# ATAPI checks

`make test` also runs the ATAPI suites; parser parity requires a host C compiler
(`cc`). The [common setup](README.md) applies.

- `atapi`, `block_io`, `atapi_attention`: phases, deadlines, sense data,
  progress, reset retries, media changes and config bounds on both CPUs.
- `ata_equivalence`: ATA dispatch with ATAPI compiled in/out on both CPUs/flavors.
- `atapi_rom`: CODE-only ATAPI device builds on both CPUs/flavors.
- `atapi_cis`, `atapi_match`, `atapi_parity`: CIS validation, inherited defaults,
  runtime opt-in and agreement with pcmciacheck on 68000.
- `atapi_toggle`, `atapi_policy`, `atapi_ownership`, `startup_ownership`,
  `atapi_config_loader`, `media_change`: preferences, ownership, startup and media
  counters on 68000.

These mock hardware/OS boundaries. Verify boot, empty drive, disc/card replacement
and a full-disc read with checksum on Amiga hardware.
