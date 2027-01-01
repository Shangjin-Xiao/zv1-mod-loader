/* ZV-1 Mod Loader v2 preload loader: shared declarations (camera build + host test build).
 *
 * The loader is a small shared library loaded into im.elf via /setting/mode/preload +
 * /setting/mode/dmode ("3p"). In every process except im.elf it returns from its constructor
 * immediately. In im.elf a detached worker thread waits for libtestcmd.so / viewUnified2.so
 * to be mapped, stages the package into /tmp_bt and performs the same install the upstream
 * ptrace guard does (relocated shim into the libtestcmd page-tail cave, two tab-rectangle
 * slots, three hook branches), entirely in-process.
 * See docs/DESIGN.md for the full design and the fail-closed rules.
 */
#ifndef ZV1_LOADER_H
#define ZV1_LOADER_H
#include <stdint.h>
#include <stddef.h>

/* ---- ZV-1 2.01 layout constants (zv1_layout.py; hooks/rect/cave all [C]) ---- */
#define ZV1_REF_VIEW_BASE    0x155E6000u
#define ZV1_REF_TESTCMD_BASE 0x05660000u
#define ZV1_SHIM_ADDR        0x05662800u   /* REF_TESTCMD_BASE + 0x2800 */
#define ZV1_CAVE_OFF         0x2800u
#define ZV1_SHIM_CAP         2048u
#define ZV1_HOOK_SET_ROOT_OFF  0x7F4D30u
#define ZV1_HOOK_REFRESH_OFF   0x7F5168u
#define ZV1_HOOK_OPEN_ITEM_OFF 0x7F572Cu
#define ZV1_RECT1_OFF          0x9F0CF0u
#define ZV1_RECT2_OFF          0x9F0D70u
#define ZV1_REQ_MAGIC          0x5132484Du /* "ML2Q" */
#define ZV1_SHIM_MAGIC         0x4853324Du /* "M2SH" (ShimState.magic) */
#define ZV1_MAX_FAILS          3u

/* ---- On-camera paths ---- */
#define ZV1_DISABLE_PATH  "/setting/zv1_mlv2_loader.disable"
#define ZV1_FAILS_PATH    "/setting/zv1_mlv2_loader.fails"
#define ZV1_STAGE_DIR     "/tmp_bt/mlv2"
#define ZV1_MODS_DIR      "/tmp_bt/mods"
#define ZV1_CORE_DST      "/tmp_bt/mlv2/core.bin"
#define ZV1_MANAGED_MARK  "/tmp_bt/mlv2/sd-managed"
#define ZV1_LOG_PATH      "/tmp_bt/mlv2/loader.log"

/* Worker outcomes (also the host-test vocabulary). */
enum zv1l_result {
    ZV1L_ACTIVE = 0,        /* installed and the core proved itself (ShimState live, core loaded) */
    ZV1L_INSTALLED_UNPROVEN,/* shim+hooks written and verified; core not seen within the watch window */
    ZV1L_ALREADY,           /* a previous boot's install is resident and intact */
    ZV1L_NOT_TARGET,        /* gate: not im.elf */
    ZV1L_DISABLED,          /* gate: disable marker present */
    ZV1L_FAILS_EXHAUSTED,   /* fail counter at the cap: loader no longer attempts anything */
    ZV1L_NO_PACKAGE,        /* no SD package found (normal state: card absent or no package) */
    ZV1L_BAD_PACKAGE,       /* package present but failed validation (pins/format) */
    ZV1L_TMPBT_TIMEOUT,     /* /tmp_bt tmpfs never appeared */
    ZV1L_LIBS_TIMEOUT,      /* target libraries never mapped */
    ZV1L_STAGE_FAIL,        /* staging into /tmp_bt failed */
    ZV1L_STATE_REFUSED,     /* cave/hooks in an unexpected state: fail-closed, nothing written */
    ZV1L_WRITE_FAIL         /* a write/readback failed mid-install; rolled back */
};

/* Gate: 1 when this process should run the worker (comm is im.elf, no disable marker). */
int zv1l_gate(void);
/* Worker body. Assumes the gate passed. Never calls exit/abort; always returns a result. */
enum zv1l_result zv1l_worker(void);

/* ---- Platform layer (implemented per build in zv1_loader.c) ---- */
int      zv1l_read_all(const char *path, uint8_t **out, uint32_t *len); /* malloc'ed, caller frees */
int      zv1l_write_all(const char *path, const void *data, uint32_t len);
int      zv1l_write_inplace(const char *path, const void *data, uint32_t len); /* no O_TRUNC: safe on nfats=1 FAT12 */
int      zv1l_exists(const char *path);
int      zv1l_mkdir_p(const char *path);
int      zv1l_copy(const char *src, const char *dst);
int      zv1l_list_mods(const char *dir, char (*names)[64], int max);   /* *.mod basenames */
int      zv1l_mem_read(uint32_t addr, void *dst, uint32_t n);
int      zv1l_mem_write(uint32_t addr, const void *src, uint32_t n);
int      zv1l_unprotect(uint32_t addr, uint32_t n);  /* add W to the pages covering [addr, addr+n) */
int      zv1l_reprotect(uint32_t addr, uint32_t n);  /* restore the perms recorded by unprotect */
void     zv1l_flush_cache(uint32_t addr, uint32_t n);
void     zv1l_sleep_ms(uint32_t ms);
void     zv1l_log(const char *msg, uint32_t val);

#ifdef ZV1L_HOST_TEST
/* Host-test hooks into the platform layer (test harness only; not in the camera build). */
void zv1l_host_reset(void);
void zv1l_host_add_region(uint32_t base, uint8_t *buf, uint32_t size);
void zv1l_host_fail_write_at(uint32_t addr);          /* next write covering addr fails once */
void zv1l_host_set_slot_watch(uint32_t addr, uint32_t state_ptr); /* emulate the menu adopting the shim */
void zv1l_host_set_delayed_slot_watch(uint32_t addr, uint32_t state_ptr, int after_sleeps); /* Phase 9b late adoption */
#endif

#endif
