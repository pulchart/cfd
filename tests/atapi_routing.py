#!/usr/bin/env python3
"""the ATA CIS gate decides first; only a card it refuses is weighed as a
drive. Drives the real _t_identify through the gate against a card.resource
that serves CopyTuple/DeviceTuple from a CIS image, with the same image in
attribute memory for the ATAPI walk. Checks where each card ends up, what
GETCONFIG byte 15 then says, and that pcmciacheck's gate agrees.
Run: python3 tests/atapi_routing.py
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path
from amitools.binfmt.BinFmt import BinFmt
from amitools.binfmt.Relocate import Relocate
from amitools.vamos.machine import Machine
from toolchain import PTABLE_SRC, ROOT, VASM

BASE, UNIT, DEV, ATTR, EXEC, CARD, CFG, STACK = (
    0x10000,
    0x100000,
    0x140000,
    0x200000,
    0x280000,
    0x2C0000,
    0x2E0000,
    0x300000,
)
EQ = (
    "CFD_ExecBase",
    "CFD_CardBase",
    "CFD_AtapiOn",
    "CFU_AtapiOnSeen",
    "CFU_AtapiJudged",
    "CFU_AtapiRefused",
    "CFU_Optical",
    "CFU_AtapiCfgBase",
    "CFU_AttrPtr",
    "CFU_OpenFlags",
    "CFU_EventFlags",
    "CARD_STATUSF_CCDET",
    "ReadCardStatus",
    "BeginCardAccess",
    "EndCardAccess",
    "ReleaseCard",
    "CardResetCard",
    "CardProgramVoltage",
    "CopyTuple",
    "DeviceTuple",
    "WaitIO",
    "SendIO",
    "CheckIO",
    "_AbortIO",
)


def build(tmp):
    obj = tmp / "cfd"
    lst = tmp / "cfd.lst"
    subprocess.run(
        [
            VASM,
            "-quiet",
            "-Fhunkexe",
            "-m68000",
            "-DATAPI=1",
            "-DFUNCEXT_VOTING=1",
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
            v = int(m.group(2), 16)
            eq[m.group(1)] = v - (1 << 32) if v >> 31 else v
    for n in EQ:
        assert n in eq, "missing equate " + n
    return BinFmt().load_image(str(obj)), eq


GATE_MAIN = r"""
int main(void){
  int n=0; char line[16];
  while(scanf("%2s",line)==1){ unsigned v; sscanf(line,"%x",&v); CIS_IMAGE[n*2]=(UBYTE)v; n++; }
  printf("%d\n",AtaGate());
  return 0;
}
"""
PRELUDE = r"""
#include <stdio.h>
typedef unsigned char UBYTE; typedef unsigned short UWORD; typedef unsigned long ULONG;
#define CISTPL_DEVICE 0x01
#define CISTPL_VERS_1 0x15
#define CISTPL_CONFIG 0x1a
#define CISTPL_CFTABLE_ENTRY 0x1b
#define CISTPL_FUNCID 0x21
#define CISTPL_FUNCE  0x22
static UBYTE CIS_IMAGE[4096];
static UBYTE CisByte(int offset){ return offset*2 < (int)sizeof(CIS_IMAGE) ? CIS_IMAGE[offset*2] : 0; }
"""


def build_gate(tmp):
    src = (ROOT / "src/pcmciacheck.c").read_text()
    body = src[
        src.index("#define ATAPI_CISMAX") : src.index("/* What the card offers, entry by entry.")
    ]
    out = tmp / "gate.c"
    out.write_text(PRELUDE + body + GATE_MAIN)
    exe = tmp / "gate"
    subprocess.run(["cc", "-std=c99", "-O1", "-w", "-o", str(exe), str(out)], check=True)
    return exe


def tuples(cis):
    pos = 0
    while pos + 1 < len(cis):
        code = cis[pos]
        if code == 0xFF:
            return
        if code == 0:
            pos += 1
            continue
        link = cis[pos + 1]
        yield code, cis[pos : pos + 2 + link]
        pos += 2 + link


class Rig:
    def __init__(self, image, eq):
        self.eq = eq
        self.trace = []
        self.m = Machine.from_name("68000", ram_size=16384)
        self.cpu, self.mem = self.m.get_cpu(), self.m.get_mem()
        self.mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
        self.syms = {
            s.name.decode(): BASE + s.offset
            for s in image.get_segments()[0].get_symtab().get_symbols()
        }
        self.mem.w32(4, EXEC)
        self.mem.w32(DEV + eq["CFD_ExecBase"], EXEC)
        self.mem.w32(DEV + eq["CFD_CardBase"], CARD)
        self.mem.w32(UNIT + eq["CFU_AttrPtr"], ATTR)
        self.mem.w16(UNIT + eq["CFU_OpenFlags"], 4)  # compat: reset through card.resource
        self.cis = b""
        self.late = {}
        self.devtype = None
        r = self

        def copytuple():
            buf, code, size = r.cpu.r_reg(8), r.cpu.r_reg(1) & 0xFF, r.cpu.r_reg(0) & 0xFFFF
            r.note(("CopyTuple", code))
            if r.late.get(code, 0):  # not readable yet
                r.late[code] -= 1
                r.note(("CopyTuple miss", code))
                r.d0(0)
                return
            for c, t in tuples(r.cis):
                if c == code:
                    r.mem.w_block(buf, bytes(t[:size]))
                    r.d0(1)
                    return
            r.d0(0)

        def devicetuple():
            t = r.mem.r_block(r.cpu.r_reg(8), 3)
            st = r.cpu.r_reg(9)
            typ = r.devtype if r.devtype is not None else (t[2] >> 4 if t[1] else 0)
            r.mem.w32(st, 0x800)
            r.mem.w32(st + 4, 250)
            r.mem.w8(st + 8, typ)
            r.d0(st)

        self.hook(CARD, eq["CopyTuple"], copytuple)
        self.hook(CARD, eq["DeviceTuple"], devicetuple)
        self.hook(CARD, eq["ReadCardStatus"], lambda: r.d0(eq["CARD_STATUSF_CCDET"]))
        self.hook(CARD, eq["BeginCardAccess"], lambda: r.d0(1))
        self.hook(CARD, eq["EndCardAccess"], lambda: r.d0(1))
        self.hook(CARD, eq["ReleaseCard"], lambda: r.note("ReleaseCard"))
        self.hook(CARD, eq["CardResetCard"], lambda: r.d0(1))
        self.hook(CARD, eq["CardProgramVoltage"], lambda: (r.note("5V"), r.d0(1)))
        self.hook(EXEC, eq["WaitIO"], lambda: None)
        # CFU_TimeReq as a deadline: done after a second of Wait40s
        self.hook(EXEC, eq["SendIO"], lambda: setattr(r, "armed", r.trace.count("Wait40")))
        self.hook(EXEC, eq["CheckIO"], lambda: r.d0(r.trace.count("Wait40") - r.armed >= 25))
        self.hook(EXEC, eq["_AbortIO"], lambda: None)
        self.armed = 0
        self.stub("Wait40", lambda: r.note("Wait40"))
        for name in ("_MountAgentSignal", "ConfigureHBA", "NotifyClients"):
            self.stub(name)
        self.stub("_AtapiIdentify", lambda: (r.note("IDENTIFY PACKET"), r.d0(0)))
        for name in (
            "_t_cis_gate_end",
            "_t_identify_failed",
            "_t_iok",
            "_t_check",
            "_AtapiReportRefused",
        ):
            self.mark(name)

    def hook(self, base, lvo, fn):
        t = self.m.get_traps().alloc(lambda op, pc, f=fn: f())
        self.mem.w16(base + lvo, 0xA000 | t)
        self.mem.w16(base + lvo + 2, 0x4E75)

    def stub(self, name, fn=None):
        t = self.m.get_traps().alloc(lambda op, pc, f=fn: f() if f else None)
        self.mem.w16(self.syms[name], 0xA000 | t)
        self.mem.w16(self.syms[name] + 2, 0x4E75)

    def mark(self, name):
        self.stub(name, lambda n=name: self.trace.append(n))

    def note(self, what):
        self.trace.append(what)

    def d0(self, v):
        self.cpu.w_reg(0, v & 0xFFFFFFFF)

    def go(self, label, a0=None):
        for r in range(15):
            self.cpu.w_reg(r, 0x77770000 + r)
        if a0 is not None:
            self.cpu.w_reg(8, a0)
        self.cpu.w_reg(11, UNIT)
        self.cpu.w_reg(12, DEV)
        self.cpu.w_reg(14, CARD)
        self.m.prepare(self.syms[label], STACK)
        st = self.m.execute(4000000)
        assert self.m.was_exit(st), label + " did not settle"

    def insert(self, cis, on, late=None, devtype=None):
        """devtype: what DeviceTuple reports, when card.resource differs from
        the raw CIS bytes"""
        self.cis = cis
        self.trace = []
        self.late = dict(late or {})
        self.devtype = devtype
        self.mem.w_block(ATTR, bytes(2048))
        for i, b in enumerate(cis):
            self.mem.w8(ATTR + 2 * i, b)
        self.mem.w8(DEV + self.eq["CFD_AtapiOn"], on)
        self.mem.w8(UNIT + self.eq["CFU_AtapiOnSeen"], on)
        self.go("_t_identify")
        t = self.trace
        waits = t[t.index("5V") :].count("Wait40") if "5V" in t else -1
        self.go("_AtapiConfig", a0=CFG)
        b15 = self.mem.r8(CFG + 3)
        return [x for x in t if x not in ("Wait40", "5V") and not isinstance(x, tuple)], waits, b15

    def close(self):
        self.m.cleanup()


def tpl(code, data=b""):
    return bytes([code, len(data)]) + data


H = bytes.fromhex
# Transcend TS16GCF133 from pcmciacheck -cis: CONFIG, CFTABLE, FUNCID, FUNCE IDE
# and VERS_1 verbatim; DEVICE/DEVICE_OC data and the second FUNCE reconstructed
TS16G = (
    H("01 04 df 79 01 ff")
    + H("1c 05 02 df ff ff ff")
    + H("18 02 df 01")
    + H("20 04 f1 00 01 01")
    + H("15 19 04 01")
    + b"TRANSCEND\0TS16GCF133\0"
    + H("00 ff")
    + H("21 02 04 01")
    + H("22 02 01 01")
    + H("22 03 02 0c 0f")
    + H("1a 05 01 03 00 02 0f")
    + H("1b 08 c0 c0 a1 01 55 08 00 20")
    + H("1b 06 00 01 21 b5 1e 4d")
    + H("1b 0a c1 41 99 01 55 64 f0 ff ff 20")
    + H("1b 06 01 01 21 b5 1e 4d")
    + H("1b 0f c2 41 99 01 55 ea 61 f0 01 07 f6 03 01 ee 20")
    + H("1b 06 02 01 21 b5 1e 4d")
    + H("1b 0f c3 41 99 01 55 ea 61 70 01 07 76 03 01 ee 20")
    + H("1b 06 03 01 21 b5 1e 4d")
    + H("14 00 ff")
)
# the PCMCIA CD-ROM I2, byte for byte from its own -cis dump (raw CIS:
# DEVICE type 0)
I2 = (
    H("01 03 00 00 ff 15 14 04 01")
    + b"PCMCIA\0CD-ROM\0I2\0\xff"
    + H("1a 05 01 03 00 01 03")
    + H("1b 0c c1 81 18 ca 61 70 01 07 76 03 01 2f")
    + H("1b 0b 02 18 ca 61 e8 01 07 ee 03 01 2b")
    + H("1b 0b 03 18 ca 61 68 01 07 6e 03 01 2a")
    + H("40 13 00 41")
    + b"RGOSY\0RESEARCH\x009\0\xff"
    + bytes(3)
    + H("14 00 ff")
)
I2_WIRING = H("1a 05 01 03 00 01 03") + H("1b 0c c1 81 18 ca 61 70 01 07 76 03 01 2f")
# an adapter calling itself a fixed disk without the IDE extension: the gate
# refuses it, so its wiring is weighed
FUNCID_ONLY = H("01 03 00 00 ff") + tpl(0x21, H("04 00")) + I2_WIRING + H("ff")
# a disk over IDE declared by DEVICE and FUNCE alone
FUNCE_ONLY = (
    H("01 03 d0 00 ff")
    + tpl(0x22, H("01 01"))
    + H("1a 05 01 03 00 02 0f")
    + H("1b 0f c2 41 99 01 55 ea 61 f0 01 07 f6 03 01 ee 20")
    + H("ff")
)
# a network card: neither a disk nor wiring we drive
LAN = (
    H("01 03 00 00 ff")
    + tpl(0x21, H("06 00"))
    + H("1a 05 01 03 00 02 0f")
    + H("1b 08 c1 41 99 01 55 08 00 20")
    + H("ff")
)

CASES = [
    # name,           cis,         on, route,              b15
    ("TS16G off", TS16G, 0, ["_t_cis_gate_end"], 0),
    ("TS16G on", TS16G, 1, ["_t_cis_gate_end"], 0),
    ("I2 raw on", I2, 1, ["IDENTIFY PACKET", "_t_identify_failed"], 1),
    ("I2 raw off", I2, 0, ["_AtapiReportRefused", "ReleaseCard", "_t_check"], 1),
    ("FUNCID only on", FUNCID_ONLY, 1, ["IDENTIFY PACKET", "_t_identify_failed"], 1),
    ("FUNCE only on", FUNCE_ONLY, 1, ["_t_cis_gate_end"], 0),
    ("LAN on", LAN, 1, ["ReleaseCard", "_t_check"], 2),
]

bad = []


def check(name, cond, detail=""):
    print(f"  {name:44} {'ok ' if cond else 'FAIL'} {detail}")
    if not cond:
        bad.append(name)


with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))
    gate = build_gate(Path(t))
    r = Rig(image, eq)
    try:
        for name, cis, on, route, b15 in CASES:
            tr, waits, got15 = r.insert(cis, on)
            check(name + ": route", tr == route, str(tr))
            check(name + ": GETCONFIG byte 15", got15 == b15, str(got15))
            ata = "_t_cis_gate_end" in route
            tool = int(
                subprocess.run(
                    [str(gate)],
                    input=" ".join("%02x" % b for b in cis),
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
            check(name + ": pcmciacheck gate agrees", tool == ata, str(tool))
            if name == "I2 raw on":
                check("I2 raw: gate read again for a second", waits == 25, str(waits))
        # a FUNCE whose data would run past the CIS the tool reads is not read
        edge = (
            H("01 03 d0 00 ff")
            + tpl(0x80, bytes(250))
            + tpl(0x80, bytes(251))
            + H("22 02")
            + H("01 01 ff")
        )
        assert edge.index(b"\x22\x02") == 510
        tool = int(
            subprocess.run(
                [str(gate)],
                input=" ".join("%02x" % b for b in edge),
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        check("pcmciacheck gate: FUNCE past the CIS end", tool == 0, str(tool))
        # a CF after a refused drive must not inherit the drive's state
        r.insert(I2, 0)
        tr, _, b15 = r.insert(TS16G, 0)
        check("I2 then TS16G: route", tr == ["_t_cis_gate_end"], str(tr))
        check("I2 then TS16G: byte 15", b15 == 0, str(b15))
        check("I2 then TS16G: judged cleared", r.mem.r8(UNIT + eq["CFU_AtapiJudged"]) == 0)
        # a FUNCE that becomes readable only after several reads keeps the
        # card on the ATA path: the gate retries, PACKET is never sent
        tr, _, b15 = r.insert(TS16G, 1, late={0x22: 4})
        misses = r.trace.count(("CopyTuple miss", 0x22))
        check("late FUNCE: retried until readable", misses == 4, str(misses))
        check("late FUNCE: ATA route, no IDENTIFY PACKET", tr == ["_t_cis_gate_end"], str(tr))
        check("late FUNCE: byte 15", b15 == 0, str(b15))
        # no CIS yet after the reset: the gate is read again until it is
        tr, waits, b15 = r.insert(TS16G, 1, late={0x01: 3, 0x21: 3})
        check("CIS not ready: gate read again", waits == 3, str(waits))
        check("CIS not ready: ATA route, no IDENTIFY PACKET", tr == ["_t_cis_gate_end"], str(tr))
        # the I2 as card.resource reports it on hardware: DeviceTuple says
        # 0x0D although the raw dump gives type 0, so the drive reaches the
        # wiring check through the FUNCE give-up, not through FUNCID
        for on, route in (
            (1, ["IDENTIFY PACKET", "_t_identify_failed"]),
            (0, ["_AtapiReportRefused", "ReleaseCard", "_t_check"]),
        ):
            tr, waits, b15 = r.insert(I2, on, devtype=0x0D)
            reads = r.trace.count(("CopyTuple", 0x22))
            check(f"I2 DEVICE 0x0D, ATAPI {on}: FUNCE ten times a read", reads == 260, str(reads))
            check(f"I2 DEVICE 0x0D, ATAPI {on}: gate read for a second", waits == 25, str(waits))
            check(f"I2 DEVICE 0x0D, ATAPI {on}: route", tr == route, str(tr))
            check(f"I2 DEVICE 0x0D, ATAPI {on}: byte 15", b15 == 1, str(b15))
        # a refused drive, a real removal, then a CF
        r.insert(I2, 0)
        r.trace = []
        r.go("_t_disown")
        tr, _, b15 = r.insert(TS16G, 0)
        check("I2, removal, TS16G: route", tr == ["_t_cis_gate_end"], str(tr))
        check(
            "I2, removal, TS16G: nothing turned away", r.mem.r8(UNIT + eq["CFU_AtapiRefused"]) == 0
        )
        check("I2, removal, TS16G: byte 15", b15 == 0, str(b15))
        # removal forgets the judgement even though the walk's bases stay
        r.insert(I2, 0)
        r.trace = []
        r.go("_t_disown")
        check("removal: judged cleared", r.mem.r8(UNIT + eq["CFU_AtapiJudged"]) == 0)
        check(
            "removal: walk bases left as they were",
            r.mem.r16(UNIT + eq["CFU_AtapiCfgBase"]) == 0x100,
            hex(r.mem.r16(UNIT + eq["CFU_AtapiCfgBase"])),
        )
        r.go("_AtapiConfig", a0=CFG)
        check("removal: byte 15", r.mem.r8(CFG + 3) == 0, str(r.mem.r8(CFG + 3)))
    finally:
        r.close()
print(
    f"{len(bad)} routing check(s) failed"
    if bad
    else "every card takes the route the gate gives it",
    file=sys.stderr,
)
sys.exit(1 if bad else 0)
