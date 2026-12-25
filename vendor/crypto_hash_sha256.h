#pragma once
#include <stdint.h>
typedef struct {
  uint32_t state[8];
  uint64_t count;
  uint8_t buf[64];
} crypto_hash_sha256_state;
int crypto_hash_sha256_init(crypto_hash_sha256_state *);
int crypto_hash_sha256_update(crypto_hash_sha256_state *, const unsigned char *,
                              unsigned long long);
int crypto_hash_sha256_final(crypto_hash_sha256_state *, unsigned char *);
