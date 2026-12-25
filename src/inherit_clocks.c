#include "hardware/clocks.h"
// The bootloader already executed the V1.5 scratch-X switch. Initialize
// this image's SDK frequency bookkeeping without touching the muxes.
void __wrap_clocks_init(void) {
  clock_set_reported_hz(clk_sys, 125 * MHZ);
  clock_set_reported_hz(clk_ref, 12 * MHZ);
  clock_set_reported_hz(clk_usb, 48 * MHZ);
  clock_set_reported_hz(clk_adc, 48 * MHZ);
  clock_set_reported_hz(clk_rtc, 46875);
  clock_set_reported_hz(clk_peri, 125 * MHZ);
}
