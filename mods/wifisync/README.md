# WiFiSync ZV-1 (v6)

Native Wi-Fi HTTP media browser, `.mod` manager, and password-protected web server for **Sony ZV-1 (CN, firmware v2.01)** running Mod Loader v2 (`SMOD v2`, `flags = 0x20`, zero firmware hooks, `738.3 KiB` total RAM).

Part of [zv1-mod-loader](../../README.md).

## Features

| Capability | Details |
|---|---|
| **Pure native Wi-Fi HTTP (`0.0.0.0:8765`)** | Runs over Sony's built-in 5 GHz "Send to Smartphone" AP (`http://192.168.122.1:8765`) without touching GPIO, Wi-Fi kernel modules, BLE, or suspend hooks. |
| **Photos, RAW, and XAVC S video** | Browses and downloads `DCIM/*.JPG`, `*.ARW`, and `PRIVATE/M4ROOT/CLIP/*.MP4` with native thumbnail previews (`PRIVATE/M4ROOT/THMBNL/*T01.JPG`) and HTTP `Range` video streaming. |
| **Web `.mod` manager** | Uploads (with in-browser SHA-256 and SMOD v2 header validation) and deletes `.mod` files directly from a phone, tablet, or desktop browser. |
| **Light and dark responsive UI** | Embedded web UI with light/dark themes and a 228 px left sidebar on tablets and desktops. |
| **Password protection and lockout** | First-visit setup stores a salted SHA-256 password (minimum 4 characters) in `ws_auth.cfg` using a fixed-size atomic write without `O_TRUNC`. All media, mod, and status routes require `HttpOnly; SameSite=Strict` session cookies (or `Authorization: Bearer`). Five consecutive wrong passwords trigger a 30 s lockout (`429`). |
| **On-camera password reset** | Open `MENU > Mods > WiFiSync ZV-1`, press **Right**, select `Web Password`, and choose **`Reset Password`** to clear a forgotten password. |

## Build and test

Requires `arm-linux-gnueabi-gcc` (for the ARM Thumb-2 `.mod`) plus host `gcc` and `python3` (for the 70-case host TCP E2E suite):

```bash
cd mods/wifisync
python3 build_zv1_mod.py          # outputs out_arm/WiFiSync_ZV1_v6.mod (738.3 KiB RAM)
python3 test_wifisync_zv1_host.py # ALL 70 CHECKS PASSED
```

## Quick usage on ZV-1

1. Install Mod Loader v2 following [docs/RUNBOOK.md](../../docs/RUNBOOK.md).
2. Copy `WiFiSync_ZV1_v6.mod` into `/setting/mlv2_pkg/mods/` (or `mods/` on the SD card) and cold boot.
3. Enable `MENU > Mods > WiFiSync ZV-1` (`ON`).
4. Start Sony's native **Send to Smartphone** Wi-Fi AP on the camera and connect your phone, tablet, or PC.
5. Open `http://192.168.122.1:8765`, set a password on first visit, and browse or download photos, RAWs, and MP4 videos.

## License and attribution

MIT License. Derived from upstream [AlphaPrism-dev/prism-mods](https://github.com/AlphaPrism-dev/prism-mods) `WiFiSync` (see [LICENSE.upstream](LICENSE.upstream)), adapted for Sony ZV-1 (CN, firmware v2.01) with native-only HTTP mode, XAVC S `.MP4` video support, an updated responsive UI, and salted SHA-256 password authentication.

---

## 中文说明

- 面向 **Sony ZV-1（国行固件 v2.01）** 的纯原厂 Wi-Fi HTTP 传图、视频播放与插件管理 Mod（零固件 Hook，总内存 `738.3 KiB < 1 MiB`），归属 [zv1-mod-loader](../../README.zh-CN.md)。
- 将编译生成的 `WiFiSync_ZV1_v6.mod` 放入 `/setting/mlv2_pkg/mods/` 并冷启动，在相机 `MENU > Mods > WiFiSync ZV-1` 开启后，打开自带「发送到智能手机」Wi-Fi 热点，浏览器访问 `http://192.168.122.1:8765` 即可浏览下载 JPG / RAW / XAVC S `.MP4` 视频并管理 `.mod` 插件。
- 首次访问自动引导设置密码（加盐 SHA-256 持久化保存，连续输错 5 次锁定 30 秒）；忘记密码可在相机 `MENU > Mods > WiFiSync ZV-1` 按 **右键** 进入 `Web Password` 选择 **`Reset Password`** 一键重置。
