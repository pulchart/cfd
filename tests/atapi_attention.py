"""Guard reset retries and pending medium changes through real packet decoding.

Run: python3 tests/atapi_attention.py.
Only the transport and REQUEST SENSE response are mocked.
"""

import re
import runpy
import subprocess
import tempfile
from pathlib import Path

from toolchain import PTABLE_SRC, ROOT, VASM

HELPERS = runpy.run_path(str(Path(__file__).with_name("atapi.py")))

UNIT, BUF = HELPERS["UNIT"], HELPERS["BUF"]


def build(directory, cpu):
    obj, listing = directory / cpu, directory / (cpu + ".lst")
    subprocess.run(
        [
            VASM,
            "-quiet",
            "-Fhunkexe",
            "-m" + cpu,
            "-DATAPI=1",
            *(["-D__68020__=1"] if cpu == "68020" else []),
            "-I",
            "src",
            "-I",
            str(PTABLE_SRC),
            "-L",
            str(listing),
            "-o",
            str(obj),
            "src/cfd.s",
        ],
        cwd=ROOT,
        check=True,
    )
    eq = dict(
        (name, int(value, 16))
        for name, value in re.findall(
            r"^([A-Za-z_][\w]*)\s+E:([0-9A-Fa-f]{8})\s*$", listing.read_text(), re.MULTILINE
        )
    )
    return HELPERS["BinFmt"]().load_image(str(obj)), eq


def read_case(
    image,
    eq,
    cpu,
    asc,
    pending=0,
    actual=18,
    response=0x70,
    additional=10,
    sense_error=0,
    repeat=False,
):
    h = HELPERS["Harness"](image, cpu)
    calls = []
    try:
        h.mem.w32(UNIT + eq["CFU_BlockSize"], 2048)
        h.mem.w8(UNIT + eq["CFU_AtapiChanged"], pending)
        h.mem.w_block(BUF, b"\xcc" * 2048)

        def raw():
            request = h.cpu.r_reg(13)
            calls.append(h.mem.r32(h.mem.r32(request + 12) + 2))
            if len(calls) == 1 or repeat:
                h.mem.w8(request + 21, 2)
                h.mem.w8(UNIT + eq["CFU_IDESense"], 6)
                h.mem.w8(UNIT + eq["CFU_AtapiChanged"], 1)
                h.ret(45)
            else:
                count = h.mem.r32(request + 4)
                h.mem.w32(request + 8, count)
                h.mem.w_block(h.mem.r32(request), b"\x5a" * count)
                h.ret(0)

        def sense():
            data = bytearray(18)
            data[0], data[2], data[7], data[12] = response, 6, additional, asc
            h.mem.w_block(UNIT + eq["CFU_AtapiData"], bytes(data))
            h.mem.w32(UNIT + eq["CFU_AtapiReq"] + 8, actual)
            h.ret(sense_error)

        h.trap("_AtapiRaw", raw)
        h.trap("_AtapiInternal", sense)
        blocks = h.call("_ReadBlocks", {0: 100, 1: 1, 9: BUF})
        return (
            len(calls),
            blocks,
            h.mem.r8(UNIT + eq["CFU_IOErr"]),
            h.mem.r8(UNIT + eq["CFU_AtapiChanged"]),
            h.mem.r8(BUF),
        )
    finally:
        h.close()


def refresh_case(image, eq, cpu, response, actual=18, key=6, pending=0):
    """Execute TUR, sense decoding and capacity refresh; mock only packet I/O."""
    h = HELPERS["Harness"](image, cpu)
    calls = []
    try:
        h.mem.w32(UNIT + eq["CFU_DriveSize"], 100)
        h.mem.w8(UNIT + eq["CFU_AtapiChanged"], pending)
        h.mem.w_block(UNIT + eq["CFU_AtapiData"], b"\x06" * 36)

        def raw():
            req = h.cpu.r_reg(13)
            opcode = h.mem.r8(h.mem.r32(req + 12))
            calls.append(opcode)
            if opcode == 0:
                h.ret(45)
            elif opcode == 3:
                data = bytearray(18)
                data[0], data[2], data[7] = response, key, 10
                if response == 0x72:
                    data[1], data[8], data[9] = 2, 0x80, 8
                h.mem.w_block(h.mem.r32(req), bytes(data[:actual]))
                h.mem.w32(req + 8, actual)
                h.ret(0)
            elif opcode == 0x25:
                data = h.mem.r32(req)
                h.mem.w32(data, 99)
                h.mem.w32(data + 4, 2048)
                h.mem.w32(req + 8, 8)
                h.ret(0)
            else:
                raise AssertionError(opcode)

        h.trap("_AtapiRaw", raw)
        capacity = h.call("_AtapiRefresh")
        return capacity, h.mem.r8(UNIT + eq["CFU_AtapiChanged"]), calls
    finally:
        h.close()


REFRESH_CASES = [
    ("current attention refreshes", dict(response=0x70), (100, 1, [0, 3, 37])),
    ("VALID current attention refreshes", dict(response=0xF0), (100, 1, [0, 3, 37])),
    ("not-ready stays absent", dict(response=0x70, key=2), (0, 0, [0, 3])),
    ("descriptor ASC is not a key", dict(response=0x72), (0, 0, [0, 3])),
    ("deferred attention is not current", dict(response=0x71), (0, 0, [0, 3])),
    ("short sense ignores stale bytes", dict(response=0x70, actual=2), (0, 0, [0, 3])),
    ("short descriptor stays absent", dict(response=0x72, actual=8), (0, 0, [0, 3])),
    ("rejected sense preserves pending change", dict(response=0x71, pending=1), (0, 1, [0, 3])),
]


CASES = [
    ("medium changed: no reread", dict(asc=0x28), (1, 0, 29, 1, 0xCC)),
    ("reset: retry same block once", dict(asc=0x29), (2, 1, 0, 0, 0x5A)),
    ("reset retains earlier change", dict(asc=0x29, pending=1), (1, 0, 29, 1, 0xCC)),
    ("repeated reset terminates", dict(asc=0x29, repeat=True), (2, 0, 20, 0, 0xCC)),
    ("other attention is not reset", dict(asc=0x2A), (1, 0, 20, 1, 0xCC)),
    ("short sense cannot retry", dict(asc=0x29, actual=13), (1, 0, 20, 1, 0xCC)),
    ("failed sense cannot retry", dict(asc=0x29, sense_error=20), (1, 0, 20, 1, 0xCC)),
    ("undeclared ASC cannot retry", dict(asc=0x29, additional=0), (1, 0, 20, 1, 0xCC)),
    ("descriptor sense is not fixed", dict(asc=0x29, response=0x72), (1, 0, 20, 1, 0xCC)),
    ("deferred sense is not current", dict(asc=0x29, response=0x71), (1, 0, 20, 1, 0xCC)),
    ("fixed VALID bit accepted", dict(asc=0x29, response=0xF0), (2, 1, 0, 0, 0x5A)),
]

if __name__ == "__main__":
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        for cpu in ("68000", "68020"):
            image, eq = build(Path(tmp), cpu)
            HELPERS["E"].update(eq)
            for name, kwargs, expected in CASES:
                result = read_case(image, eq, cpu, **kwargs)
                ok = result == expected
                failures += not ok
                print(cpu, name, "PASS" if ok else "FAIL", result)
            for name, kwargs, expected in REFRESH_CASES:
                result = refresh_case(image, eq, cpu, **kwargs)
                ok = result == expected
                failures += not ok
                print(cpu, name, "PASS" if ok else "FAIL", result)
    raise SystemExit(bool(failures))
