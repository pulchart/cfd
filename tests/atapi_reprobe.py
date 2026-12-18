#!/usr/bin/env python3
"""a changed ATAPI setting cycles only an optical unit or a drive we turned
away, which is given back and identified again when it returns as an
insertion. A card the ATA gate took keeps working: no matcher, no
ReleaseCard, no client notification. Drives the real _AtapiReprobe with the setting moved
both ways.
Run: python3 tests/atapi_reprobe.py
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

BASE, UNIT, DEV, EXEC, CARD, STACK = 0x10000, 0x100000, 0x140000, 0x280000, 0x2C0000, 0x300000
OWNCARD, RELEASECARD = 6, 12
NEED = (
    "CFD_ExecBase",
    "CFD_CardBase",
    "CFD_AtapiOn",
    "CFU_AtapiOnSeen",
    "CFU_AtapiRefused",
    "CFU_Optical",
    "CFU_DriveSize",
    "CFU_IDEAddr",
    "CFU_PLength",
    "CFU_AtapiChanged",
    "CFU_CardHandle",
    "CAH_CardFlags",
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
    for n in NEED:
        assert n in eq, "missing equate " + n
    return BinFmt().load_image(str(obj)), eq


def run(image, eq, on, seen, optical, refused, size):
    m = Machine.from_name("68000", ram_size=8192)
    try:
        cpu, mem = m.get_cpu(), m.get_mem()
        mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
        syms = {
            s.name.decode(): BASE + s.offset
            for s in image.get_segments()[0].get_symtab().get_symbols()
        }
        mem.w32(DEV + eq["CFD_ExecBase"], EXEC)
        mem.w32(DEV + eq["CFD_CardBase"], CARD)
        trace = []

        def trap(addr, fn):
            t = m.get_traps().alloc(lambda op, pc, f=fn: f())
            mem.w16(addr, 0xA000 | t)
            mem.w16(addr + 2, 0x4E75)

        trap(CARD - RELEASECARD, lambda: trace.append("ReleaseCard"))
        trap(CARD - OWNCARD, lambda: (trace.append("OwnCard"), cpu.w_reg(0, 0)))
        for lvo in (132, 138, 324):  # Forbid, Permit, Signal
            trap(EXEC - lvo, lambda: None)
        for name in (
            "NotifyClients",
            "_MountAgentSignal",
            "_AtapiMatchCIS",
            "_AtapiTimerStop",
            "_t_identify",
            "_t_check",
        ):
            trap(syms[name], lambda n=name: (trace.append(n), cpu.w_reg(0, 0)))
        mem.w8(DEV + eq["CFD_AtapiOn"], on)
        mem.w8(UNIT + eq["CFU_AtapiOnSeen"], seen)
        mem.w8(UNIT + eq["CFU_Optical"], optical)
        mem.w8(UNIT + eq["CFU_AtapiRefused"], refused)
        mem.w32(UNIT + eq["CFU_DriveSize"], size)
        # what a working card carries; a reprobe that leaves it alone keeps it
        mem.w32(UNIT + eq["CFU_IDEAddr"], 0xA20000)
        mem.w16(UNIT + eq["CFU_PLength"], 0x1234)
        mem.w8(UNIT + eq["CFU_AtapiChanged"], 0x5A)
        mem.w8(UNIT + eq["CFU_CardHandle"] + eq["CAH_CardFlags"], 0x21)
        for r in range(15):
            cpu.w_reg(r, 0x88880000 + r)
        cpu.w_reg(11, UNIT)
        cpu.w_reg(12, DEV)
        m.prepare(syms["_AtapiReprobe"], STACK)
        assert m.was_exit(m.execute(400000)), "reprobe did not return"
        state = (
            mem.r8(UNIT + eq["CFU_AtapiOnSeen"]),
            mem.r8(UNIT + eq["CFU_Optical"]),
            mem.r8(UNIT + eq["CFU_AtapiRefused"]),
            mem.r32(UNIT + eq["CFU_DriveSize"]),
        )
        kept = (
            mem.r32(UNIT + eq["CFU_IDEAddr"]) == 0xA20000
            and mem.r16(UNIT + eq["CFU_PLength"]) == 0x1234
            and mem.r8(UNIT + eq["CFU_AtapiChanged"]) == 0x5A
            and mem.r8(UNIT + eq["CFU_CardHandle"] + eq["CAH_CardFlags"]) == 0x21
        )
        return trace, state, kept
    finally:
        m.cleanup()


CYCLE = [
    "NotifyClients",
    "_MountAgentSignal",
    "_AtapiTimerStop",
    "ReleaseCard",
    "OwnCard",
    "_t_check",  # the card comes back as an insertion
]
CASES = [
    # name,                         on,seen,optical,refused,size,    trace,       state after
    ("live ATA card, setting 0->1", 1, 0, 0, 0, 0x1DCF000, ["_t_check"], (1, 0, 0, 0x1DCF000)),
    ("live ATA card, setting 1->0", 0, 1, 0, 0, 0x1DCF000, ["_t_check"], (0, 0, 0, 0x1DCF000)),
    ("empty slot, setting 0->1", 1, 0, 0, 0, 0, ["_t_check"], (1, 0, 0, 0)),
    ("optical unit, setting 1->0", 0, 1, 0xFF, 0, 0x48000, CYCLE, (0, 0, 0, 0)),
    ("optical, empty tray, 1->0", 0, 1, 0xFF, 0, 0, CYCLE, (0, 0, 0, 0)),
    ("drive turned away, 0->1", 1, 0, 0, 0xFF, 0, CYCLE, (1, 0, 0, 0)),
    ("optical unit, no real change", 1, 1, 0xFF, 0, 0x48000, ["_t_check"], (1, 0xFF, 0, 0x48000)),
]

bad = []


def check(name, cond, detail=""):
    print(f"  {name:46} {'ok ' if cond else 'FAIL'} {detail}")
    if not cond:
        bad.append(name)


with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))
    for name, on, seen, opt, ref, size, want, after in CASES:
        tr, state, kept = run(image, eq, on, seen, opt, ref, size)
        check(name, tr == want, str(tr))
        check(name + ": state", state == after, str(tuple(hex(x) for x in state)))
        if want == ["_t_check"]:
            check(name + ": unit and handle untouched", kept)
print(
    f"{len(bad)} reprobe check(s) failed" if bad else "the setting cycles only what it governs",
    file=sys.stderr,
)
sys.exit(1 if bad else 0)
