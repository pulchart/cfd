#!/usr/bin/env python3
"""one setting decides whether ATAPI runs at all, and anything the
parser cannot read exactly leaves it off. Field offsets come from the
assembler's own symbol listing, so a moved field fails loudly here.
Run: python3 tests/atapi_toggle.py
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

BASE, CFG, STACK = 0x10000, 0x200000, 0x300000
NEED = ("CFG_Buf", "CFG_Trunc", "CFG_AtapiOn", "CFG_AtapiLegacy")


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


def run(image, eq, text, truncated=False, strip=False):
    m = Machine.from_name("68000", ram_size=4096)
    try:
        cpu, mem = m.get_cpu(), m.get_mem()
        mem.w_block(BASE, bytes(Relocate(image).relocate_one_block(BASE)))
        syms = {
            s.name.decode(): BASE + s.offset
            for s in image.get_segments()[0].get_symtab().get_symbols()
        }
        mem.w_block(CFG + eq["CFG_Buf"], text.encode("latin-1") + b"\0")
        mem.w8(CFG + eq["CFG_Trunc"], 1 if truncated else 0)
        mem.w8(CFG + eq["CFG_AtapiOn"], 0x5A)
        mem.w8(CFG + eq["CFG_AtapiLegacy"], 0x5A)
        for r in range(15):
            cpu.w_reg(r, 0x77770000 + r)
        cpu.w_reg(13, CFG)
        if strip:
            cpu.w_reg(8, CFG + eq["CFG_Buf"])
            m.prepare(syms["_cfgStripComments"], STACK)
            assert m.was_exit(m.execute(4000000)), "stripper did not return"
            for r in range(15):
                cpu.w_reg(r, 0x77770000 + r)
            cpu.w_reg(13, CFG)
        m.prepare(syms["_AtapiParsePrefs"], STACK)
        st = m.execute(4000000)
        assert m.was_exit(st), "parser did not return"
        assert cpu.r_sp() == STACK, "parser left the stack unbalanced"
        return mem.r8(CFG + eq["CFG_AtapiOn"]), mem.r8(CFG + eq["CFG_AtapiLegacy"])
    finally:
        m.cleanup()


ON, OFF = 1, 0
CASES = [
    ("on", "ATAPI 1\n", False, ON, 0),
    ("off", "ATAPI 0\n", False, OFF, 0),
    ("equals-form", "ATAPI = 1\n", False, ON, 0),
    ("tabs-and-cr", "ATAPI\t1 \r\n", False, ON, 0),
    ("no-newline", "ATAPI 1", False, ON, 0),
    ("other-keys-around", "AUTOMOUNT 1\nATAPI 1\nUNMOUNT FAT\n", False, ON, 0),
    # nothing below may switch it on
    ("absent", "AUTOMOUNT 1\n", False, OFF, 0),
    ("empty", "", False, OFF, 0),
    ("bare-key", "ATAPI\n", False, OFF, 0),
    ("bare-key-eof", "ATAPI", False, OFF, 0),
    ("bare-equals", "ATAPI =\n", False, OFF, 0),
    ("value-two", "ATAPI 2\n", False, OFF, 0),
    ("value-word", "ATAPI yes\n", False, OFF, 0),
    ("trailing-junk", "ATAPI 1 junk\n", False, OFF, 0),
    ("two-settings-agree", "ATAPI 1\nATAPI 1\n", False, OFF, 0),
    ("two-settings-differ", "ATAPI 1\nATAPI 0\n", False, OFF, 0),
    ("off-then-on", "ATAPI 0\nATAPI 1\n", False, OFF, 0),
    ("truncated-file", "ATAPI 1\n", True, OFF, 0),
    # the retired keys enable nothing, but are worth reporting
    ("legacy-profile", "ATAPI_PROFILE PCMCIA_CDROM_I2\n", False, OFF, 1),
    ("legacy-allow", 'ATAPI_ALLOW "PCMCIA" "CD-ROM" "I2"\n', False, OFF, 1),
    ("legacy-plus-setting", 'ATAPI_ALLOW "A" "B" "C"\nATAPI 1\n', False, ON, 1),
    ("legacy-bare", "ATAPI_PROFILE\n", False, OFF, 1),
]
STRIPPED = [
    ("commented-out", ";ATAPI 1\n", OFF, 0),
    ("hash-commented", "#ATAPI 1\n", OFF, 0),
    ("trailing-comment", "ATAPI 1 ; explain it\n", ON, 0),
    ("commented-legacy", ';ATAPI_ALLOW "A" "B" "C"\nATAPI 1\n', ON, 0),
]
bad = []
with tempfile.TemporaryDirectory() as t:
    image, eq = build(Path(t))
    for name, text, trunc, want_on, want_legacy in CASES:
        on, legacy = run(image, eq, text, trunc)
        ok = (bool(on) == bool(want_on)) and (bool(legacy) == bool(want_legacy))
        print(f"  {name:22} {'ok ' if ok else 'FAIL'} on={bool(on)} legacy={bool(legacy)}")
        if not ok:
            bad.append((name, on, legacy, want_on, want_legacy))
    for name, text, want_on, want_legacy in STRIPPED:
        on, legacy = run(image, eq, text, False, strip=True)
        ok = (bool(on) == bool(want_on)) and (bool(legacy) == bool(want_legacy))
        print(f"  {name:22} {'ok ' if ok else 'FAIL'} on={bool(on)} legacy={bool(legacy)}")
        if not ok:
            bad.append((name, on, legacy, want_on, want_legacy))
n = len(CASES) + len(STRIPPED)
print(f"{n - len(bad)}/{n} settings behave as the contract says", file=sys.stderr)
for b in bad:
    print("  FAIL", b, file=sys.stderr)
sys.exit(1 if bad else 0)
