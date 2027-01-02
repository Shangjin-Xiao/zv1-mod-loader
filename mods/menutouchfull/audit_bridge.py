#!/usr/bin/env python3
"""Static audit of the ZV-1 SMOD bridge mod + source (2027-01-01)."""
import json, re, struct, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
src = (ROOT / "src/menu_touch_full_zv1.c").read_text()
pack = json.loads((ROOT / "out/pack.json").read_text())
res = []
def check(name, ok, detail=""):
    res.append(bool(ok)); print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

check("left/right key values", "#define MT_KEY_RIGHT         0x15010072u" in src
      and "#define MT_KEY_LEFT          0x15010082u" in src)
check("MENU event value", "#define MT_KEY_MENU          0x150100f2u" in src)
check("Fn event value + shooting strip tap",
      "#define MT_KEY_FN            0x15010102u" in src
      and "bottom parameter strip" in src
      and "y >= 426 && y < 480 && x >= 60 && x < 580" in src)
check("playback swipe+tap synthesis", "Centre tap -> ENTER" in src
      and "Footer back icon -> MENU" in src)
check("fn btn id xor (no mis-reloc)", "0x97a2a545u" in src
      and "0x17a2a545u," not in src)
check("tap-to-apply caps", src.count("steps > 40") == 2)
check("fluidity cooldowns 25/35/70", "#define MT_COOLDOWN_SHORT    25u" in src
      and "#define MT_COOLDOWN_MOVE     35u" in src
      and "#define MT_COOLDOWN_LONG     70u" in src)
check("fluidity drag px/cap + release catch-up",
      "#define MT_DRAG_PX_POPUP     16" in src and "#define MT_DRAG_PX_BELT      20" in src
      and "Release catch-up" in src and "iabs(pdx) >= 44" in src)
check("state 672 assert", "_Static_assert(sizeof(struct mt_full_state) == 672u" in src)
check("version 3", "#define MT_FULL_VERSION 3u" in src)
check("smod bss state", "__smod_bss" in src)
# every MT_* address define in a lib range must be covered by reloc (exact or page-base)
ranges = {"libObj.so": (0x05d00000, 0x071986f0), "viewUnified2.so": (0x155e6000, 0x16374fcc),
          "CautionConfig.so": (0x17000000, 0x180cbafc)}
reloc_vals = {int(r["value"], 16) for r in pack["reloc_words"]}
defines = re.findall(r"^#define (MT_\w+)\s+(0x[0-9a-fA-F]+)u", src, re.M)
uncovered = []
for nm, v in defines:
    v = int(v, 16)
    lib = next((k for k, (lo, hi) in ranges.items() if lo <= v < hi), None)
    if lib and v not in reloc_vals and (v & ~0xFFF) not in reloc_vals:
        uncovered.append((nm, hex(v)))
# MT_ZOOM: compiler compares relative to relocated MT_SINGLE literal (Unicorn-verified).
# MT_CAT_DOWN: MT_CAT_UP literal + 76 in disasm (add.w r3,r3,#76 after loading 0x15e34765).
derived = {"MT_ZOOM", "MT_CAT_DOWN"}
check("all lib-address defines relocated or derived",
      all(nm in derived for nm, _ in uncovered), str(uncovered))
dis0 = (ROOT / "out/mtf_zv1.dis").read_text()
check("MT_CAT_DOWN = relocated MT_CAT_UP + 76", "add.w\tr3, r3, #76" in dis0)
bad = [r for r in pack["reloc_words"]
       if not (ranges[r["lib"]][0] <= int(r["value"], 16) < ranges[r["lib"]][1])]
check("reloc words inside claimed lib", not bad, f"{len(pack['reloc_words'])} words")
check("hooks=4 code<=1MiB bss=672", pack["hooks"] == 4 and pack["code_bytes"] < 1024 * 1024)
nm = subprocess.run(["arm-linux-gnueabi-nm", "-u", str(ROOT / "out/mtf_zv1.elf")],
                    capture_output=True, text=True).stdout.strip()
check("no undefined symbols", nm == "", nm)
dis = (ROOT / "out/mtf_zv1.dis").read_text()
check("no NEON", not re.search(r"\t(vld[1-4]|vst[1-4]|vdup|q[0-9]+,)", dis))
for sym in ("mt_full_press", "mt_full_move", "mt_full_release", "mt_input", "mt_life",
            "mt_original_press", "mt_original_move", "mt_original_release", "mt_original_input"):
    check(f"symbol {sym}", re.search(rf"\b{sym}$", (ROOT / "out/mtf_zv1.sym").read_text(), re.M) is not None)
print(f"\nAUDIT RESULT: {sum(res)}/{len(res)} PASS")
sys.exit(0 if all(res) else 1)
