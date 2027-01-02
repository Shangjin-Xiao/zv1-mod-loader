#!/bin/bash
# Build ZV-1 MenuTouchFull SMOD v2 bridge mod. Offline only.
set -euo pipefail
cd "$(dirname "$0")"
REPO=../bionz-x-research-repo
OUT=out
mkdir -p "$OUT"
common=(-mthumb -mcpu=cortex-a5 -mfpu=vfpv3-d16 -mfloat-abi=softfp -Os -ffreestanding
        -fno-builtin -nostdlib -nostartfiles -fno-stack-protector -fomit-frame-pointer
        -Wall -Wextra -Werror -fpie -fvisibility=hidden)
arm-linux-gnueabi-gcc "${common[@]}" -DMT_SMOD_V2 -c src/menu_touch_full_zv1.c -o "$OUT/mtf_zv1.o"
arm-linux-gnueabi-gcc "${common[@]}" -c src/trampoline_zv1.S -o "$OUT/tramp_zv1.o"
for o in "$OUT/mtf_zv1.o" "$OUT/tramp_zv1.o"; do
  if arm-linux-gnueabi-readelf -rW "$o" | grep -E "R_ARM_(ABS32|GOT|TARGET1|PLT32|JUMP_SLOT|GLOB_DAT)"; then
    echo "$o has absolute/GOT relocations" >&2; exit 1
  fi
done
arm-linux-gnueabi-ld --build-id=none -T "$REPO/tools/native_camera/mlv2/mod_v2.ld" \
  "$OUT/mtf_zv1.o" "$OUT/tramp_zv1.o" -o "$OUT/mtf_zv1.elf"
if arm-linux-gnueabi-nm -u "$OUT/mtf_zv1.elf" | grep .; then
  echo "undefined symbols" >&2; exit 1
fi
dis=$(arm-linux-gnueabi-objdump -d --no-addresses --no-show-raw-insn "$OUT/mtf_zv1.elf")
if grep -E $'\t(vld[1-4]|vst[1-4]|vdup|vmov\\.i|vorr|veor|vadd\\.i)|[[:space:],{]q[0-9]+|[[:space:],{]d(1[6-9]|2[0-9]|3[01])\\b' <<< "$dis"; then
  echo "NEON instruction" >&2; exit 1
fi
arm-linux-gnueabi-objdump -d "$OUT/mtf_zv1.elf" > "$OUT/mtf_zv1.dis"
arm-linux-gnueabi-nm -n "$OUT/mtf_zv1.elf" > "$OUT/mtf_zv1.sym"
# Hook targets/orig bytes: libObj.so baseline 6f054bbb, reference base 0x05d00000.
(cd "$REPO" && python3 -m tools.research.pack_mod_v2 \
  --elf "$OLDPWD/$OUT/mtf_zv1.elf" --name "Menu Touch Full" \
  --on mt_life --off mt_life --bss 672 \
  --hook "0x0632acbc:2de9f04788b04ff014090122:mt_full_press" \
  --hook "0x0632ad78:2de9f0478ab04ff0140804af:mt_full_move" \
  --hook "0x0632abb0:2de9f04788b04ff014080122:mt_full_release" \
  --hook "0x060fae00:2de9f04f8bb05a4d00af0846:mt_input" \
  --reloc-layout "$OLDPWD/src/reference_layout_zv1.txt" \
  --out "$OLDPWD/$OUT/MenuTouchFull.mod") | tee "$OUT/pack.json"
sha256sum "$OUT/MenuTouchFull.mod"
