#include "storage.h"
#include "hardware/structs/dma.h"
#include "hardware/structs/watchdog.h"
#include "hardware/sync.h"
#include "pico/bootrom.h"
#include <string.h>

_Static_assert(PICO_FLASH_SIZE_BYTES == 0x80000, "wrong flash size");
const uint8_t *flash_view(uint32_t off) {
  return (const uint8_t *)(XIP_NOCACHE_NOALLOC_BASE + off);
}
bool slot_check(unsigned slot, image_header *h) {
  if (slot > RESCUE)
    return false;
  uint32_t addr = slot_offset(slot);
  memcpy(h, flash_view(addr), sizeof *h);
  return image_valid(h, flash_view(addr + 256), slot == RESCUE ? 2 : 0);
}

// SDK 1.3.0 flash.c sequence, adapted for a RAM-only application with
// boot2 resident in protected Flash. Never mask GPIO, timer or I2C IRQs.
static bool operation(uint32_t off, const uint8_t *data) {
  if (off >= 0x72000 || off < 0x20000 || (off & (data ? 255 : 4095)))
    return false;
  for (unsigned i = 0; i < NUM_DMA_CHANNELS; i++)
    if (dma_hw->ch[i].ctrl_trig & DMA_CH0_CTRL_TRIG_BUSY_BITS)
      return false;
  static uint32_t boot2[64];
  memcpy(boot2, flash_view(0), 256);
  rom_connect_internal_flash_fn connect =
      rom_func_lookup_inline(ROM_FUNC_CONNECT_INTERNAL_FLASH);
  rom_flash_exit_xip_fn leave = rom_func_lookup_inline(ROM_FUNC_FLASH_EXIT_XIP);
  rom_flash_range_erase_fn erase =
      rom_func_lookup_inline(ROM_FUNC_FLASH_RANGE_ERASE);
  rom_flash_range_program_fn program =
      rom_func_lookup_inline(ROM_FUNC_FLASH_RANGE_PROGRAM);
  rom_flash_flush_cache_fn flush =
      rom_func_lookup_inline(ROM_FUNC_FLASH_FLUSH_CACHE);
  if (!connect || !leave || !erase || !program || !flush)
    return false;
  __compiler_memory_barrier();
  connect();
  leave();
  if (data)
    program(off, (const uint8_t *)data, 256);
  else
    erase(off, 4096, 65536, 0xd8);
  flush();
  ((void (*)(void))((uintptr_t)boot2 | 1))();
  __compiler_memory_barrier();
  if (data)
    return memcmp(flash_view(off), data, 256) == 0;
  for (unsigned i = 0; i < 4096; i++)
    if (flash_view(off)[i] != 255)
      return false;
  return true;
}
bool flash_page(uint32_t off, const uint8_t *data) {
  return off >= 0x70000 && data && operation(off, data);
}
bool flash_sector(uint32_t off) {
  return off >= 0x70000 && operation(off, NULL);
}
#ifdef OTA_APP
#include "hardware/gpio.h"
#include "jetson.h"
bool slot_write(unsigned slot, const uint8_t *p, uint32_t size) {
  metadata m;
  meta_load(&m);
  if (slot > 1 || slot == m.confirmed || slot == watchdog_hw->scratch[0] ||
      m.pending != SLOT_NONE || size <= 256 || size > SLOT_SIZE)
    return false;
  uint32_t addr = slot_offset(slot);
  // Invalidate header first. A torn image has no trusted manifest.
  for (unsigned i = 0; i < size; i += 4096)
    if (!gpio_get(BMCU_POWER_EN) || !operation(addr + i, NULL))
      return false;
  for (unsigned i = 256; i < size; i += 256) {
    uint32_t page[64];
    memset(page, 255, sizeof page);
    memcpy(page, p + i, size - i < 256 ? size - i : 256);
    if (!gpio_get(BMCU_POWER_EN) || !operation(addr + i, (uint8_t *)page))
      return false;
  }
  return gpio_get(BMCU_POWER_EN) && operation(addr, p);
}
#endif
