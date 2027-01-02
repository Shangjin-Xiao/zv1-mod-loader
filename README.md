# zv1-mod-loader

English | [简体中文](README.zh-CN.md)

A fail-closed, `LD_PRELOAD`-based delivery loader for **Mod Loader v2 (MLv2)** on the **Sony ZV-1 (firmware v2.01)**.

It loads into `im.elf` via the stock `/setting/mode/dmode` (`3p`) + `/setting/mode/preload` mechanism, waits for `libtestcmd.so` and `viewUnified2.so`, verifies SHA-256 and FNV-1a pins, stages `core.bin` and `.mod` plugins into `/tmp_bt`, and installs the relocated MLv2 shim and menu hooks in-process.

![Mods tab](docs/zv1-mods-tab.jpg)

> [!CAUTION]
> **Hardware & Firmware Scope**
> Verified **ONLY** on a **China mainland (CN) Sony ZV-1 running firmware v2.01**.
> Do **NOT** blindly flash or install on other regions, other firmware versions, or other Sony camera bodies. Modifying `/setting/mode/dmode` and `/setting/mode/preload` carries brick risk if the shared library fails to load in `im.elf`. **Use strictly at your own risk.**

---

## Credits & Legal Notice

- Built on the **Mod Loader v2** protocol, `ML2Q` request format, relocation rules, shim/core contract, and SMOD v2 plugin model from **[AlphaPrism-dev/prism-loader](https://github.com/AlphaPrism-dev/prism-loader)** (`Copyright (c) 2026 ivica00`, maintainer `@doughn0`).
- Licensed under the **MIT License** — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full upstream copyright and license text.
- **No Sony proprietary files are included** in this repository (no firmware dumps, no `.so` libraries, no `core.bin`/`mlv2.req` binaries). You must extract `libc-2.11.2.so`, `libpthread-2.11.2.so`, and `ld-2.11.2.so` from your own camera to cross-compile.

---

## Safety Architecture

1. **Process Gate**: Reads `/proc/self/comm`; every process other than `im.elf` returns from the constructor immediately without spawning threads or touching `/setting`.
2. **Kill Switch (`.disable`)**: If `/setting/zv1_mlv2_loader.disable` exists, the constructor exits immediately before spawning the worker thread. Always stage this 0-byte file before arming `dmode`.
3. **3-Strike In-Place Circuit Breaker (`.fails`)**:
   - Before touching `im.elf` memory, the loader writes `fails + 1` to `/setting/zv1_mlv2_loader.fails` using a **fixed 2-byte in-place overwrite without `O_TRUNC`** (`zv1l_write_inplace`), avoiding FAT allocation table mutation on single-FAT FAT12 (`/setting`, `nfats=1`).
   - If the persist fails, the loader aborts without patching memory.
   - Once `fails >= 3`, the loader permanently refuses to run until `/setting/zv1_mlv2_loader.fails` is manually removed.
4. **Two-Phase Proof Watch (Phase 9a / 9b)**:
   - **Phase 9a (0–20 s)**: Keeps `fails + 1` armed on disk while waiting for `ShimState` (`M2SH` + pinned `core.bin` FNV-1a `expected_core_fnv`). After 20 s alive without crashing `im.elf`, restores `fails` to its pre-boot value so normal shooting boots without opening MENU never self-lock.
   - **Phase 9b (20–180 s)**: Continues watching for first MENU open; upon seeing a valid non-zero slot pointer, re-arms `fails + 1` until `M2SH` + `expected_core_fnv` verify, then clears `fails` to `0\n`.
5. **Fail-Closed State Machine & Hash Pinning**:
   - Compile-time SHA-256 pins for `mlv2.req` and `core.bin`, plus `core.bin` header+12 FNV-1a (`ZV1_PIN_CORE_FNV`).
   - Verifies the `libtestcmd.so` page-tail cave (`+0x2800`) is all-zero and all three `viewUnified2.so` hook sites match stock bytes before writing.
   - Every write is read back and verified; any mismatch rolls back all prior steps in reverse order.
   - `zv1l_unprotect()` refuses to patch if `/proc/self/maps` cannot be read or the target page is missing.
   - Built with `-fvisibility=hidden` (zero exported dynamic symbols) and `-mfloat-abi=soft` (zero VFP/NEON instructions).
6. **Zero-Flash Runtime & Clean Rollback**:
   - Patched code lives only in RAM (`im.elf` mapping + `/tmp_bt` tmpfs).
   - Removing `/setting/mode/dmode`, `/setting/mode/preload`, and the loader files restores 100% stock behavior after a `>= 30 s` battery-pull cold boot. (**Never `rmdir /setting/mode`** — that directory exists in stock firmware.)

---

## Repository Layout

```text
src/
  zv1_loader.c              # Loader core + camera/host platform layers
  zv1_loader.h              # ZV-1 fw 2.01 layout constants & interface
  zv1_sha256.c / .h         # Self-contained FIPS 180-4 SHA-256 (no libcrypto)
  zv1_pins.h                # Placeholder pins (build script refuses all-zero pins)
  gen_pins.py               # Generates zv1_pins.h (SHA-256 + core FNV) from mlv2 build
  build_loader_v2.sh        # Firmware-linked ARM cross-build + host test build
  verify_loader_symbols.py  # Offline ELF symbol/version/float-ABI checker vs glibc 2.11.2
  verify_loader_dump.py     # Independent relocation + branch encoding verifier
  test_zv1_loader_host.c    # 18-case hermetic host test suite
  zv1_hello_mod.c           # Hookless SMOD v2 install-verification plugin
docs/
  DESIGN.md                 # Architecture & fail-closed design
  RUNBOOK.md                # Stage 0–2 installation, rehearsal & Rollback A/B guide (EN)
  RUNBOOK.zh-CN.md          # Stage 0–2 installation, rehearsal & Rollback A/B guide (ZH)
  HASHES.md                 # Expected SHA-256 manifest (hashes only, no binaries)
  HARDWARE-VERIFICATION.md  # Sanitized on-camera verification log & evidence chain
```

---

## Reproducible Build & Verification

### Prerequisites
- `arm-linux-gnueabi-gcc` & `arm-linux-gnueabi-readelf` / `arm-linux-gnueabi-strip`
- Host `gcc` and `python3`
- A finished MLv2 ZV-1 build directory containing `mlv2.req` and `core.bin`
- Firmware glibc 2.11.2 libraries extracted from your own camera: `libpthread-2.11.2.so`, `libc-2.11.2.so`, `ld-2.11.2.so`

### Build & Run Hermetic Host Tests
```bash
./src/build_loader_v2.sh /path/to/mlv2-build ./out /path/to/fwlib
./out/test_zv1_loader_host /path/to/mlv2-build
python3 src/verify_loader_dump.py /path/to/mlv2-build /path/to/mlv2-build
```

Expected verification output:
- `verify_loader_symbols.py`: `31 version-verified OK, 3 weak-unversioned, 0 failures` (`ALL SYMBOL CHECKS PASSED`)
- `test_zv1_loader_host`: `ALL LOADER HOST TESTS PASSED` (18/18 checks)
- `verify_loader_dump.py`: `LOADER DUMP CROSS-CHECK PASSED`
- Deterministic build: two consecutive runs produce byte-identical `zv1_mlv2_loader.so` (`17,788` bytes, SHA-256 `5a0c3e7e9dc86276131883dfc4093c7644ca88014c1a40cf57f25944c63b9f78` for the pinned build in [docs/HASHES.md](docs/HASHES.md)).

---

## Documentation

- [docs/DESIGN.md](docs/DESIGN.md) — Architecture, timing, and fail-closed guarantees
- [docs/RUNBOOK.md](docs/RUNBOOK.md) / [docs/RUNBOOK.zh-CN.md](docs/RUNBOOK.zh-CN.md) — Stage 0–2 field runbook, `LD_BIND_NOW=1` rehearsal gate, and Rollback A/B
- [docs/HASHES.md](docs/HASHES.md) — Expected SHA-256 checksums
- [docs/HARDWARE-VERIFICATION.md](docs/HARDWARE-VERIFICATION.md) — Sanitized on-camera verification evidence

## Bundled MIT Mods

- [`mods/wifisync/`](mods/wifisync/README.md) — **WiFiSync ZV-1 (v6)**: Native Wi-Fi HTTP photo/RAW/MP4 video browser, `.mod` manager, and salted SHA-256 password protection (MIT, derived from AlphaPrism WiFiSync).
