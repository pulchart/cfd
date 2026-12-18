## 20261218-dev

<!-- COMPONENTS:BEGIN -->
_Components in this release_:

- `compactflash.device 4.0-dev (18.12.2026)` _(new)_
- `compactflash.automount 2.2-dev (18.12.2026)` _(new)_
- `ptable.library 3.1 (12.12.2026)` _(new)_
- `CFInfo 2.0-dev (18.12.2026)` _(new)_
- `pcmciaspeed 1.37 (03.10.2026)`
- `pcmciacheck 2.4-dev (18.12.2026)` _(new)_
- `lsptres 1.4 (12.12.2026)` _(new)_
<!-- COMPONENTS:END -->

##### 'compactflash.device 4.0'
- Added PCMCIA ATAPI CD/DVD drives, enabled with `ATAPI 1` in `cfd.prefs`. The disc mounts as `CD0`, `HANDLER_ATAPI` and the other `<fs>` keys choose its handler, and `ATAPI_SPEED` sets the Gayle timing. It needs ptable.library 3.1.
- Removed the CRs left in the serial debug lines.

##### 'compactflash.automount 2.2'
- Removed the CRs left in the serial debug lines.

#### Tools

##### 'CFInfo 2.0'
- Reports the ATAPI setting and an identified CD/DVD drive.

##### 'pcmciacheck 2.4'
- `-cis` says whether compactflash.device can drive the card as ATAPI.
- `-cis` shows the right speed for extended CIS timings in the 10ms range.

## 20261127

_Components in this release_:

- `compactflash.device 3.0 (27.11.2026)` _(new)_
- `compactflash.automount 2.1 (27.11.2026)` _(new)_
- `ptable.library 3.0 (27.11.2026)` _(new)_
- `CFInfo 1.40 (03.10.2026)`
- `pcmciaspeed 1.37 (03.10.2026)`
- `pcmciacheck 2.3 (27.11.2026)` _(new)_
- `lsptres 1.3 (15.11.2026)`

##### 'compactflash.device 3.0'
- Version 1.34 fixed newer cards that were not identified, but **why the fix worked stayed a mystery for more than a year**. **It turned out to work only by a side effect**, and a correct fix replaces it now.
- The same fix also covers SD-to-CF adapters, so the workaround that 1.33 added for them is gone.
- Improved AROS and ApolloOS support. The device no longer hangs when it is first opened, crashes with the full build or freezes the system when a card is inserted.
- When a card's CIS cannot be read right after a reset, it is read again for up to a second instead of the card being released at once.

##### 'compactflash.automount 2.1'
- Fixed a crash under AROS with the full build, found by the new integration tests.

#### Install
- Install sets the execute bit on the files it copies.

#### Tools

##### 'pcmciacheck 2.3'
- `-identify` judges the card by read mode 0, the only mode compactflash.device reads IDENTIFY in.

#### Build and tests
- Improved build. Every change is built and packaged automatically, the same way on every machine, and the release archive comes from that build.
- Much improved testing with new integration tests in FS-UAE and an emulated PCMCIA card. They insert, swap and pull out cards, even in the middle of a write, and run automatically on AROS and ApolloOS, and locally also on AmigaOS 3.1 and 3.2.3. See [integration tests](https://github.com/pulchart/cfd/tree/master/tests/integration).

## 20261115

_Components in this release_:

- `compactflash.device 2.2 (15.11.2026)` _(new)_
- `compactflash.automount 2.0 (27.08.2026)`
- `ptable.library 2.3 (15.11.2026)` _(new)_
- `CFInfo 1.40 (03.10.2026)`
- `pcmciaspeed 1.37 (03.10.2026)`
- `pcmciacheck 2.2 (03.10.2026)`
- `lsptres 1.3 (15.11.2026)` _(new)_

##### 'compactflash.device'
- `cfd.prefs` can be up to 2047 bytes, was 511.
- `UNMOUNT` reads filesystem names from its own line only.
- New `cfd.prefs` keys `HANDLER_<fs>`, `DOSTYPE_<fs>`, `FORCE_<fs>`, `STACK_<fs>` and `PRI_<fs>` choose the handler per filesystem, RDB partitions included. They need ptable.library 2.3.
- Setup asks for the handler, stack and priority of DOS/FFS, SFS and PFS partitions, and can load fat95 from `L:` over a resident one.

## 20261007

_Components in this release_:

- `compactflash.device 2.1 (30.09.2026)`
- `compactflash.automount 2.0 (27.08.2026)`
- `ptable.library 2.2 (03.10.2026)` _(new)_
- `CFInfo 1.40 (03.10.2026)` _(new)_
- `pcmciaspeed 1.37 (03.10.2026)` _(new)_
- `pcmciacheck 2.2 (03.10.2026)` _(new)_
- `lsptres 1.2 (03.10.2026)` _(new)_

#### Install

- New Installer and Setup scripts (setup writes cfd.prefs).
- Reworked icon positions.

#### ptable.library 2.2, lsptres 1.2

- Synced with amigaos-ptable, ptable.library ships in small and full variants.

#### Tools

##### 'CFInfo 1.40'
- Improved paging.

##### 'pcmciacheck 2.2'
- Improved paging.
- `-cis` lists all I/O ranges of a configuration entry.
- Output lines end in LF alone.

##### 'pcmciaspeed 1.37'
- Output lines end in LF alone.

## 20260930

_Components in this release_:

- `compactflash.device 2.1 (30.09.2026)` _(new)_
- `compactflash.automount 2.0 (27.08.2026)`
- `ptable.library 2.1 (30.09.2026)` _(new)_
- `CFInfo 1.39 (30.09.2026)` _(new)_
- `pcmciaspeed 1.36 (02.01.2026)`
- `pcmciacheck 2.1 (30.09.2026)` _(new)_
- `lsptres 1.1 (30.09.2026)` _(new)_

##### 'compactflash.device 2.1'
- An empty `ENV:cfd.prefs` gives the built-in defaults; before, the saved copy in `ENVARC:` was used instead.
- `cfd.prefs` is read up to the documented 511 bytes; one byte less was read before.

##### 'CFInfo 1.39'
- The `-- more --` prompt is shown in italic, reversed.

##### 'pcmciacheck 2.1'
- `pcmciacheck -cis` also lists the card's configuration entries, reads the CIS at 720ns unless a timing is given, and pages a screenful at a time on a console.

## 20260911

_Components in this release_:

- `compactflash.device 2.0 (11.09.2026)` _(new)_
- `compactflash.automount 2.0 (27.08.2026)` _(new)_
- `ptable.library 2.0 (11.09.2026)` _(new)_
- `CFInfo 1.38 (11.09.2026)` _(new)_
- `pcmciaspeed 1.36 (02.01.2026)`
- `pcmciacheck 2.0 (06.08.2026)` _(new)_
- `lsptres 1.0 (11.09.2026)` _(new)_

#### New major version of compactflash.device 2.0 driver

- **Automount.** Hotplugged cards mount automatically at DOS time, on by default. Can be disabled with `AUTOMOUNT 0` in the new `ENV:cfd.prefs` config file. Removing a card fully unmounts all supported filesystems by default (`UNMOUNT <names>` restricts it, `UNMOUNT NONE` keeps the handlers). Boot and automount bringup is split into a separate `compactflash.automount` module. Cold boot registers the RDB partitions (the autoboot chain); MBR, GPT and flat partitions are mounted by the automount agent once DOS is up, so `cfd.prefs` applies to them on a ROM-resident system too. See [automount.md](automount.md) for the full reference; [automount-review.md](automount-review.md) walks the feature scenario by scenario with the expected result of each.

#### New major version of ptable.library 2.0 (bundled)

- **Unified partition scanning.** A shared partition-table library the driver now uses instead of its own parser. It scans RDB, MBR, GPT and flat (whole-disk) partition tables and publishes every partition into a shared `partition.resource`. The new `lsptres` tool lists the resource. See [ptable.md](https://github.com/pulchart/amigaos-ptable/blob/HEAD/docs/ptable.md) and [lsptres.md](https://github.com/pulchart/amigaos-ptable/blob/HEAD/docs/lsptres.md).

#### Tools

##### 'CFInfo 1.38'

- The report prints one screenful at a time; any key continues, `Q` stops.
- Output lines end in `LF` alone.

##### 'pcmciacheck 2.0'

- **New `-identify` read-stability test.** ([#67](https://github.com/pulchart/cfd/issues/67)) Reads the same sector several times per mode and reports `STABLE`, `UNSTABLE` or `STUCK`. A card that returns different bytes on each read, or the same word over and over, corrupts files, and that is why the driver refuses it with `FAILED (data mismatch)` or `FAILED (repeated pattern)`. Only the mode the driver actually uses decides the verdict. `-r <runs>` sets the number of runs (default 5). Console only, no log file, like `-cis`.

- **A Gayle PCMCIA timing can be given** (`100`, `150`, `250`, `720`): `-s <speed>` for the normal run, `pcmciacheck -identify <speed>` for the stability test. Both accept `all`: `-identify all` prints a verdict matrix so you can see whether a card only misbehaves at the faster timings, and `-s all` repeats the capture at every timing and logs all of them, so the raw data behind such a fault can be attached to a bug report. Restored on exit, and a diagnostic only: the driver programs that register itself.

## 20260614

_Components in this release_:

- `compactflash.device 1.44 (04.06.2026)`
- `ptable.library 1.1 (07.06.2026)`
- `CFInfo 1.37 (11.01.2026)`
- `pcmciaspeed 1.36 (02.01.2026)`
- `pcmciacheck 1.39 (22.05.2026)`

##### Packaging

Documentation-only update (no binaries changed). Release notes and original CFD history are included in [docs/changes.md](changes.md) document.

## 20260609

_Components in this release_:

- `compactflash.device 1.44 (04.06.2026)` _(new)_
- `ptable.library 1.1 (07.06.2026)` _(new)_
- `CFInfo 1.37 (11.01.2026)`
- `pcmciaspeed 1.36 (02.01.2026)`
- `pcmciacheck 1.39 (22.05.2026)` _(new)_

##### CompactFlash Driver

* **Fixed a crash in the ROM-resident driver when running WHDLoad.** (Issue #56) Programs that take over the machine flush idle libraries and devices to free memory before they run. The idle ROM-resident compactflash.device looked unused, got flushed, and that corrupted the program's memory setup, causing a guru (`0x0100000F`, bad `FreeMem`). Mounting a CF card first avoided it (the filesystem then held the device open), and so did WHDLoad's `NoFlushMem` option. The driver now keeps itself in use.

* **Non-IDE PCMCIA cards (e.g. ATAPI CD/DVD adapters) are now released earlier in the identify process.** (Issue #47) Rejecting after IDENTIFY is too late: the IDENTIFY attempt could leave the card in a state where dedicated drivers (such as `telmexatapi.device`) could no longer claim it. The CIS gate reintroduced checks for a well-formed Disk Interface FUNCEXT declaring IDE before IDENTIFY runs, with up to 10 retries to tolerate unstable CIS reads. Please report if you see any CF card detection regression.

* **ATAPI handler compiled out by default.** Build with `ATAPI=1` to keep it. See [ATAPI status](../README.md#atapi-status) for details.

##### Partition Table library

* **Duplicate RDB drive names are made unique at cold boot.** (Issue #57) When two cards carry RDBs that reuse the same partition name (for example both define `DH0`), the duplicates appeared together in the early-startup boot menu. A clashing name now gets a numeric suffix (`DH0.1`, `DH0.2`, ...).

* Loads filesystem handlers stored in a compacted format (`RELOC32SHORT` relocations).

* A partition with a damaged RDB entry is skipped instead of mounted. If a card's RDB describes a partition with incomplete settings (a `DosEnvec` shorter than the `DOSTYPE` field).

* Filesystem handlers loaded from a card's RDB now appear in `FileSystem.resource` under their own name instead of `ptable.library`.

##### Tools

* **`pcmciacheck -cis`**: new option that prints a readable summary of the identification data carried by the inserted PCMCIA card (manufacturer, card type, version, etc.). Handy when you want to understand why an unusual card is or isn't accepted by the driver, or when reporting a problem card.

##### Packaging

* **Archive version is now a date (YYYYMMDD).** The release bundle ships several independently-versioned pieces (`compactflash.device`, `ptable.library`, `CFInfo`, `pcmciaspeed`, `pcmciacheck`), each on its own cadence, so a single `v1.x` number for the whole archive never matched what was actually inside.

## v1.43 (19.05.2026)

#### Driver

* **Fix hot-plug regression introduced in v1.41**: inserting or removing a CF card no longer fails to notify filesystem handlers that live in a Kickstart ROM (e.g. fat95 in a custom ROM). Affected setups saw the card mount correctly but silently skip hot-plug events after that. With `Flags = 8` the bug was visible in the serial log as a spurious `..drop stale client` line on card removal:
  ```
  [CFD] Card removed
  [CFD] ..client IS_Code=0x00E4D3AA
  [CFD] ..drop stale client at 0x403DFC00
  ```

## v1.42 (16.05.2026)

This release introduces **autoboot and automount from RDB-partitioned CF cards**.

#### Driver

* **Autoboot from RDB at cold-boot**: a bootable RDB partition on the inserted card boots straight into Workbench. All RDB partitions appear   at cold start without `DEVS:DOSDrivers/` entries. Filesystem handlers stored on the card are loaded automatically. Requires `ptable.library` to be ROM-resident; disk-only install is mountable-only without it. When a card is present and stable all loops exit on the first iteration. The worst-case extra delay (~1.8 s) is paid once on the first `OpenDevice` with no card inserted.

* **Stricter CIS gate**: as the CIS detection code improved over time, the fallback that accepted cards without a readable `CISTPL_FUNCID` was dropped. Such cards now fail the CIS gate, freeing them for their proper driver.

#### Others

* Release archive version and compactflash.device version are now tracked independently (Makefile change)
* New distribution layout: two build flavors per CPU tier in dedicated folders. `dist/full/<cpu>/` as debug-capable (serial output enabled) and `dist/small/<cpu>/` without any debug output via serial line, The `<cpu>` is `68000` for any 68k or `68020` for 68020+.

## v1.41 (18.04.2026)

This release focuses on stability and CPU compatibility improvements across both shipped CPU tiers (`68000` / `68010` and `68020+`).

#### Driver

* **IO path streamlined**: internal cleanup in the IO path (see [IO path dispatch](../README.md#io-path-dispatch))
* **The driver now ships two CPU tiers**:
  - `68020+` at `devs/68020/compactflash.device` (A1200 stock, and 68020+ accelerators: 030/040/060/080)
  - `68000` at `devs/68000/compactflash.device` (stock A600)
* **68020+ build uses native 32-bit math**: `mulu.l` / `divul.l` / `bfffo` are inlined at the call sites via macros and fully replace the 68000 compatibility routines (which are excluded from the 020+ binary). No functional change.

#### Others

* Experimental `COPYBURST` build option removed (had no effect in practice).

## v1.40 (12.04.2026)

#### Driver

* **CIS gate accepts only known CompactFlash device types** ([#38](https://github.com/pulchart/cfd/issues/38))
  - Accepts cards whose CIS reports device type `0x0D` (FUNCSPEC) or `0x05` (FLASH), the two types CompactFlash cards are known to use.
  - Other memory-card types are rejected early, so the driver no longer tries ATA IDENTIFY on cards that are not expected to behave like ATA devices and will not get stuck on them. (see [CIS gate decision](../README.md#cis-gate-decision))

#### Others

* Rebuild by vasm 2.0e

## v1.39 (10.02.2026)

#### Driver

* **Checking stability of I/O port access** ([#33](https://github.com/pulchart/cfd/issues/33)) -- Cards with unreliable data transfer are now detected and rejected to prevent data corruption. Thanks to [Freddy](https://www.amigaportal.cz/member/2607-freddy) for sending the CF card for analysis.

#### Others

* git repository restructured
* Rebuild by vasm 2.0d

## v1.38 (27.01.2026)

#### Driver

Reworks CIS handling to avoid side effects with non-storage PCMCIA cards (e.g. WiFi) and restores PCMCIA (Gayle) timing setup.

* **CIS gate (PCMCIA card type filter)** ([#25](https://github.com/pulchart/cfd/issues/25))
  - Reads `CISTPL_FUNCID` (when available) and rejects non-disk cards early to avoid interfering with other PCMCIA devices (e.g. WiFi).
  - If `CISTPL_FUNCID` is missing/unreadable, the driver continues for compatibility (some CF cards/adapters do not provide reliable CIS tuples).

* **PCMCIA (Gayle) timing setup**
  - Restores access timing setup from `CISTPL_DEVICE` via `CardAccessSpeed` (v1.37 didn't program timing based on CIS speed).

#### Tools

* **pcmciacheck simplifies test output**

#### Others

* documentation improvements

## v1.37 (17.01.2026)

#### Driver

* **Improved card detection reliability**
  - Fixes unreliable CopyTuple CIS reads by using the card's ATA IDENTIFY data instead. Seen with Transcend CF 133 4GB (Firmware 20110407) and ACA1234.
  - The config address is still read from the card CIS when available, with an automatic fallback to the standard address.
  - `Flags = 2` is deprecated (the fallback is now automatic).

* **Autodetect multi-sector override capability**
  - Driver estimates by simple test during init if multi-sector override works
  - If test passes (DRQ clears properly), 256 sector mode is enabled for best performance
  - If test fails (DRQ stays high), falls back to firmware-reported value for compatibility
  - `Flags = 16` still available as manual override to force 256 sector mode
  - `Flags = 32` skips auto-detection and uses firmware-reported value directly
  - Debug output shows detection result: "DRQ issue not detected" / "DRQ issue detected"

* **CFD_GETCONFIG command (0xED)**
  - New SCSI passthrough command to retrieve driver internal configuration

#### Tools

* **CFInfo shows driver configuration**
  - Displays mount flags, multi-sector settings (firmware vs actual)
  - Requires driver v1.37+ for config display (card info still works with v1.36+)

* **pcmciacheck tests all 5 transfer modes**
  - Added mode 4 (MMAP) memory-mapped transfer testing

#### Others

* Typo fixes throughout documentation

## v1.36 (08.01.2026)

#### Driver

* **MuForce hit fix when using Format** ([#8](https://github.com/pulchart/cfd/issues/8))
  - Fixed memory access issue detected by MuForce during disk formatting operations
* **Clear stale card data on removal**
  - CFU_IDEStatus, CFU_IDEError, CFU_IDEAddr, CFU_ConfigAddr cleared when card is removed
  - CFU_MultiSize, CFU_MultiSizeRW cleared to reset multi-sector settings
  - 512-byte IDENTIFY buffer (CFU_ConfigBlock) fully cleared - prevents stale model/serial/firmware/capacity data
  - Prevents returning stale data when no card is present or after card swap
* **SD-to-CF adapter retry fix**
  - when ATA IDENTIFY retries exhaust (regression in v1.33), now tries ATAPI IDENTIFY PACKET DEVICE before giving up (as v1.32)
  - Fixes potential hang on SD-to-CF adapters
* **Implement ATA_IDENTIFY command**
  - retrieve the cached ATA IDENTIFY data from the driver

#### Tools

* **CFInfo utility**
  - displays card model, serial, firmware, capacity, and capabilities
* **pcmciaspeed utility**
  - Recreated PCMCIA memory access timing benchmark tool
* **pcmciacheck utility**
  - Recreated PCMCIA check tool

#### Others

* **AmigaGuide documentation**
  - Native Amiga .guide files included in release
* **Gayle memory timing**
  - Experimental: disabled by default, compile with `GTIMING=1` to enable
  - Maps card's ATA PIO mode to Gayle PCMCIA memory timing
* **Improved code documentation**
  - Architecture overview with register conventions
  - Documented CFU structure fields
  - Added function headers with input/output/register usage

## v1.35 (31.12.2025)

* **Serial debug output** - set `Flags = 8` to enable debug messages via serial port
  - Shows card insert/remove, identification, size, and MultiSize
  - Replaces cfddebug tool with readable text-based serial output
* **Enforce multi mode** - set `Flags = 16` to force 256 sector reads/writes per IO request, even if card firmware does not support it
  - Can improve performance on capable cards (1MB/s -> 2MB/s)
  - **Warning:** May cause data corruption on unsupported cards - see [Enforce Multi Mode](../README.md#enforce-multi-mode-flag-16)
* **Simplified SD-to-CF adapter support** - cleaner retry mechanism for IDENTIFY command introduced in v1.33

## v1.34 (22.10.2025)

* Improved compatibility with >=2014 Firmware CF cards
  - Workaround for "get IDE ID" on large capacity cards
  - Multi-sector IO uses firmware reported value to improve compatibility

## Original CFD History Through v1.33

| Version | Date | Changes |
|---------|------|---------|
| v1.33 | 1/2017 | Init reliability fix, SD card adapter support (Paul Carter) |
| v1.32 | 11/2009 | Error messages, open source release (Torsten Jager) |
| v1.31 | 11/2009 | Fixed "memory mapped" mode bug |
| v1.30 | 11/2009 | Major API rework for kickstart ROMs |
| v1.29 | 11/2009 | Transfer mode autoconfiguration |
| v1.28 | 04/2009 | First ROMable attempt |
| v1.27 | 02/2009 | Fast interrupt support for Kingston cards |
| v1.25 | 07/2004 | Interrupt watchdog |
| v1.24 | 10/2003 | CARDBUS investigation |
| v1.23 | 06/2003 | IDE interrupt enabling |
| v1.22 | 05/2003 | Alternative card socket reset |
| v1.21 | 04/2003 | Write multiple, PCMCIA soft reset, CFA_ERASE |
| v1.20 | 10/2002 | ATAPI fix, spinup from standby |
| v1.19 | 10/2002 | Accept cards without valid signature |
| v1.18 | 09/2002 | Forced card socket activation |
| v1.17 | 08/2002 | Transfer mode autosense |
| v1.16 | 08/2002 | Transfer mode testing, word access default |
| v1.15 | 08/2002 | ATAPI support |
| v1.14 | 07/2002 | Ready check before commands |
| v1.13 | 06/2002 | Double read workaround |
| v1.12 | 06/2002 | Slowed transfer mode, PCMCIA speed tool |
| v1.11 | 06/2002 | SCSI Inquiry fix, 5VDC programming voltage |
| v1.10 | 05/2002 | PCMCIA status change handling |
| v1.09 | 05/2002 | "cfd first" hack, SCSI 6-byte commands |
| v1.08 | 04/2002 | Interrupt handling, faster reads |
| v1.07 | 04/2002 | Debug tool and disk icon |
| v1.06 | 03/2002 | PCMCIA I/O address space |
| v1.05 | 03/2002 | TD64 and SCSI emulation |
| v1.04 | 03/2002 | Bug fixes, quiet shutdown |
| v1.03 | 03/2002 | Auto-repeat for faulty cards |
| v1.02 | 03/2002 | Minimal exec command set |
| v1.01 | 02/2002 | First experiments |
