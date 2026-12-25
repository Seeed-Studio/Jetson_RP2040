#include "management.h"
#ifdef OTA_APP
#include "ota.h"
#endif
#include "crypto_hash_sha256.h"
#include <string.h>

enum { IDLE, ACTIVE, VERIFIED, EXPIRED };
enum { OK, LENGTH, CRC, STATE, ORDER, OFFSET, TIMEOUT, COMMAND };
transfer_status transfer;
static crypto_hash_sha256_state hash;
static uint64_t last;
static uint16_t sequence;
static uint8_t previous[FRAME_MAX], previous_len;
static uint32_t le(const uint8_t *p, unsigned n) {
  uint32_t x = 0;
  while (n)
    x = x * 256 + p[--n];
  return x;
}
static uint16_t crc16(const uint8_t *p, unsigned n) {
  uint16_t c = 0xffff;
  while (n--) {
    c ^= (uint16_t)*p++ << 8;
    for (int i = 0; i < 8; i++)
      c = (c << 1) ^ ((c & 0x8000) ? 0x1021 : 0);
  }
  return c;
}
bool transfer_expire(uint64_t now) {
  if (transfer.state != ACTIVE || now - last < 5000000)
    return false;
  transfer.state = EXPIRED;
  transfer.error = TIMEOUT;
  return true;
}
static int accept(const uint8_t *p, unsigned len, uint64_t now) {
  if (len < 4 || len > FRAME_MAX)
    return LENGTH;
  if (crc16(p, len - 2) != le(p + len - 2, 2))
    return CRC;
  if (*p == 0x10) {
#ifdef OTA_APP
    if (p[1] >= 0x11 && p[1] <= 0x17)
      return ota_command(p, len);
#endif
    switch (p[1]) {
    case 1: {
      if (len != 8)
        return LENGTH;
      uint32_t total = le(p + 2, 4);
      if (!total || total > 524288)
        return LENGTH;
      transfer = (transfer_status){.state = ACTIVE, .total = total};
      previous_len = sequence = 0;
      last = now;
      crypto_hash_sha256_init(&hash);
      return OK;
    }
    case 2:
      if (len != 4)
        return LENGTH;
      if (transfer.state != ACTIVE || transfer.received != transfer.total)
        return STATE;
      crypto_hash_sha256_final(&hash, transfer.digest);
      transfer.state = VERIFIED;
      return OK;
    case 3:
      if (len != 4)
        return LENGTH;
      transfer = (transfer_status){0};
      return OK;
    default:
      return COMMAND;
    }
  }
  if (*p != 0x20)
    return COMMAND;
  if (transfer.state != ACTIVE)
    return STATE;
  if (len < 11 || p[7] != len - 10)
    return LENGTH;
  if (previous_len == len && !memcmp(p, previous, len)) {
    last = now;
    return OK;
  }
  if (le(p + 1, 2) != sequence)
    return ORDER;
  if (le(p + 3, 4) != transfer.received)
    return OFFSET;
  unsigned n = p[7], remaining = transfer.total - transfer.received;
  if (n > remaining || (n < 16 && n != remaining))
    return LENGTH;
#ifdef OTA_APP
  ota_buffer(transfer.received, p + 8, n);
#endif
  crypto_hash_sha256_update(&hash, p + 8, n);
  transfer.received += n;
  transfer.progress = 100 * transfer.received / transfer.total;
  sequence++;
  memcpy(previous, p, len);
  previous_len = len;
  last = now;
  return OK;
}
void transfer_process(const uint8_t *p, unsigned len, uint64_t now) {
  transfer_expire(now);
  transfer.error = accept(p, len, now);
}
