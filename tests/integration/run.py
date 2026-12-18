#!/usr/bin/env python3
"""compactflash.device, ptable.library and fat95 on an emulated PCMCIA IDE
card (WinUAE, A1200 or A600).

    run.py --os NAME [--config FILE] [--scenario NAME ...] [--work DIR]
    run.py --list

Runs in an amiga-winuae OS image (make test-integration): AMIGA_SYSTEM is the
system directory, AMIGA_KICKSTART the ROM and AMIGA_KICKSTART_EXT its second
half. --os names the OS profile of the config. Preparation copies the system
directory and puts the driver set and the test tools on it: the driver,
ptable.library, lsptres and CFInfo from dist/, the guest tools from make,
fat95, lsfsres, dd and PFS3 from their releases unless the config names builds.
With GH_TOKEN set, fat95, lsfsres and dd come from the package of the newest
fat95 CI run instead (fat95_ci.py).
Each scenario then gets its own card image, cfd.prefs and steps; the guest
writes its findings to the host directory OUT:, and the host checks them, the
serial log (FLAGS 8) and the image. Exit 0 when every scenario passes.

WinUAE needs: the card on its PCMCIA IDE controller (the SRAM card on its
PCMCIA SRAM one), Fast RAM at most 4 MB (8 MB Zorro II overlaps the PCMCIA
window and card.resource stays off) and HANDLER_FAT in cfd.prefs. The guest
tools cardout and cardin take the card out of the slot and put it back
through uaelib function 120. UAE generates its own card CIS, so CIS routing
is not covered.
"""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import yaml
import fat95_ci
from scenarios import BASE_PREFS, CF0_MOUNTLIST, MIX, RDB, SCENARIOS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent  # relative paths in the config start here
IMAGE_SECTORS = 131072  # 64 MB card
MIX_SECTORS = 245760  # 120 MB card for the mixed layouts
BIG_SECTORS = 10485760  # 5 GB sparse card, its FAT32 partition starts past 4 GB
SRAM_BYTES = 1048576  # 1 MB SRAM card
BOOT_LIMIT = 60  # seconds to the first line in OUT:log.txt
GPT_FAT = "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"

# this repository's builds (make)
BUILDS = {
    "cfd": "dist/full/68020/devs/compactflash.device",
    "cfinfo": "dist/c/CFInfo",
    "ptable": "dist/full/68020/libs/ptable.library",
    "lsptres": "dist/c/lsptres",
}
# guest tools (make devinfo holdfile cardout cardin noreq)
GUEST_TOOLS = [
    ROOT / "build/tools" / n for n in ("devinfo", "holdfile", "cardout", "cardin", "noreq")
]
# releases fetched into build/deps when the config names no build:
# key: (url, SHA-256 of the download, file in the lha archive or None for a plain file)
FAT95_LHA = "https://github.com/pulchart/fat95/releases/download/v20261115/fat95.v20261115.lha"
FAT95_SHA256 = "0493cea074caccda415716ff0035fad06ee88a86e61a1e48419f89afed36e758"
RELEASES = {
    "fat95": (FAT95_LHA, FAT95_SHA256, "fat95/l/68020/fat95"),
    "lsfsres": (FAT95_LHA, FAT95_SHA256, "fat95/c/lsfsres"),
    "dd": (FAT95_LHA, FAT95_SHA256, "fat95/c/dd"),
    "pfs3": (
        "https://github.com/pulchart/pfs3aio/releases/download/20261119-1/pfs3aio-20261119-1-020-gcc13",
        "7d42e1257752299572c0453394c04c6d5d37128abda6a0d454654db8e72a3761",
        None,
    ),
    "pfs3_000": (
        "https://github.com/pulchart/pfs3aio/releases/download/20261119-1/pfs3aio-20261119-1-000-gcc13",
        "e9dcdf57ae350f00639cfe82a30eb0698b3108abb08d5483799e58bd67b7b6a8",
        None,
    ),
}
DEPS = ROOT / "build/deps"
PATH_KEYS = (*BUILDS, *RELEASES, "work")

STARTUP = """SetPatch >NIL:
FailAt 200
MakeDir RAM:T RAM:ENV
Assign >NIL: ENV: RAM:ENV
Assign >NIL: T: RAM:T
Echo "start" >OUT:log.txt
noreq
Execute OUT:steps
OUT:CFInfo >OUT:cfinfo.txt
Echo "DONE" >OUT:done
"""


def sh(*a, **k):
    return subprocess.run([str(x) for x in a], check=True, capture_output=True, **k)


def fetch(key):
    """A release file, downloaded once into build/deps and checked by SHA-256."""
    url, sha256, member = RELEASES[key]
    name = url.rsplit("/", 1)[1]
    dest = DEPS / (member or name)
    if not dest.exists():
        download = DEPS / name
        if not download.exists():
            data = urllib.request.urlopen(url).read()
            if hashlib.sha256(data).hexdigest() != sha256:
                sys.exit("%s: unexpected SHA-256" % url)
            DEPS.mkdir(parents=True, exist_ok=True)
            download.write_bytes(data)
        if member:
            sh("lha", "-xqw=%s" % DEPS, download)
            # lha keeps the archive's owner, a foreign uid outside the container
            sh("chown", "-R", "%d:%d" % (os.getuid(), os.getgid()), DEPS)
    return dest


def from_archive(lha, key):
    """fat95, lsfsres or dd out of a fat95 package, unpacked next to it."""
    member = RELEASES[key][2]
    dest = lha.parent / member
    if not dest.exists() or dest.stat().st_mtime < lha.stat().st_mtime:
        sh("lha", "-xqfw=%s" % lha.parent, lha)
        sh("chown", "-R", "%d:%d" % (os.getuid(), os.getgid()), lha.parent)
    return dest


def prepare(cfg, osc, work):
    """The boot volume, a copy of the system directory; returns the WinUAE
    line that attaches it."""
    sysdir = work / "boot"
    shutil.copytree(os.environ["AMIGA_SYSTEM"], sysdir, symlinks=True)
    subprocess.run(["chmod", "-R", "u+w", str(sysdir)], check=True)  # an ISO tree is read-only
    if not (sysdir / "C/Format").exists():  # AmigaOS keeps it in System/
        shutil.copyfile(sysdir / "System/Format", sysdir / "C/Format")
    payload = [
        (ROOT / "build/tools/noreq", "C/noreq"),
        (cfg["lsptres"], "C/lsptres"),
        (cfg["lsfsres"], "C/lsfsres"),
        (cfg["dd"], "C/dd"),
        (cfg["cfd"], "Devs/compactflash.device"),
        (cfg["ptable"], "Libs/ptable.library"),
        (cfg["fat95"], "L/fat95"),
    ]
    for src, dest in payload:
        shutil.copyfile(src, sysdir / dest)
    startup = STARTUP if osc.get("setpatch", True) else STARTUP.replace("SetPatch >NIL:\n", "")
    (sysdir / "S/Startup-Sequence").write_text(startup)
    return sysdir, ["filesystem2=rw,Boot:Boot:%s,10" % sysdir]


def ntfs_volume(path, sectors):
    """An NTFS boot sector, enough for a handler to tell the volume apart."""
    with path.open("r+b") as f:
        f.write(b"\xeb\x52\x90NTFS    " + (512).to_bytes(2, "little") + b"\x08")
        f.seek(0x28)
        f.write((sectors - 1).to_bytes(8, "little"))
        f.seek(510)
        f.write(b"\x55\xaa")


def mix_partition(path, fs, sectors, payload):
    path.unlink(missing_ok=True)
    if fs.startswith("fat"):
        bits = fs[3:]
        extra = ["-s", "1"] if bits == "32" else []
        sh("mkfs.fat", "-C", "-F", bits, *extra, "-n", fs.upper(), path, sectors // 2)
        tmp = path.with_suffix(".payload")
        tmp.write_bytes(payload)
        sh("mcopy", "-i", path, tmp, "::payload.bin")
        tmp.unlink()
        return
    with path.open("wb") as f:
        f.truncate(sectors * 512)
    if fs == "ntfs":
        ntfs_volume(path, sectors)
    else:
        sh("mkfs.exfat", "-L", "EXFAT", path)


def card_image(d, layout, payload, cfg, name="cf.hdf"):
    hdf = d / name
    if layout == "sram":
        with hdf.open("wb") as f:
            f.truncate(SRAM_BYTES)
        return hdf, []
    if layout == "rdb":
        cmd = ["rdbtool", "-f", str(hdf), "create", "size=64Mi", "+", "init", "rdb_cyls=32", "+",
               "fsadd", str(cfg["pfs3"]), "dostype=0x50465303"]  # fmt: skip
        for name, dostype, _ in RDB:
            cmd += [
                "+",
                "add",
                "name=%s" % name,
                "size=48%",
                "dostype=0x%08X" % dostype,
                "bs=512",
                "pri=-10",
            ]
        subprocess.run(cmd, check=True, capture_output=True)
        return hdf, []
    mix = layout.endswith("_mix")
    with hdf.open("wb") as f:
        f.truncate(
            (MIX_SECTORS if mix else BIG_SECTORS if layout == "big" else IMAGE_SECTORS) * 512
        )
    if layout == "mbr_mix":
        first = MIX[0]
        table = "label: dos\nstart=2048, size=%d, type=%x\ntype=f\n" % (
            first[1],
            first[2],
        ) + "".join("size=%d, type=%x\n" % (n, t) for _, n, t in MIX[1:])
    elif layout == "gpt_mix":
        table = "label: gpt\n" + "".join("size=%d, type=%s\n" % (n, GPT_FAT) for _, n, _ in MIX)
    elif layout == "big":
        table = "label: dos\nstart=9437184, size=524288, type=c\n"
    else:
        table = "label: dos\nstart=2048, size=126976, type=6\n"
    subprocess.run(
        ["sfdisk", "-q", str(hdf)], input=table, text=True, check=True, capture_output=True
    )
    dump = sh("sfdisk", "-J", hdf, text=True).stdout
    parts = [(p["start"], p["size"]) for p in json.loads(dump)["partitiontable"]["partitions"]
             if str(p["type"]).lower() not in ("5", "f")]  # not the extended container  # fmt: skip
    fss = [m[0] for m in MIX] if mix else ["fat32" if layout == "big" else "fat16"]
    for i, ((start, size), fs) in enumerate(zip(parts, fss, strict=True)):
        part = d / ("part%d.img" % i)
        mix_partition(part, fs, size, payload)
        sh(
            "dd",
            "if=%s" % part,
            "of=%s" % hdf,
            "bs=512",
            "seek=%d" % start,
            "conv=notrunc,sparse",
            "status=none",
        )
        part.unlink()
    return hdf, parts


def winuae_pids(pgid):
    """Live WinUAE processes in the process group of xvfb-run."""
    pids = []
    for d in Path("/proc").iterdir():
        try:
            stat = (d / "stat").read_text()
        except OSError:
            continue
        name, f = stat[stat.index("(") + 1 : stat.rindex(")")], stat[stat.rindex(")") + 2 :].split()
        if name == "winuae" and f[0] != "Z" and int(f[2]) == pgid:  # state, pgrp
            pids.append(int(d.name))
    return pids


def stop(p):
    # WinUAE first, so it exits cleanly before Xvfb goes
    for pid in winuae_pids(p.pid):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, 15)
    for _ in range(30):
        if not winuae_pids(p.pid):
            break
        time.sleep(0.1)
    for sig in (15, 9):  # the emulator can outlive SIGTERM once the guest hangs
        try:
            os.killpg(p.pid, sig)
        except ProcessLookupError:
            break
        time.sleep(3)
    p.wait()


class Result:
    def __init__(self, cfg, d, hdf, parts, payload, up):
        self.cfg, self.out, self.hdf, self.parts, self.payload, self.up = (
            cfg,
            d / "out",
            hdf,
            parts,
            payload,
            up,
        )
        self.serial = (d / "serial.txt").read_text(errors="replace")

    def text(self, name):
        p = self.out / name
        return p.read_text(errors="replace") if p.exists() else ""

    def got(self, n):
        p = self.out / ("got%d.bin" % n)
        return p.read_bytes() if p.exists() else None

    def image_file(self, name, part=0):
        r = subprocess.run(["mcopy", "-n", "-i", "%s@@%d" % (self.hdf, self.parts[part][0] * 512), "::" + name, "-"],
                           capture_output=True, env=dict(os.environ, MTOOLS_SKIP_CHECK="1"))  # fmt: skip
        return r.stdout if r.returncode == 0 else None

    def ata_only(self):
        """CFInfo reports an ATA card and the driver never weighed it as an ATAPI drive."""
        info = self.text("cfinfo.txt")
        weighed = any(t in self.serial for t in ("ATAPI cor/io/ctl", "ATAPI drive in the slot"))
        return "Type:       ATA" in info and "ATAPI wiring" not in info and not weighed

    def serial_order(self, *marks):
        pos = 0
        for m in marks:
            pos = self.serial.find(m, pos)
            if pos < 0:
                return False
        return True

    def devinfo(self, dev):
        for line in self.text("devinfo.txt").splitlines():
            f = line.split()
            if f and f[0].rstrip(":").upper() == dev and len(f) >= 4:
                try:
                    return int(f[2]), int(f[3])
                except ValueError:
                    pass
        return (None, None)


def emulate(cfg, d, cfgfile, name):
    """Run WinUAE until the guest writes OUT:done or the limit passes. A start
    that dies or shows no sign of the guest by BOOT_LIMIT is tried once more:
    Xvfb now and then fails to come up. Returns (in time, seconds)."""
    out = d / "out"
    # HOME and WINUAE_INI keep the user's WinUAE settings out
    env = dict(os.environ, HOME=str(d / "home"), WINUAE_INI=str(d / "home/winuae.ini"),
               XDG_RUNTIME_DIR=str(d / "xdg"), SDL_VIDEODRIVER="x11", SDL_AUDIODRIVER="dummy")  # fmt: skip
    env.pop("WAYLAND_DISPLAY", None)
    limit = cfg["limit"]
    for attempt in (1, 2):
        with (d / "winuae.log").open("a") as emu:
            p = subprocess.Popen(["xvfb-run", "-a", cfg["winuae"], "-f", str(cfgfile)], env=env, stdout=emu,
                                 stderr=subprocess.STDOUT, start_new_session=True)  # fmt: skip
            t0 = time.monotonic()
            try:
                while (
                    time.monotonic() - t0 < limit
                    and p.poll() is None
                    and not (out / "done").exists()
                ):
                    if time.monotonic() - t0 > BOOT_LIMIT and not (out / "log.txt").exists():
                        break
                    # OUT:swap while the card is out: the other card takes its place
                    if (out / "swap").exists() and not (out / "swapped").exists():
                        (d / "cf.hdf").write_bytes((d / "cf2.hdf").read_bytes())
                        (out / "swapped").touch()
                    time.sleep(1)
                took = time.monotonic() - t0
                in_time = (out / "done").exists() and took <= limit
                if in_time:
                    time.sleep(1)  # let the last host write land
            finally:
                stop(p)
        if (out / "log.txt").exists():
            return in_time, took
        if attempt == 1:
            print("  %s: the guest did not start, starting WinUAE again" % name)
    return False, took


def run(cfg, osname, osc, sysdir, boot, work, name, sc):
    d = work / name
    for sub in ("out", "xdg", "home"):
        (d / sub).mkdir(parents=True)
    out = d / "out"
    payload, up = os.urandom(300000), os.urandom(70000)
    hdf, parts = card_image(d, sc.get("layout", "mbr"), payload, cfg)
    other = os.urandom(300000) if sc.get("other_card") else None
    if other:
        card_image(d, "mbr", other, cfg, "cf2.hdf")
    (out / "up.bin").write_bytes(up)
    if "big.bin" in sc["steps"]:
        (out / "big.bin").write_bytes(os.urandom(32 << 20))
    # the driver reads SYS:Prefs/Env-Archive/cfd.prefs when ENV: has none
    prefs = {**BASE_PREFS, **osc.get("prefs", {}), **sc.get("prefs", {})}
    archive = sysdir / "Prefs/Env-Archive"
    archive.mkdir(parents=True, exist_ok=True)
    (archive / "cfd.prefs").write_text("".join("%s %s\n" % kv for kv in prefs.items()))
    (out / "yes").write_text("y\ny\ny\n\n\n")
    for tool in GUEST_TOOLS:
        shutil.copyfile(tool, out / tool.name)
    shutil.copyfile(cfg["cfinfo"], out / "CFInfo")
    if "mountlist" in sc:
        (out / sc["mountlist"]).write_text(CF0_MOUNTLIST.format(name=sc["mountlist"]))
    (out / "steps").write_text(sc["steps"].format(wait=cfg["wait"], copy=osc.get("copy", "Copy")))
    serial = d / "serial.txt"
    serial.touch()
    rom, ext = os.environ["AMIGA_KICKSTART"], os.environ.get("AMIGA_KICKSTART_EXT")
    if "model" in osc:  # the image keeps each model's ROM as <model>.rom beside it
        rom = str(Path(rom).with_name(osc["model"] + ".rom"))
    model, cpu = osc.get("model", "A1200"), str(osc.get("cpu", "68020"))
    if sc.get("layout") == "sram":
        card = ["pcmciasram_rom_file=%s" % hdf, "pcmciasram_rom_options=inserted=true"]
    else:
        card = ["pcmciaide_rom_file=:ENABLED", "pcmciaide_rom_options=inserted=true",
                "hardfile2=rw,DH1:%s,0,0,0,512,0,,ide0_pcmciaide" % hdf]  # fmt: skip
    lines = (
        ["use_gui=no", "chipset=%s" % ("aga" if model == "A1200" else "ecs"), "chipset_compatible=%s" % model,
         "cpu_model=%s" % cpu, "cpu_24bit_addressing=%s" % ("false" if cpu == "68040" else "true"),
         "cpu_speed=max", "cpu_compatible=false", "chipmem_size=4", "fastmem_size=4", "kickstart_rom_file=%s" % rom]
        + (["fpu_model=68040", "cycle_exact=false"] if cpu == "68040" else [])  # 68000 and 68020 stay cycle-exact
        + (["kickstart_ext_rom_file=%s" % ext] if ext else [])
        + ["nr_floppies=0", "floppy0type=-1", "joyport1=none", "filesystem2=rw,OUT:OUT:%s,-128" % out]
        + boot + list(osc.get("uae", []))
        + ["pcmcia=true", *card, "unix.serial_port=%s" % serial, ""]
    )  # fmt: skip
    cfgfile = d / "run.uae"
    cfgfile.write_text("\n".join(lines))
    in_time, took = emulate(cfg, d, cfgfile, name)
    r = Result(cfg, d, hdf, parts, payload, up)
    r.other = other
    checks = [("finished in time", in_time), *sc["checks"](r)]
    print("== %s %s: %s" % (osname, name, sc["doc"]))
    for what, ok in checks:
        print("  %-48s %s" % (what, "ok" if ok else "FAIL"))
    passed = all(ok for _, ok in checks)
    print("  %s in %.0f s, %s" % ("PASS" if passed else "FAIL", took, d))
    return passed


def resolve(value):
    """A config path: absolute as given, relative from the repository root."""
    p = Path(value).expanduser()
    return p if p.is_absolute() else ROOT / p


def load_config(path):
    cfg = {"winuae": "winuae", "wait": 10, "limit": 180, "work": "build/integration"}
    cfg.update(BUILDS)
    cfg.update(yaml.safe_load(path.read_text()) or {})
    if "os" not in cfg:
        sys.exit("%s lacks os" % path)
    for k in PATH_KEYS:
        if k in cfg:
            cfg[k] = resolve(cfg[k])
    return cfg


def shown(p):
    """A path relative to the repository root when it is near it."""
    try:
        return os.path.relpath(p, ROOT) if p.is_relative_to(ROOT.parent) else str(p)
    except ValueError:
        return str(p)


def main():
    sys.stdout.reconfigure(line_buffering=True)  # progress shows up in a log file
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--config", type=Path, default=Path(os.environ.get("CFD_IT_CONFIG", HERE / "config.yaml"))
    )
    ap.add_argument("--os", help="OS profile of the config")
    ap.add_argument(
        "--scenario", action="append", choices=sorted(SCENARIOS), help="run only these (repeatable)"
    )
    ap.add_argument("--list", action="store_true", help="list the scenarios and exit")
    ap.add_argument(
        "--work",
        type=Path,
        help="new directory for the run (default: a new one under the config's work)",
    )
    a = ap.parse_args()
    if a.list:
        for name, s in SCENARIOS.items():
            print("%-18s %s" % (name, s["doc"]))
        return
    cfg = load_config(a.config)
    if a.os not in cfg["os"]:
        sys.exit("--os: one of %s" % ", ".join(cfg["os"]))
    osc = cfg["os"][a.os] or {}
    unset = [v for v in ("AMIGA_SYSTEM", "AMIGA_KICKSTART") if not os.environ.get(v)]
    if unset:
        sys.exit("%s not set: run in an amiga-winuae OS image" % " and ".join(unset))
    # runs of other OS images share build/deps
    DEPS.mkdir(parents=True, exist_ok=True)
    with open(DEPS / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lha = None
        if os.environ.get("GH_TOKEN"):
            lha, source = fat95_ci.latest()
            print("  fat95: " + source)
        for k in RELEASES:
            if k not in cfg:
                cfg[k] = from_archive(lha, k) if lha and RELEASES[k][0] == FAT95_LHA else fetch(k)
    if osc.get("tier") == "68000":  # the 68000 builds of the driver, ptable.library and fat95
        for k in ("cfd", "ptable", "fat95"):
            cfg[k] = Path(str(cfg[k]).replace("/68020/", "/68000/"))
        cfg["pfs3"] = cfg["pfs3_000"]
    builds = [cfg[k] for k in (*BUILDS, *RELEASES) if not cfg[k].exists()]
    builds += [p for p in GUEST_TOOLS if not p.exists()]
    if builds:
        sys.exit("missing builds: %s" % ", ".join(map(shown, builds)))
    # a fat95 with exFAT carries the boot sector signature; the mixed cards then expect exFAT to mount
    cfg["fat95_exfat"] = b"EXFAT   " in cfg["fat95"].read_bytes()
    names = a.scenario or list(SCENARIOS)
    work = (a.work or cfg["work"] / time.strftime("cfd-it-%Y%m%d-%H%M%S")).resolve()
    if work.exists():
        sys.exit("%s exists; give a new --work directory" % work)
    work.mkdir(parents=True)
    print("%s: %s" % (a.os, " ".join(names)))
    print(
        "  fat95 %s: exFAT partitions %s"
        % (shown(cfg["fat95"]), "mount" if cfg["fat95_exfat"] else "refused")
    )
    skipped = []
    # scenarios an OS profile cannot run, with the reason
    for n, why in (osc.get("skip") or {}).items():
        if n in names and n not in skipped:
            skipped.append(n)
            print("== %s %s: %s" % (a.os, n, SCENARIOS[n]["doc"]))
            print("  SKIP: %s" % why)
    todo = [n for n in names if n not in skipped]
    sysdir, boot = prepare(cfg, osc, work)
    failed = [n for n in todo if not run(cfg, a.os, osc, sysdir, boot, work, n, SCENARIOS[n])]
    print(
        "%s: %d/%d scenarios passed%s%s"
        % (
            a.os,
            len(todo) - len(failed),
            len(todo),
            "; failed: " + ", ".join(failed) if failed else "",
            "; skipped: " + ", ".join(skipped) if skipped else "",
        )
    )
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
