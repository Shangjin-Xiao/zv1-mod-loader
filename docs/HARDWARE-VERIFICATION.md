# Hardware Verification Evidence (Sony ZV-1 CN, Firmware v2.01)

This document summarizes the sanitized offline and on-camera verification chain on a **China mainland (CN) Sony ZV-1 running firmware v2.01**. Sections 1 and 2 record the initial Revision 1 bring-up (`17,788` bytes, SHA-256 `5a0c3e7e9dc86276131883dfc4093c7644ca88014c1a40cf57f25944c63b9f78`); Section 3 records the current Revision 2 build (`17,816` bytes, SHA-256 `21cb41e672050b3306387aa3c70c1cd3b55643339c42fa185b587a6c1b751cab`, matching [HASHES.md](HASHES.md)) with the Mods tab-bar vertical-line fix.

## 1. Offline Verification

| Check | Result | Details |
|---|---|---|
| Reproducible build | **PASS** | Two independent builds produced byte-identical `17,788`-byte `.so` (`5a0c3e7e...`) |
| `verify_loader_symbols.py` | **PASS** | `34 undefined, 31 version-verified OK, 3 weak-unversioned, 0 failures` against camera glibc 2.11.2 (`libpthread.so.0`, `libc.so.6`, `ld-linux.so.3`) |
| Float ABI & visibility | **PASS** | `-mfloat-abi=soft` (zero VFP/NEON), `-fvisibility=hidden` (zero exported dynamic symbols) |
| `test_zv1_loader_host` | **PASS** | 18/18 hermetic host test cases passed (gate, fail-closed, rollback, `expected_core_fnv` regression, Phase 9a/9b, in-place 2-byte `.fails` inode/size preservation) |
| `verify_loader_dump.py` | **PASS** | Guard-equivalent relocated shim, 3 hook branches, and 2 rect slots verified byte-for-byte |

## 2. On-Camera Verification Chain

### Stage 1.4: `LD_BIND_NOW=1` Rehearsal Gate
- Negative control (`LD_PRELOAD=/nonexistent_test.so`): produced `ERROR: ld.so: object '/nonexistent_test.so' from LD_PRELOAD cannot be preloaded: ignored.`
- Formal rehearsal #1 (`LD_BIND_NOW=1 LD_PRELOAD=/setting/zv1_mlv2_loader.so /bin/busybox true`): `exit1=0`, `0` bytes stderr.
- Formal rehearsal #2 (`LD_BIND_NOW=1 LD_PRELOAD=/setting/zv1_mlv2_loader.so /bin/busybox ls /setting`): `exit2=0`, `0` bytes stderr.
- `/setting/zv1_mlv2_loader.fails`: absent.

### Stage 1.6: First Armed Cold Boot with `.disable` Present
- `im.elf` mapped `/setting/zv1_mlv2_loader.so` (`r-xp`, `r--p`, `rw-p`).
- PMCA connected normally over USB without pressing MENU.
- `/setting/zv1_mlv2_loader.fails`: absent; `/tmp_bt/mlv2`: absent.
- `libtestcmd.so` base header readback: `7f454c46` (4 B).
- `libtestcmd.so+0x2800` cave readback (2,048 B): `e5a00aa9991ac8a5ee3109844d84a55583bd20572ad3ffcd42792f3c36b183ad` (all zero, untouched).

### Stage 1.7 and Stage 2: Active Cold Boot and Plugin Smoke Test
- `/tmp_bt/mlv2/core.bin` staged SHA-256: `421beea609a9a8ccc7c2fff6350339efe4cc182e5d717a37164794861e7ab414`.
- `/tmp_bt/mlv2/sd-managed` and `/tmp_bt/mods/ZV1Hello.mod` present.
- `/tmp_bt/mlv2/loader.log` (sanitized full 3-stage proof):
  ```text
  loader installed 51283615
  loader alive fff76e38
  loader active fff76e38
  ```
- `/setting/zv1_mlv2_loader.fails`: `2` bytes (`0\n`).
- Camera MENU displayed the **Mods** tab containing **ZV1 Loader Test**; toggling ON then OFF wrote `/tmp_bt/mods/zv1_hello.log`:
  ```text
  ZV1_HELLO on
  ZV1_HELLO off
  ```
- All 5 stock system libraries remained unchanged on flash; shooting, playback, and menu navigation operated with zero regressions.

## 3. Revision 2: Mods Tab-Bar Vertical-Line Fix (Hardware-Verified)

- **Root Cause**: The initial ZV-1 shim (`shim+0x2c0`, FNV `0x51283615`) called `Widget::setMode(menu + 0x8690, 3)` instead of the ZV-1 tab-bar icon widget offset `menu + 0x097C`, causing stray vertical-line artifacts to appear across the top MENU tab bar when switching tabs.
- **Fix**: Patched `shim+0x2c0` to target `menu + 0x097C` (`mlv2.req`, `1,144` bytes, SHA-256 `cc1f157fc70c44bba976d6d448200f1637dce399983d0c49c01e2a62e6dbe797`, shim FNV `0xc050b2fb`) and rebuilt `zv1_mlv2_loader.so` (`17,816` bytes, SHA-256 `21cb41e672050b3306387aa3c70c1cd3b55643339c42fa185b587a6c1b751cab`) with updated `ZV1_PIN_REQ_SHA256`.
- **Offline Verification**:
  - `arm-linux-gnueabi-objdump` confirmed exact Thumb-2 `menu + 0x097C` calculation at `shim+0x2c0`.
  - `verify_loader_symbols.py`: `38 undefined, 35 version-verified OK, 3 weak-unversioned, 0 failures`.
  - `test_zv1_loader_host`: **ALL PASSED**.
- **On-Camera Verification**: Atomic `.new` -> SHA-256 -> `mv` replacement on Sony ZV-1 CN fw 2.01; cold reboot and full MENU tab-bar traversal (including the Mods tab) confirmed all stray vertical lines are completely eliminated.
