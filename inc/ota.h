#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Little endian. Exactly one Flash page. The first 192 bytes are signed.
typedef struct {
  uint8_t product[4], format, role, firmware, hw_min, hw_max, reserved[3];
  uint32_t build, length, load, msp, entry;
  uint8_t digest[32], padding[128], signature[64];
} image_header;

// Read only a complete header. role 0 is an application, 2 is Recovery.
bool image_header_valid(const image_header *h, unsigned role);
// Caller must supply a full, readable slot (or an already length-checked copy).
bool image_valid(const image_header *h, const uint8_t *payload, unsigned role);
// Use this interface for a possibly truncated SRAM download.
bool image_staged_valid(const uint8_t *data, size_t size, unsigned role);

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

#define SLOT_SIZE 0x28000u
#define SLOT_NONE 255u
#define RESCUE 2u
static inline uint32_t slot_offset(unsigned slot) {
  return slot == RESCUE ? 0x10000u : 0x20000u + slot * SLOT_SIZE;
}
bool slot_check(unsigned slot, image_header *h);

#ifdef OTA_APP
bool slot_write(unsigned slot, const uint8_t *package, uint32_t size);

void ota_init(void);
void ota_publish(uint8_t *dst);
void ota_buffer(uint32_t offset, const uint8_t *data, unsigned size);
int ota_command(const uint8_t *p, unsigned len);
#endif
