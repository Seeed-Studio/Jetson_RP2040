// Host-only fault model. No board or probe is accessed.
#include "metadata.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

enum { BASE = 0x70000, SECTOR = 4096, PAGE = 256, NONE = 255 };
static uint8_t nor[SECTOR * 2];
static int budget = -1;
static bool silent_failure;
static unsigned erases;
static const uint32_t builds[] = {1, 2, 9};

const uint8_t *flash_view(uint32_t off) {
  assert(off >= BASE && off < BASE + sizeof nor);
  return nor + (off - BASE);
}

static bool consume(void) {
  if (budget < 0)
    return true;
  if (!budget)
    return false;
  budget--;
  return true;
}

bool flash_page(uint32_t off, const uint8_t *data) {
  assert(off >= BASE && off <= BASE + sizeof nor - PAGE && !(off % PAGE));
  uint8_t *p = nor + (off - BASE);
  for (unsigned i = 0; i < PAGE; i++) {
    assert(p[i] == 0xff);
    if (!consume())
      return silent_failure;
    p[i] &= data[i];
  }
  return true;
}

bool flash_sector(uint32_t off) {
  assert(off == BASE || off == BASE + SECTOR);
  erases++;
  for (unsigned i = 0; i < SECTOR; i++) {
    if (!consume())
      return silent_failure;
    nor[off - BASE + i] = 0xff;
  }
  return true;
}

// Independent fixture, using the packer's little-endian format and CRC
// from Python zlib.crc32 on the first 252 bytes.
static void seed(unsigned sector, uint32_t gen, uint32_t crc) {
  uint8_t *p = nor + sector * SECTOR;
  memset(p, 0, 512);
  memcpy(p, "JM01", 4);
  memcpy(p + 4, &gen, 4);
  p[9] = NONE;
  p[12] = 1;
  memcpy(p + 252, &crc, 4);
}

static metadata factory(void) {
  memset(nor, 0xff, sizeof nor);
  seed(0, 1, 0x0e0eb1ef);
  seed(1, 2, 0xee9b813d);
  metadata m;
  assert(meta_select(&m, builds, true) == 0 && m.generation == 2);
  return m;
}

static void journal_tests(void) {
  metadata m = factory();
  // Any single-bit corruption in either half of the newest record.
  for (unsigned bit = 0; bit < 4096; ++bit) {
    nor[SECTOR + bit / 8] ^= 1u << (bit % 8);
    assert(meta_load(&m) && m.generation == 1);
    nor[SECTOR + bit / 8] ^= 1u << (bit % 8);
  }
  nor[20] ^= 1;
  assert(meta_load(&m) && m.generation == 2);
  nor[SECTOR + 20] ^= 1;
  assert(!meta_load(&m));
  assert(meta_select(&m, builds, true) == 2);
  assert(m.confirmed == 2 && m.confirmed_build == builds[2]);
  assert(meta_select(&m, (uint32_t[]){1, 2, 0}, true) == NONE);
  assert(meta_select(&m, builds, true) == 2);
  m.pending = 0;
  m.pending_build = builds[0];
  assert(meta_save(&m));
  assert(meta_select(&m, builds, true) == 0 && m.attempts == 1);
  assert(meta_select(&m, builds, true) == 0 && m.attempts == 2);
  assert(meta_select(&m, builds, true) == 2 && m.pending == NONE);

  factory();
  seed(0, UINT32_MAX - 1, 0x4b8a83d4);
  seed(1, UINT32_MAX, 0xa2d691a5);
  assert(meta_load(&m) && m.generation == UINT32_MAX);
  metadata stale = m;
  assert(meta_save(&m) && m.generation == 0);
  assert(!meta_save(&stale));
  assert(meta_load(&m) && m.generation == 0);
  assert(meta_save(&m) && m.generation == 1);

  metadata invalid = m;
  invalid.pending = m.confirmed;
  invalid.pending_build = m.confirmed_build;
  assert(!meta_save(&invalid));
  invalid.pending = 3;
  assert(!meta_save(&invalid));
  invalid.pending = 1;
  invalid.attempts = 3;
  assert(!meta_save(&invalid));
  invalid = m;
  invalid.confirmed = NONE;
  assert(!meta_save(&invalid));
  puts("PASS journal integrity, sector loss, Recovery re-provisioning, serial "
       "wrap");
}

static void selection_tests(void) {
  metadata m = factory();
  assert(meta_select(&m, (uint32_t[]){0, 2, 9}, true) == 2);
  assert(meta_select(&m, (uint32_t[]){0, 0, 0}, true) == NONE);
  assert(meta_select(&m, (uint32_t[]){3, 2, 9}, true) == 2);
  m.pending = 2;
  m.pending_build = builds[2];
  assert(meta_save(&m));
  assert(meta_select(&m, builds, false) == 2 && m.pending == NONE);
  assert(meta_select(&m, builds, true) == 0 && m.confirmed == 0);

  m.pending = 1;
  m.pending_build = 3;
  assert(meta_save(&m));
  assert(meta_select(&m, builds, true) == 0 && m.reason == META_INVALID);
  m.pending = 1;
  m.pending_build = 2;
  assert(meta_save(&m));
  uint32_t generation = m.generation;
  assert(meta_select(&m, builds, false) == 0 && m.attempts == 0);
  assert(m.generation == generation);
  budget = 10;
  assert(meta_select(&m, builds, true) == 0 && !m.attempts);
  budget = -1;
  assert(meta_select(&m, builds, true) == 1 && m.attempts == 1);
  assert(meta_select(&m, builds, false) == 0 && m.attempts == 1);
  assert(meta_select(&m, builds, true) == 1 && m.attempts == 2);
  assert(meta_select(&m, builds, true) == 0 && m.reason == META_EXHAUSTED);
  assert(m.pending == NONE && m.confirmed == 0 && m.attempts == 0);
  assert(meta_select(&m, builds, true) == 0);

  m.pending = 1;
  m.pending_build = 2;
  assert(meta_save(&m));
  assert(meta_select(&m, builds, true) == 1);
  m.confirmed = 1;
  m.confirmed_build = 2;
  m.pending = NONE;
  m.pending_build = m.attempts = 0;
  m.reason = META_CONFIRMED;
  assert(meta_save(&m));
  assert(meta_select(&m, builds, true) == 1 && m.pending == NONE);
  puts("PASS one-shot Recovery, invalid and deferred candidates, rollback, "
       "confirm");
}

static void power_cuts(unsigned existing) {
  metadata m = factory();
  while (m.generation != existing)
    assert(meta_save(&m));
  uint8_t before[sizeof nor];
  memcpy(before, nor, sizeof nor);
  const int cost = (existing >= 16 ? SECTOR : 0) + 2 * PAGE;
  for (int i = 0; i <= cost; ++i) {
    memcpy(nor, before, sizeof nor);
    metadata next = m;
    next.pending = 1;
    next.pending_build = 2;
    budget = i;
    erases = 0;
    assert(meta_save(&next) == (i == cost));
    assert(erases == (existing >= 16));
    budget = -1; // reboot from the bytes that made it to Flash
    metadata observed;
    assert(meta_load(&observed));
    assert(!memcmp(&observed, i == cost ? &next : &m, sizeof observed));
    assert(meta_select(&observed, builds, true) == (i == cost ? 1 : 0));
  }
  printf("PASS %d cut positions, prior generation %u, silent failures %d\n",
         cost + 1, existing, silent_failure);
}

int main(void) {
  journal_tests();
  selection_tests();
  power_cuts(2);
  power_cuts(16);
  power_cuts(17);
  silent_failure = true;
  power_cuts(2);
  power_cuts(16);
  return 0;
}
