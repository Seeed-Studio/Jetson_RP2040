#pragma once
#include <stdint.h>
void ota_init(void);
void ota_publish(uint8_t *dst);
void ota_buffer(uint32_t offset, const uint8_t *data, unsigned size);
int ota_command(const uint8_t *p, unsigned len);
