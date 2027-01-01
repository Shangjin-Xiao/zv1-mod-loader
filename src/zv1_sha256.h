/* Minimal SHA-256 (FIPS 180-4) for the ZV-1 MLv2 preload loader: the loader must not depend
 * on libcrypto (not guaranteed present in every root process it is preloaded into), so the
 * package pins are checked with this self-contained implementation. */
#ifndef ZV1_SHA256_H
#define ZV1_SHA256_H
#include <stdint.h>
#include <stddef.h>

typedef struct {
    uint32_t h[8];
    uint64_t len;
    uint8_t  buf[64];
    uint32_t buflen;
} zv1_sha256_ctx;

void zv1_sha256_init(zv1_sha256_ctx *c);
void zv1_sha256_update(zv1_sha256_ctx *c, const void *data, size_t len);
void zv1_sha256_final(zv1_sha256_ctx *c, uint8_t out[32]);
void zv1_sha256(const void *data, size_t len, uint8_t out[32]);
/* Lowercase hex, out must hold 65 bytes. */
void zv1_sha256_hex(const uint8_t digest[32], char out[65]);

#endif
