# 阶段 0–2 实机安装、预演与回滚操作手册（Sony ZV-1 国行固件 v2.01）

[English](RUNBOOK.md) | 简体中文

> [!CAUTION]
> **仅在国行（CN）Sony ZV-1 固件 v2.01 实机验证。**
> 其他地区或固件版本请勿盲刷。严禁跳过阶段 1.4 的 `LD_BIND_NOW=1` 预演门或阶段 1.6 的带 `.disable` 首次冷启动核验。

## 实机 Shell 铁律

1. **所有外部命令统一加 `/bin/busybox ` 前缀**：ZV-1 真机 BusyBox 无 `od`、`tr`、`df`。
2. **`/tmp` 实为闪存（`nflasha10`）**：临时文件用完必须立即 `rm -f` 并执行 `/bin/busybox sync`。
3. **`/setting/mode` 原厂基线存在且为空**：回滚 A 时**严禁执行 `rmdir /setting/mode`**。
4. **回滚严禁合并 `rm`**：必须先删 `dmode` + `sync` + 核对，再删 `preload`。

---

## 阶段 0：只读基线核验

写任何文件前，先核对 5 个系统库完整 64 位 SHA-256（与 [HASHES.md](HASHES.md) 逐字一致）：

```sh
/bin/busybox sha256sum /usr/lib/libtestcmd.so /usr/lib/viewUnified2.so /usr/lib/libObj.so /usr/lib/CautionConfig.so /usr/lib/viewUnified4.so
```

若任一哈希不一致，**立刻停手**，当前固件与本偏移表不匹配。

---

## 阶段 1 前半段（零变砖风险：未写 `preload` / `dmode`）

### 1.0 写前 TOCTOU 复核与 `/setting` 目录项确认
```sh
/bin/busybox sha256sum /usr/lib/libtestcmd.so
/bin/busybox ls -la /setting /setting/mode /etc/ld.so.preload 2>&1
/bin/busybox ls -la /setting | /bin/busybox wc -l
```
期望：`libtestcmd.so` 命中基线；`/setting` 无旧残留且目录项远低于 512；`/setting/mode` 为空；`/etc/ld.so.preload` 不存在。

### 1.1 先落盘 0 字节逃生开关 `.disable`
```sh
: > /setting/.zv1_mlv2_loader.disable.tmp && /bin/busybox sync && /bin/busybox mv /setting/.zv1_mlv2_loader.disable.tmp /setting/zv1_mlv2_loader.disable && /bin/busybox sync && /bin/busybox ls -l /setting/zv1_mlv2_loader.disable
```
期望：存在，大小 `0`。

### 1.2 部署 `/setting/mlv2_pkg/` 与 `/setting/zv1_mlv2_loader.so`
1. 相机 `shell` 建目录：
   ```sh
   /bin/busybox mkdir -p /setting/mlv2_pkg/boot-mod-loader /setting/mlv2_pkg/mods && /bin/busybox sync
   ```
2. 按 `Ctrl+C` 退回 `pmca-console` `>` 提示符，用 `push` 传至临时名：
   ```text
   push mlv2.req /setting/mlv2_pkg/boot-mod-loader/.mlv2.req.tmp
   push core.bin /setting/mlv2_pkg/boot-mod-loader/.core.bin.tmp
   push ZV1Hello.mod /setting/mlv2_pkg/mods/.ZV1Hello.mod.tmp
   push zv1_mlv2_loader.so /setting/.zv1_mlv2_loader.so.tmp
   ```
3. 重新 `shell`，核对四项完整 64 位 SHA-256 及 `.so` 字节数（`17816`，与 [HASHES.md](HASHES.md) 一致）：
   ```sh
   /bin/busybox sha256sum /setting/mlv2_pkg/boot-mod-loader/.mlv2.req.tmp /setting/mlv2_pkg/boot-mod-loader/.core.bin.tmp /setting/mlv2_pkg/mods/.ZV1Hello.mod.tmp /setting/.zv1_mlv2_loader.so.tmp
   /bin/busybox wc -c /setting/.zv1_mlv2_loader.so.tmp
   ```
4. 四项全部命中 [HASHES.md](HASHES.md) 后原子改名并二次复核：
   ```sh
   (/bin/busybox chmod 755 /setting/.zv1_mlv2_loader.so.tmp || true) && /bin/busybox sync && \
   /bin/busybox mv /setting/mlv2_pkg/boot-mod-loader/.mlv2.req.tmp /setting/mlv2_pkg/boot-mod-loader/mlv2.req && \
   /bin/busybox mv /setting/mlv2_pkg/boot-mod-loader/.core.bin.tmp /setting/mlv2_pkg/boot-mod-loader/core.bin && \
   /bin/busybox mv /setting/mlv2_pkg/mods/.ZV1Hello.mod.tmp /setting/mlv2_pkg/mods/ZV1Hello.mod && \
   /bin/busybox mv /setting/.zv1_mlv2_loader.so.tmp /setting/zv1_mlv2_loader.so && /bin/busybox sync
   /bin/busybox sha256sum /setting/mlv2_pkg/boot-mod-loader/mlv2.req /setting/mlv2_pkg/boot-mod-loader/core.bin /setting/mlv2_pkg/mods/ZV1Hello.mod /setting/zv1_mlv2_loader.so
   ```

### 1.3 未武装冷启动预检
拔电池 `>= 30 s` → 冷启动，**不按 MENU 直接插 USB 连 PMCA**（顺带确认不开菜单即可连 PMCA）。复核 `.disable`（0 B）、`.so` 哈希、`/setting/mode` 仍为空。

### 1.4 局部 `LD_BIND_NOW=1` 预演门（不过严禁进入 1.5！）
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
硬判据：阴性对照含 `cannot be preloaded`；两次正式预演 `exit=0`、`0` 字节 stderr；`.fails` 不存在。

---

## 阶段 1 后半段（武装入口，5a / 5b 双确认）

### 1.5a 先写 `/setting/mode/preload`（27 B，无换行）
单独写 `preload` 不会触发加载，仍处于安全态。
```sh
printf '/setting/zv1_mlv2_loader.so' > /setting/mode/.preload.tmp && (/bin/busybox chmod 644 /setting/mode/.preload.tmp || true) && /bin/busybox sync && /bin/busybox mv /setting/mode/.preload.tmp /setting/mode/preload && /bin/busybox sync
/bin/busybox xxd -p /setting/mode/preload
/bin/busybox wc -c /setting/mode/preload
[ "$(/bin/busybox cat /setting/mode/preload)" = "/setting/zv1_mlv2_loader.so" ] && echo PRELOAD-OK
```
硬判据：`2f73657474696e672f7a76315f6d6c76325f6c6f616465722e736f`、`27`、`PRELOAD-OK`。

### 1.5b-pre 写 `dmode` 前最终现场复核
```sh
/bin/busybox ls -l /setting/zv1_mlv2_loader.disable
/bin/busybox sha256sum /setting/zv1_mlv2_loader.so
```
确认 `.disable` 仍在且为 `0` 字节、`.so` 完整哈希无误。

### 1.5b 【高危转折点 / 确认 #1】写 `/setting/mode/dmode`（2 B `3p`，无换行）
```sh
printf '3p' > /setting/mode/.dmode.tmp && (/bin/busybox chmod 644 /setting/mode/.dmode.tmp || true) && /bin/busybox sync && /bin/busybox mv /setting/mode/.dmode.tmp /setting/mode/dmode && /bin/busybox sync
/bin/busybox xxd -p /setting/mode/dmode
/bin/busybox wc -c /setting/mode/dmode
/bin/busybox ls -la /setting/mode/
```
硬判据：`3370`（绝不能含 `0a` 或 `0d`）、`2`、`/setting/mode/` 仅含 `dmode` 与 `preload`。若有任何字节不符，**严禁重启**，立即执行应急停手：
```sh
/bin/busybox rm -f /setting/mode/dmode /setting/mode/.dmode.tmp && /bin/busybox sync && /bin/busybox rm -f /setting/mode/preload /setting/mode/.preload.tmp && /bin/busybox sync && /bin/busybox ls -la /setting/mode/
```

### 1.6 带 `.disable` 标记的首次武装冷启动核验
1. 拔电池 `>= 30 s` → 开机画面后静默等 `135–150 s` → 不按 MENU 直接连 PMCA：
   ```sh
   for p in /proc/[0-9]*; do if [ "$(/bin/busybox cat $p/comm 2>/dev/null)" = "im.elf" ]; then echo "=== IM_PID=${p#/proc/} ==="; /bin/busybox grep libtestcmd $p/maps; /bin/busybox grep zv1_mlv2 $p/maps; fi; done
   /bin/busybox ls -la /setting/zv1_mlv2_loader.fails /tmp_bt/mlv2 2>&1
   ```
2. 按本次 `<IM_PID>` 与 `libtestcmd.so` 基址换算 `<base_dec>` 与 `<blk_dec> = (base_dec + 0x2800) / 2048`，直读核验 ELF 头与全零洞：
   ```sh
   /bin/busybox dd if=/proc/<IM_PID>/mem of=/tmp/pos.bin bs=1 skip=<base_dec> count=4
   /bin/busybox xxd -p /tmp/pos.bin
   /bin/busybox wc -c /tmp/pos.bin
   /bin/busybox dd if=/proc/<IM_PID>/mem of=/tmp/cave.bin bs=2048 skip=<blk_dec> count=1
   /bin/busybox wc -c /tmp/cave.bin
   /bin/busybox sha256sum /tmp/cave.bin
   /bin/busybox rm -f /tmp/pos.bin /tmp/cave.bin && /bin/busybox sync
   ```
5 项硬判据全中：`maps` 含 `/setting/zv1_mlv2_loader.so`、`.fails` 不存在、`/tmp_bt/mlv2` 不存在、`pos.bin` == `7f454c46`、`cave.bin` == `e5a00aa9991ac8a5ee3109844d84a55583bd20572ad3ffcd42792f3c36b183ad`。

### 1.7 【确认 #2】删除 `.disable` 正式激活
```sh
/bin/busybox rm -f /setting/zv1_mlv2_loader.disable && /bin/busybox sync && /bin/busybox ls -la /setting/zv1_mlv2_loader.disable 2>&1
```
**人工熔断纪律**：
- 拔电池 `>= 30 s` 冷启动，静默等 `135–150 s`，并在约 `170 s` 内按一次 `MENU`（落入 Phase 9b 180 秒监听窗）。
- **若首次按 MENU 瞬间黑屏或重启**：立刻拔电池 `>= 30 s`，冷启动后**千万不要按 MENU**，直接连 PMCA 放回 0 B `/setting/zv1_mlv2_loader.disable`。

---

## 阶段 2：实机验收

1. **自启日志与暂存核验**：`/tmp_bt/mlv2/core.bin` 哈希命中、`sd-managed` 与 `ZV1Hello.mod` 在位、`/tmp_bt/mlv2/loader.log` 见 `installed c050b2fb`（Rev 2 shim FNV；Rev 1 为 `51283615`）/ `alive fff76e38` / `active fff76e38`、`/setting/zv1_mlv2_loader.fails` 为 2 字节 `0\n`。
2. **插件实测**：MENU → **Mods** 页签 → 开关 **ZV1 Loader Test**，核验 `/tmp_bt/mods/zv1_hello.log` 写入 `ZV1_HELLO on` / `ZV1_HELLO off`。
3. **日常加装插件**：直接将 `.mod` 放入 `/setting/mlv2_pkg/mods/` 并 `sync` 后冷启动即可，不受格式化或更换 SD 卡影响。

---

## 回滚 A（完整卸载）与回滚 B（临时停用）

### 回滚 B：临时停用
```sh
: > /setting/.zv1_mlv2_loader.disable.tmp && /bin/busybox sync && /bin/busybox mv /setting/.zv1_mlv2_loader.disable.tmp /setting/zv1_mlv2_loader.disable && /bin/busybox sync
```
拔电池 `>= 30 s` 冷启动即可。

### 回滚 A：100% 恢复原厂态（严禁合并 `rm`，严禁 `rmdir /setting/mode`！）
```sh
/bin/busybox rm -f /setting/mode/dmode /setting/mode/.dmode.tmp && /bin/busybox sync && /bin/busybox ls -la /setting/mode/dmode 2>&1
/bin/busybox rm -f /setting/mode/preload /setting/mode/.preload.tmp && /bin/busybox sync && /bin/busybox ls -la /setting/mode/ 2>&1
/bin/busybox rm -f /setting/zv1_mlv2_loader.so /setting/.zv1_mlv2_loader.so.tmp /setting/zv1_mlv2_loader.disable /setting/.zv1_mlv2_loader.disable.tmp /setting/zv1_mlv2_loader.fails
/bin/busybox rm -rf /setting/mlv2_pkg /setting/mlv2_pkg.off && /bin/busybox sync
/bin/busybox ls -la /setting /setting/mode
```
拔电池 `>= 30 s` 冷启动即 100% 恢复原厂态。
