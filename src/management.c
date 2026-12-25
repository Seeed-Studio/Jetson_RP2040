#include "management.h"
#include "hardware/gpio.h"
#include "hardware/i2c.h"
#include "hardware/irq.h"
#include "hardware/structs/watchdog.h"
#include "hardware/sync.h"
#include "jetson.h"
#include "ota.h"
#include "pico/time.h"
#include "transfer.h"
static uint8_t ota_status[96];
#include <string.h>

// Single core: IRQ publishes one bounded request, foreground owns the hash.
// Only mask I2C0 during publication, never the power IRQs.
static uint8_t request[FRAME_MAX];
static volatile uint8_t pending;
static transfer_status published;
static uint8_t completed;

#define EVT(x) I2C_IC_INTR_STAT_R_##x##_BITS
static uint8_t frame[FRAME_MAX], image[160], used, cursor;
static bool reading;
static uint16_t errors;
static void fault(void) {
  if (errors != UINT16_MAX)
    errors++;
}
static void finish(void) {
  if (used == 1)
    cursor = frame[0];
  else if (used) {
    if (pending || (frame[0] != 0x10 && frame[0] != 0x20))
      fault();
    else {
      if (used <= FRAME_MAX)
        memcpy(request, frame, used);
      __dmb();
      pending = used;
    }
  }
  used = 0;
  reading = false;
}
static void snapshot(void) {
  image[0] = 0x4a;
  image[1] = 0x52;
  image[2] = 1;
  image[3] = JETSON_VER;
  image[4] = 1;
  uint32_t pins = gpio_get_all();
  image[5] = ((pins >> SYS_5V_EN) & 1) | ((pins >> BMCU_POWER_EN & 1) << 1) |
             ((pins >> RESET_N & 1) << 2) | ((pins >> BMCU_ACOK & 1) << 3) |
             ((pins >> SHUTDOWN_REQ & 1) << 4) |
             ((pins >> BMCU_PWR_BTN & 1) << 5);
  image[6] = watchdog_hw->reason & 3;
  image[7] = 15;
  memcpy(image + 64, ota_status, 96);
  uint32_t seconds = time_us_64() / 1000000;
  memcpy(image + 8, &seconds, 4);
  memcpy(image + 12, &errors, 2);
  image[14] = ((sio_hw->gpio_out >> SYS_5V_EN) & 1) |
              ((sio_hw->gpio_out >> BMCU_POWER_EN & 1) << 1);
  image[15] = completed;
  image[16] = 0xff;
  memset(image + 28, 0xff, 4);
  image[17] = pending ? 4 : published.state;
  image[18] = published.error;
  image[19] = published.progress;
  memcpy(image + 20, &published.received, 4);
  memcpy(image + 24, &published.total, 4);
  memcpy(image + 32, published.digest, 32);
}
static void service(void) {
  i2c_hw_t *hw = i2c0_hw;
  uint32_t s = hw->intr_stat;
  if (s & EVT(TX_ABRT)) {
    (void)hw->clr_tx_abrt;
    reading = false;
    fault();
  }
  if (s & EVT(RX_OVER)) {
    (void)hw->clr_rx_over;
    used = sizeof frame + 1;
    fault();
  }
  if (s & EVT(TX_OVER)) {
    (void)hw->clr_tx_over;
    fault();
  }
  if (s & EVT(RX_DONE)) {
    (void)hw->clr_rx_done;
    cursor = 0;
    reading = false;
  }
  unsigned n = hw->rxflr;
  for (unsigned i = 0; i < n && i < 16; i++) {
    uint32_t b = hw->data_cmd;
    if (b & I2C_IC_DATA_CMD_FIRST_DATA_BYTE_BITS)
      finish();
    if (used < sizeof frame)
      frame[used++] = b;
    else
      used = sizeof frame + 1;
  }
  if (s & EVT(RESTART_DET)) {
    (void)hw->clr_restart_det;
    reading = false;
  }
  if (s & EVT(STOP_DET)) {
    (void)hw->clr_stop_det;
    if (reading)
      cursor = 0;
    finish();
  }
  if (s & EVT(RD_REQ)) {
    if (used)
      finish();
    if (!reading) {
      if (cursor >= sizeof image || (cursor >= 28 && cursor < 32) ||
          cursor == 16)
        fault();
      snapshot();
      reading = true;
    }
    hw->data_cmd = cursor < sizeof image ? image[cursor] : 0xff;
    if (cursor != 255)
      cursor++;
    (void)hw->clr_rd_req;
  }
}
void management_init(void) {
  ota_init();
  ota_publish(ota_status);
  i2c_init(i2c0, 400000);
  i2c_set_slave_mode(i2c0, true, 0x42);
  i2c_hw_t *hw = i2c0_hw;
  hw->enable = 0;
  hw->ack_general_call = 0;
  hw->con |= I2C_IC_CON_STOP_DET_IFADDRESSED_BITS;
  hw->intr_mask = EVT(RX_FULL) | EVT(RD_REQ) | EVT(STOP_DET) |
                  EVT(RESTART_DET) | EVT(TX_ABRT) | EVT(RX_DONE) |
                  EVT(RX_OVER) | EVT(TX_OVER);
  irq_set_exclusive_handler(I2C0_IRQ, service);
  irq_set_priority(I2C0_IRQ, 0xc0);
  irq_set_enabled(I2C0_IRQ, true);
  hw->enable = 1;
  gpio_set_function(0, GPIO_FUNC_I2C);
  gpio_set_function(1, GPIO_FUNC_I2C);
}
void management_poll(void) {
  uint8_t n = pending;
  __dmb();
  uint64_t now = time_us_64();
  if (n)
    transfer_process(request, n, now);
  else if (!transfer_expire(now))
    return;
  irq_set_enabled(I2C0_IRQ, false);
  published = transfer;
  ota_publish(ota_status);
  if (transfer.error)
    fault();
  if (n) {
    completed++;
    __dmb();
    pending = 0;
  }
  irq_set_enabled(I2C0_IRQ, true);
}
