# Expected SHA-256 Manifest (Hashes Only — No Binaries Included)

> No Sony proprietary libraries or compiled binaries are distributed in this repository. Use this table to verify your own camera's baseline libraries and your locally built artifacts before installation.

## 1. Stock Camera Baseline Libraries (Sony ZV-1 CN, Firmware v2.01)

| On-Camera Path | Expected SHA-256 |
|---|---|
| `/usr/lib/libtestcmd.so` | `f56f6c5a35e021138e6a1dfffdba35847e38bbb26d6d49ef7dea9419ffb00fe8` |
| `/usr/lib/viewUnified2.so` | `5235e89b...` (verify against your local fw 2.01 baseline) |
| `/usr/lib/libObj.so` | `6f054bbb...` (verify against your local fw 2.01 baseline) |
| `/usr/lib/CautionConfig.so` | `3dd48305fdf77629b9b2d54f65cbb9b39dbf7cee1444c0ee3995e5e0886f90a1` |
| `/usr/lib/viewUnified4.so` | `52486f978642050ca1d91ec31d622243afcd1b9d0c9ff929e878d29f4228d4be` |

## 2. Deployed Loader & MLv2 Package Artifacts (Verified Build)

| On-Camera Path | Bytes | Expected SHA-256 / Hex | Notes |
|---|---:|---|---|
| `/setting/zv1_mlv2_loader.so` | `17,788` | `5a0c3e7e9dc86276131883dfc4093c7644ca88014c1a40cf57f25944c63b9f78` | Reproducible ARMv7-A soft-float build, `-fvisibility=hidden`, 31/31 glibc 2.11.2 symbols verified |
| `/setting/mlv2_pkg/boot-mod-loader/mlv2.req` | `1,144` | `514315ff7e111ddda71f63fc513905018fb237665bf0392e6140b5e6133f7c69` | Pinned via `ZV1_PIN_REQ_SHA256` (shim FNV `0x51283615`) |
| `/setting/mlv2_pkg/boot-mod-loader/core.bin` | `10,696` | `421beea609a9a8ccc7c2fff6350339efe4cc182e5d717a37164794861e7ab414` | Pinned via `ZV1_PIN_CORE_SHA256` & `ZV1_PIN_CORE_FNV` (`0xfff76e38`) |
| `/setting/mlv2_pkg/mods/ZV1Hello.mod` | `268` | `8d2d625266ae7925d405f1e457a1c58a2405655cd72b000d93686b2e13977d77` | Hookless verification plugin (`ZV1 Loader Test`) |
| `/setting/mode/preload` | `27` | hex: `2f73657474696e672f7a76315f6d6c76325f6c6f616465722e736f` | `/setting/zv1_mlv2_loader.so` (no trailing newline) |
| `/setting/mode/dmode` | `2` | hex: `3370` | `3p` (no trailing newline) |
| `/setting/zv1_mlv2_loader.fails` | `2` | `0\n` (`300a`) | Fixed 2-byte in-place overwrite (no `O_TRUNC`) |

## 3. Reference Zero-Cave Hash

- 2,048 bytes of `0x00` (`libtestcmd.so+0x2800` untouched cave):
  `e5a00aa9991ac8a5ee3109844d84a55583bd20572ad3ffcd42792f3c36b183ad`
