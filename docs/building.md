# Building cfd

## Requirements

Podman and an amigaos-ptable checkout: the `extern/ptable` submodule or `PTABLE=`. Every target runs in the [amiga-toolchain](https://github.com/pulchart/container-amiga-toolchain) image, which holds vasm, vbcc, the NDK, the test and lint tools, md2guide and lha. Outside the image `make` runs the requested targets there, in one container, with the checkout and `PTABLE` mounted; inside it, as in CI, make runs them directly. make pulls a newer `latest` when the registry has one; `TOOLCHAIN_IMAGE=` selects another image, such as a dated tag or the Docker Hub copy.

## ptable.library

`ptable.library`, `lsptres` and `lsptres.guide` are built in amigaos-ptable by its own make, which every build runs, and copied into `dist/`. During ptable development build against a local checkout:

```sh
export PTABLE=/path/to/amigaos-ptable
```

`make ptable-sync` moves `extern/ptable` to its `origin/master` tip and rebuilds; commit the gitlink afterwards.

## Release

```sh
make clean; make; make guide; make release
```

`make clean` also cleans the `PTABLE` checkout.

## Targets

| Target | Does |
|--------|------|
| `make` | drivers, automount, ptable.library copies, tools |
| `make full`, `small`, `full-000`, `small-000` | one driver variant |
| `make tools` | CFInfo, pcmciacheck, pcmciaspeed, lsptres |
| `make guide` | AmigaGuide files from Markdown |
| `make stage` | archive tree in `build/stage` |
| `make release` | Aminet LHA archive and readme |
| `make test` | emulated test suites |
| `make lint` | ruff and yamllint |
| `make checksums`, `clean`, `distclean`, `help` | sizes and checksums, cleanup, target list |

CI runs on every pull request, master push and manual run in the image's current digest. It lints, builds and tests in parallel and uploads the build as `cfd-dist.<version>`. The WinUAE integration suite runs on the build in the amiga-winuae images of AROS and ApolloOS. Then it packs that build into the release archive, checks that the archive holds the build's drivers, ptable.library copies and tools and uploads the archive with its readme as `cfd.<version>`. Each run's summary lists the image, the built files, the test suites and the archive with a download link.

CI builds the head commit of a pull request, not the merge commit GitHub makes for it, and sets `CI_SUFFIX`, which replaces the version suffix of the archive and of every component: `-pr<n>.<hash>` in pull request n, `-master.<hash>` on a master push and `-ci.<hash>` in a manual run, with the short hash of the built commit. A CI build never carries the name of a release, the release archive comes from a local build. `<version>` above is the archive's version, such as `v20261122-pr12.6da062e`.

Options: `V=1` verbose, `GTIMING=1` Gayle timing (experimental), `FUNCEXT_VOTING=0`, `ATAPI=1`.

Output goes to `dist/<flavour>/<cpu>/{devs,libs}/`, `dist/c/` and `dist/docs/`, which git ignores. `dist/ENVARC`, `dist/Storage` and `dist/images` are sources.

## Install script

`make stage` joins fragments into `Install` and `Setup` and replaces `@VERSION@`. `Install.info` and `Setup.info` start them with `Installer`.

| File | Does |
|------|------|
| `install/cfd.head` | version, final report names `SYS:`, welcome, variables for `ptable.inc` |
| `$(PTABLE)/install/common.inc` | `P_COPY`: copies a file, asks before replacing a newer one; `P_LOADMODULE`: one LoadModule line in `S:User-Startup` shared by cfd and fat95 |
| `$(PTABLE)/install/ptable.inc` | CPU and small/full choice, `ptable.library` to `LIBS:` |
| `install/cfd.inc` | device and automount, tools list, optional parts, `LoadModule` line |
| `install/cfd.tail` | `(exit)` |
| `install/setup.head`, `setup.inc`, `setup.tail` | `Setup`: one question per `cfd.prefs` setting, writes `ENVARC:` and optionally `ENV:` |

- `Install` = `cfd.head` + `common.inc` + `ptable.inc` + `cfd.inc` + `cfd.tail`.
- `Setup` = `setup.head` + `setup.inc` + `setup.tail`.

The CPU and variant chosen in `ptable.inc` select the device and automount too. `cfd.head` sets `ptable-ask-lsptres` to 0; `lsptres` is in the tools list. Build with `PTABLE=` pointing at an amigaos-ptable checkout.
