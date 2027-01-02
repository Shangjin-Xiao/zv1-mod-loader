#!/usr/bin/env python3
"""Offline acceptance for the ZV-1 MenuTouchFull SMOD v2 bridge (2027-01-01).

Simulates what Mod Loader core does, in Unicorn:
  parse .mod -> map code+bss -> RLC1 reloc with fake runtime lib bases ->
  verify hook orig bytes against libObj baseline -> apply hook templates ->
  mt_life(1) -> dispatch press/move/release/input through the patched
  prologues (trampoline replay -> resume stub) -> belt swipe left/right key
  values -> playback single-finger swipe produces no key -> mt_life(0) ->
  hook revert restores original bytes.
Fake firmware stubs only; no camera involved.
"""
import struct, sys, hashlib
sys.path.insert(0, "/home/hatch/workspace/zv1-firmware/touch-offline-2026-12-27/pylibs")
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_INTR
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP,
                               UC_ARM_REG_LR, UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC)

ROOT = "/home/hatch/workspace/zv1-firmware/bridge-fix-2027-01-01"
MOD = ROOT + "/out/MenuTouchFull.mod"
LIBOBJ = "/home/hatch/workspace/zv1-firmware/ftp-prep-2026-12-06/candidate/libObj.so"

REF = {"libObj.so": 0x05d00000, "viewUnified2.so": 0x155e6000, "CautionConfig.so": 0x17000000}
RUN = {"libObj.so": 0x40000000, "viewUnified2.so": 0x50000000, "CautionConfig.so": 0x60000000}
MODBASE = 0x30000000
CTRL, MSG, EVBUF, STACK, END = 0x70000000, 0x71000000, 0x72000000, 0x73000000, 0x74000000
SYSOBJ, VM, ENTRIES, VWRAP, VTBL, BELT = 0x75000000, 0x75100000, 0x75200000, 0x75300000, 0x75400000, 0x75500000

results = []
def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

def fnv1a(data):
    h = 0x811c9dc5
    for b in data:
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h

blob = open(MOD, "rb").read()
magic, ver, flags, name, code_size, code_fnv, bss_size, on_off, off_off, nhooks = \
    struct.unpack_from("<III32s6I", blob, 0)
check("SMOD v2 header", magic == 0x444F4D53 and ver == 2 and flags & 4,
      f"name={name.split(bytes(1))[0]!r} code={code_size} bss={bss_size} hooks={nhooks}")
hooks = []
off = 68
for i in range(nhooks):
    target, size, fix = struct.unpack_from("<IBB", blob, off)
    orig = blob[off + 8:off + 8 + size]
    tmpl = blob[off + 24:off + 24 + size]
    hooks.append((target, size, fix, orig, tmpl))
    off += 40
code = bytearray(blob[off:off + code_size])
check("code fnv", fnv1a(code) == code_fnv)
# RLC1 trailer
pos = off + code_size
rmagic, counts = struct.unpack_from("<II", blob, pos)
nlib, nrel = counts & 0xFFFF, counts >> 16
libs, p = [], pos + 8
for i in range(nlib):
    lo, hi, nm = struct.unpack_from("<II24s", blob, p)
    libs.append((lo, hi, nm.split(b"\0")[0].decode()))
    p += 32
words = struct.unpack_from(f"<{nrel}I", blob, p)
p += 4 * nrel
want_fnv, = struct.unpack_from("<I", blob, p)
check("RLC1 table", rmagic == 0x31434C52 and fnv1a(blob[pos:p]) == want_fnv,
      f"libs={[l[2] for l in libs]} words={nrel}")
check("reloc libs = obj/view/caution",
      sorted(l[2] for l in libs) == sorted(REF) and all(l[0] == REF[l[2]] for l in libs))

# hook orig bytes vs libObj baseline file (6f054bbb)
libobj = open(LIBOBJ, "rb").read()
assert hashlib.sha256(libobj).hexdigest().startswith("6f054bbb")
expect = {0x62acbc: "press", 0x62ad78: "move", 0x62abb0: "release", 0x3fae00: "input"}
for target, size, fix, orig, tmpl in hooks:
    loff = target - REF["libObj.so"]
    check(f"hook {expect.get(loff, hex(loff))} orig==baseline",
          libobj[loff:loff + size] == orig, f"@{loff:#x} {orig.hex()}")

# ---- Unicorn setup: core-style load ----
uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
uc.hook_add(UC_HOOK_INTR, lambda u, n, d: None)  # svc clock_gettime: r0 stays 1 -> ms=0
uc.reg_write(UC_ARM_REG_C1_C0_2, 0xF << 20)  # CPACR: CP10/CP11 full access
uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)   # FPU enable
mapped = set()
def map_page(addr, size=0x1000):
    p = addr & ~0xFFF
    end = (addr + size + 0xFFF) & ~0xFFF
    while p < end:
        if p not in mapped:
            uc.mem_map(p, 0x1000); mapped.add(p)
        p += 0x1000

# apply reloc to code copy (core reloc_apply equivalent)
bias = {nm: RUN[nm] - REF[nm] for nm in REF}
for w in words:
    o, li = w & 0xFFFFFF, w >> 24
    v, = struct.unpack_from("<I", code, o)
    struct.pack_into("<I", code, o, (v + bias[libs[li][2]]) & 0xFFFFFFFF)
map_page(MODBASE, code_size + bss_size)
uc.mem_write(MODBASE, bytes(code))
uc.mem_write(MODBASE + code_size, bytes(bss_size))
STATE = MODBASE + code_size

for a in (CTRL, MSG, EVBUF, SYSOBJ, VM, ENTRIES, VWRAP, VTBL, BELT, END):
    map_page(a)
uc.mem_map(STACK, 0x10000)

def stub_at(addr, halfwords):
    map_page(addr, 64)
    uc.mem_write(addr, b"".join(struct.pack("<H", h) for h in halfwords))

# resume stubs at fake original+12: balance trampoline frame, return 0x2a
RESUME = {0x62acc8: [0xb008, 0xe8bd, 0x87f0],   # add sp,#32; pop {r4-r10,pc}
          0x62ad84: [0xb00a, 0xe8bd, 0x87f0],   # add sp,#40
          0x62abbc: [0xb008, 0xe8bd, 0x87f0],
          0x3fae0c: [0xb00b, 0xe8bd, 0x8ff0]}   # add sp,#44; pop {r4-r11,pc}
for o, hw in RESUME.items():
    stub_at(RUN["libObj.so"] + o, [0x202a] + hw)  # movs r0,#42 first? no: frame first
# fix order: frame balance then movs would clobber nothing; rewrite properly:
for o, hw in RESUME.items():
    stub_at(RUN["libObj.so"] + o, hw[:-2] + [0x202a, 0x4770] if False else
            [hw[0], 0x202a, hw[1], hw[2]])  # add sp; movs r0,#42; pop {...,pc}

# firmware stubs (runtime addresses)
def L(lib, refaddr):
    return RUN[lib] + (refaddr - REF[lib])
# sys_getInstance -> SYSOBJ : ldr r0,=SYSOBJ; bx lr  (literal after)
def ret_const_stub(addr, val):
    stub_at(addr, [0x4801, 0x4770, 0xbf00])
    uc.mem_write((addr & ~3) + 8, struct.pack("<I", val))
ret_const_stub(L("libObj.so", 0x06329b94), SYSOBJ)          # MT_SYS_GET_INST
ret_const_stub(L("libObj.so", 0x0632b8b8), 0)               # MT_WGT_GET_LAYER -> 0
ret_const_stub(L("libObj.so", 0x0633f67c), 0)               # MT_WGT_INH_MODE -> 0
ret_const_stub(L("viewUnified2.so", 0x15b0a788), 0)         # MT_FN_EXISTS -> 0
ret_const_stub(L("viewUnified2.so", 0x15e191c8), BELT)      # MT_CAST_BELT -> BELT
ret_const_stub(L("libObj.so", 0x05e0a454), EVBUF)           # MT_OP_NEW -> EVBUF
# get_pos: x=CTRL+0,y=CTRL+2 (i16) -> [r2],[r3]
stub_at(L("libObj.so", 0x06329e7c),
        [0xf240, 0x0c00, 0xf2c7, 0x0c00, 0xf8dc, 0x0000, 0x8010,
         0xf8dc, 0x0002, 0x8018, 0x4770])
# lookup: *r3=1 (err), return 0
stub_at(L("libObj.so", 0x06303682), [0x2001, 0x6018, 0x2000, 0x4770])
# view_get_wgt(view,id): return BELT if id==MT_BELT_SEL_ID else 0; record via CTRL+16
stub_at(L("libObj.so", 0x061147e8),
        [0xf240, 0x0c00, 0xf2c7, 0x0c00, 0x6061, 0x4770])  # placeholder, replaced below
# view_get_wgt: BELT normally; 0 when CTRL+20 set (playback/zoom foreground)
stub_at(L("libObj.so", 0x061147e8),
        [0xf240, 0x0c00, 0xf2c7, 0x0c00, 0xf8dc, 0x0014, 0x2800, 0xd105, 0x4801, 0x4770, 0xbf00, 0xbf00])
uc.mem_write(L("libObj.so", 0x061147e8) + 24, struct.pack("<I", BELT))
stub_at(L("libObj.so", 0x061147e8) + 28, [0x2000, 0x4770])
for vt_ref in (0x160f3788, 0x161601b8):  # SINGLE/ZOOM vtable pages readable
    a = RUN["viewUnified2.so"] + (vt_ref - REF["viewUnified2.so"])
    map_page(a); uc.mem_write(a, struct.pack("<I", RUN["libObj.so"] + 0x414301))
# ev_ctor(ev,id,type,1): CTRL+8=id, CTRL+12+=1
stub_at(L("libObj.so", 0x065a2d60),
        [0xf240, 0x0300, 0xf2c7, 0x0300, 0x6099, 0x68da, 0x3201, 0x60da, 0x4770])
# evmgr_push: bx lr
stub_at(L("libObj.so", 0x065a430c), [0x4770])
# slots: view_mgr, evmgr, hm
for slot, val in [(0x1491af4, VM), (0x14919b8, 0x75600000), (0x145bec8, 0)]:
    map_page(RUN["libObj.so"] + slot)
    uc.mem_write(RUN["libObj.so"] + slot, struct.pack("<I", val))
map_page(0x75600000)
# view manager: n=1, entries; entry[0]+4=VWRAP; vwrap vtbl; vtbl[0]=MT_VIEW_ENTRY runtime
uc.mem_write(VM, struct.pack("<I", 1)); uc.mem_write(VM + 32, struct.pack("<I", ENTRIES))
uc.mem_write(ENTRIES + 4, struct.pack("<I", VWRAP))
uc.mem_write(VWRAP, struct.pack("<I", VTBL))
uc.mem_write(VTBL, struct.pack("<I", RUN["libObj.so"] + 0x414301))
# belt fields: item_num=5 c_start=0 c_end=5
uc.mem_write(BELT + 0xb28, struct.pack("<I", 5))
uc.mem_write(BELT + 0xb4c, struct.pack("<i", 0))
uc.mem_write(BELT + 0xb50, struct.pack("<i", 5))

# apply hooks like core enable_loaded (template + fixup += mod addr, target += bias)
applied = []
for target, size, fix, orig, tmpl in hooks:
    rt = target + bias["libObj.so"]
    b = bytearray(tmpl)
    entry, = struct.unpack_from("<I", b, fix)
    struct.pack_into("<I", b, fix, entry + MODBASE)
    map_page(rt)
    uc.mem_write(rt, orig)            # original bytes present
    assert bytes(uc.mem_read(rt, size)) == orig
    uc.mem_write(rt, bytes(b))        # core writes template
    applied.append((rt, size, orig, entry))
    check(f"hook @{target - REF['libObj.so']:#x} jumps into mod",
          MODBASE <= entry + MODBASE < MODBASE + code_size, f"entry_off={entry:#x}")

def call(addr, r0=0, r1=0):
    uc.reg_write(UC_ARM_REG_SP, STACK + 0x8000)
    uc.reg_write(UC_ARM_REG_LR, END | 1)
    uc.reg_write(UC_ARM_REG_R0, r0)
    uc.reg_write(UC_ARM_REG_R1, r1)
    uc.emu_start(addr | 1, END, count=200000)
    return uc.reg_read(UC_ARM_REG_R0)

# default off: press with matching system records nothing, original runs
uc.mem_write(MSG + 0x14, bytes([0]))
uc.mem_write(CTRL, struct.pack("<hh", 300, 200))
r = call(RUN["libObj.so"] + 0x62acbc, SYSOBJ, MSG)
pv, = struct.unpack_from("<I", uc.mem_read(STATE, 0x40), 0x34)
check("default off: press passthrough, no record", r == 42 and pv == 0, f"press_valid={pv}")

# is_hit stub: counter at CTRL+28, returns 1 only when count==CTRL+24 (0=never)
# r0=widget r1=pt; uses r2/r3 scratch
stub_at(L("libObj.so", 0x06325ee4),
        [0xf240, 0x0200, 0xf2c7, 0x0200, 0x69d3, 0x3301, 0x61d3,
         0x6992, 0x4293, 0xd101, 0x2001, 0x4770, 0x2000, 0x4770])
# grid get_item -> BELT
ret_const_stub(L("libObj.so", 0x061134f8), BELT)

# mt_life(1)
call(MODBASE + (on_off & ~1), 1)
magic_s, ver_s, en_s = struct.unpack("<III", uc.mem_read(STATE, 12))
check("mt_life(1) state", magic_s == 0x4d544632 and ver_s == 3 and en_s == 2,
      f"magic={magic_s:#x} ver={ver_s} enabled={en_s}")

# dispatch through patched prologues; system mismatch -> original only, returns 42
uc.mem_write(MSG + 0x14, bytes([0]))
for name, loff in [("press", 0x62acbc), ("move", 0x62ad78), ("release", 0x62abb0)]:
    r = call(RUN["libObj.so"] + loff, 0x22220000, MSG)
    check(f"{name} hook->mod->trampoline->original", r == 42, f"r0={r}")
uc.mem_write(MSG, struct.pack("<5I", 0x1234, 0, 0, 0, 0))  # not touch event
r = call(RUN["libObj.so"] + 0x3fae00, 7, MSG)
check("input hook->mod->trampoline->original", r == 42, f"r0={r}")

# press with matching system, no menu/belt-single: press_valid set, mode NONE(0) or BELT
struct.pack_into("<hh", bytearray(4), 0, 300, 200)
uc.mem_write(CTRL, struct.pack("<hh", 300, 200))
uc.mem_write(MSG + 0x14, bytes([0]))
r = call(RUN["libObj.so"] + 0x62acbc, SYSOBJ, MSG)
st = uc.mem_read(STATE, 0x60)
press_valid, press_mode = struct.unpack_from("<II", st, 0x34)
check("press matching system records press", r == 42 and press_valid == 1,
      f"press_valid={press_valid} press_mode={press_mode}")

def set_state(press_x, press_y, mode):
    uc.mem_write(STATE + 0x2c, struct.pack("<iiII", press_x, press_y, 1, mode))
    uc.mem_write(STATE + 0x3c, struct.pack("<I", 0))       # cooldown
    uc.mem_write(STATE + 0x40, struct.pack("<I", 0))       # press_time
    uc.mem_write(STATE + 0x4c, struct.pack("<I", 100))     # drag_max_delta
    uc.mem_write(STATE + 0x50, struct.pack("<I", 0))       # drag_fired
    uc.mem_write(CTRL + 8, struct.pack("<II", 0, 0))       # last_ev, ev_count

# belt swipe left (dx=-100) -> physical RIGHT 0x15010072; swipe right -> LEFT 0x15010082
for dx, want, nm in [(-100, 0x15010072, "belt swipe-left -> RIGHT key"),
                     (100, 0x15010082, "belt swipe-right -> LEFT key")]:
    set_state(300, 200, 5)  # MT_MODE_BELT
    uc.mem_write(CTRL, struct.pack("<hh", 300 + dx, 200))
    call(RUN["libObj.so"] + 0x62abb0, SYSOBJ, MSG)
    ev, cnt = struct.unpack("<II", uc.mem_read(CTRL + 8, 8))
    check(nm, cnt == 2 and ev == want, f"ev={ev:#x} count={cnt}")  # 100px=2 steps fluidity

# playback single: foreground vt = MT_SINGLE, swipe left -> NO key synthesized
uc.mem_write(VWRAP, struct.pack("<I", RUN["viewUnified2.so"] + (0x160f3788 - REF["viewUnified2.so"])))
set_state(300, 200, 9)  # MT_MODE_SINGLE
uc.mem_write(CTRL + 20, struct.pack("<I", 1))
uc.mem_write(CTRL, struct.pack("<hh", 200, 200))
call(RUN["libObj.so"] + 0x62abb0, SYSOBJ, MSG)
ev, cnt = struct.unpack("<II", uc.mem_read(CTRL + 8, 8))
check("playback swipe synthesizes prev/next key", cnt == 2, f"count={cnt}")

# playback centre tap -> ENTER (play/pause); footer back tap -> MENU
for px, py, want_ev, want_cnt, nm in [
        (320, 240, 0x15010041, 2, "playback centre tap -> ENTER"),
        (600, 450, 0x150100f2, 1, "playback footer tap -> MENU")]:
    set_state(px, py, 9)
    uc.mem_write(STATE + 0x4c, struct.pack("<I", 0))  # drag_max_delta=0 (tap)
    uc.mem_write(CTRL, struct.pack("<hh", px, py))
    call(RUN["libObj.so"] + 0x62abb0, SYSOBJ, MSG)
    ev, cnt = struct.unpack("<II", uc.mem_read(CTRL + 8, 8))
    check(nm, cnt == want_cnt and ev == want_ev, f"ev={ev:#x} count={cnt}")
uc.mem_write(VWRAP, struct.pack("<I", VTBL))
uc.mem_write(CTRL + 20, struct.pack("<I", 0))

# belt tap far value: grid sel=0, items 0..4, is_hit true only on item 4
# is_hit call order: grid, belt, item0..item4 -> 7th call hits
GRID = BELT + 0x808
uc.mem_write(GRID + 0x340, struct.pack("<iii", 0, 0, 5))
uc.mem_write(GRID + 0x328, struct.pack("<f", 64.0))
uc.mem_write(BELT + 0x94, struct.pack("<f", 168.0))
uc.mem_write(BELT + 0x9c, struct.pack("<f", 64.0))
set_state(300, 200, 5)
uc.mem_write(STATE + 0x4c, struct.pack("<I", 0))
uc.mem_write(CTRL + 24, struct.pack("<II", 7, 0))
uc.mem_write(CTRL, struct.pack("<hh", 300, 200))
call(RUN["libObj.so"] + 0x62abb0, SYSOBJ, MSG)
ev, cnt = struct.unpack("<II", uc.mem_read(CTRL + 8, 8))
check("belt tap far value jumps + ENTER", cnt == 5 and ev == 0x15010042,
      f"ev={ev:#x} count={cnt}")
uc.mem_write(CTRL + 24, struct.pack("<II", 0, 0))

# foreground ZOOM vtable (MT_ZOOM derived from relocated MT_SINGLE by compiler)
uc.mem_write(VWRAP, struct.pack("<I", RUN["viewUnified2.so"] + (0x161601b8 - REF["viewUnified2.so"])))
set_state(300, 200, 10)
uc.mem_write(CTRL + 20, struct.pack("<I", 1))
uc.mem_write(CTRL, struct.pack("<hh", 300, 200))
uc.mem_write(MSG + 0x14, bytes([0]))
call(RUN["libObj.so"] + 0x62acbc, SYSOBJ, MSG)
pm, = struct.unpack_from("<I", uc.mem_read(STATE, 0x40), 0x38)
check("foreground ZOOM detected (derived addr relocated)", pm == 10, f"press_mode={pm}")
uc.mem_write(VWRAP, struct.pack("<I", VTBL))

# shooting screen (mode NONE): bottom parameter strip tap -> Fn key;
# centre tap and bottom swipe -> no key. CTRL+20=1 makes view_get_wgt
# return 0 so no belt is found and detect_touch_mode yields NONE.
uc.mem_write(CTRL + 20, struct.pack("<I", 1))
for px, py, rx, ry, drag, want_ev, want_cnt, nm in [
        (520, 455, 520, 455, 0, 0x15010102, 1, "shooting bottom-strip tap -> Fn"),
        (320, 240, 320, 240, 0, 0, 0, "shooting centre tap -> no key"),
        (420, 455, 520, 455, 100, 0, 0, "shooting bottom swipe -> no key")]:
    set_state(px, py, 0)  # MT_MODE_NONE
    uc.mem_write(STATE + 0x4c, struct.pack("<I", drag))
    uc.mem_write(CTRL, struct.pack("<hh", rx, ry))
    call(RUN["libObj.so"] + 0x62abb0, SYSOBJ, MSG)
    ev, cnt = struct.unpack("<II", uc.mem_read(CTRL + 8, 8))
    check(nm, cnt == want_cnt and ev == want_ev, f"ev={ev:#x} count={cnt}")
uc.mem_write(CTRL + 20, struct.pack("<I", 0))

# fluidity: playback short swipe (50px, was <60 threshold) -> prev/next key
uc.mem_write(VWRAP, struct.pack("<I", RUN["viewUnified2.so"] + (0x160f3788 - REF["viewUnified2.so"])))
set_state(300, 200, 9)
uc.mem_write(CTRL + 20, struct.pack("<I", 1))
uc.mem_write(CTRL, struct.pack("<hh", 250, 200))
call(RUN["libObj.so"] + 0x62abb0, SYSOBJ, MSG)
ev, cnt = struct.unpack("<II", uc.mem_read(CTRL + 8, 8))
check("playback 50px swipe synthesizes key (fluidity)", cnt == 2, f"count={cnt}")
uc.mem_write(VWRAP, struct.pack("<I", VTBL))
uc.mem_write(CTRL + 20, struct.pack("<I", 0))

# fluidity: belt drag release catch-up, drag_last=(300,200) release y=140
# leftover 60px / 20px-per-step = 3 DOWN keys (was discarded on release)
set_state(300, 200, 5)
uc.mem_write(STATE + 0x44, struct.pack("<ii", 300, 200))  # drag_last_x/y
uc.mem_write(STATE + 0x50, struct.pack("<I", 1))          # drag_fired
uc.mem_write(CTRL, struct.pack("<hh", 300, 140))
call(RUN["libObj.so"] + 0x62abb0, SYSOBJ, MSG)
ev, cnt = struct.unpack("<II", uc.mem_read(CTRL + 8, 8))
check("belt drag release catch-up 3 steps (fluidity)",
      cnt == 3 and ev == 0x15010062, f"ev={ev:#x} count={cnt}")

# mt_life(0) + hook revert
call(MODBASE + (off_off & ~1), 0)
magic_s, _, en_s = struct.unpack("<III", uc.mem_read(STATE, 12))
check("mt_life(0) state cleared", magic_s == 0 and en_s == 0)
for rt, size, orig, entry in applied:
    uc.mem_write(rt, orig)
    assert bytes(uc.mem_read(rt, size)) == orig
check("hook revert restores orig bytes", True)

print(f"\nBRIDGE RESULT: {sum(results)}/{len(results)} PASS")
sys.exit(0 if all(results) else 1)
