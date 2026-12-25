#pragma once
#include "image.h"
#include "metadata.h"
#define SLOT_SIZE 0x28000u
#define SLOT_NONE 255u
#define RESCUE 2u
static inline uint32_t slot_offset(unsigned slot) {
  return slot == RESCUE ? 0x10000u : 0x20000u + slot * SLOT_SIZE;
}
bool slot_check(unsigned slot, image_header *h);
#ifdef OTA_APP
bool slot_write(unsigned slot, const uint8_t *package, uint32_t size);
#endif
