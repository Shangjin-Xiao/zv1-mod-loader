# ZV-1 Preload Loader Design (`zv1_mlv2_loader.so`)

## 1. Scope and Responsibility

`zv1_mlv2_loader.so` is a small ARMv7-A soft-float shared library (`17,816` bytes stripped in the current verified build; see [HASHES.md](HASHES.md)) installed at `/setting/zv1_mlv2_loader.so` and loaded exclusively into `im.elf` via the stock `bootin.elf` mechanism:

- `/setting/mode/preload` = `/setting/zv1_mlv2_loader.so` (27 bytes, no trailing newline)
- `/setting/mode/dmode` = `3p` (2 bytes, no trailing newline)

Its sole responsibility is **in-process delivery** of the upstream **Mod Loader v2 (MLv2)** (`AlphaPrism-dev/prism-loader`):

1. Locate the MLv2 package (`boot-mod-loader/mlv2.req`, `core.bin`, and `mods/*.mod`), prioritizing `/setting/mlv2_pkg` (because cold-boot `PrFILE2` does not yet mount the SD card into Linux VFS) with fallback to `/mnt`, `/mnt/mmca1`, `/media/mmca1`, `/mnt/sd`.
2. Validate compile-time SHA-256 pins (`ZV1_PIN_REQ_SHA256`, `ZV1_PIN_CORE_SHA256`) and `core.bin` header+12 FNV-1a (`ZV1_PIN_CORE_FNV`).
3. Wait for `/tmp_bt` tmpfs and for `viewUnified2.so` and `libtestcmd.so` to appear in `/proc/self/maps`.
4. Stage `core.bin` and `*.mod` into `/tmp_bt/mlv2/` and `/tmp_bt/mods/` and re-verify staged `core.bin` SHA-256.
5. Relocate the ML2Q v2 shim for the live library bases and apply the exact same patches as upstream `mlv2_guard.c` (`libtestcmd.so+0x2800` cave, two tab-rectangle slots, three Thumb-2 hook branches in `viewUnified2.so`).

All patched code lives strictly in RAM and tmpfs. Power-cycling with `.disable` present or removing `dmode`/`preload` restores 100% stock behavior.

---

## 2. Constructor Gate and Timing

Because `LD_PRELOAD` constructors execute before `im.elf` `dlopen()`s `libtestcmd.so` (`im.elf -> libObj -> libsencore -> libtestcmd`):

- `zv1l_ctor()` calls `zv1l_gate()` first:
  1. Reads `/proc/self/comm` and requires an exact match to `im.elf` (6 bytes, optional `\n`). Non-target processes return immediately without touching `/setting` or spawning threads.
  2. Checks `access("/setting/zv1_mlv2_loader.disable", F_OK) == 0`. If present, returns immediately.
- If the gate passes, `zv1l_ctor()` spawns a **detached pthread** (`worker_main`) and returns immediately. If `pthread_create()` fails, it never runs synchronously in the constructor.
- The worker polls `/proc/mounts` for ` /tmp_bt tmpfs ` (500 ms interval, up to 120 s) and `/proc/self/maps` for offset-0 mappings of `viewUnified2.so` and `libtestcmd.so` (250 ms interval, up to 120 s).

---

## 3. Fail-Closed Guarantees and Circuit Breakers

### 3.1 Kill Switch (`.disable`)
`/setting/zv1_mlv2_loader.disable` (0 bytes) disables the loader at the constructor gate before any thread creation or memory access. During installation it is created *before* writing `preload` or `dmode`, guaranteeing a safe intermediate state where the `.so` is mapped into `im.elf` without patching anything.

### 3.2 Write-Ahead 3-Strike Circuit Breaker (`.fails`)
`/setting/zv1_mlv2_loader.fails` stores a single decimal digit followed by `\n` (fixed **2 bytes**):

- **Single-FAT FAT12 safety (`zv1l_write_inplace`)**: `/setting` on ZV-1 is a single-FAT FAT12 filesystem (`nfats=1`, 16 KiB clusters). Calling `open(..., O_TRUNC)` frees and reallocates the FAT cluster on every write and creates a 0-byte window on unexpected power loss. `zv1l_write_inplace()` opens with `O_WRONLY | O_CREAT` (no `O_TRUNC`), overwrites 2 bytes at offset 0, and calls `fsync()`.
- **Hard fail-closed on write error**: If persisting `fails + 1` before patching fails, the worker aborts with `ZV1L_WRITE_FAIL` without touching memory.
- **Cap at 3**: If `fails >= 3`, the worker logs `fails_exhausted` and returns `ZV1L_FAILS_EXHAUSTED` without reading any package or memory.
- **Missing package is not a failure**: Returning `ZV1L_NO_PACKAGE` leaves `.fails` untouched.

### 3.3 Two-Phase Proof Watch (Phase 9a / 9b)
After the shim, rect slots, and hooks are written and verified:

- **Phase 9a (0 to 20 s, 80 x 250 ms)**: Keeps write-ahead `fails + 1` on disk so any immediate crash trips the 3-strike breaker. Polls the cave slot word (`cave + 0`) for an aligned pointer `>= 0x10000`, then verifies `ShimState.magic == 0x4853324D` (`"M2SH"`) and `ShimState.core_fnv == expected_core_fnv` (`ZV1_PIN_CORE_FNV`, extracted from `core.bin` header+12, not `req.fnv`, which is the shim's FNV).
  - If verified, clears `.fails` to `0\n`, logs `active`, and returns `ZV1L_ACTIVE`.
  - If 20 s elapse without crashing `im.elf`, restores `.fails` to its pre-boot value and logs `alive`. This ensures normal shooting boots where the user never presses MENU do not accumulate false strikes.
- **Phase 9b (20–180 s, 640 × 250 ms)**: Continues watching for the first MENU open. As soon as a valid non-zero slot pointer appears in `cave + 0`, immediately re-arms `.fails` to `fails + 1` before validating `M2SH` + `expected_core_fnv`, then clears `.fails` to `0\n` upon full confirmation.

### 3.4 Fail-Closed Memory State Machine & Page Protection
- Before patching, the loader checks:
  - Cave is all-zero (`cave_zero`), all 3 hooks match stock bytes (`hooks_stock`), and both rect slots are either stock zeros or `PATCH_RECT`.
  - If cave (from byte 4) and hooks already match our relocated install, returns `ZV1L_ALREADY` and clears `.fails`.
  - Any other partial or unknown state is refused (`ZV1L_STATE_REFUSED`), increments `.fails`, and writes nothing.
- `zv1l_unprotect()` parses `/proc/self/maps` to record exact original page permissions and **returns `-1` (hard abort)** if `/proc/self/maps` cannot be read or the target page is not found.
- Each of the 6 write steps (`shim`, `rect1`, `rect2`, `set_root`, `refresh`, `open_item`) is read back and compared byte-for-byte, followed by `__builtin___clear_cache()` and `zv1l_reprotect()`. Any failure rolls back all written steps in reverse order.

---

## 4. Old-glibc (2.11.2) Binary Compatibility

Modern `arm-linux-gnueabi-gcc` toolchains default to host glibc 2.34+ symbols (`pthread_create@GLIBC_2.34`, `__stat64_time64@GLIBC_2.34`), which fail to resolve on Sony CE Linux's glibc 2.11.2:

- `zv1l_exists()` uses `access(path, F_OK)` (`access@@GLIBC_2.4`) instead of `stat()`.
- `src/build_loader_v2.sh` links directly against user-supplied firmware `libpthread-2.11.2.so`, `libc-2.11.2.so`, and `ld-2.11.2.so` with `-Wl,--no-as-needed`, `-Wl,--no-undefined`, `-fvisibility=hidden`, `-mfloat-abi=soft`, and `-Wl,--build-id=none`.
- `src/verify_loader_symbols.py` parses `.gnu.version_r` and `--dyn-syms` offline to prove 100% of non-weak undefined symbols resolve against the firmware libraries with zero VFP/NEON instructions.
