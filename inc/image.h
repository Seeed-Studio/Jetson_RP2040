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
