#!/usr/bin/env python3
"""Block I/O: real assembled code, mocked ATAPI transport."""

import argparse
import struct
import subprocess
import tempfile
import re
from pathlib import Path
from amitools.binfmt.BinFmt import BinFmt
from amitools.binfmt.Relocate import Relocate
from amitools.vamos.machine import Machine
from toolchain import PTABLE_SRC, ROOT, VASM

BASE, UNIT, CMD, BUF, STACK = 0x10000, 0x40000, 0x50000, 0x100000, 0x90000
VERSION = {
    k: int(v)
    for k, v in re.findall(
        r"^(FILE_VERSION|FILE_REVISION)\s*=\s*(\d+)",
        (ROOT / "src/cfd_version.i").read_text(),
        re.MULTILINE,
    )
}
MASK = 0xFFFFFFFF


E = {}  # cfd equates from the vasm listing


def equates(lst):
    for m in re.finditer(r"^([A-Za-z_]\w*)\s+E:([0-9A-Fa-f]{8})\s*$", Path(lst).read_text(), re.M):
        E[m.group(1)] = int(m.group(2), 16)


def expected(count, bs, mode):
    left = count
    lba = 100
    buf = BUF
    packets = []
    err = 0
    while left:
        if not bs or bs > 0x7FFFFFFF:
            err = 20
            break
        n = min(left, 65535, 0x7FFFFFFF // bs)
        length = n * bs
        packets.append((lba, n, length, buf))
        if mode == "attention" and len(packets) == 1:
            continue  # the same chunk comes once more
        if mode == "attention_forever":
            if len(packets) < 2:
                continue  # one retry, then give up
            err = 20
            break
        if mode in ("notready", "medium"):
            err = 20
            break
        if mode in ("gone", "changed"):
            err = 29
            break
        if mode == "error" or (mode == "late_error" and len(packets) == 2):
            err = 20
            break
        actual = length
        if mode == "short" or mode == "late_error":
            actual = max(1, n // 2) * bs
        if mode == "zero":
            actual = 0
        if mode == "partial":
            actual = length - 1
        if not actual or actual % bs:
            err = 20
            break
        done = actual // bs
        left -= done
        lba = (lba + done) & MASK
        buf = (buf + actual) & MASK
    return packets, count - left, buf, err


def machine(image, cpu_name):
    m = Machine.from_name(cpu_name, ram_size=2048)
    mem = m.get_mem()
    mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
    syms = {
        s.name.decode(): BASE + s.offset for s in image.get_segments()[0].get_symtab().get_symbols()
    }
    return m, syms


def atapi(image, cpu_name, routine, count, bs, mode):
    m, syms = machine(image, cpu_name)
    try:
        cpu, mem = m.get_cpu(), m.get_mem()
        packets = []

        def packet():
            ptr = cpu.r_reg(8)
            cdb = mem.r32(ptr + 12)
            n = mem.r16(cdb + 7)
            length = mem.r32(ptr + 4)
            packets.append((mem.r32(cdb + 2), n, length, mem.r32(ptr)))
            assert len(packets) < 100, "no progress"
            assert mem.r8(cdb) == (0x28 if routine == "_ReadBlocks" else 0x2A)
            assert mem.r16(ptr + 16) == 10
            # the direction bit has to survive being or-ed with autosense, and
            # the status byte next to it must stay clear
            assert mem.r8(ptr + 20) == (3 if routine == "_ReadBlocks" else 0), mem.r8(ptr + 20)
            assert mem.r8(ptr + 21) == 0, mem.r8(ptr + 21)
            actual = length
            err = 0
            if mode in ("short", "late_error"):
                actual = max(1, n // 2) * bs
            if mode == "zero":
                actual = 0
            if mode == "partial":
                actual = length - 1
            key = asc = 0
            sense = {
                "attention": (6, 0x29),
                "notready": (2, 4),
                "attention_forever": (6, 0x29),
                "changed": (6, 0x28),
                "medium": (3, 0x11),
            }
            if mode in sense:
                fail = len(packets) == 1 if mode in ("attention", "notready", "medium") else True
                if fail:
                    err = 45
                    key, asc = sense[mode]
            if mode == "error" or (mode == "late_error" and len(packets) == 2):
                err = 45
            if mode == "gone":
                err = 29
            mem.w8(UNIT + E["CFU_IDESense"], key)
            mem.w8(UNIT + E["CFU_IDEAsc"], asc)
            mem.w32(ptr + 8, actual & MASK)
            for r in (1, 7, 8, 9):
                cpu.w_reg(r, 0xDEAD0000 + r)
            cpu.w_reg(0, err)

        tid = m.get_traps().alloc(lambda op, pc: packet())
        mem.w16(syms["_Packet"], 0xA000 | tid)
        mem.w16(syms["_Packet"] + 2, 0x4E75)
        mem.w16(UNIT + E["CFU_PLength"], 12)
        mem.w32(UNIT + E["CFU_BlockSize"], bs)
        for r in range(16):
            cpu.w_reg(r, 0x1200 + r)
        cpu.w_reg(11, UNIT)
        cpu.w_reg(9, BUF)
        cpu.w_reg(0, 100)
        cpu.w_reg(1, count)
        saved = {r: cpu.r_reg(r) for r in (*range(2, 8), 10, 11, 12, 13)}
        m.prepare(syms[routine], STACK)
        state = m.execute(2000000)
        assert m.was_exit(state), "did not return"
        exp, ret, buf, err = expected(count, bs, mode)
        assert packets == exp, (routine, count, bs, mode, packets, exp)
        assert cpu.r_reg(0) == ret, (cpu.r_reg(0), ret)
        assert mem.r8(UNIT + E["CFU_IOErr"]) == err, (mem.r8(UNIT + E["CFU_IOErr"]), err)
        assert cpu.r_reg(9 if routine == "_ReadBlocks" else 8) == buf
        assert cpu.r_sp() == STACK
        assert all(cpu.r_reg(r) == v for r, v in saved.items())
    finally:
        m.cleanup()


def config(image, cpu_name, length, null, optical=True, judged=False):
    m, syms = machine(image, cpu_name)
    try:
        cpu, mem = m.get_cpu(), m.get_mem()
        mem.w_block(BUF - 16, b"\xa5" * 96)
        mem.w32(CMD, 0 if null else BUF)
        mem.w32(CMD + 4, length)
        mem.w32(CMD + 8, 0xDEADBEEF)
        mem.w16(UNIT + E["CFU_OpenFlags"], 0x1234)
        mem.w16(UNIT + E["CFU_MultiSize"], 16)
        mem.w16(UNIT + E["CFU_MultiSizeRW"], 256)
        mem.w8(UNIT + E["CFU_ReceiveMode"], 3)
        mem.w8(UNIT + E["CFU_WriteMode"], 2)
        if judged:
            mem.w8(UNIT + E["CFU_AtapiJudged"], 0xFF)  # the ATA gate refused it
        for r in range(16):
            cpu.w_reg(r, 0x1200 + r)
        cpu.w_reg(10, CMD)
        cpu.w_reg(11, UNIT)
        cpu.w_reg(12, 0x42000)
        saved = {r: cpu.r_reg(r) for r in (*range(2, 8), *range(10, 15))}
        m.prepare(syms["_CFDGetConfig"], STACK)
        st = m.execute(10000)
        assert m.was_exit(st)
        size = 16 if optical else 12
        n = 0 if null else min(length, size)
        # 12 legacy bytes, then: not bound, no medium, ATAPI off, and byte 15:
        # 0 when no card was weighed as a drive, 2 when one was and the
        # fixture has no wiring we drive
        payload = struct.pack(
            ">HBBHHHBB",
            size,
            VERSION["FILE_VERSION"],
            VERSION["FILE_REVISION"],
            0x1234,
            16,
            256,
            3,
            2,
        ) + bytes([0, 0, 0, 2 if judged else 0])
        assert bytes(mem.r_block(BUF, n)) == payload[:n]
        assert bytes(mem.r_block(BUF + n, 64 - n)) == b"\xa5" * (64 - n)
        assert bytes(mem.r_block(BUF - 16, 16)) == b"\xa5" * 16
        assert mem.r32(CMD + 8) == (n if n else 0xDEADBEEF)
        assert cpu.r_reg(0) == 0 and cpu.r_sp() == STACK
        assert all(cpu.r_reg(r) == v for r, v in saved.items())
    finally:
        m.cleanup()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path, default=ROOT)
    args = ap.parse_args()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for cpu in ("68000", "68020"):
            for flavor in ("small", "full"):
                out = Path(tmp) / f"{cpu}-{flavor}"
                flags = (
                    ["-DATAPI=1"]
                    + (["-D__68020__=1"] if cpu == "68020" else [])
                    + (["-DDEBUG=1"] if flavor == "full" else [])
                )
                subprocess.run(
                    [
                        VASM,
                        "-quiet",
                        "-Fhunkexe",
                        "-m" + cpu,
                        *flags,
                        "-I",
                        str(PTABLE_SRC),
                        "-L",
                        f"{out}.lst",
                        "-o",
                        str(out),
                        "src/cfd.s",
                    ],
                    cwd=args.source,
                    check=True,
                )
                equates(f"{out}.lst")
                image = BinFmt().load_image(str(out))
                n = 0
                for routine in ("_ReadBlocks", "_WB2"):
                    # only reads retry: a write that is refused stays refused
                    retrying = ("attention", "notready", "attention_forever", "medium", "changed")
                    modes = ("full", "short", "zero", "partial", "error", "late_error", "gone")
                    if routine == "_ReadBlocks":
                        modes = modes + retrying
                    for bs in (512, 2048, 2352, 0x1000000, 0, 0x80000000, 0xFFFFFFFF):
                        for mode in modes:
                            atapi(image, cpu, routine, 64, bs, mode)
                            n += 1
                    for count, bs in ((0, 512), (65536, 512), (128, 0x1000000), (1, 0x7FFFFFFF)):
                        atapi(image, cpu, routine, count, bs, "full")
                        n += 1
                for length in (*range(18), 64):
                    for null in (False, True):
                        for judged in (False, True):
                            config(image, cpu, length, null, judged=judged)
                rows.append(
                    dict(cpu=cpu, flavor=flavor, atapi_cases=n, config_cases=76, passed=True)
                )
                # Keep the config contract covered when ATAPI support is omitted.
                flags.remove("-DATAPI=1")
                subprocess.run(
                    [
                        VASM,
                        "-quiet",
                        "-Fhunkexe",
                        "-m" + cpu,
                        *flags,
                        "-I",
                        str(PTABLE_SRC),
                        "-o",
                        str(out),
                        "src/cfd.s",
                    ],
                    cwd=args.source,
                    check=True,
                )
                image = BinFmt().load_image(str(out))
                for length in (*range(18), 64):
                    for null in (False, True):
                        config(image, cpu, length, null, optical=False)
                rows.append(
                    dict(
                        cpu=cpu,
                        flavor=flavor + " ATAPI=0",
                        atapi_cases=0,
                        config_cases=38,
                        passed=True,
                    )
                )
    for row in rows:
        print(
            row["cpu"],
            row["flavor"],
            row["atapi_cases"],
            "I/O +",
            row["config_cases"],
            "config cases passed",
        )


if __name__ == "__main__":
    main()
