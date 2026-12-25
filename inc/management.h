#pragma once
#include <stdbool.h>
#include <stdint.h>

void management_init(void);
void management_poll(void);

#define FRAME_MAX 42
typedef struct {
  uint32_t received, total;
  uint8_t state, error, progress, digest[32];
} transfer_status;
void transfer_process(const uint8_t *p, unsigned len, uint64_t now);
bool transfer_expire(uint64_t now);
extern transfer_status transfer;
