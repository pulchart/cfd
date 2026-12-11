#!/usr/bin/env python3
"""the CIS walk must read the configuration base from wherever the
tuples happen to sit, and must refuse anything it cannot parse rather than
guess. Offsets come from the assembler's symbol listing.
Run: python3 tests/atapi_cis.py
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

BASE, UNIT, DEV, ATTR, STACK = 0x10000, 0x100000, 0x140000, 0x200000, 0x300000
NEED = ("CFU_AttrPtr", "CFU_AtapiCfgBase")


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


def tpl(code, data=b""):
    return bytes([code, len(data)]) + data


VERS1 = tpl(0x15, bytes([4, 1]) + b"PCMCIA\0CD-ROM\0I2\0\xff")
CONFIG = tpl(0x1A, bytes([0x01, 0x03, 0x00, 0x01, 0x03]))
DEVICE = tpl(0x01, bytes([0x00, 0x00, 0xFF]))
CFT = tpl(0x1B, bytes([0xC1, 0x81, 0x18, 0xCA, 0x61, 0x70, 0x01, 0x07, 0x76, 0x03, 0x01, 0x2F]))
END = b"\xff"
REAL = DEVICE + VERS1 + CONFIG + CFT + END


def run(image, eq, cis):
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
            cpu.w_reg(r, 0x55550000 + r)
        cpu.w_reg(11, UNIT)
        cpu.w_reg(12, DEV)
        m.prepare(syms["_AtapiWalkCIS"], STACK)
        st = m.execute(4000000)
        assert m.was_exit(st), "walker did not return"
        assert cpu.r_sp() == STACK, "walker left the stack unbalanced"
        return cpu.r_reg(0), mem.r16(UNIT + eq["CFU_AtapiCfgBase"])
    finally:
        m.cleanup()


PAD = tpl(0x80, bytes(6))
CASES = [
    ("real-card", REAL, 1, 0x100),
    ("tuples-relocated", PAD + CONFIG + PAD + VERS1 + CFT + END, 1, 0x100),
    ("vers1-last", CONFIG + CFT + VERS1 + END, 1, 0x100),
    ("one-byte-base", VERS1 + tpl(0x1A, bytes([0x00, 0x03, 0x42, 0x03])) + END, 1, 0x42),
    ("no-config", DEVICE + VERS1 + END, 1, 0),
    ("no-vers1", DEVICE + CONFIG + CFT + END, 1, 0x100),
    # a name is stepped over, not read, so nothing inside VERS_1 can fail a walk
    ("vers1-unterminated", DEVICE + bytes([0x15, 0x06, 4, 1]) + b"ABCD" + CONFIG + END, 1, 0x100),
    ("vers1-too-short", DEVICE + tpl(0x15, bytes([4])) + CONFIG + END, 1, 0x100),
    (
        "vers1-very-long",
        DEVICE + tpl(0x15, bytes([4, 1]) + b"X" * 60 + b"\0\xff") + CONFIG + END,
        1,
        0x100,
    ),
    # nothing below parses, so no address may survive
    ("no-end-tuple", DEVICE + VERS1 + CONFIG, 0, None),
    ("link-is-ff", DEVICE + bytes([0x15, 0xFF]) + END, 0, None),
    ("null-tuple-first", b"\x00" + REAL, 0, None),
    ("config-too-short", VERS1 + tpl(0x1A, bytes([0x01, 0x03])) + END, 0, None),
    ("base-past-tuple", VERS1 + tpl(0x1A, bytes([0x03, 0x03, 0x00])) + END, 0, None),
    (
        "length-past-limit",
        tpl(0x80, bytes(250)) + tpl(0x80, bytes(4)) + bytes([0x15, 0xFE]) + bytes(10) + END,
        0,
        None,
    ),
]
bad = []
with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))
    CASES.append(("no-end-in-512", bytes([0x80, 0x02, 0, 0]) * 200, 0, None))
    for name, cis, want_ok, want_base in CASES:
        ok, base = run(image, eq, cis)
        good = (bool(ok) == bool(want_ok)) and base == (want_base if want_ok else 0)
        print(f"  {name:22} {'ok ' if good else 'FAIL'} walk={ok} base={base:#x}")
        if not good:
            bad.append((name, ok, base, want_ok, want_base))
print(f"{len(CASES) - len(bad)}/{len(CASES)} CIS layouts read as the tuples say", file=sys.stderr)
for b in bad:
    print("  FAIL", b, file=sys.stderr)
sys.exit(1 if bad else 0)
