# zv1-mod-loader

[English](README.md) | 简体中文

面向 **Sony ZV-1（固件 v2.01）** 的 Fail-Closed `LD_PRELOAD` 自启送达加载器，用于在 `im.elf` 启动后加载 **Mod Loader v2 (MLv2)**。

加载器通过原厂 `/setting/mode/dmode`（`3p`）与 `/setting/mode/preload` 机制仅注入 `im.elf`，等待 `libtestcmd.so` 与 `viewUnified2.so` 映射就绪，校验内钉的 SHA-256 与 FNV-1a 指纹后，将 `core.bin` 与 `.mod` 插件暂存至 `/tmp_bt` 并在进程内完成重定位安装。

> [!CAUTION]
> **机型与固件范围声明**
> 本项目**仅在国行（CN）Sony ZV-1 固件 v2.01 实机验证**。
> **其他地区版本、其他固件版本或其他机型请勿盲刷，风险自担。** 修改 `/setting/mode/dmode` 与 `/setting/mode/preload` 若导致 `im.elf` 无法加载，将导致相机无法开机且无法连接 PMCA。

---

## 致谢与合规声明

- 本项目基于 **[AlphaPrism-dev/prism-loader](https://github.com/AlphaPrism-dev/prism-loader)**（`Copyright (c) 2026 ivica00`，维护者 `@doughn0`）的 Mod Loader v2 架构、`ML2Q` 请求格式、重定位规则、`ShimState` / `core.bin` 协议及 SMOD v2 插件规范构建。
- 采用 **MIT License** 开源，完整上游版权声明与许可原文见 [LICENSE](LICENSE) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- **本仓库不包含任何 Sony 原厂库、固件镜像、反编译输出或编译好的二进制产物**。交叉编译时请从你自己的相机提取 `libc-2.11.2.so`、`libpthread-2.11.2.so` 与 `ld-2.11.2.so`。

---

## 安全边界与保护机制

1. **进程门控**：构造函数先读 `/proc/self/comm`，非 `im.elf` 进程立即返回，不建线程、不碰 `/setting`。
2. **逃生开关（`.disable`）**：存在 `/setting/zv1_mlv2_loader.disable` 时立即退出。武装 `dmode` 前务必先落盘 0 字节 `.disable`。
3. **3 次原地熔断（`.fails`）**：
   - 写内存前先将 `fails + 1` 写入 `/setting/zv1_mlv2_loader.fails`；采用**不带 `O_TRUNC` 的固定 2 字节原地覆写**（`zv1l_write_inplace`），避免在单 FAT 表的 FAT12（`/setting`, `nfats=1`）上反复修改分配表。
   - 若计数落盘失败，直接拒装且不改内存；达到 3 次后彻底停用，需手动删除 `.fails` 恢复。
4. **双阶段实证监听（Phase 9a / 9b）**：
   - **Phase 9a（0–20 秒）**：维持 `fails + 1` 武装，监听 `ShimState`（`M2SH` + 钉死的 `core.bin` FNV-1a `expected_core_fnv`）。存活满 20 秒未崩溃则恢复开机前计数，保证日常只拍照不开菜单不会误锁。
   - **Phase 9b（20–180 秒）**：继续监听首次按 MENU；一旦出现有效非零 slot 指针，立刻重臂 `fails + 1`，待 `M2SH` 与 `expected_core_fnv` 全部实证后清零为 `0\n`。
5. **Fail-Closed 状态机与指纹钉死**：
   - 编译期钉死 `mlv2.req` 与 `core.bin` 的 SHA-256 及 `core.bin` header+12 FNV-1a（`ZV1_PIN_CORE_FNV`）。
   - 写入前校验 `libtestcmd.so` 页尾洞（`+0x2800`）全零、三个 `viewUnified2.so` 钩子位点为原厂字节；每步写后回读，任何失败逆序全量回滚。
   - `zv1l_unprotect()` 在 `/proc/self/maps` 读取或查页失败时硬拒绝；编译启用 `-fvisibility=hidden`（零导出符号）与 `-mfloat-abi=soft`（零 VFP/NEON）。
6. **无闪存驻留补丁与完整回滚**：
   - 补丁仅活在 RAM 与 `/tmp_bt` tmpfs 中；删除 `dmode`、`preload` 与加载器文件后拔电池 `>= 30 s` 冷启动即 100% 恢复原厂态（**严禁 `rmdir /setting/mode`**）。

---

## 可复现构建与宿主机测试

```bash
./src/build_loader_v2.sh /path/to/mlv2-build ./out /path/to/fwlib
./out/test_zv1_loader_host /path/to/mlv2-build
python3 src/verify_loader_dump.py /path/to/mlv2-build /path/to/mlv2-build
```

- 符号校验（`verify_loader_symbols.py`）：31/31 真机 glibc 2.11.2 符号通过，0 失败。
- 宿主机单测（`test_zv1_loader_host`）：18/18 项全部通过。
- 重定位独立复算（`verify_loader_dump.py`）：逐字节一致。

---

## 文档导航

- [docs/DESIGN.md](docs/DESIGN.md) — 架构与 Fail-Closed 设计说明（英文）
- [docs/RUNBOOK.zh-CN.md](docs/RUNBOOK.zh-CN.md) / [docs/RUNBOOK.md](docs/RUNBOOK.md) — 阶段 0–2 实机操作手册、`LD_BIND_NOW=1` 预演门与回滚 A/B
- [docs/HASHES.md](docs/HASHES.md) — 预期 SHA-256 哈希清单（不含原厂二进制）
- [docs/HARDWARE-VERIFICATION.md](docs/HARDWARE-VERIFICATION.md) — 脱敏后的国行 ZV-1 v2.01 实机验收证据链

## 内置 MIT 插件

- [`mods/wifisync/`](mods/wifisync/README.md) — **WiFiSync ZV-1 (v6)**：纯原厂 Wi-Fi HTTP 照片/RAW/MP4 视频浏览下载、`.mod` 网页管理与加盐 SHA-256 密码保护插件（MIT，基于 AlphaPrism WiFiSync 适配）。
