// SPDX-License-Identifier: MIT
#include "pico.h"
#include "hardware/structs/scb.h"
#include "hardware/sync.h"
#include "hardware/regs/addressmap.h"

extern void j401_sdk_runtime_init(void);
extern int main(void);

// CRT0 has copied the application to RAM, but its own return path is in
// flash. Stay in SRAM from here through clock setup and entry to main.
void __attribute__((noreturn)) runtime_init(void)
{
    // SDK 1.3.0 copies VTOR to its final RAM table after clocks_init().
    // Stage a separate copy before the frequency change so that this read
    // also stays in SRAM, without modifying SDK code.
    static uint32_t vectors[48] __attribute__((aligned(256)));
    uintptr_t src = scb_hw->vtor;
    if (src >= XIP_BASE && src < XIP_NOALLOC_BASE)
        src += XIP_NOCACHE_NOALLOC_BASE - XIP_BASE;
    for (unsigned i = 0; i < count_of(vectors); ++i)
        vectors[i] = ((const volatile uint32_t *)src)[i];
    __dmb();
    scb_hw->vtor = (uintptr_t)vectors;
    __dsb();
    __isb();

    j401_sdk_runtime_init();
    main();
    for (;;)
        tight_loop_contents();
}
