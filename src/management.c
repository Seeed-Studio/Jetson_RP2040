#include "management.h"
#include "hardware/gpio.h"
#include "hardware/i2c.h"
#include "hardware/irq.h"
#include "jetson.h"
#include <string.h>

#define EVT(x) I2C_IC_INTR_STAT_R_##x##_BITS
static uint8_t frame[42], image[64], used, cursor;
static bool reading;
static uint16_t errors;
static void fault(void) {
  if (errors != UINT16_MAX)
    errors++;
}
static void finish(void) {
  if (used == 1)
    cursor = frame[0];
  else if (used)
    fault();
  used = 0;
  reading = false;
}
static void snapshot(void) {
  image[0] = 0x4a;
  image[1] = 0x52;
  image[2] = 1;
  image[3] = JETSON_VER;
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
    finish();
  }
  if (s & EVT(RD_REQ)) {
    if (used)
      finish();
    if (!reading) {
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
void management_poll(void) {}
