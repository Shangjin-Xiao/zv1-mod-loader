# Third-Party Notices and Attribution

This repository contains original preload-delivery code, host tests, build/verification scripts, and documentation for Sony ZV-1 (firmware v2.01), built on top of the Mod Loader v2 protocol, request format (`ML2Q`), shim/core contract (`ShimState` / `M2SH`), and SMOD v2 plugin format designed by **AlphaPrism-dev/prism-loader**.

**No Sony proprietary binaries, firmware images, shared libraries, or decompiled firmware outputs are included in this repository.** Users must supply their own firmware libraries from their own camera when cross-compiling.

---

## 1. AlphaPrism-dev / prism-loader

- **Repository**: <https://github.com/AlphaPrism-dev/prism-loader>
- **Organization Owner / Copyright Holder**: `ivica00` (`@ivica00`)
- **Maintainer**: `@doughn0`
- **License**: MIT License
- **Used for**: Mod Loader v2 (`MLv2`) architecture, `ML2Q` v2 request format, relocation rules, hook branch encodings (`mlv2_guard.c` semantics), `ShimState` (`M2SH`) / `core.bin` (`MLCR`) handshake contract, and `SMOD` v2 plugin conventions (`hello_mod.c` diagnostic style).

Verbatim upstream license text:

```text
MIT License

Copyright (c) 2026 ivica00

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## 2. Design Pattern Acknowledgments

- **Boot failure counter circuit-breaker pattern**: Inspired by MaxDYF's `boot.guard` concept of auto-disabling after repeated boot failures; re-implemented here with write-ahead persistence, fixed 2-byte in-place updates (for `nfats=1` FAT12 safety), and two-phase proof-watch semantics.
- **On-camera shell access**: Installation and recovery runbooks use `pmca-console` from the [OpenMemories / Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) community project.
