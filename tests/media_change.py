#!/usr/bin/env python3
"""a filesystem that cannot be interrupted about a disc has only
TD_CHANGENUM to notice one. The counter must move exactly when the driver
notifies, and TD_CHANGESTATE must keep saying whether a disc is there.
Run: python3 tests/media_change.py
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

BASE, UNIT, DEV, REQ, EXEC, STACK = 0x10000, 0x100000, 0x140000, 0x160000, 0x280000, 0x300000
IO_ACTUAL = 32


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
    for n in ("CFU_ChangeNum", "CFU_Clients", "CFU_DriveSize", "CFU_CardReady", "CFD_ExecBase"):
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
        for lvo in (132, 138):
            t = self.m.get_traps().alloc(lambda op, pc: None)
            self.mem.w16(EXEC - lvo, 0xA000 | t)
            self.mem.w16(EXEC - lvo + 2, 0x4E75)
        lst = UNIT + eq["CFU_Clients"]  # an empty exec List
        self.mem.w32(lst, lst + 4)
        self.mem.w32(lst + 4, 0)
        self.mem.w32(lst + 8, lst)

    def call(self, label):
        for r in range(15):
            self.cpu.w_reg(r, 0x22220000 + r)
        self.cpu.w_reg(10, REQ)
        self.cpu.w_reg(11, UNIT)
        self.cpu.w_reg(12, DEV)
        self.m.prepare(self.syms[label], STACK)
        st = self.m.execute(200000)
        assert self.m.was_exit(st), label + " did not return"
        assert self.cpu.r_sp() == STACK, label + " left the stack unbalanced"
        return self.cpu.r_reg(0)

    def num(self):
        return self.mem.r32(UNIT + self.eq["CFU_ChangeNum"])

    def close(self):
        self.m.cleanup()


bad = []


def check(name, cond, detail=""):
    print(f"  {name:42} {'ok ' if cond else 'FAIL'} {detail}")
    if not cond:
        bad.append(name)


with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))

    d = Dev(image, eq)
    try:
        d.mem.w32(UNIT + eq["CFU_ChangeNum"], 7)
        rc = d.call("_ChangeNum")
        check(
            "TD_CHANGENUM reports the counter",
            d.mem.r32(REQ + IO_ACTUAL) == 7 and rc == 0,
            str(d.mem.r32(REQ + IO_ACTUAL)),
        )
    finally:
        d.close()

    d = Dev(image, eq)
    try:
        start = d.num()
        d.call("NotifyClients")
        first = d.num()
        check("a notification moves the counter", first == start + 1, f"{start}->{first}")
        for _ in range(4):
            d.call("NotifyClients")
        check("every notification moves it once", d.num() == start + 5, str(d.num()))
        d.call("_ChangeNum")
        check(
            "the reported value is the current one",
            d.mem.r32(REQ + IO_ACTUAL) == d.num(),
            str(d.mem.r32(REQ + IO_ACTUAL)),
        )
    finally:
        d.close()

    # the counter must never go backwards, or a handler concludes nothing changed
    d = Dev(image, eq)
    try:
        d.mem.w32(UNIT + eq["CFU_ChangeNum"], 0xFFFFFFFE)
        seen = []
        for _ in range(3):
            d.call("NotifyClients")
            seen.append(d.num())
        check("it wraps rather than sticking", seen == [0xFFFFFFFF, 0, 1], str(seen))
    finally:
        d.close()

    for size, want in ((0, 1), (1000, 0)):
        d = Dev(image, eq)
        try:
            d.mem.w16(UNIT + eq["CFU_CardReady"], 1)
            d.mem.w32(UNIT + eq["CFU_DriveSize"], size)
            d.call("_ChangeState")
            got = d.mem.r32(REQ + IO_ACTUAL)
            check(
                f"TD_CHANGESTATE says {'no disc' if want else 'disc'} at size {size}",
                got == want,
                str(got),
            )
        finally:
            d.close()

src = (ROOT / "src/cfd.s").read_text()
a = src.index("\tdc.w\tCMD_READ")
nsd = src[a : src.index("NSCMD_DEVICEQUERY", a)]
check("TD_CHANGENUM is offered to NSCMD_DEVICEQUERY", "TD_CHANGENUM" in nsd)

print(f"{8 - len(bad)}/8 media-change checks behave as the contract says", file=sys.stderr)
for b in bad:
    print("  FAIL", b, file=sys.stderr)
sys.exit(1 if bad else 0)
