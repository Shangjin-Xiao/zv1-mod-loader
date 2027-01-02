# Expected SHA-256 Manifest (Hashes Only — No Binaries Included)

> No Sony proprietary libraries or compiled binaries are distributed in this repository. Use this table to verify your own camera's baseline libraries and your locally built artifacts before installation.

## 1. Stock Camera Baseline Libraries (Sony ZV-1 CN, Firmware v2.01)

| On-Camera Path | Expected SHA-256 (Unmodified Stock CN fw 2.01) |
|---|---|
| `/usr/lib/libtestcmd.so` | `f56f6c5a35e021138e6a1dfffdba35847e38bbb26d6d49ef7dea9419ffb00fe8` |
| `/usr/lib/viewUnified2.so` | `6df626f5ea17970ddd48aeca52eeb924d119b22b8ed491ee643c907b033a840e` |
| `/usr/lib/libObj.so` | `49fd771830f5efc27d79ebef965eeadf68dad6fcae4b22710ed7b4af1350068d` |
| `/usr/lib/CautionConfig.so` | `5b0152c3c936a26b2638023916bc739e2ec54804240296fe8f16af36d22cd11a` |
| `/usr/lib/viewUnified4.so` | `acec670d203e7d847514493becc727714af65477e61897d224d0d4c394eaa4fb` |

> **Note**: These hashes correspond to unmodified stock CN firmware v2.01. At runtime, `zv1_mlv2_loader.so` patches only `libtestcmd.so` (`+0x2800` cave) and `viewUnified2.so` (`0x7F4D30`, `0x7F5168`, `0x7F572C`, `0x9F0CF0`, `0x9F0D70`) in RAM; unrelated patches at non-overlapping offsets do not alter those sites, though cameras with prior library modifications will naturally show different whole-file digests and must be verified against their own known baseline before installing.

## 2. Deployed Loader & MLv2 Package Artifacts (Verified Build)

| On-Camera Path | Bytes | Expected SHA-256 / Hex | Notes |
|---|---:|---|---|
| `/setting/zv1_mlv2_loader.so` | `17,816` | `21cb41e672050b3306387aa3c70c1cd3b55643339c42fa185b587a6c1b751cab` | Reproducible ARMv7-A soft-float build, `-fvisibility=hidden`, 35/35 glibc 2.11.2 symbols verified (tab-bar fix pins) |
| `/setting/mlv2_pkg/boot-mod-loader/mlv2.req` | `1,144` | `cc1f157fc70c44bba976d6d448200f1637dce399983d0c49c01e2a62e6dbe797` | Pinned via `ZV1_PIN_REQ_SHA256` (shim FNV `0xc050b2fb`, tab-bar icon offset `menu + 0x097C` fix) |
| `/setting/mlv2_pkg/boot-mod-loader/core.bin` | `10,696` | `421beea609a9a8ccc7c2fff6350339efe4cc182e5d717a37164794861e7ab414` | Pinned via `ZV1_PIN_CORE_SHA256` & `ZV1_PIN_CORE_FNV` (`0xfff76e38`) |
| `/setting/mlv2_pkg/mods/ZV1Hello.mod` | `268` | `8d2d625266ae7925d405f1e457a1c58a2405655cd72b000d93686b2e13977d77` | Hookless verification plugin (`ZV1 Loader Test`) |
| `/setting/mode/preload` | `27` | hex: `2f73657474696e672f7a76315f6d6c76325f6c6f616465722e736f` | `/setting/zv1_mlv2_loader.so` (no trailing newline) |
| `/setting/mode/dmode` | `2` | hex: `3370` | `3p` (no trailing newline) |
| `/setting/zv1_mlv2_loader.fails` | `2` | `0\n` (`300a`) | Fixed 2-byte in-place overwrite (no `O_TRUNC`) |

## 3. Reference Zero-Cave Hash

- 2,048 bytes of `0x00` (`libtestcmd.so+0x2800` untouched cave):
  `e5a00aa9991ac8a5ee3109844d84a55583bd20572ad3ffcd42792f3c36b183ad`
