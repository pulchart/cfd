#!/usr/bin/env python3
"""the worker publishes one byte of policy and the unit task acts on it.
A byte cannot be read half written, so the question left is whether a setting
that changed and changed back still tears a mounted medium down. It must not.
Run: python3 tests/atapi_policy.py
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

BASE, UNIT, DEV, CFG, EXEC, STACK = 0x10000, 0x100000, 0x140000, 0x200000, 0x280000, 0x300000
LVO_FORBID, LVO_PERMIT, LVO_SIGNAL = 132, 138, 324
NEED = (
    "CFG_AtapiOn",
    "CFD_AtapiOn",
    "CFU_AtapiOnSeen",
    "CFD_ExecBase",
    "CFU_EventFlags",
    "CFU_CardSig",
    "CFU_Process",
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


class Dev:
    def __init__(self, image, eq):
        self.eq = eq
        self.m = Machine.from_name("68000", ram_size=8192)
        self.cpu, self.mem = self.m.get_cpu(), self.m.get_mem()
        self.mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
        self.syms = {
            s.name.decode(): BASE + s.offset
            for s in image.get_segments()[0].get_symtab().get_symbols()
        }
        self.mem.w32(DEV + eq["CFD_ExecBase"], EXEC)
        self.mem.w32(UNIT + eq["CFU_CardSig"], 1 << 7)
        self.mem.w32(UNIT + eq["CFU_Process"], 0x999000)
        self.signals = 0

        def signal():
            self.signals += 1

        for lvo, fn in (
            (LVO_FORBID, lambda: None),
            (LVO_PERMIT, lambda: None),
            (LVO_SIGNAL, signal),
        ):
            t = self.m.get_traps().alloc(lambda op, pc, f=fn: f())
            self.mem.w16(EXEC - lvo, 0xA000 | t)
            self.mem.w16(EXEC - lvo + 2, 0x4E75)

    def call(self, label):
        for r in range(15):
            self.cpu.w_reg(r, 0x66660000 + r)
        self.cpu.w_reg(11, UNIT)
        self.cpu.w_reg(12, DEV)
        self.cpu.w_reg(13, CFG)
        self.m.prepare(self.syms[label], STACK)
        st = self.m.execute(200000)
        assert self.m.was_exit(st), label + " did not return"
        assert self.cpu.r_sp() == STACK, label + " left the stack unbalanced"
        return self.cpu.r_reg(0)

    def stage(self, on):
        self.mem.w8(CFG + self.eq["CFG_AtapiOn"], 1 if on else 0)

    def live(self):
        return self.mem.r8(DEV + self.eq["CFD_AtapiOn"])

    def close(self):
        self.m.cleanup()


bad = []


def check(name, cond, detail=""):
    print(f"  {name:44} {'ok ' if cond else 'FAIL'} {detail}")
    if not cond:
        bad.append(name)


with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))

    d = Dev(image, eq)
    try:
        d.mem.w8(DEV + eq["CFD_DosHook"], 0xA5)  # the DosHook byte below it
        d.stage(True)
        d.call("_AtapiApplyPrefs")
        check("switching on publishes and signals", d.live() == 1 and d.signals == 1, str(d.live()))
        check("the byte below it is untouched", d.mem.r8(DEV + eq["CFD_DosHook"]) == 0xA5)
        d.stage(True)
        d.call("_AtapiApplyPrefs")
        check("the same setting signals nothing", d.signals == 1, str(d.signals))
        d.stage(False)
        d.call("_AtapiApplyPrefs")
        check(
            "switching off publishes and signals", d.live() == 0 and d.signals == 2, str(d.live())
        )
    finally:
        d.close()

    d = Dev(image, eq)
    try:
        d.mem.w8(UNIT + eq["CFU_AtapiOnSeen"], 0)
        d.mem.w8(DEV + eq["CFD_AtapiOn"], 1)
        check("a unit behind the setting is told so", d.call("_AtapiTakePending") != 0)
        check("and is up to date afterwards", d.call("_AtapiTakePending") == 0)
    finally:
        d.close()

    # changed and changed back before the unit looked: nothing for it to do
    d = Dev(image, eq)
    try:
        d.mem.w8(UNIT + eq["CFU_AtapiOnSeen"], 1)
        d.mem.w8(DEV + eq["CFD_AtapiOn"], 1)
        d.stage(False)
        d.call("_AtapiApplyPrefs")
        d.stage(True)
        d.call("_AtapiApplyPrefs")
        check("two writes that cancel out leave the live byte", d.live() == 1, str(d.live()))
        check("and the unit finds nothing to act on", d.call("_AtapiTakePending") == 0)
        check("even though both writes signalled", d.signals == 2, str(d.signals))
    finally:
        d.close()

print(f"{9 - len(bad)}/9 policy handovers behave as the contract says", file=sys.stderr)
for b in bad:
    print("  FAIL", b, file=sys.stderr)
sys.exit(1 if bad else 0)
