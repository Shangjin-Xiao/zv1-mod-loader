# zv1-mod-loader

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/Shangjin-Xiao/zv1-mod-loader?color=green)](https://github.com/Shangjin-Xiao/zv1-mod-loader/releases)
![Target: Sony ZV-1 (fw 2.01 CN)](https://img.shields.io/badge/Target-Sony%20ZV--1%20(fw%202.01%20CN)-black)
![Tests: 18 Loader + 70 WiFiSync](https://img.shields.io/badge/Tests-18%20Loader%20%2B%2070%20WiFiSync-brightgreen)

English | [简体中文](README.zh-CN.md)

A fail-closed, `LD_PRELOAD`-based delivery loader for **Mod Loader v2 (MLv2)** on the **Sony ZV-1 (CN, firmware v2.01)**, bundled with the **WiFiSync ZV-1 (v6)** native Wi-Fi HTTP media browser and `.mod` manager.

The loader injects into `im.elf` through the stock `/setting/mode/dmode` (`3p`) and `/setting/mode/preload` mechanism. It waits for `libtestcmd.so` and `viewUnified2.so` to map, verifies compile-time SHA-256 and FNV-1a pins, stages `core.bin` and `.mod` plugins into `/tmp_bt`, and installs the relocated MLv2 shim and menu hooks strictly in RAM.

![Mods tab on Sony ZV-1](docs/zv1-mods-tab.jpg)

> [!CAUTION]
> **Hardware and firmware scope**
> Verified **only** on a **China mainland (CN) Sony ZV-1 running firmware v2.01**.
> Do not install on other regions, other firmware versions, or other Sony camera bodies. Writing `/setting/mode/dmode` and `/setting/mode/preload` can brick the camera if `im.elf` fails to load the shared library. Use at your own risk, and never skip the `LD_BIND_NOW=1` rehearsal gate or the `.disable` cold-boot check in [docs/RUNBOOK.md](docs/RUNBOOK.md).

## What's included

| Component | Path | Summary |
|---|---|---|
| **MLv2 preload loader** | [`src/`](src/) | `17,816`-byte ARMv7-A soft-float shared library (`zv1_mlv2_loader.so`) with process gating, `.disable` kill switch, 3-strike FAT12-safe `.fails` circuit breaker, two-phase proof watch, 18-case host test suite, offline glibc 2.11.2 symbol verifier, and `ZV1Hello.mod` smoke-test plugin. |
| **WiFiSync ZV-1 (v6)** | [`mods/wifisync/`](mods/wifisync/README.md) | Hookless SMOD v2 native Wi-Fi HTTP server (`0.0.0.0:8765`, `738.3 KiB` total RAM) over Sony's built-in "Send to Smartphone" AP. Supports browsing and downloading JPG, ARW RAW, and XAVC S MP4 videos (with HTTP `Range` streaming), web `.mod` management, salted SHA-256 password protection, and a 70-case host TCP E2E suite. |
| **MenuTouchFull ZV-1 *(Partial / WIP)*** | [`mods/menutouchfull/`](mods/menutouchfull/README.md) | SMOD v2 + RLC1 touch navigation plugin (4 `libObj.so` hooks) covering main menu, Fn 12-grid, belts, and playback gestures, with 26-check layout audit and 33-case ARM Unicorn suite. **Partial / Work in Progress:** may contain bugs or uncovered screens. |

## Safety and recovery

| Mechanism | Behavior |
|---|---|
| **Process gate** | Reads `/proc/self/comm` in the constructor. Any process other than `im.elf` returns immediately without spawning threads or touching `/setting`. |
| **Kill switch (`.disable`)** | Exits before creating the worker thread whenever `/setting/zv1_mlv2_loader.disable` exists. Always stage this 0-byte file before arming `dmode`. |
| **3-strike circuit breaker (`.fails`)** | Writes `fails + 1` to `/setting/zv1_mlv2_loader.fails` before patching memory, using a fixed 2-byte in-place overwrite without `O_TRUNC` (`zv1l_write_inplace`) to avoid FAT table churn on single-FAT FAT12 (`/setting`, `nfats=1`). Aborts without patching if the write fails. Permanently disables itself once `fails >= 3` until `.fails` is removed manually. |
| **Two-phase proof watch (Phase 9a / 9b)** | **Phase 9a (0 to 20 s):** Keeps `fails + 1` armed while waiting for `ShimState` (`M2SH` and pinned `expected_core_fnv`). If `im.elf` stays alive for 20 s without opening MENU, restores `.fails` to its pre-boot value so normal shooting boots never self-lock. **Phase 9b (20 to 180 s):** Watches for the first MENU open, re-arms `fails + 1` on a valid slot pointer, and clears `.fails` to `0\n` once `M2SH` and `expected_core_fnv` verify. |
| **Fail-closed hash pinning and rollback** | Pins `mlv2.req` and `core.bin` SHA-256 plus `core.bin` header+12 FNV-1a at compile time. Requires an all-zero `libtestcmd.so+0x2800` cave and stock bytes at all three `viewUnified2.so` hook sites before writing. Reads back every write and rolls back all prior steps in reverse order on any mismatch. Refuses to patch if `/proc/self/maps` cannot be read. Built with `-fvisibility=hidden` and `-mfloat-abi=soft`. |
| **Zero-flash runtime and full rollback** | Patched code lives only in RAM (`im.elf` mappings and `/tmp_bt` tmpfs). Removing `/setting/mode/dmode`, `/setting/mode/preload`, and the loader files followed by a `>= 30 s` battery-pull cold boot restores 100% stock behavior. Never run `rmdir /setting/mode` because stock firmware expects that directory. |

## Bundled mod: WiFiSync ZV-1 (v6)

[`mods/wifisync/`](mods/wifisync/README.md) ships the full MIT-licensed source for **WiFiSync ZV-1 (v6)**, a hookless SMOD v2 plugin (`flags = 0x20`) that runs directly over Sony's built-in 5 GHz "Send to Smartphone" Wi-Fi AP without modifying GPIO, Wi-Fi kernel modules, BLE, or suspend hooks.

- **Media browsing and downloads:** Serves `DCIM/*.JPG`, `*.ARW` RAW files, and `PRIVATE/M4ROOT/CLIP/*.MP4` XAVC S videos with native thumbnail previews and HTTP `Range` video streaming at `http://192.168.122.1:8765`.
- **Browser `.mod` manager:** Upload (with in-browser SHA-256 and SMOD v2 header validation) and remove `.mod` plugins from a phone, tablet, or desktop browser.
- **Password protection:** First-visit setup stores a salted SHA-256 password in `ws_auth.cfg` (fixed-size atomic write without `O_TRUNC`), protects all API routes with `HttpOnly; SameSite=Strict` session cookies, and locks out for 30 s (`429`) after 5 consecutive failed attempts. Reset a forgotten password on-camera via `MENU > Mods > WiFiSync ZV-1 > Right > Web Password > Reset Password`.

Build the ARM `.mod` and run the 70-case host TCP E2E test suite:

```bash
cd mods/wifisync
python3 build_zv1_mod.py          # outputs out_arm/WiFiSync_ZV1_v6.mod (738.3 KiB RAM)
python3 test_wifisync_zv1_host.py # ALL 70 CHECKS PASSED
```

See [mods/wifisync/README.md](mods/wifisync/README.md) for installation and usage details.

## Reproducible build and verification

### Prerequisites

- `arm-linux-gnueabi-gcc`, `arm-linux-gnueabi-readelf`, and `arm-linux-gnueabi-strip`
- Host `gcc` and `python3`
- A completed MLv2 ZV-1 build directory containing `mlv2.req` and `core.bin`
- Firmware glibc 2.11.2 libraries extracted from your own camera: `libpthread-2.11.2.so`, `libc-2.11.2.so`, and `ld-2.11.2.so`

### Build and run host tests

```bash
./src/build_loader_v2.sh /path/to/mlv2-build ./out /path/to/fwlib
./out/test_zv1_loader_host /path/to/mlv2-build
python3 src/verify_loader_dump.py /path/to/mlv2-build /path/to/mlv2-build
```

Expected verification output for the current pinned build in [docs/HASHES.md](docs/HASHES.md):

- `verify_loader_symbols.py`: `35 version-verified OK, 3 weak-unversioned, 0 failures` (`ALL SYMBOL CHECKS PASSED`)
- `test_zv1_loader_host`: `ALL LOADER HOST TESTS PASSED` (18/18 checks)
- `verify_loader_dump.py`: `LOADER DUMP CROSS-CHECK PASSED`
- Deterministic output: two consecutive builds produce byte-identical `zv1_mlv2_loader.so` (`17,816` bytes, SHA-256 `21cb41e672050b3306387aa3c70c1cd3b55643339c42fa185b587a6c1b751cab`)

## Repository layout

```text
src/
  zv1_loader.c              # Loader core plus camera and host platform layers
  zv1_loader.h              # ZV-1 fw 2.01 layout constants and interface
  zv1_sha256.c / .h         # Self-contained FIPS 180-4 SHA-256 (no libcrypto)
  zv1_pins.h                # Placeholder pins (build script rejects all-zero pins)
  gen_pins.py               # Generates zv1_pins.h (SHA-256 + core FNV) from mlv2 build
  build_loader_v2.sh        # Firmware-linked ARM cross-build and host test build
  verify_loader_symbols.py  # Offline ELF symbol, version, and float-ABI checker vs glibc 2.11.2
  verify_loader_dump.py     # Independent relocation and branch encoding verifier
  test_zv1_loader_host.c    # 18-case hermetic host test suite
  zv1_hello_mod.c           # Hookless SMOD v2 install-verification plugin
mods/
  wifisync/                 # WiFiSync ZV-1 (v6) native Wi-Fi HTTP media browser & .mod manager
    README.md               # Build, test, and on-camera usage guide (EN/ZH)
    build_zv1_mod.py        # ARM Thumb-2 SMOD v2 builder
    test_wifisync_zv1_host.py # 70-case host TCP E2E test suite
    ui/index.html           # Embedded minimalist light/dark web UI source
docs/
  DESIGN.md                 # Architecture, timing, and fail-closed guarantees
  RUNBOOK.md                # Stage 0 to 2 installation, rehearsal, and Rollback A/B guide (EN)
  RUNBOOK.zh-CN.md          # Stage 0 to 2 installation, rehearsal, and Rollback A/B guide (ZH)
  HASHES.md                 # Expected SHA-256 manifest (hashes only, no binaries)
  HARDWARE-VERIFICATION.md  # Sanitized on-camera verification log and evidence chain
```

## Documentation

| Document | Contents |
|---|---|
| [docs/DESIGN.md](docs/DESIGN.md) | Loader architecture, constructor timing, and fail-closed invariants |
| [docs/RUNBOOK.md](docs/RUNBOOK.md) / [docs/RUNBOOK.zh-CN.md](docs/RUNBOOK.zh-CN.md) | Stage 0 to 2 field runbook, `LD_BIND_NOW=1` rehearsal gate, and Rollback A/B |
| [docs/HASHES.md](docs/HASHES.md) | Expected SHA-256 checksums for stock baseline libraries and verified build artifacts |
| [docs/HARDWARE-VERIFICATION.md](docs/HARDWARE-VERIFICATION.md) | Sanitized on-camera verification evidence for Rev 1 bring-up and Rev 2 tab-bar fix |
| [mods/wifisync/README.md](mods/wifisync/README.md) | WiFiSync ZV-1 (v6) features, build instructions, and quick start |

## Credits and legal notice

- Built on the **Mod Loader v2** protocol, `ML2Q` request format, relocation rules, shim/core contract, and SMOD v2 plugin model from **[AlphaPrism-dev/prism-loader](https://github.com/AlphaPrism-dev/prism-loader)** (`Copyright (c) 2026 ivica00`, maintainer `@doughn0`).
- `mods/wifisync` is derived from **[AlphaPrism-dev/prism-mods](https://github.com/AlphaPrism-dev/prism-mods)** `WiFiSync` (`Copyright (c) 2026 ivica00`, MIT License; see [mods/wifisync/LICENSE.upstream](mods/wifisync/LICENSE.upstream)).
- Licensed under the **MIT License**. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full upstream copyright and license text.
- **No Sony proprietary files are included** in this repository (no firmware dumps, `.so` libraries, or compiled `core.bin`/`mlv2.req` binaries). Extract `libc-2.11.2.so`, `libpthread-2.11.2.so`, and `ld-2.11.2.so` from your own camera to cross-compile.
