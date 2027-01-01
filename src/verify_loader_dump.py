"""Independent cross-check of the loader host test's happy-path memory dumps.

Recomputes, from mlv2.req alone, what the upstream guard would have written into the emulated
im.elf (relocated shim, three hook branches, two rectangle slots) for the moved layout used
by the test (view base 0x15F00000, libtestcmd base 0x05800000), and compares it byte-for-byte
with the dumps the loader produced. The branch encoding here follows mlv2_guard.c branches().

Usage: verify_loader_dump.py BUILD_DIR DUMP_DIR
"""
import struct
import sys
from pathlib import Path

B, D = Path(sys.argv[1]), Path(sys.argv[2])
req = (B / "mlv2.req").read_bytes()
h = struct.unpack_from("<9I", req)
assert h[0] == 0x5132484D and h[1] == 2, "not an ML2Q v2 request"
shim_off = 36 + 12 * h[8]
shim = bytearray(req[shim_off:shim_off + h[3]])
nrel = struct.unpack_from("<I", req, shim_off + h[3])[0]
relocs = struct.unpack_from(f"<{nrel}I", req, shim_off + h[3] + 4)

VIEW_BASE, TC_BASE = 0x15F00000, 0x05800000
view_bias = (VIEW_BASE - 0x155E6000) & 0xFFFFFFFF
tc_bias = (TC_BASE - 0x05660000) & 0xFFFFFFFF
for r in relocs:
    off = r & 0x3FFFFFFF
    w = struct.unpack_from("<I", shim, off)[0]
    struct.pack_into("<I", shim, off, (w + (view_bias if r >> 30 else tc_bias)) & 0xFFFFFFFF)
entries = [e + tc_bias for e in h[4:7]]

HEAD = bytes.fromhex("dff800f0")
b_sr = HEAD + struct.pack("<I", entries[0]) + bytes.fromhex("00bf00bf00bf00bf")
b_rf = HEAD + struct.pack("<I", entries[1]) + bytes.fromhex("00bf00bf00bf4ff0")
b_oi = HEAD + struct.pack("<I", entries[2]) + bytes.fromhex("2de9f043")
RECT = bytes.fromhex("150200005b004200")

view = (D / "dump_view.bin").read_bytes()
tc = (D / "dump_tc.bin").read_bytes()
fails = []
# The cave slot word (first 4 bytes) is the live ShimState pointer in the emulation; the
# guard compares the shim from byte 4, and so do we.
if tc[0x2800 + 4:0x2800 + h[3]] != bytes(shim[4:]):
    fails.append("cave shim body differs from the guard-relocated shim")
if struct.unpack_from("<I", tc, 0x2800)[0] != 0x40000000:
    fails.append("cave slot does not hold the emulated ShimState pointer")
for off, want, name in ((0x7F4D30, b_sr, "set_root"), (0x7F5168, b_rf, "refresh"),
                        (0x7F572C, b_oi, "open_item")):
    if view[off:off + len(want)] != want:
        fails.append(f"hook {name} differs from the guard branch encoding")
for off in (0x9F0CF0, 0x9F0D70):
    if view[off:off + 8] != RECT:
        fails.append(f"rect slot at {off:#x} not patched")

if fails:
    print("LOADER DUMP CROSS-CHECK FAILED:")
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("LOADER DUMP CROSS-CHECK PASSED (guard-equivalent shim, branches, rect slots)")
