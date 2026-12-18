"""Execute assembled profile code with independent CIS/PIO/state fixtures."""

import re
import struct
import subprocess
import tempfile
from pathlib import Path
from amitools.binfmt.BinFmt import BinFmt
from amitools.binfmt.Relocate import Relocate
from amitools.vamos.machine import Machine
from toolchain import PTABLE_SRC, ROOT, VASM

BASE, UNIT, DEV, REQ, CDB, BUF, ATTR, PORT, STACK = (
    0x10000,
    0x40000,
    0x42000,
    0x44000,
    0x45000,
    0x46001,
    0x50000,
    0x60000,
    0x90000,
)
CIS = (
    bytes.fromhex("01 03 00 00 ff 15 14 04 01")
    + b"PCMCIA\0CD-ROM\0I2\0\xff"
    + bytes.fromhex(
        "1a 05 01 03 00 01 03 1b 0c c1 81 18 ca 61 70 01 07 76 03 01 2f 1b 0b 02 18 ca 61 e8 01 07 ee 03 01 2b 1b 0b 03 18 ca 61 68 01 07 6e 03 01 2a 40 13"
    )
    + bytes(19)
    + bytes.fromhex("14 00 ff")
)
E = {}  # cfd equates from the vasm listing


def equates(lst):
    for line in Path(lst).read_text(errors="replace").splitlines():
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+E:([0-9A-Fa-f]{8})\s*$", line)
        if m:
            E[m.group(1)] = int(m.group(2), 16)


class Harness:
    def __init__(self, image, cpu):
        self.m = Machine.from_name(cpu, ram_size=16384)
        self.mem = self.m.get_mem()
        self.cpu = self.m.get_cpu()
        self.mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
        self.syms = {
            s.name.decode(): BASE + s.offset
            for s in image.get_segments()[0].get_symtab().get_symbols()
        }
        self.mem.w32(DEV + E["CFD_ExecBase"], 0x80000)
        self.mem.w32(DEV + E["CFD_CardBase"], 0x81000)
        self.mem.w32(UNIT + E["CFU_AttrPtr"], ATTR)
        self.mem.w32(UNIT + E["CFU_IDEAddr"], PORT)
        self.mem.w32(UNIT + E["CFU_IOPtr"], PORT - 0x170)
        self.mem.w16(UNIT + E["CFU_PLength"], 12)
        self.mem.w8(UNIT + E["CFU_Optical"], 1)
        self.mem.w8(UNIT + E["CFU_AtapiBound"], 1)
        self.mem.w32(UNIT + E["CFU_AtapiControl"], PORT - 0x170 + 0x376)
        self.mem.w8(UNIT + E["CFU_AtapiOddLane"], 1)  # 16-bit-only card
        # what the walk would have read out of the CIS: COR, taskfile, control, index
        self.mem.w16(UNIT + E["CFU_AtapiCfgBase"], 0x100)
        self.mem.w16(UNIT + E["CFU_AtapiIoBase"], 0x170)
        self.mem.w16(UNIT + E["CFU_AtapiCtlBase"], 0x376)
        self.mem.w8(UNIT + E["CFU_AtapiCfgIndex"], 1)
        self.mem.w8(0xDA8000, 64)
        for lvo in (132, 138):  # Forbid / Permit
            t = self.m.get_traps().alloc(lambda op, pc: None)
            self.mem.w16(0x80000 - lvo, 0xA000 | t)
            self.mem.w16(0x80000 - lvo + 2, 0x4E75)

    def atapi(self, on=1):
        self.mem.w8(DEV + E["CFD_AtapiOn"], on)
        self.mem.w8(UNIT + E["CFU_AtapiOnSeen"], 0xFF)

    def trap(self, addr, fn):
        if isinstance(addr, str):
            addr = self.syms[addr]
        tid = self.m.get_traps().alloc(lambda op, pc: fn())
        self.mem.w16(addr, 0xA000 | tid)
        self.mem.w16(addr + 2, 0x4E75)

    def ret(self, n=0):
        self.cpu.w_reg(0, n & 0xFFFFFFFF)

    def call(self, label, regs=None):
        for r in range(15):
            self.cpu.w_reg(r, 0x123400 + r)
        self.cpu.w_reg(11, UNIT)
        self.cpu.w_reg(12, DEV)
        for r, v in (regs or {}).items():
            self.cpu.w_reg(r, v)
        self.m.prepare(self.syms[label], STACK)
        state = self.m.execute(5000000)
        assert self.m.was_exit(state), (label, "loop", self.cpu.r_pc())
        assert self.cpu.r_sp() == STACK, (label, "stack")
        return self.cpu.r_reg(0)

    def close(self):
        self.m.cleanup()


def cis_tests(image, cpu):
    """The verdict comes from the shape of the entry and the setting. A name is
    shown, never matched, and an address is whatever the card declares; an
    entry we cannot drive releases a card the ATA gate already refused."""
    n = 0
    # 9/16/23 start the three VERS_1 strings, 31 is the register base, 41 and 44
    # the range addresses of the first entry. The card offers three entries, so a
    # byte that must sink it has to be one they share (30 the highest index, 33
    # the register mask) or be flipped in all three (39/52/65 the I/O descriptor,
    # 43/56/69 the taskfile size).
    for flips, want in [
        ([], 1),
        ([(9, 0x40)], 1),
        ([(16, 0x40)], 1),
        ([(23, 0x40)], 1),
        ([(31, 0x40)], 1),
        ([(41, 0x40)], 1),
        ([(44, 0x40)], 1),
        ([(33, 0x01)], 0),
        ([(30, 0x03)], 0),
        ([(39, 0x40), (52, 0x40), (65, 0x40)], 0),
        ([(43, 0x04), (56, 0x04), (69, 0x04)], 0),
    ]:
        h = Harness(image, cpu)
        try:
            h.atapi(1)
            cis = bytearray(CIS)
            for pos, mask in flips:
                cis[pos] ^= mask
            for i, b in enumerate(cis):
                h.mem.w8(ATTR + 2 * i, b)
            got = h.call("_AtapiMatchCIS")
            if got >= 0x80000000:
                got -= 0x100000000
            assert got == want, (flips, got, want)
            n += 1
        finally:
            h.close()
    h = Harness(image, cpu)
    try:
        h.atapi(0)
        for i, b in enumerate(CIS):
            h.mem.w8(ATTR + 2 * i, b)
        got = h.call("_AtapiMatchCIS")
        if got >= 0x80000000:
            got -= 0x100000000
        assert got == -1, "switched off must release, not probe as ATA"
        n += 1
    finally:
        h.close()
    return n


def prefs_tests(image, cpu):
    n = 0
    for value, want in [
        ("1", 1),
        ("1\n", 1),
        ("1 \t\r\n", 1),
        ("= 1", 1),
        ("0", 0),
        ("2", 0),
        ("", 0),
        ("1 junk", 0),
        ("yes", 0),
        ("1\nATAPI 0", 0),
    ]:
        for trunc in (0, 1):
            h = Harness(image, cpu)
            try:
                frame = 0x70000
                h.mem.w_block(frame, ("ATAPI " + value).encode() + b"\0")
                h.mem.w8(frame + E["CFG_Trunc"], trunc)
                h.call("_AtapiParsePrefs", {13: frame})
                assert bool(h.mem.r8(frame + E["CFG_AtapiOn"])) == bool(want if not trunc else 0), (
                    value
                )
                n += 1
            finally:
                h.close()
    return n


def register_tests(image, cpu):
    h = Harness(image, cpu)
    try:
        for reg in range(8):
            addr = PORT + (reg & ~1) + (0x10000 if reg & 1 else 0)
            h.call("_AtapiWriteReg", {0: reg, 1: 0x80 + reg})
            assert h.mem.r8(addr) == 0x80 + reg
            assert h.call("_AtapiReadReg", {0: reg}) == 0x80 + reg
    finally:
        h.close()
    return 16


def packet_test(
    image, cpu, phases, length, read=True, cdb_len=10, bad=None, aligned=False, events=None
):
    BUF = 0x46000 if aligned else 0x46001
    h = Harness(image, cpu)
    waits = []
    writes = []
    state = {"phase": -2}
    cdb = bytes([0x28 if read else 0x2A]) + bytes(range(1, cdb_len))
    expected = []
    try:
        h.mem.w_block(BUF - 1, b"\xcc" * (length + 3))
        h.mem.w_block(CDB, cdb)
        h.mem.w_block(
            REQ,
            struct.pack(
                ">LLLLHHBBLHH",
                BUF,
                length,
                0xFFFFFFFF,
                CDB,
                cdb_len,
                0xFFFF,
                int(read),
                0xFF,
                0,
                0,
                0xFFFF,
            ),
        )
        log = events if events is not None else []
        h.trap("_AtapiDeadline", lambda: (log.append("deadline"), h.ret()))
        h.trap("_AtapiTimerStop", lambda: (log.append("stop"), h.ret()))
        h.trap("_AtapiPollTimer", lambda: (log.append("poll"), h.ret()))
        h.trap(0x81000 - 24, lambda: h.ret(1))
        h.trap(0x81000 - 30, lambda: h.ret())

        def wait():
            state["phase"] += 1
            p = state["phase"]
            waits.append(p)
            if p == -1:
                status = 0
            elif p == 0:
                status = 8
            elif p <= len(phases):
                status = phases[p - 1].get("status", 8)
                h.mem.w16(PORT, 0x1234)
            else:
                status = 0
            h.mem.w8(UNIT + E["CFU_IDEStatus"], status & 255)
            h.ret(status)

        def readreg():
            reg = h.cpu.r_reg(0)
            p = state["phase"]
            if reg == 2:
                val = (
                    1
                    if p == 0
                    else (
                        phases[p - 1].get("reason", 2 if read else 0)
                        if 1 <= p <= len(phases)
                        else 3
                    )
                )
            elif reg in (4, 5):
                val = (phases[p - 1]["count"] >> (8 * (reg - 4))) & 255
            elif reg == 1:
                val = 0x60
            else:
                raise AssertionError(reg)
            h.ret(val)

        h.trap("_AtapiWait", wait)
        h.trap("_AtapiReadReg", readreg)
        h.trap("_AtapiWriteReg", lambda: writes.append((h.cpu.r_reg(0), h.cpu.r_reg(1) & 255)))
        if bad == "nullcdb":
            h.mem.w32(REQ + 12, 0)
        if bad == "nullbuf":
            h.mem.w32(REQ, 0)
        if bad == "negative":
            h.mem.w32(REQ + 4, 0x80000000)
        if bad == "overflow":
            h.mem.w32(REQ, 0xFFFFFFF0)
        try:
            result = h.call("_AtapiPacket", {8: REQ})
        except AssertionError:
            print(
                "packet failed",
                phases,
                length,
                read,
                cdb_len,
                bad,
                "waits",
                waits[:20],
                len(waits),
                "writes",
                writes[:20],
            )
            print(sorted((v, k) for k, v in h.syms.items() if v <= h.cpu.r_pc())[-5:])
            raise
        malformed = bad is not None or cdb_len < 6 or cdb_len > 12
        if malformed:
            assert result != 0 and not waits and h.mem.r32(REQ + 8) == 0, (
                bad,
                cdb_len,
                result,
                waits,
            )
        else:
            done = 0
            error = False
            for phase in phases:
                if (
                    phase.get("status", 8) != 8
                    or phase.get("reason", 2 if read else 0) != (2 if read else 0)
                    or phase["count"] == 0
                    or phase["count"] > length - done
                ):
                    error = True
                    break
                count = phase["count"]
                done += count
                expected += list((b"\x12\x34" * ((count + 1) // 2))[:count])
            assert (result != 0) == error, (phases, result)
            assert h.mem.r32(REQ + 8) == done, (phases, done, h.mem.r32(REQ + 8))
            if read:
                assert h.mem.r_block(BUF, done) == bytes(expected), (phases, done)
            assert h.mem.r8(BUF - 1) == 0xCC and h.mem.r8(BUF + length) == 0xCC, "buffer guard"
            assert h.mem.r16(REQ + 18) == cdb_len
            assert writes == [(1, 0), (4, 0), (5, 0x80), (7, 0xA0)], writes
    finally:
        h.close()


def poll_test(image, cpu, old, new, changed, ready):
    h = Harness(image, cpu)
    events = []
    try:
        h.mem.w32(UNIT + E["CFU_DriveSize"], old)
        h.mem.w8(UNIT + E["CFU_AtapiChanged"], changed)
        h.trap(0x80000 - 468, lambda: h.ret(ready))  # CheckIO
        h.trap("_AtapiTimerStop", lambda: h.ret())
        h.trap("_AtapiRefresh", lambda: h.ret(new))
        h.trap("_AtapiPollTimer", lambda: events.append("timer"))
        h.trap("NotifyClients", lambda: events.append("notify"))
        h.trap("_MountAgentSignal", lambda: events.append("mount"))
        h.call("_AtapiPoll")
        want = (
            [] if not ready else (["notify", "mount"] if old != new or changed else []) + ["timer"]
        )
        assert events == want, (old, new, changed, ready, events, want)
        assert h.mem.r32(UNIT + E["CFU_DriveSize"]) == (new if ready else old)
    finally:
        h.close()


def identify_test(
    image,
    cpu,
    word,
    inqtype=5,
    removable=True,
    actual=36,
    capacity=100,
    bases=(0x100, 0x170, 0x376),
):
    h = Harness(image, cpu)
    writes = []
    calls = []
    states = iter((0, 8, 0))
    cfg, io, ctl = bases
    try:
        h.mem.w16(UNIT + E["CFU_AtapiCfgBase"], cfg)
        h.mem.w16(UNIT + E["CFU_AtapiIoBase"], io)
        h.mem.w16(UNIT + E["CFU_AtapiCtlBase"], ctl)
        h.trap("_AtapiTimerStop", lambda: h.ret())
        h.trap("_AtapiIdentDeadline", lambda: h.ret())
        h.trap("_AtapiPollTimer", lambda: h.ret())
        h.trap("Wait40", lambda: h.ret())
        h.trap("ConfigureHBA", lambda: h.ret())
        h.trap(0x81000 - 84, lambda: h.ret())
        h.trap(0x81000 - 24, lambda: h.ret(1))
        h.trap(0x81000 - 30, lambda: h.ret())
        h.trap("_AtapiWriteReg", lambda: writes.append((h.cpu.r_reg(0), h.cpu.r_reg(1) & 255)))

        def wait():
            val = next(states)
            h.mem.w16(PORT - 0x170 + io, ((word & 255) << 8) | (word >> 8))
            h.ret(val)

        h.trap("_AtapiWait", wait)

        def internal():
            calls.append(h.cpu.r_reg(0))
            h.mem.w8(UNIT + E["CFU_AtapiData"], inqtype)
            h.mem.w8(UNIT + E["CFU_AtapiData"] + 1, 128 if removable else 0)
            h.mem.w32(UNIT + E["CFU_AtapiReq"] + 8, actual)
            h.ret()

        h.trap("_AtapiInternal", internal)
        h.trap("_AtapiRefresh", lambda: h.ret(capacity))
        ok = (
            (word & 0xDF00) == 0x8500
            and (word & 3) < 2
            and inqtype == 5
            and removable
            and actual == 36
        )
        assert h.call("_AtapiIdentify") == int(ok), (word, inqtype, actual)
        assert h.mem.r16(UNIT + E["CFU_PLength"]) == (12 + 4 * (word & 1) if ok else 0)
        assert h.mem.r32(UNIT + E["CFU_DriveSize"]) == (capacity if ok else 0)
        assert h.mem.r8(ATTR + cfg) == 0x41, hex(cfg)
        if ok:  # register bases are unsigned: they never land below the window
            iop = h.mem.r32(UNIT + E["CFU_IOPtr"])
            assert h.mem.r32(UNIT + E["CFU_IDEAddr"]) == iop + io, hex(io)
            assert h.mem.r32(UNIT + E["CFU_AtapiControl"]) == iop + ctl, hex(ctl)
        assert writes == [(6, 0xA0), (7, 0xA1)]
    finally:
        h.close()


def sense_test(image, cpu, auto, key, actual, limit, response=0x70):
    h = Harness(image, cpu)
    sense = 0x47001
    calls = []
    try:
        h.mem.w_block(CDB, bytes.fromhex("28000000000000000100"))
        h.mem.w_block(
            REQ,
            struct.pack(">LLLLHHBBLHH", BUF, 2048, 0, CDB, 10, 0, 1 | 2 * auto, 0, sense, limit, 0),
        )
        h.mem.w_block(sense - 1, b"\xcc" * 24)

        def raw():
            h.mem.w8(REQ + 21, 2)
            h.mem.w32(REQ + 8, 17)
            h.mem.w16(REQ + 18, 10)
            h.ret(45)

        def internal():
            calls.append(3)
            h.mem.w_block(UNIT + E["CFU_AtapiData"], bytes([response, 0, key]) + bytes(15))
            h.mem.w32(UNIT + E["CFU_AtapiReq"] + 8, actual)
            h.ret()

        h.trap("_AtapiRaw", raw)
        h.trap("_AtapiInternal", internal)
        assert h.call("_AtapiPacket", {8: REQ}) == 45
        copied = min(actual, limit) if auto else 0
        assert h.mem.r16(REQ + 28) == copied, (auto, key, actual, limit, h.mem.r16(REQ + 28))
        assert (
            bytes(h.mem.r_block(sense, copied)) == (bytes([response, 0, key]) + bytes(15))[:copied]
        )
        assert h.mem.r8(sense - 1) == 0xCC and h.mem.r8(sense + copied) == 0xCC
        assert h.mem.r8(REQ + 21) == 2 and h.mem.r32(REQ + 8) == 17 and h.mem.r16(REQ + 18) == 10
        assert calls == ([3] if auto else [])
    finally:
        h.close()


def deadline_test(image, cpu, busy, removed=False):
    h = Harness(image, cpu)
    checks = []
    try:
        h.mem.w8(0xDA8000, 0 if removed else 64)

        def check():
            checks.append(1)
            h.ret(1 if len(checks) > 4 else 0)

        h.trap(0x80000 - 468, check)
        h.trap("_AtapiReadReg", lambda: h.ret(0x80 if busy else 0x40))
        assert h.call("_AtapiWait") == (0xFFFFFFFF if busy or removed else 0x40)
        assert len(checks) == (0 if removed else (5 if busy else 1))
    finally:
        h.close()


def policy_tests(image, cpu):
    """The worker publishes one byte and signals only on a change; the DosHook
    byte below it must survive, and the unit must be told only what moved."""
    n = 0
    for hook in (0, 1):
        for live, new in ((0, 0), (0, 1), (1, 0), (1, 1)):
            h = Harness(image, cpu)
            signals = []
            try:
                frame = 0x70000
                h.mem.w8(DEV + E["CFD_DosHook"], hook)
                h.mem.w8(DEV + E["CFD_AtapiOn"], live)
                h.mem.w8(frame + E["CFG_AtapiOn"], new)
                h.trap(0x80000 - 324, lambda signals=signals: signals.append(1))
                h.call("_AtapiApplyPrefs", {13: frame})
                changed = live != new
                assert h.mem.r8(DEV + E["CFD_DosHook"]) == hook, "the DosHook byte was overwritten"
                assert h.mem.r8(DEV + E["CFD_AtapiOn"]) == new
                assert signals == ([1] if changed else [])
                assert bool(h.mem.r8(UNIT + E["CFU_EventFlags"]) & 8) == changed
                n += 1
            finally:
                h.close()
    return n


def read_address_tests(image, cpu):
    n = 0
    for offset, length, buf, capacity, want in (
        (0, 0, 0, 0, 0),
        (0, 2048, BUF, 100, 0),
        (2048, 4096, BUF, 100, 0),
        (1, 2048, BUF, 100, -4),
        (0, 2049, BUF, 100, -4),
        (0, 2048, 0, 100, -4),
        (0, 2048, 0xFFFFFFF0, 100, -4),
        (0, 2048, BUF, 0, 29),
        (99 * 2048, 2048, BUF, 100, 0),
        (100 * 2048, 2048, BUF, 100, -4),
        ((1 << 32) + 2048, 2048, BUF, 0xFFFFFFFF, 0),
        ((1 << 43) - 4096, 2048, BUF, 0xFFFFFFFF, 0),
        ((1 << 43) - 2048, 2048, BUF, 0xFFFFFFFF, -4),
        (1 << 43, 2048, BUF, 0xFFFFFFFF, -4),
    ):
        h = Harness(image, cpu)
        calls = []
        try:
            h.mem.w32(REQ + 32, offset >> 32)
            h.mem.w32(REQ + 44, offset & 0xFFFFFFFF)
            h.mem.w32(REQ + 36, length)
            h.mem.w32(REQ + 40, buf)
            h.mem.w32(UNIT + E["CFU_DriveSize"], capacity)

            def read(h=h, calls=calls):
                calls.append((h.cpu.r_reg(0), h.cpu.r_reg(1), h.cpu.r_reg(9)))
                h.ret(h.cpu.r_reg(1))

            h.trap("_ReadBlocks", read)
            assert h.call("_Read64", {10: REQ}) == want & 0xFFFFFFFF, (offset, length, want)
            assert calls == (
                [(offset // 2048, length // 2048, buf)] if want == 0 and length else []
            )
            assert h.mem.r32(REQ + 32) == (length if want == 0 else 0)
            n += 1
        finally:
            h.close()
    return n


def dispatch_tests(image, cpu):
    n = 0
    for opcode, length, want in (
        (0xED, 6, "config"),
        (0xEC, 6, "identify"),
        (0x28, 10, "packet"),
        (0xED, 10, "packet"),
        (0x12, 6, "packet"),
    ):
        h = Harness(image, cpu)
        calls = []
        io = 0x48000
        try:
            h.mem.w_block(CDB, bytes([opcode]) + bytes(15))
            h.mem.w32(REQ + 12, CDB)
            h.mem.w16(REQ + 16, length)
            h.mem.w32(io + 40, REQ)
            for label, name in (
                ("_CFDGetConfig", "config"),
                ("_Packet", "packet"),
                ("_ATAIdentify", "identify"),
            ):

                def trap(name=name, h=h, calls=calls):
                    calls.append(name)
                    h.ret()

                h.trap(label, trap)
            assert h.call("_ScsiCmd", {10: io}) == 0
            assert calls == [want], (opcode, length, calls)
            n += 1
        finally:
            h.close()
    return n


def absent_policy_tests(image, cpu):
    n = 0
    for optical, profile, present, want in ((1, 1, 1, 1), (0, 1, 1, 1), (0, 0, 1, 0), (0, 0, 0, 1)):
        h = Harness(image, cpu)
        calls = []
        try:
            h.mem.w8(UNIT + E["CFU_Optical"], optical)
            h.mem.w8(UNIT + E["CFU_AtapiBound"], profile)
            h.mem.w8(0xDA8000, 64 if present else 0)
            h.trap(0x85000 - 60, lambda calls=calls: calls.append("absent"))
            h.trap("_mw_close", lambda h=h: h.ret())
            h.call("_mw_unmount", {6: 0x85000, 13: 0x70000})
            assert calls == (["absent"] if want else []), (optical, profile, present, calls)
            n += 1
        finally:
            h.close()
    return n


def prefs_without_ptable_test(image, cpu):
    h = Harness(image, cpu)
    order = []
    try:
        h.mem.w32(4, 0x80000)
        h.mem.w32(DEV + E["CFD_Unit"], UNIT)
        h.trap(0x80000 - 132, lambda: h.ret())
        h.trap(0x80000 - 138, lambda: h.ret())
        h.trap(0x80000 - 276, lambda: h.ret(DEV))

        def prefs():
            order.append("prefs")
            f = h.cpu.r_reg(13)
            h.mem.w8(f + E["CFG_AtapiOn"], 1)
            h.mem.w8(f + E["CFG_AutoMount"], 0)

        def lib():
            order.append("library")
            h.ret(0)

        h.trap(0x80000 - 198, lambda: h.ret(0x70000))
        h.trap(0x80000 - 210, lambda: order.append("free"))
        h.trap("_mwReadConfig", prefs)
        h.trap(0x80000 - 552, lib)
        h.trap(0x80000 - 324, lambda: order.append("signal"))
        h.call("_MountWorkEntry")
        assert order == ["prefs", "signal", "library", "free"], order
        assert h.mem.r8(DEV + E["CFD_AtapiOn"]) == 1 and h.mem.r8(DEV + E["CFD_DosHook"]) == 0
    finally:
        h.close()
    return 1


def config_integration_tests(image, cpu):
    n = 0
    cases = [
        ("", 0),
        (";ATAPI 1\n", 0),
        (
            "ATAPI 1 # enabled\nAUTOMOUNT 0\nHANDLER_ATAPI L:ODFileSystem\nDOSTYPE_ATAPI 0x43443031\nATAPI_SPEED 250\nCONTROL_ATAPI UDF\nUNMOUNT ATAPI\n",
            1,
        ),
        ("ATAPI=1\n", 1),
        ("ATAPI 1\n" + (" " * 2100), 0),
    ]  # fills the prefs buffer: fail closed
    for content, want in cases:
        h = Harness(image, cpu)
        frame = 0x70000
        try:
            size = E["CFG_SIZEOF"]
            h.mem.w32(4, 0x80000)
            h.mem.w_block(frame - 8, b"\xa5" * (size + 16))
            h.trap(0x80000 - 552, lambda h=h: h.ret(0x82000))
            h.trap(0x80000 - 414, lambda h=h: h.ret())

            def load(h=h, content=content):
                raw = content.encode()[: E["CFG_BUFSZ"] - 1]
                h.mem.w_block(h.cpu.r_reg(13), raw)
                h.cpu.w_reg(3, len(raw))

            h.trap("_mwLoadPrefs", load)
            h.call("_mwReadConfig", {13: frame})
            pfx = frame + E["CFG_Prefixes"]
            mc = frame + E["CFG_MountCfg"]
            assert bool(h.mem.r8(frame + E["CFG_AtapiOn"])) == bool(want), (content, want)
            assert (
                h.mem.r_block(frame - 8, 8) == b"\xa5" * 8
                and h.mem.r_block(frame + size, 8) == b"\xa5" * 8
            )
            assert h.mem.r32(mc + E["mc_Size"]) == E["CFG_Overrides"] - E["CFG_MountCfg"]
            if "UNMOUNT" not in content:
                assert 0x43443000 in [h.mem.r32(pfx + i * 4) for i in range(7)]
                assert h.mem.r32(pfx + 28) == 0
            want_speed = 250 if "ATAPI_SPEED 250" in content else 0
            got = h.mem.r16(frame + E["CFG_AtapiSpeed"])
            assert got == want_speed, (content, got)
            if "HANDLER_ATAPI" in content:
                rows = [
                    frame + E["CFG_Binds"] + i * E["bnd_Sizeof"]
                    for i in range(h.mem.r32(mc + E["mc_BindCount"]))
                ]
                cd = [r for r in rows if h.mem.r32(r + E["bnd_Prefix"]) == 0x43443000]
                assert len(cd) == 1, (content, len(cd))
                ptr = h.mem.r32(cd[0] + E["bnd_Handler"])
                assert bytes(h.mem.r_block(ptr, 15)) == b"L:ODFileSystem\0"
                assert h.mem.r32(cd[0] + E["bnd_DosType"]) == 0x43443031
                assert h.mem.r8(frame + E["CFG_AutoMount"]) == 0
                assert h.mem.r32(pfx) == 0x43443000 and h.mem.r32(pfx + 4) == 0
            n += 1
        finally:
            h.close()
    return n


def unbound_register_tests(image, cpu):
    n = 0
    for missing, size in ((E["CFU_AtapiBound"], 1), (E["CFU_IDEAddr"], 4)):
        h = Harness(image, cpu)
        try:
            (h.mem.w8 if size == 1 else h.mem.w32)(UNIT + missing, 0)
            for reg in range(8):
                addr = PORT + (reg & ~1) + (0x10000 if reg & 1 else 0)
                h.mem.w8(addr, 0xCC)
                h.call("_AtapiWriteReg", {0: reg, 1: 0x55})
                assert h.mem.r8(addr) == 0xCC
                assert h.call("_AtapiReadReg", {0: reg}) == 0xFFFFFFFF
                n += 1
        finally:
            h.close()
    return n


def late_phase_test(image, cpu, late, deliver, length=2048, resume=0):
    """A drive that calls the command over before it has sent anything has a
    phase lagging the status we polled, not a short read: look again."""
    h = Harness(image, cpu)
    state = {"i": 0}
    try:
        h.mem.w_block(CDB, bytes.fromhex("28000000000000000100"))
        h.mem.w_block(BUF - 1, b"\xcc" * (length + 3))
        h.mem.w_block(
            REQ,
            struct.pack(
                ">LLLLHHBBLHH", BUF, length, 0xFFFFFFFF, CDB, 10, 0xFFFF, 1, 0xFF, 0, 0, 0xFFFF
            ),
        )
        h.trap("_AtapiDeadline", lambda: h.ret())
        h.trap("_AtapiTimerStop", lambda: h.ret())
        h.trap(0x81000 - 24, lambda: h.ret(1))
        h.trap(0x81000 - 30, lambda: h.ret())
        # resume: the drive sends that many bytes, lags as if done, then the rest
        bursts = [(8, 2, resume), (8, 2, length - resume)] if resume else [(8, 2, length)]
        script = [(0, 3, 0)] * late
        if deliver:
            for i, b in enumerate(bursts):
                script += [b] + ([(0, 3, 0)] * late if i + 1 < len(bursts) else [])
        script += [(0, 3, 0)] * 200

        def wait():
            i = state["i"]
            state["i"] += 1
            if i == 0:
                st = 0
            elif i == 1:
                st = 8
            else:
                st = script[i - 2][0]
                if st == 8:
                    h.mem.w16(PORT, 0x1234)
            h.mem.w8(UNIT + E["CFU_IDEStatus"], st & 255)
            h.ret(st)

        def readreg():
            reg = h.cpu.r_reg(0)
            i = state["i"] - 1
            if reg == 2:
                val = 1 if i == 1 else script[i - 2][1]
            elif reg in (4, 5):
                val = (script[i - 2][2] >> (8 * (reg - 4))) & 255
            else:
                val = 0x60
            h.ret(val)

        h.trap("_AtapiWait", wait)
        h.trap("_AtapiReadReg", readreg)
        h.trap("_AtapiWriteReg", lambda: None)
        assert h.call("_AtapiPacket", {8: REQ}) == 0, (late, deliver)
        want = length if deliver else 0
        assert h.mem.r32(REQ + 8) == want, (late, deliver, h.mem.r32(REQ + 8))
        if deliver:
            assert bytes(h.mem.r_block(BUF, length)) == b"\x12\x34" * (length // 2), (late, deliver)
        assert h.mem.r8(BUF - 1) == 0xCC and h.mem.r8(BUF + length) == 0xCC, "buffer guard"
    finally:
        h.close()


def main():
    with tempfile.TemporaryDirectory() as td:
        for cpu in ("68000", "68020"):
            out = Path(td) / cpu
            lst = Path(td) / (cpu + ".lst")
            subprocess.run(
                [
                    VASM,
                    "-quiet",
                    "-Fhunkexe",
                    "-L",
                    str(lst),
                    "-m" + cpu,
                    "-DATAPI=1",
                    *(
                        ["-DDEBUG=1", "-DATAPI_TRACE=1"]
                        if __import__("os").environ.get("ATAPI_DEBUG")
                        else []
                    ),
                    *(["-D__68020__=1"] if cpu == "68020" else []),
                    "-I",
                    "src",
                    "-I",
                    str(PTABLE_SRC),
                    "-o",
                    str(out),
                    "src/cfd.s",
                ],
                cwd=ROOT,
                check=True,
            )
            equates(lst)
            image = BinFmt().load_image(str(out))
            n = (
                cis_tests(image, cpu)
                + prefs_tests(image, cpu)
                + register_tests(image, cpu)
                + policy_tests(image, cpu)
                + read_address_tests(image, cpu)
                + dispatch_tests(image, cpu)
                + absent_policy_tests(image, cpu)
                + prefs_without_ptable_test(image, cpu)
                + config_integration_tests(image, cpu)
                + unbound_register_tests(image, cpu)
            )
            for read in (True, False):
                for count in (0, 1, 2, 3, 16, 17, 2048, 32768):
                    packet_test(image, cpu, [] if count == 0 else [{"count": count}], count, read)
                    n += 1
                for phases in (
                    [{"count": 2}, {"count": 3}],
                    [{"count": 0}],
                    [{"count": 6}],
                    [{"count": 2}, {"count": 4}],
                    [{"count": 2, "reason": 1}],
                    [{"count": 2, "reason": 0 if read else 2}],
                    [{"count": 2, "status": -1}],
                    [{"count": 2, "status": 1}],
                ):
                    packet_test(image, cpu, phases, 5, read)
                    n += 1
            for read in (True, False):
                for count in (1, 2, 3, 16, 17, 2048, 32768):
                    packet_test(image, cpu, [{"count": count}], count, read, aligned=True)
                    n += 1
                packet_test(image, cpu, [{"count": 3}, {"count": 2}], 5, read, aligned=True)
                n += 1
            for cdb_len in (0, 5, 13, 16):
                packet_test(image, cpu, [], 0, cdb_len=cdb_len)
                n += 1
            for bad in ("nullcdb", "nullbuf", "negative", "overflow"):
                packet_test(image, cpu, [], 32, bad=bad)
                n += 1
            for old, new in ((0, 0), (0, 100), (100, 0), (100, 100), (100, 200)):
                for changed in (0, 1):
                    for ready in (0, 1):
                        poll_test(image, cpu, old, new, changed, ready)
                        n += 1
            for word in (0x8580, 0x8581, 0x8582, 0x8583, 0x8080, 0x0580, 0xC580):
                identify_test(image, cpu, word)
                n += 1
            for t, rem, actual, cap in (
                (0, True, 36, 100),
                (5, False, 36, 100),
                (5, True, 35, 100),
                (5, True, 36, 0),
            ):
                identify_test(image, cpu, 0x8580, t, rem, actual, cap)
                n += 1
            identify_test(image, cpu, 0x8580, bases=(0x8100, 0x8170, 0x8376))
            n += 1
            # every data phase gets a fresh deadline, and the idle poll only
            # starts its second once the command is over
            events = []
            packet_test(image, cpu, [{"count": 4}] * 3, 12, aligned=True, events=events)
            assert events.count("deadline") == 4, events
            assert events[-1] == "poll" and events.count("poll") == 1, events
            n += 1
            for auto in (False, True):
                for actual in (0, 8, 13, 14, 18):
                    for limit in (0, 1, 14, 18):
                        sense_test(image, cpu, auto, 6, actual, limit)
                        n += 1
            for limit in (0, 1, 8, 18):
                sense_test(image, cpu, True, 6, 8, limit, response=0x72)
                n += 1
            for busy, removed in ((False, False), (True, False), (False, True)):
                deadline_test(image, cpu, busy, removed)
                n += 1
            # the drive may say "done" a number of looks before it offers the data
            for late in (0, 1, 5, 64):
                late_phase_test(image, cpu, late, True)
                n += 1
            late_phase_test(image, cpu, 0, False)
            n += 1
            # the drive lags between bursts too: half the data, a pause, then the rest
            for late in (1, 5, 64):
                late_phase_test(image, cpu, late, True, resume=1024)
                n += 1
            # the budget is per pause, not per command: 64 looks before every burst
            late_phase_test(image, cpu, 64, True, resume=512)
            n += 1
            print(cpu, n, "passed")


if __name__ == "__main__":
    main()
