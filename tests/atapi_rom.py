"""ATAPI device builds remain a single CODE hunk on both CPUs/flavors."""

from rom_hunks import MODULES, main

MODULES[:] = [
    (
        "src/cfd.s",
        (
            "-m" + cpu,
            "-DATAPI=1",
            *(["-D__68020__=1"] if cpu == "68020" else []),
            *(["-DDEBUG=1"] if full else []),
        ),
    )
    for cpu in ("68000", "68020")
    for full in (False, True)
]

if __name__ == "__main__":
    main()
