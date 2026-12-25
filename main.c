/**
 * Copyright (c) 2022 Seeed technology inc.
 *
 * The MIT License (MIT)
 */

#include <stdio.h>
#include "pico/stdlib.h"
#include "hardware/gpio.h"
#include "jetson.h"
#include "management.h"
#include "hardware/structs/watchdog.h"
#include "hardware/sync.h"

int main()
{
    stdio_init_all();

    printf("\nRP2040 startup!!!\n");
    printf("Version: %d.%d\n", (JETSON_VER>>4)&0x0F, (JETSON_VER)&0x0F);
    printf("Build: %s %s\n", __DATE__, __TIME__);

    jetson_init();
	jetson_wait_5v();
    // Trial protection ends before any call can assert POWER_EN.
    hw_clear_bits(&watchdog_hw->ctrl, WATCHDOG_CTRL_ENABLE_BITS);
    __dsb();
    jetson_auto_on();
    jetson_pwr_btn();
    management_init();

    for (;;) {
        management_poll();
#if 0
        gpio_put(TEST_POINT, 1);
        for(int i = 0; i < 500; i++);
        gpio_put(TEST_POINT, 0);
        for(int j = 0; j < 500; j++);
#endif
    }

    return 0;
}
