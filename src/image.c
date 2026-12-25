#include "image.h"
#include "../vendor/crypto_hash_sha256.h"
#include "../vendor/monocypher/monocypher-ed25519.h"
#include "jetson.h"
#include "ota_key.h"
#include <string.h>

_Static_assert(sizeof(image_header) == 256 &&
                   offsetof(image_header, signature) == 192 &&
                   offsetof(image_header, digest) == 32,
               "OTA manifest layout");
_Static_assert(sizeof ota_public_key == 32, "Ed25519 public key");

bool image_header_valid(const image_header *h, unsigned role) {
  if (!h || (role != 0 && role != 2))
    return false;
  size_t capacity = role == 0 ? 0x28000u : 0x10000u;
  if (memcmp(h->product, "J401", 4) || h->format != 1 || h->role != role ||
      h->firmware != JETSON_VER || !h->hw_min || h->hw_min > 11 ||
      h->hw_max < 11 || !h->build || h->length < 192 ||
      h->length > capacity - sizeof *h || h->load != 0x20000000u ||
      h->msp != 0x20042000u || !(h->entry & 1) || h->entry < h->load + 192 ||
      h->entry - h->load >= h->length)
    return false;
  for (unsigned i = 0; i < sizeof h->reserved; i++)
    if (h->reserved[i])
      return false;
  for (unsigned i = 0; i < sizeof h->padding; i++)
    if (h->padding[i])
      return false;
  return crypto_ed25519_check(h->signature, ota_public_key, (const uint8_t *)h,
                              offsetof(image_header, signature)) == 0;
}

bool image_valid(const image_header *h, const uint8_t *payload, unsigned role) {
  if (!payload || !image_header_valid(h, role))
    return false;
  uint32_t vectors[2];
  memcpy(vectors, payload, sizeof vectors);
  if (vectors[0] != h->msp || vectors[1] != h->entry)
    return false;
  crypto_hash_sha256_state state;
  uint8_t hash[32];
  crypto_hash_sha256_init(&state);
  crypto_hash_sha256_update(&state, payload, h->length);
  crypto_hash_sha256_final(&state, hash);
  return memcmp(hash, h->digest, sizeof hash) == 0;
}

bool image_staged_valid(const uint8_t *data, size_t size, unsigned role) {
  image_header header;
  if (!data || size < sizeof header)
    return false;
  memcpy(&header, data, sizeof header);
  return header.length == size - sizeof header &&
         image_valid(&header, data + sizeof header, role);
}
