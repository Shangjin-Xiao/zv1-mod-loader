#!/usr/bin/env python3
"""Cross-compile and pack WiFiSync_ZV1.mod (ARM Cortex-A5 Thumb SMOD v2).

MIT attribution: derived from AlphaPrism-dev/prism-mods WiFiSync.
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out_arm"

MOD_V2_LD = """SECTIONS
{
    . = 0;
    .text : {
        *(.text.arri_life)
        *(.text*)
        *(.rodata*)
        *(.data*)
        . = ALIGN(4);
    }
    PROVIDE_HIDDEN(__smod_bss = .);
    ASSERT(SIZEOF(.bss) == 0, "SMOD v2: use --bss or .text for writable data")
    .bss : { *(.bss*) *(COMMON) }
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.note*) *(.got*) }
}
"""

CFLAGS = [
    "-mthumb", "-mcpu=cortex-a5", "-mno-unaligned-access",
    "-mfpu=vfpv3-d16", "-mfloat-abi=softfp", "-O2",
    "-ffreestanding", "-fno-builtin", "-nostdlib", "-fno-stack-protector",
    "-fno-tree-vectorize", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
    "-Wall", "-Wextra", "-Werror", "-fpie", "-fvisibility=hidden",
    "-DWS_ZV1_NO_CAPTURE_HOOK",
    "-DWS_ZV1_NATIVE_ONLY",
]

FORBIDDEN_RELOCS = re.compile(
    r"R_ARM_(ABS32|GOT|TARGET1|PLT32|JUMP_SLOT|GLOB_DAT|MOV32|PREL31|THM_MOVW_ABS_NC|THM_MOVT_ABS)"
)
RUNTIME_HELPERS = re.compile(r"<(__aeabi_[a-z0-9]+|memcpy|memset|memcmp|strlen|strcmp)>")
TBB_TBH = re.compile(r"\stb[bh]\s")


def fnv1a_32(data: bytes) -> int:
    h = 0x811C9DC5
    for b in data:
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h


def run(cmd: list[str], capture: bool = False) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=capture, text=True)
    if proc.returncode != 0:
        if capture:
            sys.stderr.write(proc.stdout + proc.stderr)
        raise SystemExit(f"FAILED ({proc.returncode}): {' '.join(cmd)}")
    return proc


def embed_ap_script(out_h: Path) -> None:
    raw = (ROOT / "wifisync_ap.sh").read_bytes()
    if b"\x00" in raw:
        raise SystemExit("wifisync_ap.sh contains NUL byte")
    lines = [
        "/* Generated from wifisync_ap.sh */",
        "#ifndef WIFISYNC_AP_SCRIPT_H",
        "#define WIFISYNC_AP_SCRIPT_H",
        f"static const char ws_ap_script[{len(raw) + 1}] = {{",
    ]
    data = raw + b"\x00"
    for i in range(0, len(data), 16):
        lines.append("    " + ", ".join(str(b) for b in data[i : i + 16]) + ",")
    lines += ["};", "#endif", ""]
    out_h.write_text("\n".join(lines), encoding="utf-8")


def parse_symbols(elf: Path) -> dict[str, int]:
    proc = run(["arm-linux-gnueabi-nm", "-n", str(elf)], capture=True)
    syms: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms[parts[2]] = int(parts[0], 16)
    return syms


def pack_smnu(bss_off: int, cfg_off: int, items: list[tuple[str, int, list[str]]]) -> bytes:
    buf = bytearray()
    buf += b"SMNU"
    buf += struct.pack("<BBHI", len(items), bss_off, 0, cfg_off)
    for label, default_idx, opts in items:
        if len(opts) > 6:
            raise SystemExit(f"SMNU item {label} has > 6 options")
        buf += struct.pack("<BBH", len(opts), default_idx, 0)
        lb = label.encode("ascii")[:23]
        buf += lb + b"\x00" * (24 - len(lb))
        for i in range(6):
            ob = opts[i].encode("ascii")[:17] if i < len(opts) else b""
            buf += ob + b"\x00" * (18 - len(ob))
    buf += struct.pack("<I", fnv1a_32(bytes(buf)))
    return bytes(buf)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    ld_script = OUT / "mod_v2.ld"
    ld_script.write_text(MOD_V2_LD, encoding="utf-8")
    embed_ap_script(OUT / "wifisync_ap_script.h")

    c_units = [
        "wifisync_core.c",
        "wifisync_mod.c",
        "wifisync_resolver.c",
        "wifisync_trampoline.c",
        "wifisync_trust.c",
        "wifisync_pin.c",
        "wifisync_pin_rs.c",
    ]
    objs: list[Path] = []
    for src in c_units:
        obj = OUT / (Path(src).stem + ".o")
        run(["arm-linux-gnueabi-gcc", *CFLAGS, f"-I{ROOT}", f"-I{OUT}", "-c", str(ROOT / src), "-o", str(obj)])
        objs.append(obj)

    hook_obj = OUT / "wifisync_hook.o"
    run(["arm-linux-gnueabi-gcc", *CFLAGS, f"-I{ROOT}", "-c", str(ROOT / "wifisync_hook.S"), "-o", str(hook_obj)])
    objs.append(hook_obj)

    # Check forbidden relocations on every object file
    for obj in objs:
        rel = run(["arm-linux-gnueabi-readelf", "-rW", str(obj)], capture=True).stdout
        m = FORBIDDEN_RELOCS.search(rel)
        if m:
            raise SystemExit(f"Forbidden relocation in {obj.name}: {m.group(0)}\n{rel}")

    elf = OUT / "wifisync_zv1.elf"
    run(["arm-linux-gnueabi-ld", "--build-id=none", "-T", str(ld_script), *(str(o) for o in objs), "-o", str(elf)])

    # Check 0 undefined symbols
    undef = run(["arm-linux-gnueabi-nm", "-u", str(elf)], capture=True).stdout.strip()
    if undef:
        raise SystemExit(f"Undefined symbols in {elf}:\n{undef}")

    # Disassemble & check no runtime helpers, no TBB/TBH
    dis = run(["arm-linux-gnueabi-objdump", "-d", str(elf)], capture=True).stdout
    (OUT / "wifisync_zv1.dis").write_text(dis, encoding="utf-8")
    m = RUNTIME_HELPERS.search(dis)
    if m:
        raise SystemExit(f"Unexpected runtime helper in {elf}: {m.group(0)}")
    m = TBB_TBH.search(dis)
    if m:
        raise SystemExit(f"TBB/TBH jump table found in {elf}: {m.group(0)}")

    syms = parse_symbols(elf)
    for req in ("ws_on", "ws_cfg", "ws_bss_size_bytes", "ws_cfg_bss_offset"):
        if req not in syms:
            raise SystemExit(f"Missing symbol: {req}")

    raw_bin = OUT / "wifisync_zv1.bin"
    run(["arm-linux-gnueabi-objcopy", "-O", "binary", str(elf), str(raw_bin)])
    code = raw_bin.read_bytes()

    bss_off = syms["ws_bss_size_bytes"]
    bss_raw = struct.unpack_from("<I", code, bss_off)[0]
    bss_aligned = ((bss_raw + 4095) // 4096) * 4096

    cfg_bss_off_sym = syms["ws_cfg_bss_offset"]
    cfg_bss_off = struct.unpack_from("<I", code, cfg_bss_off_sym)[0]
    if cfg_bss_off > 255:
        raise SystemExit(f"ws_mod_state.cfg offset {cfg_bss_off} exceeds uint8_t SMNU limit")

    code_len = len(code)
    total_mem = code_len + bss_aligned
    if total_mem > 1024 * 1024:
        raise SystemExit(f"code ({code_len}) + bss ({bss_aligned}) = {total_mem} exceeds 1 MiB limit!")

    on_off = syms["ws_on"] | 1
    cfg_off = syms["ws_cfg"] | 1
    code_fnv = fnv1a_32(code)

    smnu_items = [("Web Password", 0, ["Keep", "Reset Password"])]
    smnu = pack_smnu(cfg_bss_off, cfg_off, smnu_items)

    name_bytes = b"WiFiSync ZV-1"
    name_padded = name_bytes + b"\x00" * (32 - len(name_bytes))
    flags = 0x20  # SMOD_V2_FLAG_SUBMENU (1-item Web Password reset), 0 RLC1 relocations, 0 hooks
    header = struct.pack(
        "<4sII32sIIIIII",
        b"SMOD",
        2,
        flags,
        name_padded,
        code_len,
        code_fnv,
        bss_aligned,
        on_off,
        on_off,
        0,  # hook_count = 0
    )
    mod_bytes = header + code + smnu
    out_mod = OUT / "WiFiSync_ZV1_v6.mod"
    out_mod.write_bytes(mod_bytes)

    # Self-verify generated .mod + SMNU trailer
    m_magic, m_ver, m_flags, m_name, m_csz, m_fnv, m_bss, m_on, m_off, m_hooks = struct.unpack_from(
        "<4sII32sIIIIII", mod_bytes, 0
    )
    assert m_magic == b"SMOD" and m_ver == 2 and m_flags == 0x20 and m_hooks == 0
    assert len(mod_bytes) == 68 + m_csz + len(smnu)
    assert fnv1a_32(mod_bytes[68 : 68 + m_csz]) == m_fnv
    s_magic, s_cnt, s_boff, s_flg, s_coff = struct.unpack_from("<4sBBHI", mod_bytes, 68 + m_csz)
    assert s_magic == b"SMNU" and s_cnt == 1 and s_boff == cfg_bss_off and s_flg == 0 and s_coff == cfg_off
    s_fnv = struct.unpack_from("<I", mod_bytes, len(mod_bytes) - 4)[0]
    assert fnv1a_32(mod_bytes[68 + m_csz : len(mod_bytes) - 4]) == s_fnv

    report = {
        "mod_path": str(out_mod),
        "mod_bytes": len(mod_bytes),
        "sha256": hashlib.sha256(mod_bytes).hexdigest(),
        "code_bytes": code_len,
        "code_fnv1a": f"0x{code_fnv:08x}",
        "bss_raw": bss_raw,
        "bss_aligned": bss_aligned,
        "total_ram_bytes": total_mem,
        "under_1mib": total_mem <= 1024 * 1024,
        "flags": f"0x{flags:02x}",
        "hooks": 0,
        "rlc1_words": 0,
        "on_offset": f"0x{on_off:x}",
        "cfg_offset": f"0x{cfg_off:x}",
        "cfg_bss_offset": cfg_bss_off,
        "smnu_bytes": len(smnu),
        "smnu_fnv1a": f"0x{s_fnv:08x}",
    }
    (OUT / "pack_zv1.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
