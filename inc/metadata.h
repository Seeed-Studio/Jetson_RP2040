#pragma once

#include <stdbool.h>
#include <stdint.h>

// Slots: 0=A, 1=B, 2=Recovery, 255=no pending slot/no bootable image.
enum {
  META_TRIAL_LIMIT = 2,
  META_FACTORY = 0,
  META_TRIAL = 1,
  META_EXHAUSTED = 2,
  META_INVALID = 3,
  META_RECOVERY = 4,
  META_ACTIVATED = 5,
  META_CONFIRMED = 6,
  META_CANCELLED = 7,
};

typedef struct metadata {
  uint32_t generation;
  uint8_t confirmed, pending, attempts, reason;
  uint32_t confirmed_build, pending_build;
} metadata;

// Offsets from Flash base. Reads must use an uncached view, writes exactly
// one aligned 256-byte page or one aligned 4096-byte sector.
const uint8_t *flash_view(uint32_t offset);
bool flash_page(uint32_t offset, const uint8_t *data);
bool flash_sector(uint32_t offset);

// No valid record: false, with a default Recovery state (build unknown).
bool meta_load(metadata *m);
// Single foreground writer. Use the generation obtained by meta_load.
// Failure: re-read before attempting any further change.
bool meta_save(metadata *m);
// Only pass independently verified build IDs (zero means invalid).
uint8_t meta_select(metadata *m, const uint32_t builds[3], bool allow_trial);
