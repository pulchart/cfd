#!/usr/bin/env python3
"""what authorises the driver to touch a card at startup.

Physical presence is not permission. This drives the real bring-up sequence
and the head of _t_identify against a card.resource that grants late and
revokes ownership while the driver waits for 5V.
Run: python3 tests/startup_ownership.py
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
EQ = (
    "CFD_ExecBase",
    "CFD_CardBase",
    "CFU_CardHandle",
    "CAH_CardFlags",
    "CFU_EventFlags",
    "CARD_STATUSF_CCDET",
    "AddIntServer",
    "Signal",
    "Wait",
    "SendIO",
    "CheckIO",
    "WaitIO",
    "_AbortIO",
    "OwnCard",
    "ReadCardStatus",
    "BeginCardAccess",
    "EndCardAccess",
    "ReleaseCard",
    "CFU_CardReady",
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


class Run:
    def __init__(self, image, eq):
        self.eq = eq
        self.trace = []
        self.m = Machine.from_name("68000", ram_size=8192)
        self.cpu, self.mem = self.m.get_cpu(), self.m.get_mem()
        self.mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
        self.syms = {
            s.name.decode(): BASE + s.offset
            for s in image.get_segments()[0].get_symtab().get_symbols()
        }
        self.mem.w32(4, EXEC)
        self.mem.w32(DEV + eq["CFD_ExecBase"], EXEC)
        self.mem.w32(DEV + eq["CFD_CardBase"], CARD)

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

    def flags(self):
        return self.mem.r8(UNIT + self.eq["CFU_CardHandle"] + self.eq["CAH_CardFlags"])

    def go(self, label):
        for r in range(15):
            self.cpu.w_reg(r, 0x77770000 + r)
        self.cpu.w_reg(11, UNIT)
        self.cpu.w_reg(12, DEV)
        self.cpu.w_reg(14, CARD)
        self.m.prepare(self.syms[label], STACK)
        st = self.m.execute(2000000)
        assert self.m.was_exit(st), label + " did not settle"
        return self.trace

    def close(self):
        self.m.cleanup()


def startup(image, eq, ccdet, late_insert=False):
    """ccdet: card physically there. late_insert: the insert interrupt
    arrives during the arbitration wait."""
    r = Run(image, eq)
    try:
        r.hook(CARD, eq["OwnCard"], lambda: (r.note(("own", r.flags())), r.d0(-1)))
        r.hook(CARD, eq["ReadCardStatus"], lambda: r.d0(eq["CARD_STATUSF_CCDET"] if ccdet else 0))
        for lvo in ("AddIntServer", "Signal", "SendIO", "WaitIO", "_AbortIO"):
            r.hook(EXEC, eq[lvo], lambda: None)
        r.hook(EXEC, eq["CheckIO"], lambda: r.d0(1))

        def wait():
            if late_insert:
                r.mem.w8(
                    UNIT + eq["CFU_EventFlags"], r.mem.r8(UNIT + eq["CFU_EventFlags"]) | 2
                )  # insert event
            r.d0(0)

        r.hook(EXEC, eq["Wait"], wait)
        for name in ("_CfdFirst", "_SocketOn", "_SpawnMountAgent", "Wait40"):
            r.stub(name)
        for name in ("_t_identify", "_t_check"):
            r.mark(name)
        return r.go("_t_1")
    finally:
        r.close()


def identify(image, eq, access, revoke_in_wait=False, end_access=None):
    """access: what BeginCardAccess answers (0 = not ours). end_access: what
    EndCardAccess answers, when the card goes between the two."""
    r = Run(image, eq)
    state = {"ok": access}
    try:
        r.hook(CARD, eq["ReadCardStatus"], lambda: r.d0(eq["CARD_STATUSF_CCDET"]))
        r.hook(CARD, eq["BeginCardAccess"], lambda: (r.note("begin"), r.d0(state["ok"])))
        r.hook(
            CARD,
            eq["EndCardAccess"],
            lambda: (r.note("end"), r.d0(state["ok"] if end_access is None else end_access)),
        )
        r.hook(CARD, eq["ReleaseCard"], lambda: r.note("release"))
        r.hook(EXEC, eq["WaitIO"], lambda: None)

        def wait40():
            if revoke_in_wait:
                state["ok"] = 0

        r.stub("Wait40", wait40)
        r.stub("_MountAgentSignal")
        for name in ("_t_ireset", "_t_check"):
            r.mark(name)
        return r.go("_t_identify")
    finally:
        r.close()


def events(image, eq, removed, policy):
    """Which pending event the control loop acts on first."""
    r = Run(image, eq)
    try:
        bits = (1 if removed else 0) | (8 if policy else 0)
        r.mem.w8(UNIT + eq["CFU_EventFlags"], bits)
        for name in ("_t_disown", "_AtapiReprobe"):
            r.mark(name)
        return r.go("_t_check"), r.mem.r8(UNIT + eq["CFU_EventFlags"])
    finally:
        r.close()


bad = []


def check(name, cond, detail=""):
    print(f"  {name:54} {'ok ' if cond else 'FAIL'} {detail}")
    if not cond:
        bad.append(name)


with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))

    print("bring-up: who may be identified")
    tr = startup(image, eq, ccdet=False)
    check("asked with DELAYOWNERSHIP", next(s for s in tr if s[0] == "own")[1] == 4, str(tr[0]))
    check("an empty slot: nothing to identify", tr[-1] == "_t_check", str(tr))
    tr = startup(image, eq, ccdet=True, late_insert=True)
    check("a grant that arrives as an insertion identifies", tr[-1] == "_t_identify", str(tr))
    tr = startup(image, eq, ccdet=True)
    check("no insertion yet, a card in the slot: identify asks", tr[-1] == "_t_identify", str(tr))

    print("identify: nothing is touched without the socket")
    tr = identify(image, eq, access=1)
    check("still ours: reset proceeds", tr == ["begin", "end", "_t_ireset"], str(tr))
    tr = identify(image, eq, access=0)
    check("not ours: released, no reset", tr == ["begin", "release", "_t_check"], str(tr))
    tr = identify(image, eq, access=1, revoke_in_wait=True)
    check("revoked while waiting for 5V: no reset", tr == ["begin", "release", "_t_check"], str(tr))
    tr = identify(image, eq, access=1, end_access=0)
    check(
        "gone between the two calls: no reset",
        tr == ["begin", "end", "release", "_t_check"],
        str(tr),
    )

    print("control loop: what a pending event outranks")
    tr, left = events(image, eq, removed=True, policy=True)
    check("removal is taken before a policy reprobe", tr == ["_t_disown"], str(tr))
    check("and the policy event is still pending", left & 8, hex(left))
    tr, left = events(image, eq, removed=False, policy=True)
    check("policy alone still reprobes", tr == ["_AtapiReprobe"], str(tr))

print("FAIL" if bad else "PASS", len(bad), "failed")
sys.exit(1 if bad else 0)
