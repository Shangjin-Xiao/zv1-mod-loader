/* ZV-1 Mod Loader install-verification mod (SMOD v2, hookless).
 *
 * Proves the loading chain end to end and changes no camera behaviour: it has no hooks and
 * references no firmware addresses, so it is valid on any body. Its only effect is appending
 * one line per ON/OFF to /tmp_bt/mods/zv1_hello.log (RAM tmpfs) and counting calls inside its
 * own RWX mapping. Modelled on the upstream hello_mod.c diagnostics (same syscall style).
 *
 * Pack:
 *   python -m tools.research.pack_mod_v2 --elf zv1_hello_mod.elf \
 *       --name "ZV1 Loader Test" --on hello_life --off hello_life --out ZV1Hello.mod
 */
#include <stdint.h>

__attribute__((section(".text.zdata"), used)) volatile uint32_t hello_calls = 0;

static int hello_sc3(int n, int a, int b, int c) {
    register int r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
    register int r7 __asm__("r7") = n;
    __asm__ volatile("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

static void hello_log(const char *word) {
    static const char path[] = "/tmp_bt/mods/zv1_hello.log";
    char buf[48];
    uint32_t n = 0;
    const char *tag = "ZV1_HELLO ";
    hello_calls += 1u;
    while (*tag && n < 40u) buf[n++] = *tag++;
    while (*word && n < 44u) buf[n++] = *word++;
    buf[n++] = '\n';
    int fd = hello_sc3(5, (int)path, 0x441 /* O_WRONLY | O_CREAT | O_APPEND */, 0644);
    if (fd < 0) return;
    hello_sc3(4, fd, (int)buf, (int)n);
    hello_sc3(6, fd, 0, 0);
}

__attribute__((section(".text.arri_life"), used)) void hello_life(int on) {
    hello_log(on ? "on" : "off");
}
