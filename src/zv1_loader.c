/* ZV-1 Mod Loader v2 preload loader — see docs/DESIGN.md.
 *
 * One source, two builds:
 *  - camera: arm-linux-gnueabi-gcc -shared -fPIC -fvisibility=hidden, installed as
 *    /setting/zv1_mlv2_loader.so and loaded into im.elf via /setting/mode/preload +
 *    /setting/mode/dmode ("3p"). The constructor gates on the process name and spawns
 *    a detached worker thread in im.elf only.
 *  - host test (-DZV1L_HOST_TEST): the same logic compiled for the host, with the platform
 *    layer redirected into a sandbox directory + registered memory regions, driven by
 *    test_zv1_loader_host.c. No camera code path differs except the platform leaves below.
 */
#include "zv1_loader.h"
#include "zv1_sha256.h"
#include "zv1_pins.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifndef ZV1L_HOST_TEST
#include <fcntl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <dirent.h>
#include <errno.h>
#endif

/* ------------------------------------------------------------------ */
/* Layout data (zv1_layout.py; the guard's family originals are byte-  */
/* identical on ZV-1, verified there).                                 */
/* ------------------------------------------------------------------ */
static const uint8_t ORIG_SET_ROOT[16] = {0x04, 0x46, 0x00, 0xaf, 0x51, 0xb1, 0x00, 0xf5,
                                          0xc2, 0x33, 0x03, 0xf5, 0x2b, 0x73, 0x19, 0x60};
static const uint8_t ORIG_REFRESH[16]  = {0x2d, 0xe9, 0xf0, 0x4f, 0x9b, 0xb0, 0x06, 0xaf,
                                          0x04, 0x46, 0x07, 0xf1, 0x20, 0x00, 0x4f, 0xf0};
static const uint8_t ORIG_OPEN_ITEM[12] = {0x00, 0xf5, 0xc2, 0x33, 0x03, 0xf5,
                                           0x2c, 0x73, 0x2d, 0xe9, 0xf0, 0x43};
static const uint8_t PATCH_RECT[8] = {0x15, 0x02, 0x00, 0x00, 0x5b, 0x00, 0x42, 0x00};
static const uint8_t ZERO8[8] = {0};

static const char *const SD_ROOTS[] = {
    "/setting/mlv2_pkg",
    "/mnt",
    "/mnt/mmca1",
    "/media/mmca1",
    "/mnt/sd"
};

#define ZV1_CORE_MAGIC 0x52434c4du /* "MLCR" */

static uint32_t fnv1a(const uint8_t *b, uint32_t n) {
    uint32_t h = 2166136261u;
    for (uint32_t i = 0; i < n; i++) h = (h ^ b[i]) * 16777619u;
    return h;
}

static uint32_t rd32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

/* Hook branches, byte-for-byte the guard's encoding (SET_ROOT_PAD = 0: the ZV-1 site is
 * 4-aligned): ldr.w pc, [pc, #0]; .word entry; then NOPs / the original tail. */
static void build_branches(uint32_t sr, uint32_t rf, uint32_t oi,
                           uint8_t b_sr[16], uint8_t b_rf[16], uint8_t b_oi[12]) {
    static const uint8_t head[4] = {0xdf, 0xf8, 0x00, 0xf0};
    static const uint8_t nop2[2] = {0x00, 0xbf};
    for (int i = 0; i < 8; i++) memcpy(b_sr + 2 * i, nop2, 2);
    memcpy(b_sr, head, 4);
    memcpy(b_sr + 4, &sr, 4);
    memcpy(b_rf, head, 4);
    memcpy(b_rf + 4, &rf, 4);
    memcpy(b_rf + 8, "\x00\xbf\x00\xbf\x00\xbf\x4f\xf0", 8);
    memcpy(b_oi, head, 4);
    memcpy(b_oi + 4, &oi, 4);
    memcpy(b_oi + 8, ORIG_OPEN_ITEM + 8, 4);
}

/* Library base from a /proc/<pid>/maps text: start of the first mapping at file offset 0 whose
 * path ends with "/<leaf>" (the guard's rule). Returns 0 when absent. */
static uint32_t maps_base(const char *maps, const char *leaf) {
    size_t n = strlen(leaf);
    const char *p = maps;
    while (*p) {
        const char *eol = strchr(p, '\n');
        size_t len = eol ? (size_t)(eol - p) : strlen(p);
        unsigned lo, hi, off;
        if (len > n + 1 && sscanf(p, "%x-%x %*4s %x", &lo, &hi, &off) == 3 && off == 0 &&
            !memcmp(p + len - n, leaf, n) && p[len - n - 1] == '/')
            return lo;
        if (!eol) break;
        p = eol + 1;
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* Fail counter (write-ahead crash evidence; see DESIGN.md §4).        */
/* ------------------------------------------------------------------ */
static uint32_t fails_read(void) {
    uint8_t *buf;
    uint32_t len, v = 0;
    if (zv1l_read_all(ZV1_FAILS_PATH, &buf, &len)) return 0;
    for (uint32_t i = 0; i < len && buf[i] >= '0' && buf[i] <= '9'; i++) v = v * 10 + (uint32_t)(buf[i] - '0');
    free(buf);
    return v;
}

/* Fixed 2-byte in-place overwrite without O_TRUNC (P1-B fix):
 * On single-FAT FAT12 (/setting, nfats=1, 16 KiB clusters), O_TRUNC frees and reallocates
 * the FAT entry on every write and leaves a 0-byte window on power loss. Overwriting 2 bytes
 * at offset 0 without O_TRUNC touches only the existing data sector and never mutates FAT1. */
static int fails_write(uint32_t v) {
    char buf[2];
    if (v > 9u) v = 9u;
    buf[0] = (char)('0' + v);
    buf[1] = '\n';
    return zv1l_write_inplace(ZV1_FAILS_PATH, buf, 2u);
}

/* ------------------------------------------------------------------ */
/* Request (mlv2.req) parsing — the guard's ML2Q v2 format.            */
/* ------------------------------------------------------------------ */
struct request {
    uint32_t shim_size, fnv, entries[3], nrel;
    const uint8_t *shim;      /* points into the file image */
    const uint32_t *relocs;   /* points into the file image */
};

static int request_parse(const uint8_t *buf, uint32_t len, struct request *r) {
    if (len < 36) return -1;
    uint32_t h[9];
    for (int i = 0; i < 9; i++) h[i] = rd32(buf + 4 * i);
    if (h[0] != ZV1_REQ_MAGIC || h[1] != 2u || h[2] != ZV1_SHIM_ADDR) return -1;
    if (!h[3] || h[3] > ZV1_SHIM_CAP || (h[3] & 3u)) return -1;
    if (!h[8] || h[8] > 4u) return -1;
    uint32_t shim_off = 36 + 12 * h[8];
    if (shim_off + h[3] + 4 > len) return -1;
    const uint8_t *shim = buf + shim_off;
    if (fnv1a(shim, h[3]) != h[7]) return -1;
    if (rd32(shim) != 0) return -1;   /* slot word must start zero */
    for (int i = 0; i < 3; i++) {
        uint32_t e = h[4 + i];
        if (!(e & 1u) || e < ZV1_SHIM_ADDR || e >= ZV1_SHIM_ADDR + h[3]) return -1;
        r->entries[i] = e;
    }
    uint32_t nrel = rd32(buf + shim_off + h[3]);
    if (nrel > 256u) return -1;
    if (shim_off + h[3] + 4 + 4 * nrel != len) return -1;
    const uint32_t *rel = (const uint32_t *)(buf + shim_off + h[3] + 4);
    for (uint32_t i = 0; i < nrel; i++) {
        uint32_t off = rel[i] & 0x3fffffffu;
        if (off < 4u || off + 4u > h[3] || (off & 3u) || (rel[i] >> 30) > 1u) return -1;
    }
    r->shim_size = h[3];
    r->fnv = h[7];
    r->shim = shim;
    r->nrel = nrel;
    r->relocs = rel;
    return 0;
}

static int sha256_of_file(const char *path, uint8_t out[32]) {
    uint8_t *buf;
    uint32_t len;
    if (zv1l_read_all(path, &buf, &len)) return -1;
    zv1_sha256(buf, len, out);
    free(buf);
    return 0;
}

static int pin_match(const uint8_t digest[32], const char *pin_hex) {
    char hex[65];
    zv1_sha256_hex(digest, hex);
    return !strcmp(hex, pin_hex);
}

/* ------------------------------------------------------------------ */
/* Worker                                                              */
/* ------------------------------------------------------------------ */
enum zv1l_result zv1l_worker(void) {
    uint32_t fails = fails_read();
    if (fails >= ZV1_MAX_FAILS) {
        zv1l_log("fails_exhausted", fails);
        return ZV1L_FAILS_EXHAUSTED;
    }

    /* 1. Locate the SD package. Absence is a normal state: stay silent, touch nothing. */
    char pkg_dir[128] = {0}, req_path[192], core_src[192], mods_src[192];
    int have_pkg = 0;
    for (unsigned i = 0; i < sizeof(SD_ROOTS) / sizeof(SD_ROOTS[0]) && !have_pkg; i++) {
        char cand[192];
        snprintf(cand, sizeof(cand), "%s/boot-mod-loader/mlv2.req", SD_ROOTS[i]);
        if (zv1l_exists(cand)) {
            snprintf(pkg_dir, sizeof(pkg_dir), "%s/boot-mod-loader", SD_ROOTS[i]);
            snprintf(mods_src, sizeof(mods_src), "%s/mods", SD_ROOTS[i]);
            have_pkg = 1;
        }
    }
    if (!have_pkg) return ZV1L_NO_PACKAGE;
    snprintf(req_path, sizeof(req_path), "%s/mlv2.req", pkg_dir);
    snprintf(core_src, sizeof(core_src), "%s/core.bin", pkg_dir);

    /* 2. Validate the package against the compiled-in pins before touching anything else.
     *    Also extract expected_core_fnv from core.bin header (+12), which shim.bin writes
     *    into ShimState+4 upon successful core load (P1-2 fix: do NOT compare against req.fnv). */
    uint8_t digest[32];
    uint8_t *req_buf = 0, *core_buf = 0;
    uint32_t req_len = 0, core_len = 0, expected_core_fnv = 0;
    struct request req;
    int pkg_bad = 0;
    if (zv1l_read_all(req_path, &req_buf, &req_len)) {
        pkg_bad = 1;
    } else {
        zv1_sha256(req_buf, req_len, digest);
        if (!pin_match(digest, ZV1_PIN_REQ_SHA256) || request_parse(req_buf, req_len, &req))
            pkg_bad = 1;
    }
    if (!pkg_bad) {
        if (zv1l_read_all(core_src, &core_buf, &core_len)) {
            pkg_bad = 1;
        } else {
            zv1_sha256(core_buf, core_len, digest);
            if (!pin_match(digest, ZV1_PIN_CORE_SHA256) || core_len < 20u ||
                rd32(core_buf) != ZV1_CORE_MAGIC || rd32(core_buf + 12) != ZV1_PIN_CORE_FNV) {
                pkg_bad = 1;
            } else {
                expected_core_fnv = ZV1_PIN_CORE_FNV;
            }
        }
    }
    free(core_buf);
    if (pkg_bad) {
        free(req_buf);
        fails_write(fails + 1);
        zv1l_log("bad_package", fails + 1);
        return ZV1L_BAD_PACKAGE;
    }

    /* 3. Wait for the /tmp_bt tmpfs (the SD worker's mount; creating dirs before it mounts
     *    would hide them under the mount point). */
    int tmpbt_ok = 0;
    for (int i = 0; i < 240 && !tmpbt_ok; i++) {
        uint8_t *mounts;
        uint32_t mlen;
        if (!zv1l_read_all("/proc/mounts", &mounts, &mlen)) {
            tmpbt_ok = strstr((const char *)mounts, " /tmp_bt tmpfs ") != 0;
            free(mounts);
        }
        if (!tmpbt_ok) zv1l_sleep_ms(500);
    }
    if (!tmpbt_ok) { free(req_buf); return ZV1L_TMPBT_TIMEOUT; }

    /* 4. Wait for both target libraries in our own maps. */
    uint32_t view_base = 0, testcmd_base = 0;
    for (int i = 0; i < 480 && (!view_base || !testcmd_base); i++) {
        uint8_t *maps;
        uint32_t mlen;
        if (!zv1l_read_all("/proc/self/maps", &maps, &mlen)) {
            if (!view_base) view_base = maps_base((const char *)maps, "viewUnified2.so");
            if (!testcmd_base) testcmd_base = maps_base((const char *)maps, "libtestcmd.so");
            free(maps);
        }
        if (!view_base || !testcmd_base) zv1l_sleep_ms(250);
    }
    if (!view_base || !testcmd_base) { free(req_buf); return ZV1L_LIBS_TIMEOUT; }
    uint32_t view_bias = view_base - ZV1_REF_VIEW_BASE;
    uint32_t testcmd_bias = testcmd_base - ZV1_REF_TESTCMD_BASE;

    /* 5. Stage core + mods into /tmp_bt (the shim loads the core from MLV2_CORE_PATH). */
    char names[16][64];
    int nmods = zv1l_list_mods(mods_src, names, 16);
    if (zv1l_mkdir_p(ZV1_STAGE_DIR) || zv1l_mkdir_p(ZV1_MODS_DIR) ||
        zv1l_copy(core_src, ZV1_CORE_DST)) {
        free(req_buf);
        zv1l_log("stage_fail", 0);
        return ZV1L_STAGE_FAIL;
    }
    for (int i = 0; i < nmods; i++) {
        char src[512], dst[512];
        if (snprintf(src, sizeof(src), "%s/%s", mods_src, names[i]) >= (int)sizeof(src) ||
            snprintf(dst, sizeof(dst), "%s/%s", ZV1_MODS_DIR, names[i]) >= (int)sizeof(dst) ||
            zv1l_copy(src, dst)) { free(req_buf); zv1l_log("stage_fail", 1); return ZV1L_STAGE_FAIL; }
    }
    if (sha256_of_file(ZV1_CORE_DST, digest) || !pin_match(digest, ZV1_PIN_CORE_SHA256)) {
        free(req_buf);
        zv1l_log("stage_fail", 2);
        return ZV1L_STAGE_FAIL;
    }
    zv1l_write_all(ZV1_MANAGED_MARK, "", 0);

    /* 6. Relocate the shim for the live layout (the guard's rule: word += bias by kind). */
    uint8_t *shim = (uint8_t *)malloc(ZV1_SHIM_CAP);
    if (!shim) { free(req_buf); return ZV1L_STAGE_FAIL; }
    memset(shim, 0, ZV1_SHIM_CAP);
    memcpy(shim, req.shim, req.shim_size);
    for (uint32_t i = 0; i < req.nrel; i++) {
        uint32_t off = req.relocs[i] & 0x3fffffffu;
        uint32_t w = rd32(shim + off) + ((req.relocs[i] >> 30) ? view_bias : testcmd_bias);
        memcpy(shim + off, &w, 4);
    }
    uint32_t entries[3];
    for (int i = 0; i < 3; i++) entries[i] = req.entries[i] + testcmd_bias;
    uint8_t b_sr[16], b_rf[16], b_oi[12];
    build_branches(entries[0], entries[1], entries[2], b_sr, b_rf, b_oi);

    uint32_t cave = testcmd_base + ZV1_CAVE_OFF;
    uint32_t h_sr = view_base + ZV1_HOOK_SET_ROOT_OFF;
    uint32_t h_rf = view_base + ZV1_HOOK_REFRESH_OFF;
    uint32_t h_oi = view_base + ZV1_HOOK_OPEN_ITEM_OFF;
    uint32_t rct1 = view_base + ZV1_RECT1_OFF;
    uint32_t rct2 = view_base + ZV1_RECT2_OFF;

    /* 7. Inspect the current state; anything unrecognized is a hard refusal. */
    uint8_t cur[16], cur_cave[ZV1_SHIM_CAP];
    int hooks_stock, hooks_ours, cave_zero, cave_ours, rect_ok;
    if (zv1l_mem_read(cave, cur_cave, req.shim_size) ||
        zv1l_mem_read(h_sr, cur, 16)) { free(shim); free(req_buf); return ZV1L_STATE_REFUSED; }
    hooks_stock = !memcmp(cur, ORIG_SET_ROOT, 16);
    hooks_ours = !memcmp(cur, b_sr, 16);
    if (zv1l_mem_read(h_rf, cur, 16)) { free(shim); free(req_buf); return ZV1L_STATE_REFUSED; }
    hooks_stock = hooks_stock && !memcmp(cur, ORIG_REFRESH, 16);
    hooks_ours = hooks_ours && !memcmp(cur, b_rf, 16);
    if (zv1l_mem_read(h_oi, cur, 12)) { free(shim); free(req_buf); return ZV1L_STATE_REFUSED; }
    hooks_stock = hooks_stock && !memcmp(cur, ORIG_OPEN_ITEM, 12);
    hooks_ours = hooks_ours && !memcmp(cur, b_oi, 12);
    cave_zero = 1;
    for (uint32_t i = 0; i < req.shim_size; i++) if (cur_cave[i]) { cave_zero = 0; break; }
    cave_ours = !memcmp(cur_cave + 4, shim + 4, req.shim_size - 4);   /* word 0 is the live slot */
    rect_ok = 0;
    uint8_t rect1[8], rect2[8];
    if (!zv1l_mem_read(rct1, rect1, 8) && !zv1l_mem_read(rct2, rect2, 8))
        rect_ok = (!memcmp(rect1, ZERO8, 8) || !memcmp(rect1, PATCH_RECT, 8)) &&
                  (!memcmp(rect2, ZERO8, 8) || !memcmp(rect2, PATCH_RECT, 8));

    if (cave_ours && hooks_ours) {
        free(shim);
        free(req_buf);
        if (fails) fails_write(0);
        zv1l_log("already", req.fnv);
        return ZV1L_ALREADY;
    }
    if (!(cave_zero && hooks_stock && rect_ok)) {
        free(shim);
        free(req_buf);
        fails_write(fails + 1);
        zv1l_log("state_refused", fails + 1);
        return ZV1L_STATE_REFUSED;
    }

    /* 8. Write-ahead fail evidence (hard fail-closed if persist fails: P2-1 fix),
     *    then install in the guard's order: shim, rect slots, hooks — each write
     *    read back before the next. */
    if (fails_write(fails + 1) != 0) {
        free(shim);
        free(req_buf);
        zv1l_log("fails_write_err", fails + 1);
        return ZV1L_WRITE_FAIL;
    }
    struct { uint32_t addr, size; const uint8_t *to; const uint8_t *from; } plan[6];
    uint8_t zeros_cave[ZV1_SHIM_CAP];
    memset(zeros_cave, 0, sizeof(zeros_cave));
    plan[0] = (typeof(plan[0])){cave, req.shim_size, shim, zeros_cave};
    plan[1] = (typeof(plan[0])){rct1, 8, PATCH_RECT, rect1};
    plan[2] = (typeof(plan[0])){rct2, 8, PATCH_RECT, rect2};
    plan[3] = (typeof(plan[0])){h_sr, 16, b_sr, ORIG_SET_ROOT};
    plan[4] = (typeof(plan[0])){h_rf, 16, b_rf, ORIG_REFRESH};
    plan[5] = (typeof(plan[0])){h_oi, 12, b_oi, ORIG_OPEN_ITEM};
    int step;
    for (step = 0; step < 6; step++) {
        uint8_t back[ZV1_SHIM_CAP];
        if (zv1l_unprotect(plan[step].addr, plan[step].size) ||
            zv1l_mem_write(plan[step].addr, plan[step].to, plan[step].size) ||
            zv1l_mem_read(plan[step].addr, back, plan[step].size) ||
            memcmp(back, plan[step].to, plan[step].size)) {
            zv1l_reprotect(plan[step].addr, plan[step].size);
            break;
        }
        zv1l_flush_cache(plan[step].addr, plan[step].size);
        zv1l_reprotect(plan[step].addr, plan[step].size);
    }
    if (step < 6) {
        for (int j = step; j >= 0; j--) {   /* roll back this step and everything before it */
            if (!zv1l_unprotect(plan[j].addr, plan[j].size)) {
                zv1l_mem_write(plan[j].addr, plan[j].from, plan[j].size);
                zv1l_flush_cache(plan[j].addr, plan[j].size);
                zv1l_reprotect(plan[j].addr, plan[j].size);
            }
        }
        free(shim);
        free(req_buf);
        zv1l_log("write_fail", (uint32_t)step);
        return ZV1L_WRITE_FAIL;
    }
    free(shim);
    free(req_buf);
    zv1l_log("installed", req.fnv);

    /* 9. Proof watch (P1-2 + P1-A + P2 fixes):
     *    Phase 9a (0..20 s): keep write-ahead fails+1 on disk so any boot/patch crash
     *    trips the 3-strike circuit breaker. Validate slot pointer alignment/range before
     *    reading ShimState (M2SH + pinned core.bin FNV 0xfff76e38).
     *    At 20 s alive: hot-patch survived without crashing im.elf; restore fails to
     *    pre-boot value so normal shooting boots without pressing MENU never self-lock.
     *    Phase 9b (20..180 s): keep watching for first MENU open; as soon as a valid
     *    non-zero slot appears, re-arm fails+1 before validating M2SH+core_fnv, and
     *    clear to 0 once full core adoption is verified. */
    for (int i = 0; i < 80; i++) {
        uint32_t slot = 0, magic = 0, core_fnv = 0;
        if (!zv1l_mem_read(cave, &slot, 4) && slot >= 0x10000u && (slot & 3u) == 0u &&
            !zv1l_mem_read(slot, &magic, 4) && magic == ZV1_SHIM_MAGIC &&
            !zv1l_mem_read(slot + 4, &core_fnv, 4) && core_fnv == expected_core_fnv) {
            fails_write(0);
            zv1l_log("active", core_fnv);
            return ZV1L_ACTIVE;
        }
        zv1l_sleep_ms(250);
    }
    fails_write(fails);
    zv1l_log("alive", expected_core_fnv);
    int armed_9b = 0;
    for (int i = 0; i < 640; i++) {
        uint32_t slot = 0, magic = 0, core_fnv = 0;
        if (!zv1l_mem_read(cave, &slot, 4) && slot >= 0x10000u && (slot & 3u) == 0u) {
            if (!armed_9b) {
                fails_write(fails + 1);
                armed_9b = 1;
            }
            if (!zv1l_mem_read(slot, &magic, 4) && magic == ZV1_SHIM_MAGIC &&
                !zv1l_mem_read(slot + 4, &core_fnv, 4) && core_fnv == expected_core_fnv) {
                fails_write(0);
                zv1l_log("active", core_fnv);
                return ZV1L_ACTIVE;
            }
        }
        zv1l_sleep_ms(250);
    }
    zv1l_log("installed_unproven", expected_core_fnv);
    return ZV1L_INSTALLED_UNPROVEN;
}

/* ------------------------------------------------------------------ */
/* Gate + constructor                                                  */
/* ------------------------------------------------------------------ */
int zv1l_gate(void) {
    uint8_t *comm;
    uint32_t len;
    if (zv1l_read_all("/proc/self/comm", &comm, &len)) return 0;
    int ok = len >= 6 && !memcmp(comm, "im.elf", 6) && (len == 6 || comm[6] == '\n');
    free(comm);
    if (!ok) return 0;
    return !zv1l_exists(ZV1_DISABLE_PATH);
}

#ifndef ZV1L_HOST_TEST
static void *worker_main(void *unused) {
    (void)unused;
    zv1l_worker();
    return 0;
}

__attribute__((constructor)) static void zv1l_ctor(void) {
    if (!zv1l_gate()) return;
    pthread_t t;
    pthread_attr_t attr;
    if (pthread_attr_init(&attr)) return;
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    if (pthread_create(&t, &attr, worker_main, 0)) {
        /* Never run the worker synchronously from a constructor: blocking process startup
         * would be worse than not loading at all. */
    }
    pthread_attr_destroy(&attr);
}
#endif

/* ================================================================== */
/* Platform layer: camera build                                        */
/* ================================================================== */
#ifndef ZV1L_HOST_TEST

int zv1l_read_all(const char *path, uint8_t **out, uint32_t *len) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return -1;
    uint32_t cap = 1u << 16, n = 0;
    uint8_t *buf = (uint8_t *)malloc(cap);
    if (!buf) { close(fd); return -1; }
    for (;;) {
        if (n == cap) {
            cap *= 2;
            uint8_t *nb = (uint8_t *)realloc(buf, cap);
            if (!nb) { free(buf); close(fd); return -1; }
            buf = nb;
        }
        ssize_t r = read(fd, buf + n, cap - n);
        if (r < 0) {
            if (errno == EINTR) continue;
            free(buf);
            close(fd);
            return -1;
        }
        if (!r) break;
        n += (uint32_t)r;
    }
    close(fd);
    /* NUL-terminate for the text users (maps/mounts/comm); *len excludes it. */
    if (n == cap) {
        uint8_t *nb = (uint8_t *)realloc(buf, cap + 1);
        if (!nb) { free(buf); return -1; }
        buf = nb;
    }
    buf[n] = 0;
    *out = buf;
    *len = n;
    return 0;
}

int zv1l_write_all(const char *path, const void *data, uint32_t len) {
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return -1;
    const uint8_t *p = (const uint8_t *)data;
    uint32_t left = len;
    while (left) {
        ssize_t w = write(fd, p, left);
        if (w < 0) {
            if (errno == EINTR) continue;
            close(fd);
            return -1;
        }
        p += w;
        left -= (uint32_t)w;
    }
    fsync(fd);
    close(fd);
    return 0;
}

int zv1l_write_inplace(const char *path, const void *data, uint32_t len) {
    int fd = open(path, O_WRONLY | O_CREAT, 0644);
    if (fd < 0) return -1;
    const uint8_t *p = (const uint8_t *)data;
    uint32_t left = len;
    while (left) {
        ssize_t w = write(fd, p, left);
        if (w < 0) {
            if (errno == EINTR) continue;
            close(fd);
            return -1;
        }
        p += w;
        left -= (uint32_t)w;
    }
    fsync(fd);
    close(fd);
    return 0;
}

int zv1l_exists(const char *path) {
    /* Existence only, so access(F_OK) instead of stat(): with a modern glibc
     * toolchain stat() resolves to __stat64_time64@GLIBC_2.34, which the
     * camera's glibc 2.11.2 does not provide at all and the loader would fail
     * the dynamic linker's version check before the constructor runs.
     * access@@GLIBC_2.4 exists in the firmware libc (see docs/DESIGN.md). */
    return access(path, F_OK) == 0;
}

int zv1l_mkdir_p(const char *path) {
    char tmp[256];
    snprintf(tmp, sizeof(tmp), "%s", path);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') {
            *p = 0;
            if (mkdir(tmp, 0755) && errno != EEXIST) return -1;
            *p = '/';
        }
    }
    if (mkdir(tmp, 0755) && errno != EEXIST) return -1;
    return 0;
}

int zv1l_copy(const char *src, const char *dst) {
    uint8_t *buf;
    uint32_t len;
    if (zv1l_read_all(src, &buf, &len)) return -1;
    int rc = zv1l_write_all(dst, buf, len);
    free(buf);
    return rc;
}

int zv1l_list_mods(const char *dir, char (*names)[64], int max) {
    DIR *d = opendir(dir);
    if (!d) return 0;
    int n = 0;
    struct dirent *e;
    while ((e = readdir(d)) && n < max) {
        size_t l = strlen(e->d_name);
        if (l > 4 && l < 64 && !strcmp(e->d_name + l - 4, ".mod")) {
            memcpy(names[n], e->d_name, l + 1);
            n++;
        }
    }
    closedir(d);
    return n;
}

int zv1l_mem_read(uint32_t addr, void *dst, uint32_t n) {
    memcpy(dst, (const void *)(uintptr_t)addr, n);
    return 0;
}

int zv1l_mem_write(uint32_t addr, const void *src, uint32_t n) {
    memcpy((void *)(uintptr_t)addr, src, n);
    return 0;
}

/* Original page perms, recorded by unprotect (few regions, one install per process). */
static struct { uint32_t page; int prot; } g_saved[16];
static int g_saved_n;

int zv1l_unprotect(uint32_t addr, uint32_t n) {
    uint32_t lo = addr & ~0xFFFu, hi = (addr + n + 0xFFFu) & ~0xFFFu;
    for (uint32_t page = lo; page < hi; page += 0x1000) {
        /* Current perms from our own maps; hard abort if unreadable or missing (P2 fix). */
        int prot = 0, found = 0;
        uint8_t *maps;
        uint32_t mlen;
        if (zv1l_read_all("/proc/self/maps", &maps, &mlen)) return -1;
        const char *p = (const char *)maps;
        while (*p) {
            unsigned mlo, mhi;
            char perm[5] = {0};
            if (sscanf(p, "%x-%x %4s", &mlo, &mhi, perm) == 3 && page >= mlo && page < mhi) {
                if (perm[0] == 'r') prot |= PROT_READ;
                if (perm[1] == 'w') prot |= PROT_WRITE;
                if (perm[2] == 'x') prot |= PROT_EXEC;
                found = 1;
                break;
            }
            const char *eol = strchr(p, '\n');
            if (!eol) break;
            p = eol + 1;
        }
        free(maps);
        if (!found) return -1;
        int saved_idx = -1;
        for (int i = 0; i < g_saved_n; i++) {
            if (g_saved[i].page == page) { saved_idx = i; break; }
        }
        if (saved_idx < 0 && g_saved_n < 16) {
            g_saved[g_saved_n].page = page;
            g_saved[g_saved_n].prot = prot;
            g_saved_n++;
        }
        if (mprotect((void *)(uintptr_t)page, 0x1000, prot | PROT_WRITE)) return -1;
    }
    return 0;
}

int zv1l_reprotect(uint32_t addr, uint32_t n) {
    uint32_t lo = addr & ~0xFFFu, hi = (addr + n + 0xFFFu) & ~0xFFFu;
    int rc = 0;
    for (uint32_t page = lo; page < hi; page += 0x1000) {
        int prot = PROT_READ | PROT_EXEC;
        for (int i = 0; i < g_saved_n; i++)
            if (g_saved[i].page == page) prot = g_saved[i].prot;
        if (mprotect((void *)(uintptr_t)page, 0x1000, prot)) rc = -1;
    }
    return rc;
}

void zv1l_flush_cache(uint32_t addr, uint32_t n) {
    __builtin___clear_cache((char *)(uintptr_t)addr, (char *)(uintptr_t)(addr + n));
}

void zv1l_sleep_ms(uint32_t ms) {
    usleep(ms * 1000u);
}

void zv1l_log(const char *msg, uint32_t val) {
    int fd = open(ZV1_LOG_PATH, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd < 0) return;
    char buf[96];
    int n = snprintf(buf, sizeof(buf), "loader %s %08x\n", msg, val);
    if (n > 0) {
        ssize_t w = write(fd, buf, (size_t)n);
        (void)w;
    }
    close(fd);
}

#endif /* camera platform */

/* ================================================================== */
/* Platform layer: host test build                                     */
/* ================================================================== */
#ifdef ZV1L_HOST_TEST
#include <stdio.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <dirent.h>

static char g_root[512] = "";
static const char *root(void) {
    if (!g_root[0]) {
        const char *e = getenv("ZV1L_ROOT");
        snprintf(g_root, sizeof(g_root), "%s", e ? e : "/nonexistent");
    }
    return g_root;
}

static void sandbox(char *dst, size_t cap, const char *path) {
    snprintf(dst, cap, "%s%s", root(), path);
}

int zv1l_read_all(const char *path, uint8_t **out, uint32_t *len) {
    char real[1024];
    sandbox(real, sizeof(real), path);
    FILE *f = fopen(real, "rb");
    if (!f) return -1;
    uint32_t cap = 1u << 16, n = 0;
    uint8_t *buf = (uint8_t *)malloc(cap + 1);
    if (!buf) { fclose(f); return -1; }
    for (;;) {
        if (n == cap) {
            cap *= 2;
            uint8_t *nb = (uint8_t *)realloc(buf, cap + 1);
            if (!nb) { free(buf); fclose(f); return -1; }
            buf = nb;
        }
        size_t r = fread(buf + n, 1, cap - n, f);
        if (!r) break;
        n += (uint32_t)r;
    }
    fclose(f);
    buf[n] = 0;
    *out = buf;
    *len = n;
    return 0;
}

int zv1l_write_all(const char *path, const void *data, uint32_t len) {
    char real[1024];
    sandbox(real, sizeof(real), path);
    FILE *f = fopen(real, "wb");
    if (!f) return -1;
    int rc = fwrite(data, 1, len, f) == len ? 0 : -1;
    fclose(f);
    return rc;
}

int zv1l_write_inplace(const char *path, const void *data, uint32_t len) {
    char real[1024];
    sandbox(real, sizeof(real), path);
    int fd = open(real, O_WRONLY | O_CREAT, 0644);
    if (fd < 0) return -1;
    ssize_t w = write(fd, data, len);
    close(fd);
    return (w == (ssize_t)len) ? 0 : -1;
}

int zv1l_exists(const char *path) {
    char real[1024];
    sandbox(real, sizeof(real), path);
    return access(real, F_OK) == 0;   /* same leaf as the camera build */
}

int zv1l_mkdir_p(const char *path) {
    char real[1024], tmp[1024];
    sandbox(real, sizeof(real), path);
    snprintf(tmp, sizeof(tmp), "%s", real);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') {
            *p = 0;
            if (mkdir(tmp, 0755) && errno != EEXIST) return -1;
            *p = '/';
        }
    }
    if (mkdir(tmp, 0755) && errno != EEXIST) return -1;
    return 0;
}

int zv1l_copy(const char *src, const char *dst) {
    uint8_t *buf;
    uint32_t len;
    if (zv1l_read_all(src, &buf, &len)) return -1;
    int rc = zv1l_write_all(dst, buf, len);
    free(buf);
    return rc;
}

int zv1l_list_mods(const char *dir, char (*names)[64], int max) {
    char real[1024];
    sandbox(real, sizeof(real), dir);
    DIR *d = opendir(real);
    if (!d) return 0;
    int n = 0;
    struct dirent *e;
    while ((e = readdir(d)) && n < max) {
        size_t l = strlen(e->d_name);
        if (l > 4 && l < 64 && !strcmp(e->d_name + l - 4, ".mod")) {
            memcpy(names[n], e->d_name, l + 1);
            n++;
        }
    }
    closedir(d);
    return n;
}

/* --- emulated process memory: registered regions over host buffers --- */
static struct { uint32_t base; uint8_t *buf; uint32_t size; } g_regions[8];
static int g_nregions;
static uint32_t g_fail_write_at;
static int g_fail_armed;
static uint32_t g_watch_addr, g_watch_state;
static int g_watch_armed, g_watch_fired, g_watch_delay, g_sleep_calls;

void zv1l_host_reset(void) {
    g_nregions = 0;
    g_fail_armed = 0;
    g_watch_armed = 0;
    g_watch_fired = 0;
    g_watch_delay = 0;
    g_sleep_calls = 0;
    g_root[0] = 0;
}

void zv1l_host_add_region(uint32_t base, uint8_t *buf, uint32_t size) {
    g_regions[g_nregions].base = base;
    g_regions[g_nregions].buf = buf;
    g_regions[g_nregions].size = size;
    g_nregions++;
}

void zv1l_host_fail_write_at(uint32_t addr) {
    g_fail_write_at = addr;
    g_fail_armed = 1;
}

void zv1l_host_set_slot_watch(uint32_t addr, uint32_t state_ptr) {
    g_watch_addr = addr;
    g_watch_state = state_ptr;
    g_watch_armed = 1;
    g_watch_fired = 0;
    g_watch_delay = 0;
}

void zv1l_host_set_delayed_slot_watch(uint32_t addr, uint32_t state_ptr, int after_sleeps) {
    g_watch_addr = addr;
    g_watch_state = state_ptr;
    g_watch_armed = 1;
    g_watch_fired = 0;
    g_watch_delay = after_sleeps;
    g_sleep_calls = 0;
}

static uint8_t *xlate(uint32_t addr, uint32_t n) {
    for (int i = 0; i < g_nregions; i++)
        if (addr >= g_regions[i].base && addr + n <= g_regions[i].base + g_regions[i].size)
            return g_regions[i].buf + (addr - g_regions[i].base);
    return 0;
}

int zv1l_mem_read(uint32_t addr, void *dst, uint32_t n) {
    uint8_t *src = xlate(addr, n);
    if (!src) return -1;
    memcpy(dst, src, n);
    return 0;
}

int zv1l_mem_write(uint32_t addr, const void *src, uint32_t n) {
    if (g_fail_armed && addr <= g_fail_write_at && g_fail_write_at < addr + n) {
        g_fail_armed = 0;
        return -1;
    }
    uint8_t *dst = xlate(addr, n);
    if (!dst) return -1;
    memcpy(dst, src, n);
    /* Menu-adoption emulation: the emulated menu "runs" the shim once the install writes
     * outside the cave (rect slots / hooks) — publish the fake ShimState pointer in the
     * cave slot, as the real shim does on the first set_root. Writes to the cave itself
     * (the shim body, whose readback must still see word 0 == 0) do not trigger it. */
    if (g_watch_armed && !g_watch_fired && g_watch_delay == 0 &&
        (addr < g_watch_addr || addr >= g_watch_addr + 0x800u)) {
        uint8_t *slot = xlate(g_watch_addr, 4);
        if (slot) memcpy(slot, &g_watch_state, 4);
        g_watch_fired = 1;
    }
    return 0;
}

int zv1l_unprotect(uint32_t addr, uint32_t n) { (void)addr; (void)n; return 0; }
int zv1l_reprotect(uint32_t addr, uint32_t n) { (void)addr; (void)n; return 0; }
void zv1l_flush_cache(uint32_t addr, uint32_t n) { (void)addr; (void)n; }
void zv1l_sleep_ms(uint32_t ms) {
    (void)ms;
    g_sleep_calls++;
    if (g_watch_armed && !g_watch_fired && g_watch_delay > 0 && g_sleep_calls >= g_watch_delay) {
        uint8_t *slot = xlate(g_watch_addr, 4);
        if (slot) memcpy(slot, &g_watch_state, 4);
        g_watch_fired = 1;
    }
}

void zv1l_log(const char *msg, uint32_t val) {
    char path[1024];
    sandbox(path, sizeof(path), ZV1_LOG_PATH);
    FILE *f = fopen(path, "a");
    if (!f) return;
    fprintf(f, "loader %s %08x\n", msg, val);
    fclose(f);
}

#endif /* host platform */
