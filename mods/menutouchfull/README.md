# MenuTouchFull ZV-1

Full-menu, Fn-menu, belt selector, and playback touch navigation plugin (`SMOD v2`, `flags = 0x04` `RLC1`, 4 `libObj.so` touch hooks) for **Sony ZV-1 (CN, Firmware v2.01)** running Mod Loader v2.

## Features
- **Main Menu & Submenus**: 1-tap row selection, top tab-bar switching, page-dot tap & horizontal swipe navigation, and bottom-right MENU back tap.
- **Fn 12-Cell Grid & Belts**: Direct touch selection and drag/tap-to-apply on Fn cells, ISO / WB / Creative Style belts, and shooting-screen bottom parameter strip (opens Fn menu).
- **Playback Gestures**: Left/right swipe navigation, center-tap play/pause, and footer MENU close.
- **ZV-1 2.01 Verified Fixes**: Corrected swapped `MT_KEY_LEFT`/`MT_KEY_RIGHT` (`0x15010082`/`0x15010072`), swapped `MT_KEY_MENU`/`MT_KEY_FN` (`0x150100f2`/`0x15010102`), and firmware-exact `fn_next_slot()`.

## Build & Verification
Requires `arm-linux-gnueabi-gcc` and `python3` (with `unicorn` for ARM Thumb-2 emulation):

```bash
cd mods/menutouchfull
./build_bridge.sh              # builds out/MenuTouchFull.mod
python3 audit_bridge.py        # 26/26 static layout & symbol checks
python3 test_bridge_unicorn.py # 33/33 ARM Thumb-2 Unicorn tests
```

## License & Attribution
- MIT License. Developed with partial reference to ZAKE-Z's MIT-licensed `menu_touch_full.c` (see [`LICENSE.upstream`](LICENSE.upstream)). No Sony proprietary binaries or firmware bytes are included.

---

## 中文说明
- 面向 **索尼 ZV-1（国行 v2.01）** 的全菜单 / Fn 12 宫格 / 滚轮条 / 回放手势触屏插件（`SMOD v2` + `RLC1`，4 处 `libObj.so` 触控 Hook）。
- 已修复 ZV-1 固件左右键与 `MENU`/`Fn` 事件 ID 互换及 `fn_next_slot()` 跳转逻辑，并通过 `audit_bridge.py`（26/26）与 `test_bridge_unicorn.py`（33/33）离线仿真及实机验证。
- 源码基于 MIT 协议开源，部分参考 ZAKE-Z `menu_touch_full.c`（MIT），不含任何索尼专有二进制或固件。
