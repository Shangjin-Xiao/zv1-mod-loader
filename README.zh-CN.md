# zv1-mod-loader

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/Shangjin-Xiao/zv1-mod-loader?color=green)](https://github.com/Shangjin-Xiao/zv1-mod-loader/releases)
![Target: Sony ZV-1 (fw 2.01 CN)](https://img.shields.io/badge/Target-Sony%20ZV--1%20(fw%202.01%20CN)-black)
![Tests: 18 Loader + 70 WiFiSync](https://img.shields.io/badge/Tests-18%20Loader%20%2B%2070%20WiFiSync-brightgreen)

[English](README.md) | 简体中文

面向 **Sony ZV-1（国行固件 v2.01）** 的 Fail-Closed `LD_PRELOAD` 自启加载器，用于将 **Mod Loader v2 (MLv2)** 送达至 `im.elf` 进程，并随仓内置 **WiFiSync ZV-1 (v6)** 纯原厂 Wi-Fi HTTP 传图与 `.mod` 插件管理 Mod。

加载器通过原厂 `/setting/mode/dmode`（`3p`）与 `/setting/mode/preload` 机制仅注入 `im.elf`，等待 `libtestcmd.so` 与 `viewUnified2.so` 映射就绪，校验编译期钉死的 SHA-256 与 FNV-1a 指纹，将 `core.bin` 与 `.mod` 插件暂存至 `/tmp_bt`，并在纯内存中完成重定位与菜单挂钩。

![Sony ZV-1 Mods 页签实拍](docs/zv1-mods-tab.jpg)

> [!CAUTION]
> **机型与固件范围声明**
> 本项目**仅在国行（CN）Sony ZV-1 固件 v2.01 实机验证**。
> 请勿在其他地区版本、其他固件版本或其他索尼机型上盲刷。修改 `/setting/mode/dmode` 与 `/setting/mode/preload` 若导致 `im.elf` 无法加载共享库，相机将无法正常开机且无法连接 PMCA。使用风险自担，实机操作切勿跳过 [docs/RUNBOOK.zh-CN.md](docs/RUNBOOK.zh-CN.md) 中的 `LD_BIND_NOW=1` 预演门与带 `.disable` 首次冷启动核验。

## 包含内容

| 模块 | 目录 | 说明 |
|---|---|---|
| **MLv2 预加载器** | [`src/`](src/) | `17,816` 字节 ARMv7-A 软浮点共享库（`zv1_mlv2_loader.so`），内置进程门控、`.disable` 逃生开关、FAT12 安全的 3 次 `.fails` 熔断器、双阶段实证监听、18 项宿主机单测、离线 glibc 2.11.2 符号校验器及 `ZV1Hello.mod` 冒烟插件。 |
| **WiFiSync ZV-1 (v6)** | [`mods/wifisync/`](mods/wifisync/README.md) | 零固件 Hook 的 SMOD v2 纯原厂 Wi-Fi HTTP 服务端（`0.0.0.0:8765`，总内存 `738.3 KiB`），复用相机自带「发送到智能手机」5 GHz 热点。支持浏览器浏览下载 JPG / ARW RAW / XAVC S MP4 视频（含 HTTP `Range` 拖动播放）、网页管理 `.mod` 插件、加盐 SHA-256 密码保护，附带 70 项宿主机 TCP 端到端测试。 |
| **MenuTouchFull ZV-1 *(部分完成 / WIP)*** | [`mods/menutouchfull/`](mods/menutouchfull/README.md) | SMOD v2 + RLC1 全菜单、Fn 12 宫格、参数条与回放手势触屏插件（4 处 `libObj.so` 触控 Hook），附 26 项静态布局校验与 33 项 ARM Unicorn 仿真测试。**部分完成（Work in Progress）：** 可能存在错误或未覆盖界面。 |

## 安全边界与恢复机制

| 机制 | 行为说明 |
|---|---|
| **进程门控** | 构造函数先读 `/proc/self/comm`，非 `im.elf` 进程立即返回，不建线程、不碰 `/setting`。 |
| **逃生开关（`.disable`）** | 只要存在 `/setting/zv1_mlv2_loader.disable`，构造函数在创建工作线程前直接退出。武装 `dmode` 前务必先落盘 0 字节 `.disable`。 |
| **3 次原地熔断（`.fails`）** | 修改内存前先向 `/setting/zv1_mlv2_loader.fails` 写入 `fails + 1`。采用不带 `O_TRUNC` 的固定 2 字节原地覆写（`zv1l_write_inplace`），避免单 FAT 表 FAT12（`/setting`，`nfats=1`）频繁变更分配表。若落盘失败则直接拒装且不改内存；达到 3 次后永久停用，需手动删除 `.fails` 恢复。 |
| **双阶段实证监听（Phase 9a / 9b）** | **Phase 9a（0 至 20 秒）：** 保持 `fails + 1` 武装，等待 `ShimState`（`M2SH` 与钉死的 `expected_core_fnv`）。存活满 20 秒未崩溃则恢复开机前计数，保证日常拍照不开菜单不会误锁。**Phase 9b（20 至 180 秒）：** 继续监听首次按 MENU，发现有效非零 slot 指针立即重臂 `fails + 1`，待 `M2SH` 与 `expected_core_fnv` 全部验证后清零为 `0\n`。 |
| **Fail-Closed 指纹钉死与回滚** | 编译期钉死 `mlv2.req`、`core.bin` 的 SHA-256 及 `core.bin` header+12 FNV-1a。写入前校验 `libtestcmd.so+0x2800` 页尾洞全零且 3 处 `viewUnified2.so` 钩子位点均为原厂字节。每步写后逐字节回读，任意失败逆序全量回滚。读取 `/proc/self/maps` 失败直接硬拒绝。编译启用 `-fvisibility=hidden` 与 `-mfloat-abi=soft`。 |
| **无闪存驻留与 100% 恢复原厂** | 补丁仅驻留在 RAM（`im.elf` 内存映射与 `/tmp_bt` tmpfs）。删除 `/setting/mode/dmode`、`/setting/mode/preload` 与加载器文件后拔电池 `>= 30 s` 冷启动即可 100% 恢复原厂态。**严禁执行 `rmdir /setting/mode`**，原厂固件依赖该空目录存在。 |

## 内置插件：WiFiSync ZV-1 (v6)

[`mods/wifisync/`](mods/wifisync/README.md) 提供 **WiFiSync ZV-1 (v6)** 完整 MIT 源码。插件以零固件 Hook 模式运行（`SMOD v2`，`flags = 0x20`），直接复用相机自带「发送到智能手机」5 GHz Wi-Fi 热点，不触碰 GPIO、Wi-Fi 内核模块、蓝牙或休眠钩子。

- **照片、RAW 与 XAVC S 视频浏览下载：** 浏览器访问 `http://192.168.122.1:8765`，支持浏览下载 `DCIM/*.JPG`、`*.ARW` 与 `PRIVATE/M4ROOT/CLIP/*.MP4`，带原厂缩略图预览与 HTTP `Range` 视频流式播放。
- **网页端 `.mod` 插件管理：** 直接通过手机、平板或电脑浏览器上传（内置 SHA-256 与 SMOD v2 头部校验）和删除 `.mod` 文件。
- **密码保护与防爆破：** 首次访问引导设置密码，以加盐 SHA-256 原子写入 `ws_auth.cfg`（无 `O_TRUNC`），所有接口受 `HttpOnly; SameSite=Strict` 会话 Cookie 保护，连续输错 5 次锁定 30 秒（`429`）。忘记密码可在相机 `MENU > Mods > WiFiSync ZV-1 > 右键 > Web Password > Reset Password` 一键重置。

编译 ARM `.mod` 并运行 70 项宿主机 TCP 端到端测试：

```bash
cd mods/wifisync
python3 build_zv1_mod.py          # 生成 out_arm/WiFiSync_ZV1_v6.mod（总内存 738.3 KiB）
python3 test_wifisync_zv1_host.py # ALL 70 CHECKS PASSED
```

安装与使用详情见 [mods/wifisync/README.md](mods/wifisync/README.md)。

## 可复现构建与宿主机校验

### 前置依赖

- `arm-linux-gnueabi-gcc`、`arm-linux-gnueabi-readelf`、`arm-linux-gnueabi-strip`
- 宿主机 `gcc` 与 `python3`
- 已构建完成的 MLv2 ZV-1 目录（包含 `mlv2.req` 与 `core.bin`）
- 从你自己相机提取的固件 glibc 2.11.2 库：`libpthread-2.11.2.so`、`libc-2.11.2.so`、`ld-2.11.2.so`

### 编译与测试

```bash
./src/build_loader_v2.sh /path/to/mlv2-build ./out /path/to/fwlib
./out/test_zv1_loader_host /path/to/mlv2-build
python3 src/verify_loader_dump.py /path/to/mlv2-build /path/to/mlv2-build
```

对应 [docs/HASHES.md](docs/HASHES.md) 当前校验版本的预期输出：

- `verify_loader_symbols.py`：`35 version-verified OK, 3 weak-unversioned, 0 failures`（`ALL SYMBOL CHECKS PASSED`）
- `test_zv1_loader_host`：`ALL LOADER HOST TESTS PASSED`（18/18 项全部通过）
- `verify_loader_dump.py`：`LOADER DUMP CROSS-CHECK PASSED`（重定位逐字节一致）
- 确定性构建：连续两次构建生成逐字节一致的 `zv1_mlv2_loader.so`（`17,816` 字节，SHA-256 `21cb41e672050b3306387aa3c70c1cd3b55643339c42fa185b587a6c1b751cab`）

## 仓库结构

```text
src/
  zv1_loader.c              # 加载器核心逻辑与相机/宿主机平台层
  zv1_loader.h              # ZV-1 固件 2.01 内存布局常量与接口
  zv1_sha256.c / .h         # 自包含 FIPS 180-4 SHA-256 实现（不依赖 libcrypto）
  zv1_pins.h                # 占位指纹文件（构建脚本会拒绝全零指纹）
  gen_pins.py               # 从 mlv2 构建产物生成 zv1_pins.h（SHA-256 + core FNV）
  build_loader_v2.sh        # 链接真机 glibc 的 ARM 交叉构建与宿主机测试构建脚本
  verify_loader_symbols.py  # 离线 ELF 符号版本与软浮点 ABI 校验器
  verify_loader_dump.py     # 重定位与分支编码独立复算校验器
  test_zv1_loader_host.c    # 18 项隔离宿主机单测套件
  zv1_hello_mod.c           # 零 Hook 的 SMOD v2 安装验收测试插件
mods/
  wifisync/                 # WiFiSync ZV-1 (v6) 纯原厂 Wi-Fi HTTP 传图与插件管理 Mod
    README.md               # 构建、测试与实机使用说明（中英双语）
    build_zv1_mod.py        # ARM Thumb-2 SMOD v2 构建脚本
    test_wifisync_zv1_host.py # 70 项宿主机 TCP 端到端测试套件
    ui/index.html           # 内嵌极简浅/深色网页界面源码
docs/
  DESIGN.md                 # 架构、启动时序与 Fail-Closed 设计说明（英文）
  RUNBOOK.md                # 阶段 0 至 2 实机操作、预演与回滚手册（英文）
  RUNBOOK.zh-CN.md          # 阶段 0 至 2 实机操作、预演与回滚手册（中文）
  HASHES.md                 # 预期 SHA-256 哈希清单（不含任何原厂二进制）
  HARDWARE-VERIFICATION.md  # 脱敏后的国行 ZV-1 v2.01 实机验收证据链
```

## 文档导航

| 文档 | 内容 |
|---|---|
| [docs/DESIGN.md](docs/DESIGN.md) | 架构、构造函数时序与 Fail-Closed 保护机制说明（英文） |
| [docs/RUNBOOK.zh-CN.md](docs/RUNBOOK.zh-CN.md) / [docs/RUNBOOK.md](docs/RUNBOOK.md) | 阶段 0 至 2 实机安装手册、`LD_BIND_NOW=1` 预演门与回滚 A/B |
| [docs/HASHES.md](docs/HASHES.md) | 原厂基线库与已验证构建产物的预期 SHA-256 清单 |
| [docs/HARDWARE-VERIFICATION.md](docs/HARDWARE-VERIFICATION.md) | 脱敏后的 Rev 1 首次点亮与 Rev 2 页签竖线修复实机验收记录 |
| [mods/wifisync/README.md](mods/wifisync/README.md) | WiFiSync ZV-1 (v6) 功能说明、编译测试与实机上手指南 |

## 致谢与合规声明

- 本项目基于 **[AlphaPrism-dev/prism-loader](https://github.com/AlphaPrism-dev/prism-loader)**（`Copyright (c) 2026 ivica00`，维护者 `@doughn0`）的 Mod Loader v2 架构、`ML2Q` 请求格式、重定位规则、`ShimState` / `core.bin` 协议及 SMOD v2 插件规范构建。
- `mods/wifisync` 基于 **[AlphaPrism-dev/prism-mods](https://github.com/AlphaPrism-dev/prism-mods)** `WiFiSync`（`Copyright (c) 2026 ivica00`，MIT License，详见 [mods/wifisync/LICENSE.upstream](mods/wifisync/LICENSE.upstream)）适配改造。
- 采用 **MIT License** 开源，完整上游版权声明与许可原文见 [LICENSE](LICENSE) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- **本仓库不包含任何 Sony 原厂库、固件镜像、反编译输出或编译好的二进制产物**。交叉编译时请从你自己的相机提取 `libc-2.11.2.so`、`libpthread-2.11.2.so` 与 `ld-2.11.2.so`。
