# Stage 0–2 Installation, Rehearsal, and Rollback Runbook (Sony ZV-1 fw 2.01 CN)

English | [简体中文](RUNBOOK.zh-CN.md)

> [!CAUTION]
> **Verified ONLY on China mainland (CN) Sony ZV-1 firmware v2.01.**
> Do not execute on other regions or firmware versions. Never skip the Stage 1.4 `LD_BIND_NOW=1` rehearsal gate or the Stage 1.6 `.disable`-armed cold boot check.

## Camera Shell Ground Rules

1. **Always prefix external commands with `/bin/busybox `:** ZV-1 BusyBox lacks `od`, `tr`, and `df`, and shell builtins differ from desktop Linux.
2. **`/tmp` is flash-backed (`nflasha10`):** Always `rm -f` any temporary files under `/tmp` and run `/bin/busybox sync` immediately after use.
3. **`/setting/mode` exists and is empty in stock firmware:** **NEVER run `rmdir /setting/mode`** during rollback.
4. **Never chain unrelated `rm` commands** during rollback; remove `dmode` first, `sync`, verify, then remove `preload`.

---

## Stage 0: Read-Only Baseline Verification

Confirm your camera's stock library SHA-256 hashes match [HASHES.md](HASHES.md) before writing anything:

```sh
/bin/busybox sha256sum /usr/lib/libtestcmd.so /usr/lib/viewUnified2.so /usr/lib/libObj.so /usr/lib/CautionConfig.so /usr/lib/viewUnified4.so
```

All 5 full 64-character SHA-256 digests must match [HASHES.md](HASHES.md). If any digest differs, **STOP**. Your firmware does not match this layout.

---

## Stage 1 (Part A): Zero-Risk Staging (Before Arming `preload` / `dmode`)

### 1.0 Pre-write TOCTOU Check & `/setting` Entry Count
```sh
/bin/busybox sha256sum /usr/lib/libtestcmd.so
/bin/busybox ls -la /setting /setting/mode /etc/ld.so.preload 2>&1
/bin/busybox ls -la /setting | /bin/busybox wc -l
```
Expected: `libtestcmd.so` matches baseline; `/setting` has no leftover loader files and entry count is well below 512; `/setting/mode` is empty; `/etc/ld.so.preload` does not exist.

### 1.1 Create the 0-Byte Kill Switch (`.disable`) First
```sh
: > /setting/.zv1_mlv2_loader.disable.tmp && /bin/busybox sync && /bin/busybox mv /setting/.zv1_mlv2_loader.disable.tmp /setting/zv1_mlv2_loader.disable && /bin/busybox sync && /bin/busybox ls -l /setting/zv1_mlv2_loader.disable
```
Expected: `/setting/zv1_mlv2_loader.disable` exists with size `0`.

### 1.2 Stage `/setting/mlv2_pkg/` and `/setting/zv1_mlv2_loader.so`
1. Create directories in camera shell:
   ```sh
   /bin/busybox mkdir -p /setting/mlv2_pkg/boot-mod-loader /setting/mlv2_pkg/mods && /bin/busybox sync
   ```
2. Press `Ctrl+C` to return to the `pmca-console` `>` prompt and push to temporary filenames:
   ```text
   push mlv2.req /setting/mlv2_pkg/boot-mod-loader/.mlv2.req.tmp
   push core.bin /setting/mlv2_pkg/boot-mod-loader/.core.bin.tmp
   push ZV1Hello.mod /setting/mlv2_pkg/mods/.ZV1Hello.mod.tmp
   push zv1_mlv2_loader.so /setting/.zv1_mlv2_loader.so.tmp
   ```
3. Re-enter `shell` and verify all 4 full 64-char SHA-256 digests and `.so` byte size (`17816`, matching [HASHES.md](HASHES.md)):
   ```sh
   /bin/busybox sha256sum /setting/mlv2_pkg/boot-mod-loader/.mlv2.req.tmp /setting/mlv2_pkg/boot-mod-loader/.core.bin.tmp /setting/mlv2_pkg/mods/.ZV1Hello.mod.tmp /setting/.zv1_mlv2_loader.so.tmp
   /bin/busybox wc -c /setting/.zv1_mlv2_loader.so.tmp
   ```
4. Only after all 4 hashes match [HASHES.md](HASHES.md), atomically rename and re-verify:
   ```sh
   (/bin/busybox chmod 755 /setting/.zv1_mlv2_loader.so.tmp || true) && /bin/busybox sync && \
   /bin/busybox mv /setting/mlv2_pkg/boot-mod-loader/.mlv2.req.tmp /setting/mlv2_pkg/boot-mod-loader/mlv2.req && \
   /bin/busybox mv /setting/mlv2_pkg/boot-mod-loader/.core.bin.tmp /setting/mlv2_pkg/boot-mod-loader/core.bin && \
   /bin/busybox mv /setting/mlv2_pkg/mods/.ZV1Hello.mod.tmp /setting/mlv2_pkg/mods/ZV1Hello.mod && \
   /bin/busybox mv /setting/.zv1_mlv2_loader.so.tmp /setting/zv1_mlv2_loader.so && /bin/busybox sync
   /bin/busybox sha256sum /setting/mlv2_pkg/boot-mod-loader/mlv2.req /setting/mlv2_pkg/boot-mod-loader/core.bin /setting/mlv2_pkg/mods/ZV1Hello.mod /setting/zv1_mlv2_loader.so
   ```

### 1.3 Unarmed Cold-Boot Check
Pull the battery for `>= 30 s`, boot normally, and connect PMCA **without pressing MENU** (this also confirms PMCA works without entering MENU). Verify `.disable` (0 B), `.so` hash, and that `/setting/mode` is still empty.

### 1.4 Mandatory `LD_BIND_NOW=1` Rehearsal Gate
**Do NOT proceed to Stage 1.5 unless every check below passes:**
```sh
LD_PRELOAD=/nonexistent_test.so /bin/busybox true 2>/tmp/rehearsal.err
/bin/busybox cat /tmp/rehearsal.err
LD_BIND_NOW=1 LD_PRELOAD=/setting/zv1_mlv2_loader.so /bin/busybox true 2>/tmp/rehearsal.err
echo "exit1=$?"
/bin/busybox wc -c /tmp/rehearsal.err
/bin/busybox cat /tmp/rehearsal.err
LD_BIND_NOW=1 LD_PRELOAD=/setting/zv1_mlv2_loader.so /bin/busybox ls /setting >/dev/null 2>/tmp/rehearsal.err
echo "exit2=$?"
/bin/busybox wc -c /tmp/rehearsal.err
/bin/busybox cat /tmp/rehearsal.err
/bin/busybox rm -f /tmp/rehearsal.err && /bin/busybox sync
/bin/busybox ls -la /setting/zv1_mlv2_loader.fails 2>&1
```
Pass criteria:
- Negative control prints `cannot be preloaded`.
- Both formal rehearsals return `exit=0` and `0` bytes stderr.
- `/setting/zv1_mlv2_loader.fails` does not exist.

---

## Stage 1 (Part B): Arming the Entry Point (Dual Confirmation)

### 1.5a Write `/setting/mode/preload` (27 B, No Trailing Newline)
Writing `preload` alone does not activate `LD_PRELOAD` until `dmode` is written.
```sh
printf '/setting/zv1_mlv2_loader.so' > /setting/mode/.preload.tmp && (/bin/busybox chmod 644 /setting/mode/.preload.tmp || true) && /bin/busybox sync && /bin/busybox mv /setting/mode/.preload.tmp /setting/mode/preload && /bin/busybox sync
/bin/busybox xxd -p /setting/mode/preload
/bin/busybox wc -c /setting/mode/preload
[ "$(/bin/busybox cat /setting/mode/preload)" = "/setting/zv1_mlv2_loader.so" ] && echo PRELOAD-OK
```
Pass criteria:
- `xxd -p` = `2f73657474696e672f7a76315f6d6c76325f6c6f616465722e736f`
- `wc -c` = `27`
- `PRELOAD-OK`

### 1.5b-pre Final Pre-Arming Verification
```sh
/bin/busybox ls -l /setting/zv1_mlv2_loader.disable
/bin/busybox sha256sum /setting/zv1_mlv2_loader.so
```
Confirm `.disable` is still present (`0` bytes) and `.so` matches the expected full 64-char SHA-256.

### 1.5b [High-Risk Gate, Confirmation #1] Write `/setting/mode/dmode` (2 B `3p`, No Newline)
```sh
printf '3p' > /setting/mode/.dmode.tmp && (/bin/busybox chmod 644 /setting/mode/.dmode.tmp || true) && /bin/busybox sync && /bin/busybox mv /setting/mode/.dmode.tmp /setting/mode/dmode && /bin/busybox sync
/bin/busybox xxd -p /setting/mode/dmode
/bin/busybox wc -c /setting/mode/dmode
/bin/busybox ls -la /setting/mode/
```
Pass criteria:
- `xxd -p` = `3370` (must NOT contain `0a` or `0d`)
- `wc -c` = `2`
- `/setting/mode/` contains only `dmode` and `preload`

If ANY byte is wrong, **DO NOT reboot**. Run the emergency abort immediately:
```sh
/bin/busybox rm -f /setting/mode/dmode /setting/mode/.dmode.tmp && /bin/busybox sync && /bin/busybox rm -f /setting/mode/preload /setting/mode/.preload.tmp && /bin/busybox sync && /bin/busybox ls -la /setting/mode/
```

### 1.6 First Armed Cold Boot with `.disable` Present
1. Pull battery `>= 30 s`, power on, wait `135–150 s` without pressing MENU, then connect PMCA:
   ```sh
   for p in /proc/[0-9]*; do if [ "$(/bin/busybox cat $p/comm 2>/dev/null)" = "im.elf" ]; then echo "=== IM_PID=${p#/proc/} ==="; /bin/busybox grep libtestcmd $p/maps; /bin/busybox grep zv1_mlv2 $p/maps; fi; done
   /bin/busybox ls -la /setting/zv1_mlv2_loader.fails /tmp_bt/mlv2 2>&1
   ```
2. Using the reported `<IM_PID>` and `libtestcmd.so` base address, compute `<base_dec>` and `<blk_dec> = (base_dec + 0x2800) / 2048` on your PC, then verify the ELF header and untouched all-zero cave:
   ```sh
   /bin/busybox dd if=/proc/<IM_PID>/mem of=/tmp/pos.bin bs=1 skip=<base_dec> count=4
   /bin/busybox xxd -p /tmp/pos.bin
   /bin/busybox wc -c /tmp/pos.bin
   /bin/busybox dd if=/proc/<IM_PID>/mem of=/tmp/cave.bin bs=2048 skip=<blk_dec> count=1
   /bin/busybox wc -c /tmp/cave.bin
   /bin/busybox sha256sum /tmp/cave.bin
   /bin/busybox rm -f /tmp/pos.bin /tmp/cave.bin && /bin/busybox sync
   ```
Pass criteria (all 5 required):
- `im.elf` maps show `/setting/zv1_mlv2_loader.so` (`r-xp`/`r--p`/`rw-p`)
- `/setting/zv1_mlv2_loader.fails` does not exist
- `/tmp_bt/mlv2` does not exist
- `pos.bin` = `7f454c46` (4 B)
- `cave.bin` = `e5a00aa9991ac8a5ee3109844d84a55583bd20572ad3ffcd42792f3c36b183ad` (2048 B all-zero)

### 1.7 [Confirmation #2] Remove `.disable` to Activate
```sh
/bin/busybox rm -f /setting/zv1_mlv2_loader.disable && /bin/busybox sync && /bin/busybox ls -la /setting/zv1_mlv2_loader.disable 2>&1
```

**Manual Circuit-Breaker Discipline**:
- Pull battery `>= 30 s`, power on, wait `135–150 s` idle, then press `MENU` once (within `~170 s` so it falls inside the Phase 9b 180 s watch window).
- **If the screen blacks out or reboots on first MENU press**: immediately pull battery `>= 30 s`, power back on, **do NOT press MENU**, connect PMCA over USB, and recreate the 0-byte `/setting/zv1_mlv2_loader.disable` kill switch.

---

## Stage 2: On-Camera Acceptance

1. **Boot & Log Proof**:
   ```sh
   /bin/busybox sha256sum /tmp_bt/mlv2/core.bin
   /bin/busybox ls -la /tmp_bt/mlv2 /tmp_bt/mods /setting/zv1_mlv2_loader.fails
   /bin/busybox cat /tmp_bt/mlv2/loader.log
   ```
   Expected: `core.bin` matches [HASHES.md](HASHES.md); `sd-managed` and `ZV1Hello.mod` exist; `loader.log` shows `loader installed c050b2fb` (Rev 2 shim FNV; `51283615` on Rev 1), `loader alive fff76e38`, `loader active fff76e38`; `.fails` is 2 bytes (`0\n`).
2. **Plugin Smoke Test (`ZV1Hello.mod`)**: Open MENU -> **Mods** tab -> toggle **ZV1 Loader Test** ON and OFF -> verify `/tmp_bt/mods/zv1_hello.log` records `ZV1_HELLO on` and `ZV1_HELLO off`.
3. **Disable Paths**: Confirm re-adding 0-byte `.disable` suppresses activation; renaming `/setting/mlv2_pkg` to `/setting/mlv2_pkg.off` silently skips activation without incrementing `.fails`.

---

## Rollback A (Complete Uninstall) & Rollback B (Temporary Disable)

### Rollback B: Temporary Disable (Fastest)
```sh
: > /setting/.zv1_mlv2_loader.disable.tmp && /bin/busybox sync && /bin/busybox mv /setting/.zv1_mlv2_loader.disable.tmp /setting/zv1_mlv2_loader.disable && /bin/busybox sync
```
Pull battery `>= 30 s` and cold boot.

### Rollback A: Full Removal to 100% Stock
**Follow the exact order below. NEVER merge `rm` lines and NEVER run `rmdir /setting/mode`:**
```sh
/bin/busybox rm -f /setting/mode/dmode /setting/mode/.dmode.tmp && /bin/busybox sync && /bin/busybox ls -la /setting/mode/dmode 2>&1
/bin/busybox rm -f /setting/mode/preload /setting/mode/.preload.tmp && /bin/busybox sync && /bin/busybox ls -la /setting/mode/ 2>&1
/bin/busybox rm -f /setting/zv1_mlv2_loader.so /setting/.zv1_mlv2_loader.so.tmp /setting/zv1_mlv2_loader.disable /setting/.zv1_mlv2_loader.disable.tmp /setting/zv1_mlv2_loader.fails
/bin/busybox rm -rf /setting/mlv2_pkg /setting/mlv2_pkg.off && /bin/busybox sync
/bin/busybox ls -la /setting /setting/mode
```
Pull battery `>= 30 s` and cold boot. Verify `/setting/mode` is empty, `im.elf` maps no longer contain `zv1_mlv2_loader.so`, and the Mods tab is gone.
