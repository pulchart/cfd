# CompactFlash device in PCMCIA driver for AmigaOS.

`compactflash.device` is an AmigaOS driver for CompactFlash cards in PCMCIA slots. Fork of the original driver by Torsten Jager (Aminet: [disk/misc/cfd.lha](https://aminet.net/package/driver/media/cfd), [disk/misc/CFD133.lha](https://aminet.net/package/driver/media/CFD133)).

## compactflash.device driver

**Download**: at GitHub [Releases](https://github.com/pulchart/cfd/releases)

**Purpose**

Access digital photos, MP3 files, and other media directly from CompactFlash cards. The AmigaOS-supplied `carddisk.device` cannot properly handle CF cards, this driver provides a reliable alternative.

**Personal Note**

This driver is maintained and improved in my free time. If you'd like to support ongoing maintenance and experimentation, you can do so on [Ko-fi](https://ko-fi.com/jaroslavpulchart). You can also follow project planning and updates here: [Planning for 2026](https://ko-fi.com/post/Planning-for-2026-S6S81S7IZH).

**Community Links**

- **English Amiga Forum Thread:** [Discussion Thread](https://eab.abime.net/showthread.php?t=121575) for user questions and troubleshooting.
- **Aminet CFD Advanced Search:** [CFD releases (m68k, AmigaOS)](https://aminet.net/search?type=advanced&name=cfd&q_path=AND&path%5B%5D=driver&q_date=AND&o_date=equal&date=&q_desc=OR&desc=&q_readme=AND&readme=&q_content=AND&content=&q_arch=AND&arch%5B%5D=m68k-amigaos&search=search) shows all CFD packages, including v1.34+.

## Release Notes

See [docs/changes.md](docs/changes.md) for release news and history.

## Documentation Included

- [docs/automount.md](docs/automount.md) - autoboot, automount, and ENV:cfd.prefs configuration.
- [docs/changes.md](docs/changes.md) - release notes and original CFD history.
- [docs/CFInfo.md](docs/CFInfo.md) - CFInfo card information utility documentation.
- [docs/pcmciaspeed.md](docs/pcmciaspeed.md) - PCMCIA timing benchmark documentation.
- [docs/pcmciacheck.md](docs/pcmciacheck.md) - PCMCIA compatibility checker documentation.

## System Requirements

* Amiga 1200 or 600 (A1200 tested)
* AmigaOS 2.0+
* CF-to-PCMCIA adapter or SD-to-CF adapter (see [Hardware Notes](#hardware-notes))
* `ptable.library` (bundled) in `LIBS:` or in ROM: does all partition scanning and mounting
* Installer 43.3 or newer for `Install` (without it, install by hand)
* Works with fat95 filesystem for FAT32 support (disk/misc/fat95.lha) or native (FFS, SFS, PFS) filesystems if RDB partition table is used

## Installation

- Double-click `Install`. It detects the CPU, copies `compactflash.device` to `DEVS:` and `ptable.library` and `compactflash.automount` to `LIBS:` (small variant, full in Expert mode), and offers the tools, the CF0 mountlist, the CF0 disk icon and the example `cfd.prefs`. fat95 is installed separately.

  In Expert mode it also adds a `LoadModule` line at the top of `S:User-Startup`. cfd and fat95 share one `LoadModule` line. Adapt that line to your system as needed.

  I recommend putting `compactflash.device`, `compactflash.automount` and `ptable.library` in ROM as resident modules instead of `LoadModule`.

- Double-click `Setup` to configure the automount feature. It writes `ENVARC:cfd.prefs` and, if wanted, `ENV:cfd.prefs`, and sets the handler for DOS/FFS, SFS, PFS and FAT partitions.

  In Expert mode it also asks for the handler stack and priority, sets the driver flags (`FLAGS`) and can allow mounting a partition that is already mounted.

By hand:

| Flavour | CPU Tier | File | Size |
|---------|------|------|------|
| full | 68020+ | full/68020/devs/compactflash.device | ~19 KB |
| small | 68020+ | small/68020/devs/compactflash.device | ~15 KB |
| full | 68000+ | full/68000/devs/compactflash.device | ~20 KB |
| small | 68000+ | small/68000/devs/compactflash.device | ~15 KB |

full: serial debug output (`Flags = 8`). small: no debug code.

```
Copy cfd/small/68020/ to SYS: ALL
Copy cfd/c/CFInfo to C:
Copy cfd/ENVARC/cfd.prefs to ENVARC:cfd.prefs
Copy cfd/ENVARC/cfd.prefs to ENV:cfd.prefs
```

`devs/` and `libs/` map onto `SYS:Devs/` and `SYS:Libs/`. `cfd.prefs` is optional, automount is on by default (see [docs/automount.md](docs/automount.md)). Without automount, mount with `Storage/DOSDrivers/CF0`. On OS 3.5+ copy `def_CF0.info` to `ENVARC:Sys` and `ENV:Sys`.

## Autoboot / Automount

`compactflash.device` can boot straight from an RDB-partitioned CF card (ROM-resident only) and automount inserted cards at DOS time (RDB, MBR, GPT, and a whole card without a partition table). Both are driven by `ptable.library` plus the optional `compactflash.automount` module; without them the device still works as a plain mount-only device.

Automount is **on by default everywhere** (ROM-resident and file-based alike); disable it with `AUTOMOUNT 0` in `ENV:cfd.prefs` (see the example config above). Removing a card fully unmounts all supported filesystems by default; `UNMOUNT <names>` restricts it and `UNMOUNT NONE` keeps the handlers. The resident driver re-reads that file on every card insert and removal.

The per-filesystem config keys (`UNMOUNT` and the `<fs>` keys `FLAGS_`, `CONTROL_`, `HANDLER_`, `DOSTYPE_`, `FORCE_`, `STACK_`, `PRI_`) accept only `DOS`, `FFS`, `SFS`, `PFS`, `FAT` and `ATAPI`. Any other name is silently ignored. See [docs/automount.md](docs/automount.md) for the full config reference.

`compactflash.automount` provides the boot/automount bringup: in a ROM it gives cold-boot autoboot and opens the device after DOS so the automount agent runs; on disk you get the same run-time automount (hot-swap) by adding it to your startup-sequence with:
```
LoadModule LIBS:compactflash.automount LIBS:ptable.library DEVS:compactflash.device
```

The full reference (the `ENV:cfd.prefs` keys, deployment matrix, removable-media model, cold-boot details and serial-debug output) lives in [docs/automount.md](docs/automount.md) (`automount.guide`).

To build a Kickstart ROM with `compactflash.device` + `ptable.library` embedded, see the companion [amigaos-kickstart-builder](https://github.com/pulchart/amigaos-kickstart-builder) repo.

## Hardware Notes

You will need a special adapter card labelled "CompactFlash to PCMCIA", "PC Card" or "ATA". It looks like a normal 5mm PCMCIA card with a smaller slot for CF cards at the front side. There are two types of such adapters:
* **CF Type 1** - for standard thickness CF cards (see [images/cf-type-1.jpg](dist/images/cf-type-1.jpg))
* **CF Type 2** - also supports thicker cards like MicroDrive (see [images/cf-type-2.jpg](dist/images/cf-type-2.jpg))

Alternatively, you can use an SD-to-CF adapter with SD cards (see [images/sd-cf-adapter.jpg](dist/images/sd-cf-adapter.jpg)).

Tested with CompactFlash cards (16MB, 4GB, 8GB, 16GB, 32GB, 64GB) and SD cards via SD-to-CF adapter (SanDisk, Samsung MicroSD).

**Note:** Commodore introduced the Amiga PCMCIA port before the official PCMCIA standard was released. Your results may vary depending on your hardware combination. Your adapter **MUST** support old 16bit PC-CARD mode. 32bit CARDBUS-only adapters won't work (with gold strip with small bumps next to the connector).

In conjunction with fat95 v3.09+, cfd can use CF card's built-in erase function if available.

## Mount Flags

Set in CF0 mountlist. Flags can be combined (e.g., `Flags = 9` for cfd first + serial debug).

| Flag | Value | Description |
|------|-------|-------------|
| `cfd first` | 1 | Enable "cfd first" hack for PCMCIA conflicts with other drivers |
| `skip signature` | 2 | **unused** (v1.37+) - was "skip invalid PCMCIA signature" - as fallback happens automatically |
| `compatibility` | 4 | Use CardResource OS API instead of direct chipset access |
| `serial debug` | 8 | Output initialization messages to serial port at 9600 baud (v1.35+ full build) |
| `enforce multi mode` | 16 | Force 256 sector transfers regardless of card's reported capability (v1.35+) |
| `skip override auto-detect` | 32 | Skip multi-sector override auto-detection, use firmware value (v1.37+) |

### Debug via serial line (Flag 8)

#### Requirements

The driver can use your Amiga's serial port to report debug messages to a remote computer when serial debug output is enabled with `Flags = 8`.
You can monitor these messages on your laptop/PC via an RS232-to-USB converter. These converters typically use either a DB-9 Male or DB-9 Female connector. Since the Amiga uses a DB-25 Male connector for RS232 serial communication, you'll need an adapter to convert from DB-25 Female to DB-9 (either Male or Female, depending on your USB-to-RS232 converter type), as follows:

**Option 1: DB-9 M(ale) RS232 to USB Converter**

Use a adapter `DB-25 Female to DB-9 Female`, the adapter uses NULL MODEM connections between pins (7 wires):

| DB-25 Female (to Amiga side) | DB-9 Female (to USB Converter side) |
|------------------------------|-------------------------------------|
| n/a                          | Pin 1 (DCD) + Pin 6 (DSR)           |
| Pin 2 (TXD)                  | Pin 2 (RXD)                         |
| Pin 3 (RXD)                  | Pin 3 (TXD)                         |
| Pin 4 (RTS)                  | Pin 8 (CTS)                         |
| Pin 5 (CTS)                  | Pin 7 (RTS)                         |
| Pin 6 (DSR)                  | Pin 4 (DTR)                         |
| Pin 7 (GND)                  | Pin 5 (GND)                         |
| Pin 8 (DCD) + Pin 6 (DSR)    | n/a                                 |
| Pin 20 (DTR)                 | Pin 6 (DSR)                         |

**Option 2: DB-9 F(emale) RS232 to USB Converter**

Use a adapter `DB-25 Female to DB-9 Male`, the adapter uses Straight-Through connections between pins (9 wires):

| DB-25 Female (to Amiga side) | DB-9 Male (to USB Converter side) |
|------------------------------|-----------------------------------|
| Pin 2 (TXD)                  | Pin 3 (TXD)                       |
| Pin 3 (RXD)                  | Pin 2 (RXD)                       |
| Pin 4 (RTS)                  | Pin 7 (RTS)                       |
| Pin 5 (CTS)                  | Pin 8 (CTS)                       |
| Pin 6 (DSR)                  | Pin 6 (DSR)                       |
| Pin 7 (GND)                  | Pin 5 (GND)                       |
| Pin 8 (DCD)                  | Pin 1 (DCD)                       |
| Pin 20 (DTR)                 | Pin 4 (DTR)                       |
| Pin 22 (RI)                  | Pin 9 (RI)                        |

#### Monitoring Serial Output

Once the hardware is connected, monitor the serial port (e.g., `screen /dev/ttyUSB0 9600`, `minicom -b 9600 -o -D /dev/ttyUSB0`, `putty`) on remote computer to see online initialization process.

Lines end with a line feed only, so turn on the terminal's own carriage return: `Implicit CR in every LF` in PuTTY, `Add carriage return` in minicom, `add-cr` in most others.

Cold boot (ROM-resident `compactflash.automount` + `ptable.library`, RDB-partitioned card). The `[CFD] boot:` lines come from `compactflash.automount`, the `[PT]` lines from `ptable.library`:
```
[CFD] boot: open ptable.library ...
[CFD] boot: ptable.library not preloaded, InitResident()...
[CFD] boot: BootScanPartitions(compactflash.device,0)
[PT] cold boot: scanning for partitions
[PT] RDB partition table
[PT] + filesystem handler PFS v20.0
[PT] + boot  SDH0
[PT] + mount SDH1
[PT] cold boot done, partitions registered: 2
```

Card identification (hot-plug):
```
[CFD] compactflash.device 2.2 (15.11.2026) [68020]
[CFD] Card inserted
[CFD] Identifying card...
[CFD] Reset
[CFD] Configuring HBA
[CFD] ..done
[CFD] Setting voltage
[CFD] Voltage: 5V
[CFD] CIS gate
[CFD] ..DEVICE: type=0x0D speed=400ns size=0x00000800
[CFD] ..FUNCEXT: link=0x02, type=0x01, ifc=0x01
[CFD] ..RESULT: accept
[CFD] ..CONFIG: addr=0x00000200
(or: [CFD] ..CONFIG: default (0x200))
[CFD] RW test
[CFD] ..done, transfer mode: WORD
[CFD] Getting IDE ID ... done (ATA)
  Model: TS4GCF133...............................
  Serial: G68120052383AC0700C7
  FW: 20110407
  Max Multi (W47): 8001
  Capabilities (W49): 0200
  Multi Setting (W59): 0100
  LBA Sectors (W60-61): 00777E70
  DMA Modes (W63): 0000
  PIO Modes (W64): 0003
  UDMA Modes (W88): 0000
[CFD] IDENTIFY (raw):
W0: 848A 1E59 0000 0010 0000 0240 003F 0077 
W8: 7E70 0000 4736 3831 3230 3035 3233 3833 
W16: 4143 3037 3030 4337 0002 0002 0004 3230 
W24: 3131 3034 3037 5453 3447 4346 3133 3320 
W32: 2020 2020 2020 2020 2020 2020 2020 2020 
W40: 2020 2020 2020 2020 2020 2020 2020 8001 
...
W248: 0000 0000 0000 0000 0000 0000 0000 0000 
[CFD] Init multi mode
[CFD] ..max multi: 1
[CFD] ..set multi: 1, OK
[CFD] ..override test: OK
[CFD] ..done, multi RW: 256
[CFD] Card identified OK
[CFD] Notify clients
[MW] config: src=0 read=-1 auto=1 flags=0
[MW] scanning compactflash.device:0 for partitions
[PT] scanning for partitions
[PT] MBR partition table
[PT] new partitions: 1
[MW] scan done, partitions known: 1
[MW] mounting new partitions
[PT] mounting partitions
[PT] mounted CF0
[MW] mounted volumes: 1
[CFD] Card removed
[MW] config: src=0 read=-1 auto=1 flags=0
[MW] card removed
[PT] card removed, media absent
[PT] unmounting partitions
[PT] unmounted CF0
[MW] entries detached: 1
```
The `[MW]` lines come from the automount mount worker (they appear when `compactflash.automount` is active), the `[PT]` lines from `ptable.library`. `src=0 read=-1`: no `cfd.prefs` found, the defaults apply (`auto=1`).

#### Capturing serial output without a null-modem cable

If you don't have a null-modem cable, you can capture serial debug output on the Amiga itself using [Sashimi](https://aminet.net/package/dev/debug/Sashimi). This works at DOS time, not during cold boot.

1. Download Sashimi from Aminet, extract it, and copy the binary to `C:Sashimi`.
2. Make sure your CF0 mountlist contains `Flags = 8` (enables serial debug output).
3. From CLI, start Sashim, optionally redirecting its output to a log file:
   ```
   run sashimi >SYS:cf.log
   ```
   Or just run it interactively (output goes to the current CLI window):
   ```
   sashimi
   ```
4. Mount the CF card: `mount cf0:`. You can also attach/detach the PCMCIA card and observe the output.
5. Stop Sashimi with `CTRL+C` when done.

### Enforce Multi Mode (Flag 16)

Read and Write IO path will use 256 sectors for single IO regardless of what the card supports in Multiple Sector Mode if this flag is set (same behaviour as v1.33). The IO sector count can be limited by `MaxTransfer` (0x200 = 1 sector per IO) value in CF0 file.

**Warning:** Verify your card is capable before using for real data. Set the flag and read any text file from CF card (e.g., `type CF0:cfd.s`). The content should not contain repeating 32-byte pattern after first 512 bytes. See [images/multimode-issue.jpg](dist/images/multimode-issue.jpg) for an example of what broken output looks like on unsupported cards.

**Note:** As of v1.37, the driver uses a simple initialization test to automatically detect multi-sector operation and enables it when test pass. This flag is now only needed as a manual override if auto-detection fails for your specific card. Set Flags = 32 if detection does not work correctly with your card to disable auto-detection entirely.

```
Flags = 16
```

Combine with serial debug for testing:
```
Flags = 24
```

```
Flags = 16
MaxTransfer = 0x10000   /* 128 sectors per IO (64 KB) */
```

```
Flags = 24
MaxTransfer = 0x10000   /* debug + enforce mode, 128 sectors per IO */
```

**Tested configurations (author's experience - your results may vary):**
| Card Type | Capacity | Enforce Multi Mode |
|-----------|----------|-------------------|
| SD-to-CF adapter | SD card independent | ✓ Works with tested adapters |
| CF cards | Firmware before ~2014 | ✓ More likely to work |
| CF cards | Firmware from ~2014 onward | ✗ More likely not to work |

**Specific card examples:**
| Card Model | Firmware | Multisector Override |
|------------|----------|---------------------|
| Transcend 4GB CF 133x (TS4GCF133) | 20110407 | ✓ Works |
| Transcend 4GB CF 133x (TS4GCF133) | 20140121 | ✗ Does not work |


## CIS gate decision

When a card is inserted, the driver inspects the card's CIS (Card Information Structure) and decides whether to handle the card itself or release it back to the system so another PCMCIA driver can claim it. The decision is reported in serial debug right after the `[CFD] CIS gate` line as `[CFD] ..RESULT: accept` or `[CFD] ..RESULT: reject`.

Decision flow:

**Stage 1 - CIS gate, using CIS attribute-memory only (no IDE/CCR access yet):**

```mermaid
flowchart TD
    Own["Socket ours?<br/>BeginCardAccess"] --> Start["Card reset<br/>voltage"]
    Own -->|no| Reject["REJECT<br/>ReleaseCard"]
    Start --> Ident["CISTPL_DEVICE type 0x0D/0x05?<br/>(else CISTPL_FUNCID 0x04)"]
    Ident -->|no| Again["1 s passed?"]
    Ident --> FuncExt["CISTPL_FUNCEXT<br/>Disk Interface = IDE?<br/>10x retry"]
    FuncExt -->|no| Again
    Again -->|"no: wait 40 ms"| Ident
    FuncExt --> CfgAddr["CISTPL_CONFIG addr<br/>10x retry<br/>fallback 0x200"]
    CfgAddr --> Identify["IDENTIFY DEVICE"]
    CfgAddr -->|out of range| Reject2["REJECT<br/>ReleaseCard"]
    Again -->|yes| Atapi["ATAPI decision, see below<br/>(REJECT without ATAPI)"]
```

A card can report READY after the reset before its CIS is valid, so no tuple is found or tuples read only partly. A rejected gate is therefore read again every 40 ms, and only a card still rejected 1 s after the gate started goes on to the ATAPI decision below, or is released when the driver is built without ATAPI.

**Stage 2 - ATA classification, after the CCR and IDE registers are set up:**

```mermaid
flowchart TD
    Identify["IDENTIFY DEVICE"] --> Answer["status: DRQ or ERR<br/>within 2 s?"]
    Answer -->|"ready, no DRQ or ERR"| Identify
    Answer -->|no| Release["REJECT<br/>ReleaseCard"]
    Answer -->|ERR or DF| Packet["IDENTIFY PACKET DEVICE"]
    Packet -->|"ERR or no answer"| Release
    Packet -->|DRQ| Data
    Answer -->|DRQ| Data["512 bytes read twice<br/>equal, no repeated pattern?"]
    Data -->|no| Release
    Data -->|yes| AtaResult["ATA result?"]
    AtaResult -->|yes| Accept["ACCEPT<br/>card is a disk"]
    AtaResult -->|no| Release
```

IDENTIFY ends on DRQ, ERR or DF in the status register, which the driver reads itself after every wake-up. The whole identification has 2 s. A card that turns ready without any of them has dropped the command, as an SD-to-CF adapter does until it is ready itself, and gets it again. Whether the read worked is decided by the data, not by the status. Some cards leave DRQ set after the 512-byte block, and that alone does not reject them.

Only a card the ATA gate still refuses after that second is weighed as an ATAPI drive. That decision reads attribute memory alone and has three outcomes, not two:

```mermaid
flowchart TD
    Refused["ATA gate: REJECT"] --> Walk["Walk CIS to END<br/>CONFIG, CFTABLE_ENTRY"]
    Walk --> Wiring["An entry we can drive?<br/>option register<br/>8 taskfile registers<br/>2 control<br/>16-bit I/O"]
    Wiring -->|yes| Setting["ATAPI switched on?"]
    Setting -->|yes| Packet["IDENTIFY PACKET<br/>CD/DVD INQUIRY"]
    Packet -->|passes| Optical["ATAPI drive"]
    Packet -->|fails| Release2["ReleaseCard"]
    Setting -->|no| Release["ReleaseCard<br/>no ATAPI setup"]
    Wiring -->|no| Reject["REJECT<br/>ReleaseCard"]
```

The addresses come from the card: the driver configures what the entry declares. What it insists on is the shape, an option register and ranges of eight and two registers over 16-bit I/O, and a card without one is released. The ATA gate has priority: a card whose CIS claims an IDE disk goes to `IDENTIFY DEVICE`, even an ATAPI adapter that says so, and is then released on the ATAPI signature. Common reset, HBA setup and 5V precede CIS reads. With ATAPI off, a drivable card is released before any ATAPI register write or PACKET command.

The walk trusts only the length bytes, so tuples may appear in any order, with one restriction: a `CISTPL_CFTABLE_ENTRY` that appears before the `CISTPL_CONFIG` it belongs to is skipped, because nothing bounds its configuration index until that `CONFIG` has been read. No card is known to order them that way, and a card that did would be refused rather than misread.

Serial debug builds report an ATA accept as:

```text
[CFD] CIS gate
[CFD] ..DEVICE: type=0x0D speed=80ns size=0x00000800
[CFD] ..FUNCEXT: link=0x03, type=0x02, ifc=0x0C
[CFD] ..FUNCEXT: link=0x02, type=0x01, ifc=0x01
[CFD] ..RESULT: accept
[CFD] ..CONFIG: addr=0x00000200
[CFD] RW test
[CFD] ..done, transfer mode: WORD
[CFD] Getting IDE ID ... done (ATA)
```

A drive the setting allows logs the identity the card reports, which the driver only shows, after the ATA gate refused it:

```text
[CFD] CIS gate
[CFD] ..DEVICE: type=0x00 ...
[CFD] ATAPI allowed: "PCMCIA" "CD-ROM" "I2"
[CFD] CD/DVD blocks (2048): 0
[CFD] Card identified OK
```

A drive the driver could drive, with the setting off, is released and says so:

```text
[CFD] CIS gate
[CFD] ..DEVICE: type=0x00 ...
[CFD] ATAPI drive in the slot, the setting is off: card released
```

A card with no IDE FUNCEXT and no wiring the driver drives rejects after 1 s of gate reads. `..CONFIG:` does not appear, because the address parser only runs for accepted cards:

```text
[CFD] CIS gate
[CFD] ..DEVICE: type=0x0D ...
[CFD] ..FUNCEXT: absent
[CFD] ..not valid yet, reading the CIS again
[CFD] ..DEVICE: type=0x0D ...
[CFD] ..FUNCEXT: absent
...
[CFD] ..RESULT: reject -> ReleaseCard
```

The ATAPI check runs on a card the ATA gate refused. An entry the driver can drive must also be permitted by the `ATAPI` setting, then pass `IDENTIFY PACKET` and CD/DVD `INQUIRY`. Cards declaring no such entry are released. See [ATAPI status](#atapi-status).

`CISTPL_DEVICE` type values shown in `[CFD] ..DEVICE: type=0x..`:

| Value | Meaning | CIS gate |
|-------|---------|----------|
| 0x0 | NULL (no device) | reject |
| 0x1 | ROM | reject |
| 0x2 | OTPROM | reject |
| 0x3 | EPROM | reject |
| 0x4 | EEPROM | reject |
| 0x5 | FLASH | **accept** |
| 0x6 | SRAM | reject |
| 0x7 | DRAM | reject |
| 0xD | FUNCSPEC (function-specific memory) | **accept** |
| 0xE | EXTEND (extended type follows) | reject |

CompactFlash cards normally report `0x0D` or `0x05`.

`CISTPL_FUNCID` is only consulted when `CISTPL_DEVICE` is unavailable (some adapters/cards do not provide it). Shown in `[CFD] ..FUNCID: 0x..`:

| FUNCID | Meaning | CIS gate |
|--------|---------|----------|
| missing/unreadable | (no positive ATA evidence) | reject |
| 0x04 | Fixed Disk | accept (subject to FUNCEXT confirmation below) |
| anything else | (e.g. WiFi/LAN, serial, ...) | reject |

`CISTPL_FUNCEXT` (function extension, code `0x22`) is consulted after `CISTPL_DEVICE` / `CISTPL_FUNCID` have tentatively accepted the card. Only a well-formed Disk Interface extension declaring IDE keeps the accept; everything else - including missing or malformed FUNCEXT - rejects the card:

| FUNCEXT | Meaning | CIS gate |
|---------|---------|----------|
| absent | tuple not in CIS | **reject** |
| short tuple (link < 2) | malformed | **reject** |
| TPLFE_TYPE != 1 | not a Disk Interface extension | **reject** |
| TPLFE_TYPE = 1, Interface != 1 | Disk Interface, non-IDE (e.g. ATAPI) | **reject** |
| TPLFE_TYPE = 1, Interface = 1 (IDE) | ATA disk confirmed | **accept** |

Rejected cards are released back to the system (`ReleaseCard`) so another PCMCIA driver can claim them. The driver touches no IDE or CCR registers before the gate accepts.

### CIS gate serial debug

Debug builds (`Flags = 8`) log every gate decision so it is clear which branch fired and on what values. Each read of the gate prints its lines again; `[CFD] ..not valid yet, reading the CIS again` separates the reads. Sample lines per probe:

```
[CFD] CIS gate
[CFD] ..DEVICE: type=0x0D speed=250ns size=0x00004000
[CFD] ..FUNCEXT: link=0x02, type=0x01, ifc=0x01
[CFD] ..RESULT: accept
```

The `[CFD] ..FUNCEXT:` line appears once per probe and dumps the actual values read from the tuple. The five possible shapes - one accept and four reject reasons - are:

| FUNCEXT line | Meaning | RESULT |
|--------------|---------|--------|
| `..FUNCEXT: absent` | no tuple in CIS | reject |
| `..FUNCEXT: link=0x00, type=0x00, ifc=0x00` | tuple present but empty (link=0) | reject |
| `..FUNCEXT: link=0x01, type=0xNN, ifc=0x00` | short tuple, only sub-type byte | reject |
| `..FUNCEXT: link=0xNN, type=0xNN, ifc=0xNN` (type != 0x01) | wrong sub-type (not Disk Interface) | reject |
| `..FUNCEXT: link=0xNN, type=0x01, ifc=0xNN` (ifc != 0x01) | Disk Interface, non-IDE | reject |
| `..FUNCEXT: link=0xNN, type=0x01, ifc=0x01` | Disk Interface, IDE | **accept** |

For cards rejected earlier in the gate (bad CISTPL_DEVICE type, non-disk FUNCID) the FUNCEXT line is not printed - the reject reason is the `..DEVICE:` or `..FUNCID:` line above.

## ATAPI status

ATAPI support is compiled by default and off at runtime. Switch it on in `ENV:cfd.prefs` and `ENVARC:cfd.prefs`:

```text
ATAPI 1
```

`ATAPI 0`, no line, a malformed value, a repeated `ATAPI` line even when it repeats the same value, or a prefs file that filled its buffer all leave it off, as do the retired `ATAPI_PROFILE` and `ATAPI_ALLOW` keys, which now only report that they were seen.

The setting is permission, not recognition: this is not a general ATAPI driver, and the [CIS gate decision](#cis-gate-decision) shows what decides. `pcmciacheck -cis` says which case a card is, and CFInfo reports the setting and the wiring for the running driver.

A filesystem registered for DosType `CD01`, as a ROM-resident one is, mounts the medium; otherwise the file `HANDLER_ATAPI` names, and `FORCE_ATAPI 1` prefers that file. With neither, the medium is published but not mounted. `ATAPI_SPEED` overrides the Gayle timing, `100`, `150`, `250` or `720` ns, default 720. `L:ODFileSystem` is recommended because it accepts `ACTION_DIE`, so removing the drive retires its node. `L:CDFileSystem` also reads the medium but refuses `ACTION_DIE`, and its node is then kept and marked absent rather than forced out.

Support covers read-only data CD/DVD with 2048-byte sectors after DOS starts. Empty drives remain attached; polling detects medium changes. Raw SCSI commands pass through. Booting from the drive, audio playback and recording are outside this release.

With ptable.library 3.1, automount publishes one whole-medium `CD0` entry with DosType `CD01`, read by whichever handler binds to it. Recognising the filesystem on the medium is that handler's job, not the publisher's. See [ATAPI configuration](docs/automount.md#cd-and-dvd).

`make ATAPI=0` omits ATAPI support. Full builds with mount `FLAGS 8` report the identity, capacity or failed identify stage: 1 configuration/access, 2 drive selection, 3 IDENTIFY DRQ, 4 IDENTIFY validation, 5 INQUIRY. `ATAPI_TRACE=1` adds the first 16 CIS bytes and taskfile byte/lane/word reads. Trace never probes other configurations.

## IO path dispatch

Before v1.41 every block transfer paid a mode check and a small dispatch-table lookup. In v1.41 the dispatch is resolved once at probe time; the per-block path just jumps to the selected worker.

### Before (through v1.40)

```mermaid
flowchart TD
    Req["IO request"] --> WB["_WriteBlocks / _ReadBlocks"]
    WB --> Chunk["per-chunk loop"]
    Chunk --> Block["_rb_block / _wb_block"]
    Block --> Mode["read CFU_ReceiveMode<br/>or CFU_SendMode<br/>every block"]
    Mode -->|mode 0| Inline["inlined word-only loop<br/>(duplicated by ifnd COPYBURST)"]
    Mode -->|mode 1-4| Tbl["pi_tab / po_tab lookup<br/>jmp every block"]
    Tbl --> Workers["pi_mode1 / pi_mode2 / pi_mode3 / pi_mode4"]
```

### After (v1.41)

**Once at mode change:**

```mermaid
flowchart TD
    Evt["RWTest / _gid_end<br/>_wb_switch / _wb_bump"] --> Bind["_BindIOHandlers"]
    Bind --> Slot1["CFU_ReadBlockFn = pi_modeN"]
    Bind --> Slot2["CFU_WriteBlockFn = po_modeN"]
```

**Per IO request:**

```mermaid
flowchart TD
    Req["IO request"] --> WB["_WriteBlocks / _ReadBlocks"]
    WB --> Cache["load CFU_*BlockFn into a5<br/>once outside chunk loop"]
    Cache --> Chunk["per-chunk loop"]
    Chunk --> Block["_rb_block / _wb_block"]
    Block --> Direct["jsr (a5)"]
    Direct --> Worker["selected worker<br/>pi_modeN / po_modeN"]
```

### What that removes from the hot path

- Per-block `move.b CFU_ReceiveMode(a3)` + branch.
- Per-block `pi_tab` / `po_tab` offset load + `jmp` (the tables are now used only by the cold `_pio_in` / `_pio_out` helpers for IDENTIFY / config reads).
- The four source copies of the word-only loop that the old `ifnd COPYBURST / else` wrapping produced.

### What triggers a rebind

`_BindIOHandlers` is called from:

- end of `RWTest` (initial mode selection settles)
- `_gid_end`
- `_wb_switch` (mid-write fallback to memory-mapped mode)
- `_wb_bump` (try next send mode on error)

Outside these four sites the hot path does not consult the mode at all.

## Speed Test Results

Retaken from readme of version 1.32/1.33. Those versions behave as if **Enforce Multi Mode** is enabled.

| Card | Read | Write |
|------|------|-------|
| 16MB Hitachi | 1.0 MB/s | 600 KB/s |
| 64MB PQI | 1.4 MB/s | 1.0 MB/s |
| 128MB Samsung | 2.1 MB/s | 1.4 MB/s |
| 2GB Sandisk | 2.1 MB/s | 1.7 MB/s |
| 4GB Kingston | 2.2 MB/s | 1.9 MB/s |

## Transfer Modes

The driver auto-detects the transfer mode during card initialization by testing which PCMCIA access methods work reliably:

| Mode | Description |
|------|-------------|
| WORD | 16-bit word access to PCMCIA I/O register. Standard mode for most CF cards. |
| BYTE (data) | 8-bit byte access with high/low bytes at adjacent addresses. For cards that don't support 16-bit transfers. |
| BYTE (alt) | 8-bit byte access with high/low bytes at separate I/O addresses. For specific adapter configurations. |
| BYTE (alt2) | 8-bit byte access via alternate register. Rarely used fallback mode. |
| MMAP | Memory mapped word access. Direct memory transfer (requires PCMCIA memory mapping). |

Most CF cards work with WORD mode. The driver tests write/read patterns during initialization and falls back to BYTE modes if 16-bit access fails. The selected mode is shown in serial debug output as `[CFD] ..done, transfer mode: WORD`.

## Tools

### CFInfo

Displays card information (requires driver v1.36+). With driver v1.37+, it also shows the driver configuration. See [CFInfo.md](docs/CFInfo.md) for a detailed field reference.

### pcmciaspeed

PCMCIA memory access timing benchmark. See [pcmciaspeed.md](docs/pcmciaspeed.md) for detailed documentation.

### pcmciacheck

PCMCIA CompactFlash card compatibility testing tool. Tests the same read/write modes used by the driver to validate card compatibility. See [pcmciacheck.md](docs/pcmciacheck.md) for detailed documentation.

## Error Codes

Besides the usual AmigaOS error codes, there are some additional ones:

| Code | Description |
|------|-------------|
| 67 | Write or erase failed |
| 73 | Miscellaneous Error |
| 76, 120, 123, 124, 127 | Media format corrupt |
| 80, 84 | Sector ID not found |
| 81 | Uncorrectable checksum |
| 88 | Corrected read error |
| 95 | Data transfer error, command aborted |
| 96 | Invalid Command |
| 97 | Invalid CHS Address |
| 98 | Command needs more power than allowed |
| 103 | Media is write protected |
| 111 | Invalid LBA Address (too large) |
| 69, 112-116, 119, 126 | Self test or diagnosis failed |
| 117, 118 | Voltage out of tolerance |
| 122 | Spare sectors exhausted |

## Troubleshooting

Report issues at: https://github.com/pulchart/cfd/issues

1. Set `Flags = 8` in CF0 mountlist to enable serial debug
2. Connect serial cable and monitor (9600 baud)
3. Mount CF0:
4. Insert the card
5. Check serial output for `[CFD]` messages
6. Report the serial log along with your hardware details (the
   accelerator can matter, e.g., ACA1234 behaves differently from
   ACA1240 / ACA1260 on the same card)
7. Also attach the output of `pcmciacheck -cis` (see
   `docs/pcmciacheck.md`), which is helpful for PCMCIA card
   identification and CIS-related issues. Run it several times in
   succession without removing the card and confirm whether the
   dumps are identical. Differing dumps on repeated runs indicate
   unstable CIS attribute-memory reads, which is itself a diagnostic
   signal worth reporting.

## Building from Source

See [docs/building.md](docs/building.md).

## License

GNU Lesser General Public License v2.1

## Trademark

"CompactFlash" is (TM) by CompactFlash Association
