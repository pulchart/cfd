#!/usr/bin/env python3
"""the matcher weighs a card the ATA gate refused and has three answers.
Wiring we drive with the setting off is released untouched so another driver
can own the card; wiring we do not drive is released; and the name on the
card gates nothing at all.
Field offsets come from the assembler's own symbol listing.
Run: python3 tests/atapi_match.py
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

BASE, UNIT, DEV, ATTR, EXEC, STACK = 0x10000, 0x100000, 0x140000, 0x200000, 0x280000, 0x300000
NEED = (
    "CFU_AttrPtr",
    "CFU_AtapiBound",
    "CFD_ExecBase",
    "CFD_AtapiOn",
    "CFU_AtapiOnSeen",
    "CFU_AtapiCfgLast",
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


def tpl(code, data=b""):
    return bytes([code, len(data)]) + data


def vers1(*names):
    body = bytes([4, 1])
    for n in names:
        body += n.encode("latin-1") + b"\0"
    return tpl(0x15, body + b"\xff")


def config(base=0x100):
    return tpl(0x1A, bytes([0x01, 0x03, base & 0xFF, base >> 8, 0x03]))


def cft(io=0xCA, ranges=((0x170, 7), (0x376, 1)), indx=0xC1, iface=0x81, asz=2, lsz=1):
    body = bytes([indx]) + (bytes([iface]) if indx & 0x80 else b"") + bytes([0x18, io])
    if ranges:
        code = {0: 0, 1: 1, 2: 2, 4: 3}
        body += bytes([(code[lsz] << 6) | (code[asz] << 4) | (len(ranges) - 1)])
        for a, ln in ranges:
            body += a.to_bytes(asz, "little") + ln.to_bytes(lsz, "little")
    return tpl(0x1B, body + bytes([0x2F]))


DEVICE = tpl(0x01, bytes([0x00, 0x00, 0xFF]))
END = b"\xff"
I2 = vers1("PCMCIA", "CD-ROM", "I2")
GOOD = DEVICE + I2 + config() + cft() + END
ON, OFF = 1, 0


def run(image, eq, cis, on, stale_last=None):
    m = Machine.from_name("68000", ram_size=8192)
    try:
        cpu, mem = m.get_cpu(), m.get_mem()
        mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
        syms = {
            s.name.decode(): BASE + s.offset
            for s in image.get_segments()[0].get_symtab().get_symbols()
        }
        mem.w32(DEV + eq["CFD_ExecBase"], EXEC)
        mem.w8(DEV + eq["CFD_AtapiOn"], on)
        mem.w8(UNIT + eq["CFU_AtapiOnSeen"], 0xFF)  # a unit fresh to this setting
        mem.w_block(ATTR, bytes(2048))
        for i, b in enumerate(cis):
            mem.w8(ATTR + 2 * i, b)
        mem.w32(UNIT + eq["CFU_AttrPtr"], ATTR)
        if stale_last is not None:  # a unit that served another card
            mem.w8(UNIT + eq["CFU_AtapiCfgLast"], stale_last)
        for r in range(15):
            cpu.w_reg(r, 0x44440000 + r)
        cpu.w_reg(11, UNIT)
        cpu.w_reg(12, DEV)
        # deciding must not configure the card, on any of the three answers
        WATCH = [(ATTR, 4096), (0x1F0000, 4096)]
        before = [bytes(mem.r_block(a, n)) for a, n in WATCH]
        m.prepare(syms["_AtapiMatchCIS"], STACK)
        st = m.execute(4000000)
        assert m.was_exit(st), "matcher did not return"
        assert cpu.r_sp() == STACK, "matcher left the stack unbalanced"
        for (a, n), b in zip(WATCH, before, strict=True):
            assert bytes(mem.r_block(a, n)) == b, "the matcher wrote at %#x" % a
        d0 = cpu.r_reg(0)
        if d0 >= 0x80000000:
            d0 -= 0x100000000
        return d0, mem.r8(UNIT + eq["CFU_AtapiBound"])
    finally:
        m.cleanup()


CASES = [
    # the setting decides; the name on the card decides nothing
    ("supported-wiring-on", GOOD, ON, 1),
    ("supported-wiring-off", GOOD, OFF, -1),
    ("no-vers1-on", DEVICE + config() + cft() + END, ON, 1),
    ("no-vers1-off", DEVICE + config() + cft() + END, OFF, -1),
    ("unknown-name-on", DEVICE + vers1("A", "B", "C") + config() + cft() + END, ON, 1),
    ("name-longer-than-buffer", DEVICE + vers1("X" * 60, "B", "C") + config() + cft() + END, ON, 1),
    ("two-strings-only", DEVICE + vers1("A", "B") + config() + cft() + END, ON, 1),
    # addresses come from the card, so another set of them is still ours to drive
    ("other-config-base", DEVICE + I2 + config(0x200) + cft() + END, ON, 1),
    ("no-config", DEVICE + I2 + cft() + END, ON, 0),
    ("no-cftable", DEVICE + I2 + config() + END, ON, 0),
    ("eight-bit-only", DEVICE + I2 + config() + cft(io=0xAA) + END, ON, 0),
    ("eight-and-sixteen-bit", DEVICE + I2 + config() + cft(io=0xEA) + END, ON, 1),
    ("no-range-descriptor", DEVICE + I2 + config() + cft(io=0x4A, ranges=()) + END, ON, 0),
    ("taskfile-only", DEVICE + I2 + config() + cft(ranges=((0x170, 7),)) + END, ON, 0),
    ("control-only", DEVICE + I2 + config() + cft(ranges=((0x376, 1),)) + END, ON, 0),
    (
        "taskfile-too-short",
        DEVICE + I2 + config() + cft(ranges=((0x170, 3), (0x376, 1))) + END,
        ON,
        0,
    ),
    (
        "other-host-wiring",
        DEVICE + I2 + config() + cft(ranges=((0x1E8, 7), (0x3EE, 1))) + END,
        ON,
        1,
    ),
    # what still has to fail is the shape, not the address
    (
        "ranges-too-narrow",
        DEVICE + I2 + config() + cft(ranges=((0x1E8, 3), (0x3EE, 1))) + END,
        ON,
        0,
    ),
    (
        "control-too-wide",
        DEVICE + I2 + config() + cft(ranges=((0x1E8, 7), (0x3EE, 3))) + END,
        ON,
        0,
    ),
    ("unparseable-cis", DEVICE + I2 + config(), ON, 0),
    # the structural checks survive the whitelist going away
    (
        "config-missing-mask",
        DEVICE + I2 + tpl(0x1A, bytes([0x01, 0x03, 0x00, 0x01])) + cft() + END,
        ON,
        0,
    ),
    (
        "config-cor-absent",
        DEVICE + I2 + tpl(0x1A, bytes([0x01, 0x03, 0x00, 0x01, 0x00])) + cft() + END,
        ON,
        0,
    ),
    (
        "index-above-last",
        DEVICE + I2 + tpl(0x1A, bytes([0x01, 0x00, 0x00, 0x01, 0x03])) + cft() + END,
        ON,
        0,
    ),
    ("memory-interface", DEVICE + I2 + config() + cft(iface=0x80) + END, ON, 0),
    ("no-interface-byte", DEVICE + I2 + config() + cft(indx=0x01) + END, ON, 0),
    # Only DEFAULT entries supply an omitted interface. Force later selection.
    (
        "inherited-interface",
        DEVICE + I2 + config() + cft(ranges=((0x1E8, 3), (0x3EE, 1))) + cft(indx=0x02) + END,
        ON,
        1,
    ),
    (
        "nondefault-io-not-inherited",
        DEVICE
        + config()
        + cft(iface=0x80)
        + cft(indx=0x82, ranges=((0x170, 3), (0x376, 1)))
        + cft(indx=3)
        + END,
        ON,
        0,
    ),
    (
        "nondefault-memory-not-inherited",
        DEVICE
        + config()
        + cft(ranges=((0x170, 3), (0x376, 1)))
        + cft(indx=0x82, iface=0x80)
        + cft(indx=3)
        + END,
        ON,
        1,
    ),
    (
        "default-without-interface-resets",
        DEVICE
        + config()
        + cft(ranges=((0x170, 3), (0x376, 1)))
        + cft(indx=0x42)
        + cft(indx=3)
        + END,
        ON,
        0,
    ),
    (
        "no-default-does-not-inherit",
        DEVICE + config() + cft(indx=0x81, ranges=((0x170, 3), (0x376, 1))) + cft(indx=2) + END,
        ON,
        0,
    ),
    (
        "inherited-non-io",
        DEVICE
        + I2
        + config()
        + cft(iface=0x80, ranges=((0x1E8, 7), (0x3EE, 1)))
        + cft(indx=0x02)
        + END,
        ON,
        0,
    ),
    ("four-byte-size-code", DEVICE + I2 + config() + cft(asz=4) + END, ON, 1),
]
STALE = [
    ("cftable-before-config", DEVICE + I2 + cft() + config() + END, ON, 0, 255),
    ("normal-order-unaffected", GOOD, ON, 1, 255),
]
bad = []
with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))
    for name, cis, on, want, stale in STALE:
        d0, bound = run(image, eq, cis, on, stale_last=stale)
        ok = (d0 == want) and (bool(bound) == (want == 1))
        print(f"  {name:26} {'ok ' if ok else 'FAIL'} verdict={d0:>2} stale_last={stale}")
        if not ok:
            bad.append((name, d0, want))
    for name, cis, on, want in CASES:
        d0, bound = run(image, eq, cis, on)
        ok = (d0 == want) and (bool(bound) == (want == 1))
        print(
            f"  {name:26} {'ok ' if ok else 'FAIL'} verdict={d0:>2} setting={'on' if on else 'off'}"
        )
        if not ok:
            bad.append((name, d0, want))
n = len(CASES) + len(STALE)
print(f"{n - len(bad)}/{n} cards get the verdict the contract says", file=sys.stderr)
for b in bad:
    print("  FAIL", b, file=sys.stderr)
sys.exit(1 if bad else 0)
