#!/usr/bin/env python3
"""pcmciacheck tells the user what the driver would decide, so the two
must agree on every card. The driver's matcher runs under emulation and
pcmciacheck's analyser is compiled for the host from the same source file;
they share no code, so a disagreement here is a real finding.
Run: python3 tests/atapi_parity.py
"""

import json, re, subprocess, sys, tempfile
from pathlib import Path
from amitools.binfmt.BinFmt import BinFmt
from amitools.binfmt.Relocate import Relocate
from amitools.vamos.machine import Machine
from toolchain import PTABLE_SRC, ROOT, VASM

BASE, UNIT, DEV, ATTR, EXEC, STACK = 0x10000, 0x100000, 0x140000, 0x200000, 0x280000, 0x300000
PRELUDE = r"""
#include <stdio.h>
#include <string.h>
typedef unsigned char UBYTE; typedef unsigned short UWORD; typedef unsigned long ULONG;
#define CISTPL_VERS_1 0x15
#define CISTPL_CONFIG 0x1a
#define CISTPL_CFTABLE_ENTRY 0x1b
#define CISTPL_FUNCID 0x21
#define CISTPL_FUNCE  0x22
static UBYTE CIS_IMAGE[4096]; static int CIS_LEN;
static UBYTE CisByte(int offset){ return offset*2 < (int)sizeof(CIS_IMAGE) ? CIS_IMAGE[offset*2] : 0; }
"""
EPILOGUE = r"""
int main(int argc,char**argv){
  struct AtapiScan s; int n=0; char line[16];
  while(scanf("%2s",line)==1){ unsigned v; sscanf(line,"%x",&v); CIS_IMAGE[n*2]=(UBYTE)v; n++; }
  CIS_LEN=n;
  AtapiScanCIS(&s);
  printf("{\"ata\":%d,\"parsed\":%d,\"cfg\":%u,\"io\":%u,\"ctl\":%u}\n",
         s.ata_disk,s.parsed,
         (unsigned)s.cfg_base,(unsigned)s.io_base,(unsigned)s.ctl_base);
  return 0;
}
"""


def build_c(tmp):
    src = (ROOT / "src/pcmciacheck.c").read_text()
    a = src.index("#define ATAPI_CISMAX")
    b = src.index("/* What the card offers, entry by entry.")
    body = src[a:b]
    out = tmp / "parity.c"
    out.write_text(PRELUDE + body + EPILOGUE)
    exe = tmp / "parity"
    subprocess.run(["cc", "-std=c99", "-O1", "-w", "-o", str(exe), str(out)], check=True)
    return exe


def build_asm(tmp):
    obj = tmp / "cfd"
    lst = tmp / "cfd.lst"
    subprocess.run(
        [
            VASM,
            "-quiet",
            "-Fhunkexe",
            "-m68000",
            "-DATAPI=1",
            "-DDEBUG=1",
            "-I",
            str(PTABLE_SRC),
            "-L",
            str(lst),
            "-o",
            str(obj),
            "src/cfd.s",
        ],
        cwd=ROOT,
        check=True,
    )
    eq = {}
    for line in lst.read_text(errors="replace").splitlines():
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+E:([0-9A-Fa-f]{8})\s*$", line)
        if m:
            eq[m.group(1)] = int(m.group(2), 16)
    return BinFmt().load_image(str(obj)), eq


def run_asm(image, eq, cis):
    m = Machine.from_name("68000", ram_size=8192)
    try:
        cpu, mem = m.get_cpu(), m.get_mem()
        mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
        syms = {
            s.name.decode(): BASE + s.offset
            for s in image.get_segments()[0].get_symtab().get_symbols()
        }
        mem.w_block(ATTR, bytes(2048))
        for i, b in enumerate(cis):
            mem.w8(ATTR + 2 * i, b)
        mem.w32(UNIT + eq["CFU_AttrPtr"], ATTR)
        for r in range(15):
            cpu.w_reg(r, 0x33330000 + r)
        cpu.w_reg(11, UNIT)
        cpu.w_reg(12, DEV)
        m.prepare(syms["_OptWalkCIS"], STACK)
        assert m.was_exit(m.execute(4000000)), "walker did not return"
        return dict(
            ata=mem.r8(UNIT + eq["CFU_OptAtaDisk"]),
            parsed=1 if cpu.r_reg(0) else 0,
            cfg=mem.r16(UNIT + eq["CFU_OptCfgBase"]),
            io=mem.r16(UNIT + eq["CFU_OptIoBase"]),
            ctl=mem.r16(UNIT + eq["CFU_OptCtlBase"]),
        )
    finally:
        m.cleanup()


def tpl(code, data=b""):
    return bytes([code, len(data)]) + data


def vers1(*names):
    body = bytes([4, 1])
    for n in names:
        body += n.encode("latin-1") + b"\0"
    return tpl(0x15, body + b"\xff")


def config(base=0x100):
    return tpl(0x1A, bytes([0x01, 0x03, base & 0xFF, base >> 8, 0x03]))


def cft(
    io=0xCA, ranges=((0x170, 7), (0x376, 1)), fs=0x18, power=b"", timing=b"", indx=0xC1, iface=0x81
):
    body = (
        bytes([indx])
        + (bytes([iface]) if indx & 0x80 else b"")
        + bytes([fs])
        + power
        + timing
        + bytes([io])
    )
    if ranges:
        body += bytes([0x60 | (len(ranges) - 1)])
        for a, l in ranges:
            body += bytes([a & 0xFF, a >> 8, l])
    return tpl(0x1B, body + bytes([0x2F]))


DEVICE = tpl(0x01, bytes([0x00, 0x00, 0xFF]))
END = b"\xff"
I2 = vers1("PCMCIA", "CD-ROM", "I2")

CARDS = {
    "five-ranges": DEVICE
    + config()
    + cft(ranges=((0x100, 3), (0x110, 3), (0x120, 3), (0x170, 7), (0x376, 1)))
    + END,
    "valid-then-short-entry": DEVICE + config() + cft() + tpl(0x1B, b"\xc2") + END,
    "nondefault-io-not-inherited": DEVICE
    + config()
    + cft(iface=0x80)
    + cft(indx=0x82, ranges=((0x170, 3), (0x376, 1)))
    + cft(indx=3)
    + END,
    "nondefault-memory-not-inherited": DEVICE
    + config()
    + cft(ranges=((0x170, 3), (0x376, 1)))
    + cft(indx=0x82, iface=0x80)
    + cft(indx=3)
    + END,
    "default-without-interface-resets": DEVICE
    + config()
    + cft(ranges=((0x170, 3), (0x376, 1)))
    + cft(indx=0x42)
    + cft(indx=3)
    + END,
    "no-default-does-not-inherit": DEVICE
    + config()
    + cft(indx=0x81, ranges=((0x170, 3), (0x376, 1)))
    + cft(indx=2)
    + END,
    "real": DEVICE + I2 + config() + cft() + END,
    # a CF card announces a fixed disk over IDE; there is no ATAPI to report
    "ata-disk-card": DEVICE
    + tpl(0x21, bytes([0x04, 0x00]))
    + tpl(0x22, bytes([0x01, 0x01]))
    + config(0x200)
    + cft(ranges=((0x1F0, 7), (0x3F0, 1)))
    + END,
    # a card may carry the extension without a FUNCID, which is what the CF in
    # the slot does; either tuple is enough to say this is not an ATAPI card
    "ata-funce-only": DEVICE
    + tpl(0x22, bytes([0x02, 0x0C]))
    + tpl(0x22, bytes([0x01, 0x01]))
    + config(0x200)
    + cft(ranges=((0x1F0, 7), (0x3F0, 1)))
    + END,
    # the card in the slot, byte for byte from its own -cis dump: a second
    # version tuple and a NO_LINK follow the entries
    "real-card-dump": (
        bytes.fromhex("01 03 00 00 ff 15 14 04 01")
        + b"PCMCIA\0CD-ROM\0I2\0\xff"
        + bytes.fromhex("1a 05 01 03 00 01 03")
        + bytes.fromhex("1b 0c c1 81 18 ca 61 70 01 07 76 03 01 2f")
        + bytes.fromhex("1b 0b 02 18 ca 61 e8 01 07 ee 03 01 2b")
        + bytes.fromhex("1b 0b 03 18 ca 61 68 01 07 6e 03 01 2a")
        + bytes.fromhex("40 13 00 41")
        + b"RGOSY\0RESEARCH\09\0\xff"
        + bytes(3)
        + bytes.fromhex("14 00 ff")
    ),
    "no-vers1": DEVICE + config() + cft() + END,
    "two-strings": DEVICE + vers1("A", "B") + config() + cft() + END,
    "four-strings": DEVICE + vers1("A", "B", "C", "D") + config() + cft() + END,
    "quote-in-name": DEVICE + vers1('A"B', "C\\D", "E") + config() + cft() + END,
    "other-base": DEVICE + I2 + config(0x200) + cft() + END,
    "one-byte-base": DEVICE + I2 + tpl(0x1A, bytes([0x00, 0x03, 0x42, 0x03])) + cft() + END,
    "eight-bit": DEVICE + I2 + config() + cft(io=0xAA) + END,
    "no-ranges": DEVICE + I2 + config() + cft(io=0x4A, ranges=()) + END,
    "taskfile-only": DEVICE + I2 + config() + cft(ranges=((0x170, 7),)) + END,
    "other-host-wiring": DEVICE + I2 + config() + cft(ranges=((0x1E8, 7), (0x3EE, 1))) + END,
    "three-ranges": DEVICE + I2 + config() + cft(ranges=((0x170, 7), (0x376, 1), (0x100, 3))) + END,
    "with-power": DEVICE + I2 + config() + cft(fs=0x19, power=bytes([0x01, 0x55])) + END,
    "with-timing": DEVICE + I2 + config() + cft(fs=0x1C, timing=bytes([0x21, 0x99, 0x11])) + END,
    "power-and-timing": DEVICE
    + I2
    + config()
    + cft(fs=0x1E, power=bytes([0x03, 0x80, 0x22, 0x33]), timing=bytes([0x25, 0x10]))
    + END,
    "second-entry-wins": DEVICE
    + I2
    + config()
    + cft(ranges=((0x1E8, 7), (0x3EE, 1)))
    + cft()
    + END,
    "no-end": DEVICE + I2 + config(),
    "null-first": b"\x00" + DEVICE + I2 + config() + cft() + END,
    "link-ff": DEVICE + bytes([0x15, 0xFF]) + END,
    "long-string": DEVICE + vers1("X" * 60) + config() + END,
    "string-past-tuple": DEVICE + bytes([0x15, 0x06, 4, 1]) + b"ABCD" + config() + END,
    "short-config": DEVICE + I2 + tpl(0x1A, bytes([0x01, 0x03])) + END,
}


def lint_side_effects():
    """The host build links a real putchar, so it cannot reproduce an Amiga
    libc macro evaluating its argument twice. Refuse the pattern instead."""
    src = (ROOT / "src/pcmciacheck.c").read_text()
    hits = [
        l.strip()
        for l in src.splitlines()
        if re.search(r"\b(putchar|putc|getc|toupper|tolower)\s*\([^)]*(\+\+|--)", l)
    ]
    return hits


atacheck = []
bad = []
side = lint_side_effects()
for h in side:
    print("  SIDE EFFECT", h)
with tempfile.TemporaryDirectory() as t:
    tmp = Path(t)
    exe = build_c(tmp)
    image, eq = build_asm(tmp)
    for name, cis in CARDS.items():
        c = json.loads(
            subprocess.run(
                [str(exe)],
                input=" ".join("%02x" % b for b in cis),
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        if name == "ata-disk-card":
            atacheck.append(c["ata"] == 3)
        elif name == "ata-funce-only":
            atacheck.append(c["ata"] == 2)
        elif name == "real":
            atacheck.append(c["ata"] == 0)
        a = run_asm(image, eq, cis)
        if not a["parsed"]:
            a["cfg"] = a["io"] = a["ctl"] = 0
            a["ata"] = 0
        if not c["parsed"]:
            c["cfg"] = c["io"] = c["ctl"] = 0
            c["ata"] = 0
        same = a == c
        print(f"  {name:20} {'agree   ' if same else 'DISAGREE'} driver={a}")
        if not same:
            print(f"  {'':20}          tool  ={c}")
            bad.append(name)
if not all(atacheck) or len(atacheck) != 3:
    bad.append("ATA disk card not distinguished from an ATAPI candidate")
print(
    f"{len(CARDS) - len(bad)}/{len(CARDS)} cards read the same by driver and tool"
    f"{'' if not side else '; %d argument(s) with a side effect in a libc macro' % len(side)}",
    file=sys.stderr,
)
bad += side
for b in bad:
    print("  DISAGREE", b, file=sys.stderr)
sys.exit(1 if bad else 0)
