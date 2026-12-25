#include "metadata.h"
#include <stddef.h>
#include <string.h>

enum {
  BASE = 0x70000,
  SECTOR = 4096,
  PAGE = 256,
  RECORD = 2 * PAGE,
  RECOVERY = 2,
  NONE = 255
};

// Factory packer uses little-endian <4sI4BII, zero padding, CRC32, and a
// separate all-zero commit page. No page is programmed twice per erase.
typedef struct {
  uint8_t magic[4];
  metadata value;
  uint8_t reserved[232];
  uint32_t crc;
} body;
_Static_assert(sizeof(metadata) == 16 && sizeof(body) == PAGE &&
                   offsetof(body, crc) == 252,
               "Metadata ABI mismatch");

static uint32_t crc32(const uint8_t *data, unsigned n) {
  uint32_t crc = UINT32_MAX;
  while (n--) {
    crc ^= *data++;
    for (unsigned b = 0; b < 8; ++b)
      crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0);
  }
  return ~crc;
}

static bool filled(const uint8_t *p, unsigned n, uint8_t byte) {
  while (n--)
    if (*p++ != byte)
      return false;
  return true;
}

static bool valid(const metadata *m) {
  if (m->confirmed > RECOVERY || !m->confirmed_build)
    return false;
  if (m->pending == NONE)
    return !m->attempts && !m->pending_build;
  return m->pending <= RECOVERY && m->confirmed != m->pending &&
         m->pending_build && m->attempts <= META_TRIAL_LIMIT &&
         (m->pending != RECOVERY || !m->attempts);
}

// Return the offset of the latest valid record. Successive generations
// alternate sectors. Unsigned serial arithmetic also handles UINT32_MAX -> 0.
static uint32_t latest(metadata *m) {
  uint32_t best = 0;
  *m = (metadata){.confirmed = RECOVERY, .pending = NONE};
  for (uint32_t off = BASE; off < BASE + 2 * SECTOR; off += RECORD) {
    const uint8_t *p = flash_view(off);
    if (memcmp(p, "JM01", 4) || !filled(p + PAGE, PAGE, 0))
      continue;
    body b;
    memcpy(&b, p, sizeof b);
    if (crc32((const uint8_t *)&b, offsetof(body, crc)) != b.crc ||
        !valid(&b.value))
      continue;
    uint32_t delta = b.value.generation - m->generation;
    if (!best || (delta && delta < 0x80000000u)) {
      best = off;
      *m = b.value;
    }
  }
  return best;
}

bool meta_load(metadata *m) { return latest(m) != 0; }

bool meta_save(metadata *m) {
  metadata current;
  uint32_t prev = latest(&current);
  if (current.generation != m->generation || !valid(m))
    return false;

  // Skip torn slots. Only recycle the sector opposite the latest commit.
  uint32_t start = prev >= BASE && prev < BASE + SECTOR ? BASE + SECTOR : BASE;
  uint32_t off = start;
  while (off < start + SECTOR && !filled(flash_view(off), RECORD, 0xff))
    off += RECORD;
  if (off == start + SECTOR) {
    if (!flash_sector(start) || !filled(flash_view(start), SECTOR, 0xff))
      return false;
    off = start;
  }
  body b = {.magic = {'J', 'M', '0', '1'}, .value = *m};
  b.value.generation++;
  b.crc = crc32((const uint8_t *)&b, offsetof(body, crc));
  if (!flash_page(off, (const uint8_t *)&b) ||
      memcmp(flash_view(off), &b, PAGE))
    return false;
  memset(&b, 0, sizeof b);
  if (!flash_page(off + PAGE, (const uint8_t *)&b))
    return false;
  if (latest(&current) != off)
    return false;
  *m = current;
  return true;
}

static void clear_pending(metadata *m, uint8_t reason) {
  m->pending = NONE;
  m->pending_build = 0;
  m->attempts = 0;
  m->reason = reason;
}

uint8_t meta_select(metadata *m, const uint32_t builds[3], bool allow_trial) {
  uint8_t fallback = builds[RECOVERY] ? RECOVERY : NONE;
  if (!meta_load(m)) {
    m->confirmed_build = builds[RECOVERY];
    return fallback;
  }
  if (m->confirmed_build == builds[m->confirmed])
    fallback = m->confirmed;
  if (m->pending == NONE)
    return fallback;

  uint8_t chosen = fallback;
  if (m->pending_build != builds[m->pending]) {
    clear_pending(m, META_INVALID);
  } else if (m->pending == RECOVERY) {
    clear_pending(m, META_RECOVERY);
    chosen = RECOVERY;
  } else if (m->attempts >= META_TRIAL_LIMIT) {
    clear_pending(m, META_EXHAUSTED);
  } else if (!allow_trial) {
    return fallback;
  } else {
    m->attempts++;
    m->reason = META_TRIAL;
    chosen = m->pending;
  }
  // Never jump to an unconfirmed app if we could not debit its attempt.
  if (!meta_save(m)) {
    meta_load(m);
    return fallback;
  }
  return chosen;
}
