#!/usr/bin/env python3
"""a reprobe gives the card back and queues the handle with DELAYOWNERSHIP,
the only way AROS keeps it registered, and touches the card only when it
comes back as an insertion. Drives the real reprobe against a card.resource
that grants, refuses, and hands back a foreign owner.
Run: python3 tests/atapi_ownership.py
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
    "CFU_CardHandle",
    "CAH_CardFlags",
    "CFD_AtapiOn",
    "CFU_AtapiOnSeen",
    "CFU_AtapiRefused",
    "CFU_Optical",
    "CFU_DriveSize",
    "CARDF_REMOVEHANDLE",
)
DELAY = 4  # CARDF_DELAYOWNERSHIP, as bring-up and the reprobe register the handle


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


def run(image, eq, own_result):
    """own_result: what OwnCard answers. 0 = granted."""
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

        def release():
            trace.append(
                ("release", cpu.r_reg(0), mem.r8(UNIT + eq["CFU_CardHandle"] + eq["CAH_CardFlags"]))
            )

        def own():
            trace.append(("own", mem.r8(UNIT + eq["CFU_CardHandle"] + eq["CAH_CardFlags"])))
            cpu.w_reg(0, own_result & 0xFFFFFFFF)

        for lvo, fn in ((RELEASECARD, release), (OWNCARD, own)):
            t = m.get_traps().alloc(lambda op, pc, f=fn: f())
            mem.w16(CARD - lvo, 0xA000 | t)
            mem.w16(CARD - lvo + 2, 0x4E75)
        for lvo in (132, 138, 324):  # Forbid, Permit, Signal
            t = m.get_traps().alloc(lambda op, pc: None)
            mem.w16(EXEC - lvo, 0xA000 | t)
            mem.w16(EXEC - lvo + 2, 0x4E75)
        for name in ("NotifyClients", "_MountAgentSignal", "_AtapiTimerStop"):
            t = m.get_traps().alloc(lambda op, pc: None)
            mem.w16(syms[name], 0xA000 | t)
            mem.w16(syms[name] + 2, 0x4E75)
        # where the reprobe ends up is the whole question
        for name in ("_t_identify", "_t_check"):
            t = m.get_traps().alloc(lambda op, pc, n=name: (trace.append((n,)), cpu.w_reg(0, 0)))
            mem.w16(syms[name], 0xA000 | t)
            mem.w16(syms[name] + 2, 0x4E75)
        mem.w8(UNIT + eq["CFU_CardHandle"] + eq["CAH_CardFlags"], DELAY)
        mem.w8(DEV + eq["CFD_AtapiOn"], 1)
        mem.w8(UNIT + eq["CFU_AtapiOnSeen"], 0)
        mem.w8(UNIT + eq["CFU_AtapiRefused"], 0xFF)  # a drive we turned away
        mem.w8(UNIT + eq["CFU_Optical"], 0)
        mem.w32(UNIT + eq["CFU_DriveSize"], 0)
        for r in range(15):
            cpu.w_reg(r, 0x88880000 + r)
        cpu.w_reg(11, UNIT)
        cpu.w_reg(12, DEV)
        m.prepare(syms["_AtapiReprobe"], STACK)
        st = m.execute(400000)
        assert m.was_exit(st), "reprobe did not return"
        return trace
    finally:
        m.cleanup()


bad = []


def check(name, cond, detail=""):
    print(f"  {name:46} {'ok ' if cond else 'FAIL'} {detail}")
    if not cond:
        bad.append(name)


with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))
    RM = eq["CARDF_REMOVEHANDLE"]

    for name, result in (("granted (0)", 0), ("refused (-1)", -1), ("foreign owner", 0x00123456)):
        tr = run(image, eq, result)
        steps = [s[0] for s in tr]
        check(
            f"{name}: released, queued, card left alone",
            steps == ["release", "own", "_t_check"],
            str(steps),
        )
        rel = next(s for s in tr if s[0] == "release")
        check(f"{name}: released with REMOVEHANDLE", rel[1] == RM, hex(rel[1]))
        check(f"{name}: flags untouched while registered", rel[2] == DELAY, hex(rel[2]))
        own = next(s for s in tr if s[0] == "own")
        check(f"{name}: queued with DELAYOWNERSHIP", own[1] == DELAY, hex(own[1]))

print(
    "ownership answers handled as the contract says" if not bad else "ownership contract broken",
    file=sys.stderr,
)
for b in bad:
    print("  FAIL", b, file=sys.stderr)
sys.exit(1 if bad else 0)
