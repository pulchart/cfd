# cfd test inventory

Generated from the docstrings and `integration/scenarios.yaml` by `tests/list_tests.py`. Refresh with `make test-list-update`.

<!-- TESTS:BEGIN -->

| script | status | what it checks |
|---|---|---|
| `ata_contracts.py` | gated | ATA I/O dispatch, config bounds, geometry and media notifications. |
| `ata_equivalence.py` | - | Compare ATA dispatch with ATAPI compiled out/in, using the same source. |
| `atapi.py` | - | Execute assembled profile code with independent CIS/PIO/state fixtures. |
| `atapi_attention.py` | - | Guard reset retries and pending medium changes through real packet decoding. |
| `atapi_cis.py` | - | the CIS walk must read the configuration base from wherever the tuples happen to sit, and must refuse anything it cannot parse rather than guess. Offsets come from the assembler's symbol listing. Run: python3 tests/atapi_cis.py |
| `atapi_config_loader.py` | - | which cfd.prefs the worker actually reads, with the real loader. |
| `atapi_match.py` | - | the matcher weighs a card the ATA gate refused and has three answers. Wiring we drive with the setting off is released untouched so another driver can own the card; wiring we do not drive is released; and the name on the card gates nothing at all. Field offsets come from the assembler's own symbol listing. Run: python3 tests/atapi_match.py |
| `atapi_ownership.py` | - | a reprobe gives the card back and queues the handle with DELAYOWNERSHIP, the only way AROS keeps it registered, and touches the card only when it comes back as an insertion. Drives the real reprobe against a card.resource that grants, refuses, and hands back a foreign owner. Run: python3 tests/atapi_ownership.py |
| `atapi_parity.py` | - | pcmciacheck tells the user what the driver would decide, so the two must agree on every card. The driver's matcher runs under emulation and pcmciacheck's analyser is compiled for the host from the same source file; they share no code, so a disagreement here is a real finding. Run: python3 tests/atapi_parity.py |
| `atapi_policy.py` | - | the worker publishes one byte of policy and the unit task acts on it. A byte cannot be read half written, so the question left is whether a setting that changed and changed back still tears a mounted medium down. It must not. Run: python3 tests/atapi_policy.py |
| `atapi_reprobe.py` | - | a changed ATAPI setting cycles only an optical unit or a drive we turned away, which is given back and identified again when it returns as an insertion. A card the ATA gate took keeps working: no matcher, no ReleaseCard, no client notification. Drives the real _AtapiReprobe with the setting moved both ways. Run: python3 tests/atapi_reprobe.py |
| `atapi_rom.py` | - | ATAPI device builds remain a single CODE hunk on both CPUs/flavors. |
| `atapi_routing.py` | - | the ATA CIS gate decides first; only a card it refuses is weighed as a drive. Drives the real _t_identify through the gate against a card.resource that serves CopyTuple/DeviceTuple from a CIS image, with the same image in attribute memory for the ATAPI walk. Checks where each card ends up, what GETCONFIG byte 15 then says, and that pcmciacheck's gate agrees. Run: python3 tests/atapi_routing.py |
| `atapi_toggle.py` | - | one setting decides whether ATAPI runs at all, and anything the parser cannot read exactly leaves it off. Field offsets come from the assembler's own symbol listing, so a moved field fails loudly here. Run: python3 tests/atapi_toggle.py |
| `block_io.py` | - | Block I/O: real assembled code, mocked ATAPI transport. |
| `config_loader.py` | gated | The cfd.prefs loader: which source wins, empty sources and truncated input. |
| `media_change.py` | - | a filesystem that cannot be interrupted about a disc has only TD_CHANGENUM to notice one. The counter must move exactly when the driver notifies, and TD_CHANGESTATE must keep saying whether a disc is there. Run: python3 tests/media_change.py |
| `mountcfg.py` | gated | cfd.prefs keys to the MountCfg, override rows and UNMOUNT list. |
| `rom_hunks.py` | gated | Device, automount and bundled ptable modules assemble to one CODE hunk. |
| `startup_ownership.py` | - | what authorises the driver to touch a card at startup. |

### Integration scenarios

Run by `make test-integration` from `integration/scenarios.yaml`; [integration/README.md](integration/README.md) describes the suite. `planned` scenarios are not implemented yet.

| scenario | status | what it checks |
|---|---|---|
| `automount` | integration | default cfd.prefs: CF0 mounts on insert, reads and writes |
| `automount_off` | integration | AUTOMOUNT 0: the card is identified, nothing mounts |
| `static` | integration | AUTOMOUNT 0 and a hand mount of CF0 from a mountlist |
| `static_in_use` | integration | automounted CF0 plus a hand mount of the same partition: refused |
| `static_mount_used` | integration | MOUNT_USED 1: the hand mount of an automounted partition is let through |
| `handler_params` | integration | STACK_FAT, PRI_FAT and DOSTYPE_FAT reach the mounted node |
| `swap` | integration | the card leaves and comes back: removal seen, remounted, data intact |
| `swap_open` | integration | a file held open across the swap reads back through the same handle |
| `late_insert` | integration | the driver starts with an empty slot and the RDB card arrives later: published, formatted, written and read |
| `swap_keep` | integration | UNMOUNT NONE: CF0 kept and marked absent while the card is out, its handler serves again on insert, a file held open reads back |
| `swap_in_use` | integration | default UNMOUNT with a file open: CF0 kept on removal; the next removal without it unmounts CF0 |
| `swap_static_default` | integration | default UNMOUNT_STATIC: a hand mount serves the card, is torn down on removal and the card comes back as CF0 |
| `swap_static_keep` | integration | UNMOUNT_STATIC 0: a hand mount survives the removal, marked absent, and serves again on insert |
| `rdb` | integration | RDB with FFS and PFS3: PFS3 from the RDB, both formatted, written and read |
| `rdb_swap` | integration | the RDB card leaves and comes back: FFS and PFS3 remount, written files read back |
| `swap_partial` | integration | UNMOUNT FFS on an RDB card: the FFS partition unmounted, PFS3 kept and marked absent, both read back after the swap |
| `rdb_in_use` | integration | a file open on the FFS partition of an RDB card: CFF kept on removal; the next removal without it unmounts CFF |
| `rdb_release_out` | integration | a file open on the FFS partition is closed while the card is out: the next removal unmounts CFF |
| `mbr_mix` | integration | MBR, a primary and logical partitions: FAT12, FAT16, FAT32, NTFS, exFAT |
| `gpt_mix` | integration | GPT basic data partitions: FAT12, FAT16, FAT32, NTFS, exFAT |
| `pull_io` | integration | the card leaves in the middle of a write: removal seen, remounted, data intact |
| `swap_loop` | integration | repeated swaps leave the free memory as it was |
| `swap_other` | integration | another card goes in while the slot is empty: CF0 shows the new card |
| `sram` | integration | an SRAM card is refused at the CIS gate and nothing mounts |
| `big` | integration | a 5 GB card with its FAT32 partition past 4 GB mounts, reads and writes |

<!-- TESTS:END -->
