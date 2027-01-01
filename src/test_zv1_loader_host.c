/* Host tests for the ZV-1 MLv2 preload loader logic (zv1_loader.c built with
 * -DZV1L_HOST_TEST). The platform layer is redirected into a per-case sandbox directory
 * (ZV1L_ROOT) and registered memory regions that emulate the im.elf address space.
 *
 * Usage: test_zv1_loader_host BUILD_DIR
 *   BUILD_DIR holds mlv2.req and core.bin (the real ZV-1 build outputs). The loader under
 *   test was compiled with pins generated from exactly these files.
 * The happy-path case also dumps the emulated view/testcmd images for an independent
 * Python cross-check (verify_loader_dump.py) of the relocation + branch encoding.
 */
#include "zv1_loader.h"
#include "zv1_sha256.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *BUILD;
static int failures;
static char g_dir[512];

static uint32_t rd32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static uint8_t *slurp(const char *path, uint32_t *len) {
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *b = (uint8_t *)malloc((size_t)n);
    if (fread(b, 1, (size_t)n, f) != (size_t)n) { fclose(f); free(b); return 0; }
    fclose(f);
    *len = (uint32_t)n;
    return b;
}

static void put_file(const char *rel, const void *data, uint32_t len) {
    char path[1024];
    snprintf(path, sizeof(path), "%s/%s", g_dir, rel);
    /* create parent dirs by hand: the sandbox tree is shallow and known */
    char tmp[1024];
    snprintf(tmp, sizeof(tmp), "%s", path);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') { *p = 0; mkdir(tmp, 0755); *p = '/'; }
    }
    FILE *f = fopen(path, "wb");
    if (!f) { perror(path); exit(2); }
    fwrite(data, 1, len, f);
    fclose(f);
}

static void copy_build_file(const char *name, const char *rel) {
    char src[1024];
    snprintf(src, sizeof(src), "%s/%s", BUILD, name);
    uint32_t len;
    uint8_t *b = slurp(src, &len);
    if (!b) { fprintf(stderr, "missing build file %s\n", src); exit(2); }
    put_file(rel, b, len);
    free(b);
}

/* ------- emulated memory ------- */
#define VIEW_BASE 0x15F00000u     /* moved layout: exercises relocation */
#define TC_BASE   0x05800000u
#define STATE_BASE 0x40000000u
static uint8_t *g_view, *g_tc, *g_state;
static uint32_t g_shim_size, g_shim_fnv, g_core_fnv;

static const uint8_t ORIG_SET_ROOT[16] = {0x04, 0x46, 0x00, 0xaf, 0x51, 0xb1, 0x00, 0xf5,
                                          0xc2, 0x33, 0x03, 0xf5, 0x2b, 0x73, 0x19, 0x60};
static const uint8_t ORIG_REFRESH[16]  = {0x2d, 0xe9, 0xf0, 0x4f, 0x9b, 0xb0, 0x06, 0xaf,
                                          0x04, 0x46, 0x07, 0xf1, 0x20, 0x00, 0x4f, 0xf0};
static const uint8_t ORIG_OPEN_ITEM[12] = {0x00, 0xf5, 0xc2, 0x33, 0x03, 0xf5,
                                           0x2c, 0x73, 0x2d, 0xe9, 0xf0, 0x43};

static void setup_memory(void) {
    g_view = (uint8_t *)calloc(1, 0xA00000);
    g_tc = (uint8_t *)calloc(1, 0x3000);
    g_state = (uint8_t *)calloc(1, 0x1000);
    memcpy(g_view + ZV1_HOOK_SET_ROOT_OFF, ORIG_SET_ROOT, 16);
    memcpy(g_view + ZV1_HOOK_REFRESH_OFF, ORIG_REFRESH, 16);
    memcpy(g_view + ZV1_HOOK_OPEN_ITEM_OFF, ORIG_OPEN_ITEM, 12);
    uint32_t magic = ZV1_SHIM_MAGIC;
    memcpy(g_state, &magic, 4);
    memcpy(g_state + 4, &g_core_fnv, 4);
    zv1l_host_reset();
    zv1l_host_add_region(VIEW_BASE, g_view, 0xA00000);
    zv1l_host_add_region(TC_BASE, g_tc, 0x3000);
    zv1l_host_add_region(STATE_BASE, g_state, 0x1000);
}

static void setup_sandbox(int with_package) {
    char tmpl[] = "/tmp/zv1l-test-XXXXXX";
    if (!mkdtemp(tmpl)) { perror("mkdtemp"); exit(2); }
    snprintf(g_dir, sizeof(g_dir), "%s", tmpl);
    setenv("ZV1L_ROOT", g_dir, 1);
    put_file("proc/self/comm", "im.elf\n", 7);
    put_file("setting/.keep", "", 0);   /* /setting is a mounted filesystem on the camera */
    char maps[512];
    int n = snprintf(maps, sizeof(maps),
                     "%08x-%08x r-xp 00000000 fc:0f 111 /usr/lib/libtestcmd.so\n"
                     "%08x-%08x r-xp 00000000 fc:0f 222 /usr/lib/viewUnified2.so\n",
                     TC_BASE, TC_BASE + 0x3000, VIEW_BASE, VIEW_BASE + 0xA00000);
    put_file("proc/self/maps", maps, (uint32_t)n);
    put_file("proc/mounts", "tmpfs /tmp_bt tmpfs rw,relatime 0 0\n", 36);
    if (with_package == 1) {
        copy_build_file("mlv2.req", "setting/mlv2_pkg/boot-mod-loader/mlv2.req");
        copy_build_file("core.bin", "setting/mlv2_pkg/boot-mod-loader/core.bin");
        put_file("setting/mlv2_pkg/mods/ZV1Hello.mod", "FAKE-MOD-FOR-STAGING", 20);
    } else if (with_package == 2) {
        copy_build_file("mlv2.req", "mnt/mmca1/boot-mod-loader/mlv2.req");
        copy_build_file("core.bin", "mnt/mmca1/boot-mod-loader/core.bin");
        put_file("mnt/mmca1/mods/ZV1Hello.mod", "FAKE-MOD-FOR-STAGING", 20);
    }
}

static void teardown(void) {
    char cmd[600];
    snprintf(cmd, sizeof(cmd), "rm -rf %s", g_dir);
    if (system(cmd)) { /* best effort */ }
    free(g_view); free(g_tc); free(g_state);
    g_view = g_tc = g_state = 0;
}

static int read_fails(char *buf, size_t cap) {
    char path[1024];
    snprintf(path, sizeof(path), "%s/setting/zv1_mlv2_loader.fails", g_dir);
    FILE *f = fopen(path, "rb");
    if (!f) return -1;
    size_t n = fread(buf, 1, cap - 1, f);
    fclose(f);
    buf[n] = 0;
    return (int)n;
}

static int staged_exists(const char *rel) {
    char path[1024];
    snprintf(path, sizeof(path), "%s/%s", g_dir, rel);
    struct stat st;
    return stat(path, &st) == 0;
}

static void check(const char *name, int ok, const char *detail) {
    printf("[%s] %s%s%s\n", ok ? "PASS" : "FAIL", name, detail ? ": " : "", detail ? detail : "");
    if (!ok) failures++;
}

static const char *rname(enum zv1l_result r) {
    static const char *names[] = {"ACTIVE", "INSTALLED_UNPROVEN", "ALREADY", "NOT_TARGET",
                                  "DISABLED", "FAILS_EXHAUSTED", "NO_PACKAGE", "BAD_PACKAGE",
                                  "TMPBT_TIMEOUT", "LIBS_TIMEOUT", "STAGE_FAIL", "STATE_REFUSED",
                                  "WRITE_FAIL"};
    return names[r];
}

int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr, "usage: %s BUILD_DIR\n", argv[0]); return 2; }
    BUILD = argv[1];
    /* Request facts for expectations. */
    char rp[1024], cp[1024];
    snprintf(rp, sizeof(rp), "%s/mlv2.req", BUILD);
    snprintf(cp, sizeof(cp), "%s/core.bin", BUILD);
    uint32_t req_len, core_len;
    uint8_t *req = slurp(rp, &req_len);
    uint8_t *core = slurp(cp, &core_len);
    if (!req || !core || core_len < 20u) { fprintf(stderr, "no mlv2.req/core.bin\n"); return 2; }
    uint32_t nbuilds = rd32(req + 32);
    g_shim_size = rd32(req + 12);
    g_shim_fnv = rd32(req + 28);
    g_core_fnv = rd32(core + 12);
    if (g_shim_fnv == g_core_fnv) { fprintf(stderr, "unexpected identical fnvs\n"); return 2; }
    (void)nbuilds;

    /* 1. gate: not im.elf */
    setup_sandbox(0);
    put_file("proc/self/comm", "bash\n", 5);
    check("gate refuses non-im.elf", zv1l_gate() == 0, 0);
    teardown();

    /* 2. gate: disable marker */
    setup_sandbox(0);
    put_file("setting/zv1_mlv2_loader.disable", "", 0);
    check("gate refuses with disable marker", zv1l_gate() == 0, 0);
    teardown();

    /* 3. no package: silent no-op */
    setup_sandbox(0);
    setup_memory();
    enum zv1l_result r = zv1l_worker();
    char fb[32];
    check("no package -> NO_PACKAGE, no fail recorded",
          r == ZV1L_NO_PACKAGE && read_fails(fb, sizeof(fb)) < 0, rname(r));
    teardown();

    /* 4. bad package: corrupted core */
    setup_sandbox(1);
    setup_memory();
    {
        char path[1024];
        snprintf(path, sizeof(path), "%s/setting/mlv2_pkg/boot-mod-loader/core.bin", g_dir);
        FILE *f = fopen(path, "r+b");
        fseek(f, 100, SEEK_SET);
        fputc(0xFF, f);
        fclose(f);
    }
    r = zv1l_worker();
    int hooks_stock = !memcmp(g_view + ZV1_HOOK_SET_ROOT_OFF, ORIG_SET_ROOT, 16);
    int cave_zero = 1;
    for (uint32_t i = 0; i < g_shim_size; i++) if (g_tc[ZV1_CAVE_OFF + i]) cave_zero = 0;
    check("corrupt core -> BAD_PACKAGE, memory untouched, fail counted",
          r == ZV1L_BAD_PACKAGE && hooks_stock && cave_zero &&
          read_fails(fb, sizeof(fb)) > 0 && !strcmp(fb, "1\n"), rname(r));
    teardown();

    /* 5. fails exhausted */
    setup_sandbox(1);
    setup_memory();
    put_file("setting/zv1_mlv2_loader.fails", "3\n", 2);
    r = zv1l_worker();
    check("fails=3 -> FAILS_EXHAUSTED", r == ZV1L_FAILS_EXHAUSTED, rname(r));
    teardown();

    /* 6. dirty cave refuses */
    setup_sandbox(1);
    setup_memory();
    memset(g_tc + ZV1_CAVE_OFF, 0xAA, g_shim_size);
    r = zv1l_worker();
    check("dirty cave -> STATE_REFUSED, fail counted",
          r == ZV1L_STATE_REFUSED && read_fails(fb, sizeof(fb)) > 0 && !strcmp(fb, "1\n"), rname(r));
    teardown();

    /* 7. unknown hook bytes refuse */
    setup_sandbox(1);
    setup_memory();
    memset(g_view + ZV1_HOOK_REFRESH_OFF, 0, 16);
    r = zv1l_worker();
    check("unknown hooks -> STATE_REFUSED", r == ZV1L_STATE_REFUSED, rname(r));
    teardown();

    /* 8. mid-install write failure rolls back */
    setup_sandbox(1);
    setup_memory();
    zv1l_host_fail_write_at(VIEW_BASE + ZV1_HOOK_REFRESH_OFF);
    r = zv1l_worker();
    cave_zero = 1;
    for (uint32_t i = 0; i < g_shim_size; i++) if (g_tc[ZV1_CAVE_OFF + i]) cave_zero = 0;
    int rect_zero = 1;
    for (int i = 0; i < 8; i++)
        if (g_view[ZV1_RECT1_OFF + i] || g_view[ZV1_RECT2_OFF + i]) rect_zero = 0;
    hooks_stock = !memcmp(g_view + ZV1_HOOK_SET_ROOT_OFF, ORIG_SET_ROOT, 16) &&
                  !memcmp(g_view + ZV1_HOOK_REFRESH_OFF, ORIG_REFRESH, 16) &&
                  !memcmp(g_view + ZV1_HOOK_OPEN_ITEM_OFF, ORIG_OPEN_ITEM, 12);
    check("write failure -> WRITE_FAIL and full rollback",
          r == ZV1L_WRITE_FAIL && cave_zero && rect_zero && hooks_stock, rname(r));
    teardown();

    /* 9. happy path (moved layout) + proof watch, then a second run reports ALREADY */
    setup_sandbox(1);
    setup_memory();
    zv1l_host_set_slot_watch(TC_BASE + ZV1_CAVE_OFF, STATE_BASE);
    r = zv1l_worker();
    int staged_core = staged_exists("tmp_bt/mlv2/core.bin");
    int staged_mod = staged_exists("tmp_bt/mods/ZV1Hello.mod");
    int managed = staged_exists("tmp_bt/mlv2/sd-managed");
    int fails_cleared = read_fails(fb, sizeof(fb)) > 0 && !strcmp(fb, "0\n");
    check("happy path -> ACTIVE, staged, fails cleared",
          r == ZV1L_ACTIVE && staged_core && staged_mod && managed && fails_cleared, rname(r));
    /* dumps for the independent Python cross-check */
    put_file("dump_view.bin", g_view, 0xA00000);
    put_file("dump_tc.bin", g_tc, 0x3000);
    {
        char cmd[4096];
        if (snprintf(cmd, sizeof(cmd), "cp %s/dump_view.bin %s/dump_tc.bin %s/ 2>/dev/null; echo %s > %s",
                     g_dir, g_dir, BUILD, g_dir, "/tmp/zv1l-happy-dir.txt") < (int)sizeof(cmd)) {
            if (system(cmd)) { /* best effort */ }
        }
    }
    r = zv1l_worker();
    check("second run -> ALREADY", r == ZV1L_ALREADY, rname(r));
    teardown();

    /* 10. installed but unproven (menu never adopts the shim, fresh boot fails=0) ->
     *     survival window restores fails to 0 so shooting-only boots never self-lock */
    setup_sandbox(1);
    setup_memory();
    r = zv1l_worker();
    check("no adoption (fresh fails=0) -> INSTALLED_UNPROVEN, fails restored to 0",
          r == ZV1L_INSTALLED_UNPROVEN && read_fails(fb, sizeof(fb)) > 0 && !strcmp(fb, "0\n"), rname(r));
    teardown();

    /* 11. prior crash (fails=1) + no adoption -> prior fails=1 preserved until M2SH succeeds */
    setup_sandbox(1);
    setup_memory();
    put_file("setting/zv1_mlv2_loader.fails", "1\n", 2);
    r = zv1l_worker();
    check("no adoption (prior fails=1) -> INSTALLED_UNPROVEN, fails stays 1",
          r == ZV1L_INSTALLED_UNPROVEN && read_fails(fb, sizeof(fb)) > 0 && !strcmp(fb, "1\n"), rname(r));
    teardown();

    /* 12. P1-2 regression: ShimState+4 holds shim_fnv instead of core_fnv -> MUST NOT match ACTIVE */
    setup_sandbox(1);
    setup_memory();
    memcpy(g_state + 4, &g_shim_fnv, 4);
    zv1l_host_set_slot_watch(TC_BASE + ZV1_CAVE_OFF, STATE_BASE);
    r = zv1l_worker();
    check("P1-2 regression: wrong shim_fnv in ShimState+4 does NOT pass as ACTIVE",
          r == ZV1L_INSTALLED_UNPROVEN, rname(r));
    teardown();

    /* 13. legacy fallback /mnt/mmca1 still works */
    setup_sandbox(2);
    setup_memory();
    zv1l_host_set_slot_watch(TC_BASE + ZV1_CAVE_OFF, STATE_BASE);
    r = zv1l_worker();
    check("legacy /mnt/mmca1 fallback -> ACTIVE",
          r == ZV1L_ACTIVE && read_fails(fb, sizeof(fb)) > 0 && !strcmp(fb, "0\n"), rname(r));
    teardown();

    /* 14. P2-1 regression: unwritable .fails refuses to patch memory */
    setup_sandbox(1);
    setup_memory();
    {
        char fdir[1024];
        snprintf(fdir, sizeof(fdir), "%s/setting/zv1_mlv2_loader.fails", g_dir);
        mkdir(fdir, 0755); /* directory blocks open(..., O_WRONLY|O_CREAT) -> forces fails_write failure */
    }
    r = zv1l_worker();
    hooks_stock = !memcmp(g_view + ZV1_HOOK_SET_ROOT_OFF, ORIG_SET_ROOT, 16);
    cave_zero = 1;
    for (uint32_t i = 0; i < g_shim_size; i++) if (g_tc[ZV1_CAVE_OFF + i]) cave_zero = 0;
    check("P2-1 regression: unwritable .fails -> WRITE_FAIL, memory untouched",
          r == ZV1L_WRITE_FAIL && hooks_stock && cave_zero, rname(r));
    teardown();

    /* 15. Phase 9b late adoption (slot populated after 20s alive revert, at sleep #100) */
    setup_sandbox(1);
    setup_memory();
    put_file("setting/zv1_mlv2_loader.fails", "1\n", 2);
    zv1l_host_set_delayed_slot_watch(TC_BASE + ZV1_CAVE_OFF, STATE_BASE, 100);
    r = zv1l_worker();
    check("Phase 9b late adoption -> ACTIVE, prior fails=1 cleared to 0",
          r == ZV1L_ACTIVE && read_fails(fb, sizeof(fb)) > 0 && !strcmp(fb, "0\n"), rname(r));
    teardown();

    /* 16. P1-A regression: Phase 9b slot appears but ShimState never validates -> fails re-armed to F+1 */
    setup_sandbox(1);
    setup_memory();
    memcpy(g_state + 4, &g_shim_fnv, 4); /* wrong FNV -> never validates */
    zv1l_host_set_delayed_slot_watch(TC_BASE + ZV1_CAVE_OFF, STATE_BASE, 100);
    r = zv1l_worker();
    check("P1-A regression: Phase 9b unvalidated slot re-arms fails to 1",
          r == ZV1L_INSTALLED_UNPROVEN && read_fails(fb, sizeof(fb)) > 0 && !strcmp(fb, "1\n"), rname(r));
    teardown();

    /* 17. P1-B regression: in-place 2-byte .fails preserves exact 2-byte size and inode */
    setup_sandbox(1);
    setup_memory();
    put_file("setting/zv1_mlv2_loader.fails", "0\n", 2);
    {
        char fpath[1024];
        snprintf(fpath, sizeof(fpath), "%s/setting/zv1_mlv2_loader.fails", g_dir);
        struct stat st1, st2;
        stat(fpath, &st1);
        zv1l_host_set_slot_watch(TC_BASE + ZV1_CAVE_OFF, STATE_BASE);
        r = zv1l_worker();
        stat(fpath, &st2);
        check("P1-B regression: in-place 2B .fails preserves inode and size=2",
              r == ZV1L_ACTIVE && st1.st_ino == st2.st_ino && st2.st_size == 2 &&
              read_fails(fb, sizeof(fb)) == 2 && !strcmp(fb, "0\n"), rname(r));
    }
    teardown();

    printf(failures ? "LOADER HOST TESTS FAILED: %d\n" : "ALL LOADER HOST TESTS PASSED\n", failures);
    return failures ? 1 : 0;
}
