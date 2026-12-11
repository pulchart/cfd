"""Compare ATA dispatch with ATAPI compiled out/in, using the same source."""

import re
import subprocess
import tempfile
from pathlib import Path
from amitools.binfmt.BinFmt import BinFmt
from amitools.binfmt.Relocate import Relocate
from amitools.vamos.machine import Machine
from toolchain import PTABLE_SRC, ROOT, VASM

BASE, UNIT, DEV, REQ, BUF, STACK = 0x10000, 0x40000, 0x42000, 0x44000, 0x50000, 0x90000


E = {}  # cfd equates from the vasm listing


def equates(lst):
    for m in re.finditer(r"^([A-Za-z_]\w*)\s+E:([0-9A-Fa-f]{8})\s*$", Path(lst).read_text(), re.M):
        E[m.group(1)] = int(m.group(2), 16)


def observe(im, cpu, label, offset, length, geometry=False):
    m = Machine.from_name(cpu, ram_size=2048)
    mem = m.get_mem()
    c = m.get_cpu()
    events = []
    try:
        mem.w_block(BASE, bytes(Relocate(im).relocate_one_block(BASE)))
        sym = {
            s.name.decode(): BASE + s.offset
            for s in im.get_segments()[0].get_symtab().get_symbols()
        }
        for name in ("_ReadBlocks", "_WB2"):

            def op(name=name):
                events.append((name, c.r_reg(0), c.r_reg(1), c.r_reg(9)))
                c.w_reg(0, c.r_reg(1))

            tid = m.get_traps().alloc(lambda opcode, pc, fn=op: fn())
            mem.w16(sym[name], 0xA000 | tid)
            mem.w16(sym[name] + 2, 0x4E75)
        mem.w32(UNIT + E["CFU_DriveSize"], 12345)
        mem.w32(UNIT + E["CFU_BlockSize"], 512)
        mem.w16(UNIT + E["CFU_BlockShift"], 9)
        mem.w16(UNIT + E["CFU_ConfigBlock"] + 12, 63)
        mem.w16(UNIT + E["CFU_ConfigBlock"] + 6, 16)
        mem.w32(REQ + 32, offset >> 32)
        mem.w32(REQ + 44, offset & 0xFFFFFFFF)
        mem.w32(REQ + 36, length)
        mem.w32(REQ + 40, BUF)
        for r in range(15):
            c.w_reg(r, 0x123400 + r)
        c.w_reg(10, REQ)
        c.w_reg(11, UNIT)
        c.w_reg(12, DEV)
        m.prepare(sym[label], STACK)
        st = m.execute(100000)
        assert m.was_exit(st) and c.r_sp() == STACK
        return (
            c.r_reg(0),
            mem.r32(REQ + 32),
            bytes(mem.r_block(BUF, 32)),
            events,
            [c.r_reg(r) for r in (*range(2, 8), 10, 11, 12, 13)],
        )
    finally:
        m.cleanup()


with tempfile.TemporaryDirectory() as td:
    for cpu in ("68000", "68020"):
        for full in (False, True):
            ims = []
            for atapi in (False, True):
                out = Path(td) / f"{cpu}-{full}-{atapi}"
                flags = (
                    (["-DDEBUG=1"] if full else [])
                    + (["-DATAPI=1"] if atapi else [])
                    + (["-D__68020__=1"] if cpu == "68020" else [])
                )
                subprocess.run(
                    [
                        VASM,
                        "-quiet",
                        "-Fhunkexe",
                        "-m" + cpu,
                        *flags,
                        "-I" + str(PTABLE_SRC),
                        "-L",
                        f"{out}.lst",
                        "-o",
                        str(out),
                        "src/cfd.s",
                    ],
                    cwd=ROOT,
                    check=True,
                )
                equates(f"{out}.lst")
                ims.append(BinFmt().load_image(str(out)))
            n = 0
            for label in ("_Read", "_Read64", "_Write", "_Write64"):
                for offset, length in (
                    (0, 0),
                    (0, 512),
                    (512, 2048),
                    (513, 1025),
                    ((1 << 32) + 512, 512),
                ):
                    a, b = [observe(im, cpu, label, offset, length) for im in ims]
                    assert a == b, (label, offset, length, a, b)
                    n += 1
            for label, length in (("_GetGeometry", 32), ("_GetGeometry", 0), ("_ProtStatus", 0)):
                a, b = [observe(im, cpu, label, 0, length) for im in ims]
                assert a == b, (label, a, b)
                n += 1
            print(cpu, "full" if full else "small", n, "ATA-equivalent cases")
