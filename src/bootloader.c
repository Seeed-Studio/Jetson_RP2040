#include "hardware/gpio.h"
#include "hardware/structs/scb.h"
#include "hardware/sync.h"
#include "hardware/timer.h"
#include "hardware/watchdog.h"
#include "jetson.h"
#include "storage.h"
#include <string.h>

static bool load_slot(unsigned slot, uint32_t build) {
  image_header h;
  uint32_t base = slot_offset(slot);
  memcpy(&h, flash_view(base), sizeof h);
  if (!build || h.build != build ||
      h.length > (slot == RESCUE ? 0xff00 : 0x27f00))
    return false;
  memcpy((void *)SRAM_BASE, flash_view(base + 256), h.length);
  // Verify the bytes we will execute, including the vector pair.
  return image_valid(&h, (void *)SRAM_BASE, slot == RESCUE ? 2 : 0);
}

int main(void) {
  uint32_t builds[3] = {0};
  metadata m;
  for (unsigned i = 0; i < 3; i++) {
    image_header h;
    if (slot_check(i, &h))
      builds[i] = h.build;
  }
  // Before SYS_5V_EN, shutdown and ACOK are not reliable power-policy inputs.
  // Debit a pending trial on boot. Only the application may enable Jetson.
  unsigned slot = meta_select(&m, builds, true);
  if (slot > RESCUE || !load_slot(slot, builds[slot])) {
    slot = RESCUE;
    if (!load_slot(slot, builds[slot]))
      for (;;)
        tight_loop_contents();
  }
  watchdog_hw->scratch[0] = slot;
  watchdog_hw->scratch[1] = builds[slot];
  if (slot < RESCUE && m.pending == slot)
    watchdog_enable(7000, false);
  // No IRQ may target boot SRAM once the application clears its BSS.
  __asm volatile("cpsid i" ::: "memory");
  *(volatile uint32_t *)0xe000e180 = ~0u;
  *(volatile uint32_t *)0xe000e280 = ~0u;
  scb_hw->vtor = SRAM_BASE;
  __dsb();
  __isb();
  __asm volatile("ldmia %0!, {r1,r2}\n msr msp,r1\n cpsie i\n bx r2" ::"l"(
                     (uint32_t *)SRAM_BASE)
                 : "r1", "r2", "memory");
  __builtin_unreachable();
}
