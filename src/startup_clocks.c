// SPDX-License-Identifier: BSD-3-Clause
// Adapted from Raspberry Pi Pico SDK 1.3.0 hardware_clocks/clocks.c.
// Copyright (c) 2020 Raspberry Pi (Trading) Ltd.

#include "pico.h"
#include "hardware/clocks.h"
#include "hardware/platform_defs.h"
#include "hardware/pll.h"
#include "hardware/watchdog.h"
#include "hardware/xosc.h"

#if XOSC_MHZ != 12
#error "The J401 PLL settings require a 12 MHz XOSC"
#endif

// Both muxes start on source 0 with both PLLs locked. Keep this entire
// transition, including literal loads and polling loops, off the XIP bus.
static void __noinline __scratch_x("clock_switch") switch_sys_then_ref(void)
{
    clock_hw_t *sys = &clocks_hw->clk[clk_sys];
    clock_hw_t *ref = &clocks_hw->clk[clk_ref];
    const uint32_t sys_src = CLOCKS_CLK_SYS_CTRL_SRC_VALUE_CLKSRC_CLK_SYS_AUX;
    const uint32_t ref_src = CLOCKS_CLK_REF_CTRL_SRC_VALUE_XOSC_CLKSRC;

    // Keep the existing divider if it already slows the clock. Restore /1
    // after each mux acknowledges its new source.
    if (sys->div < (1u << CLOCKS_CLK_SYS_DIV_INT_LSB))
        sys->div = 1u << CLOCKS_CLK_SYS_DIV_INT_LSB;
    hw_write_masked(&sys->ctrl,
                    CLOCKS_CLK_SYS_CTRL_AUXSRC_VALUE_CLKSRC_PLL_SYS << CLOCKS_CLK_SYS_CTRL_AUXSRC_LSB,
                    CLOCKS_CLK_SYS_CTRL_AUXSRC_BITS);
    hw_write_masked(&sys->ctrl, sys_src, CLOCKS_CLK_SYS_CTRL_SRC_BITS);
    while (!(sys->selected & (1u << sys_src)))
        tight_loop_contents();
    sys->div = 1u << CLOCKS_CLK_SYS_DIV_INT_LSB;

    // The CPU now runs from PLL_SYS, independently of the REF transition.
    if (ref->div < (1u << CLOCKS_CLK_REF_DIV_INT_LSB))
        ref->div = 1u << CLOCKS_CLK_REF_DIV_INT_LSB;
    hw_write_masked(&ref->ctrl, ref_src, CLOCKS_CLK_REF_CTRL_SRC_BITS);
    while (!(ref->selected & (1u << ref_src)))
        tight_loop_contents();
    ref->div = 1u << CLOCKS_CLK_REF_DIV_INT_LSB;
}

// Called by runtime_init before main via the linker's --wrap=clocks_init.
void __wrap_clocks_init(void)
{
    watchdog_start_tick(XOSC_MHZ);
    clocks_hw->resus.ctrl = 0;
    xosc_init();

    hw_clear_bits(&clocks_hw->clk[clk_sys].ctrl, CLOCKS_CLK_SYS_CTRL_SRC_BITS);
    while (clocks_hw->clk[clk_sys].selected != 1u)
        tight_loop_contents();
    hw_clear_bits(&clocks_hw->clk[clk_ref].ctrl, CLOCKS_CLK_REF_CTRL_SRC_BITS);
    while (clocks_hw->clk[clk_ref].selected != 1u)
        tight_loop_contents();

    pll_init(pll_sys, 1, 1500 * MHZ, 6, 2);
    pll_init(pll_usb, 1, 480 * MHZ, 5, 2);
    switch_sys_then_ref();
    clock_set_reported_hz(clk_sys, 125 * MHZ);
    clock_set_reported_hz(clk_ref, 12 * MHZ);

    clock_configure(clk_usb, 0, CLOCKS_CLK_USB_CTRL_AUXSRC_VALUE_CLKSRC_PLL_USB,
                    48 * MHZ, 48 * MHZ);
    clock_configure(clk_adc, 0, CLOCKS_CLK_ADC_CTRL_AUXSRC_VALUE_CLKSRC_PLL_USB,
                    48 * MHZ, 48 * MHZ);
    clock_configure(clk_rtc, 0, CLOCKS_CLK_RTC_CTRL_AUXSRC_VALUE_CLKSRC_PLL_USB,
                    48 * MHZ, 46875);
    clock_configure(clk_peri, 0, CLOCKS_CLK_PERI_CTRL_AUXSRC_VALUE_CLK_SYS,
                    125 * MHZ, 125 * MHZ);
}
