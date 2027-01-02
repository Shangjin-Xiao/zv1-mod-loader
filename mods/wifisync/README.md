# WiFiSync ZV-1 (v6)

Native Wi-Fi HTTP media browser, `.mod` manager, and password-protected web server for **Sony ZV-1 (CN, Firmware v2.01)** running Mod Loader v2 (`SMOD v2`, `flags = 0x20`, zero firmware hooks).

## Features
- **Pure Native Wi-Fi HTTP (`0.0.0.0:8765`)**: Works directly over Sony's built-in 5 GHz "Send to Smartphone" AP (`http://192.168.122.1:8765`) without touching GPIO, Wi-Fi kernel modules, BLE, or suspend hooks.
- **Photos, RAW & XAVC S Video**: Browse & download `DCIM/*.JPG`, `*.ARW`, and `PRIVATE/M4ROOT/CLIP/*.MP4` with native thumbnail previews (`PRIVATE/M4ROOT/THMBNL/*T01.JPG`) and HTTP `Range` video streaming.
- **Web `.mod` Manager**: Upload (with in-browser SHA-256 + SMOD v2 header validation) and remove `.mod` files directly from a phone, tablet, or desktop browser.
- **Minimalist Light/Dark UI**: Pure white / deep charcoal palette with restrained blue accents and a 228 px left sidebar on tablets/desktops.
- **Password Protection & Anti-Brute-Force**:
  - **First-visit setup**: Guides you to create a password (min 4 characters) stored as salted SHA-256 (`ws_auth.cfg`, fixed-size atomic write without `O_TRUNC`).
  - **Session authentication**: Gates all media/mod/status endpoints behind `HttpOnly; SameSite=Strict` session cookies (or `Authorization: Bearer`) and locks out for 30 s (`429`) after 5 consecutive wrong passwords.
  - **On-camera password reset**: In `MENU → Mods → WiFiSync ZV-1`, press **Right** → `Web Password` → **`Reset Password`** to clear the stored password if forgotten.

## Build & Test
Requires `arm-linux-gnueabi-gcc` (for the ARM Thumb-2 `.mod`) and `gcc` + `python3` (for the 70-case host TCP E2E suite):

```bash
cd mods/wifisync
python3 build_zv1_mod.py          # -> out_arm/WiFiSync_ZV1_v6.mod (< 1 MiB total RAM)
python3 test_wifisync_zv1_host.py # -> ALL 70 CHECKS PASSED
```

## Quick Usage on ZV-1
1. Copy `WiFiSync_ZV1_v6.mod` into `/setting/mlv2_pkg/mods/` (or SD `mods/`).
2. Enable **MENU → Mods → WiFiSync ZV-1** (`ON`).
3. Start Sony's native **Send to Smartphone** Wi-Fi AP on the camera and connect your phone/iPad/PC.
4. Open `http://192.168.122.1:8765`, set your password on first visit, and browse/download photos, RAWs, and MP4 videos.

## License & Attribution
- MIT License. Derived from upstream [AlphaPrism-dev/prism-mods](https://github.com/AlphaPrism-dev/prism-mods) `WiFiSync` (see [`LICENSE.upstream`](LICENSE.upstream)), adapted for Sony ZV-1 (fw 2.01) with native-only HTTP mode, XAVC S `.MP4` video support, refined minimalist UI, and salted SHA-256 password authentication.

---

## 中文说明
- 面向 **索尼 ZV-1（国行 v2.01）** 的纯原厂 Wi-Fi HTTP 传图/视频/插件管理 Mod（零固件 Hook，总内存 `738.3 KiB < 1 MiB`）。
- 开启相机自带「发送到智能手机」Wi-Fi 热点后，浏览器访问 `http://192.168.122.1:8765` 即可浏览下载 JPG / RAW / XAVC S `.MP4` 视频并管理 `.mod` 插件。
- 首次访问自动引导设置密码（加盐 SHA-256 持久化保存，连续输错 5 次锁定 30 秒）；如忘记密码，在相机 `MENU → Mods → WiFiSync ZV-1` 按 **右键** → `Web Password` 选 **`Reset Password`** 即可一键重置。
