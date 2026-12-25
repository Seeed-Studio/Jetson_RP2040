#include "ota.h"
#include "hardware/gpio.h"
#include "hardware/structs/watchdog.h"
#include "jetson.h"
#include "storage.h"
#include "transfer.h"
#include <string.h>

enum { NORMAL, TRIAL, RECOVERY, DEFERRED };
enum {
  INSTALL = 0x11,
  VERIFY,
  ACTIVATE,
  CONFIRM,
  ABORT,
  ROLLBACK,
  REQUEST_RECOVERY
};
enum {
  BAD_STATE = 8,
  INVALID_PACKAGE,
  FLASH_FAILED,
  JOURNAL_FAILED,
  BAD_BUILD,
  BAD_MODE,
  BAD_READBACK,
  NO_POWER
};
static metadata meta;
static uint8_t active, mode, last_error, staged = SLOT_NONE;
static bool ready, checked;
static uint8_t active_hash[32], verified[32];
static uint8_t package[SLOT_SIZE] __attribute__((aligned(4)));

void ota_init(void) {
  active = watchdog_hw->scratch[0];
  if (!meta_load(&meta))
    meta.confirmed_build = BUILD_ID;
  mode = active == RESCUE ? RECOVERY : active == meta.pending ? TRIAL : NORMAL;
#ifdef RECOVERY_IMAGE
  if (active != RESCUE)
    return;
#else
  if (active > 1)
    return;
#endif
  if (watchdog_hw->scratch[1] != BUILD_ID)
    return;
  image_header h;
  memcpy(&h, flash_view(slot_offset(active)), sizeof h);
  if (h.build != BUILD_ID)
    return;
  memcpy(active_hash, h.digest, 32);
  ready = true;
}

void ota_publish(uint8_t *dst) {
  if (!ready)
    return;
  const uint8_t status[16] = {'J',
                              '4',
                              '0',
                              '1',
                              11,
                              1,
                              active,
                              meta.confirmed,
                              meta.pending,
                              meta.attempts,
                              mode,
                              meta.pending != SLOT_NONE ? 2
                              : checked                 ? 3
                              : staged != SLOT_NONE     ? 1
                                                        : 0,
                              last_error,
                              meta.reason,
                              staged,
                              0};
  uint32_t ids[] = {BUILD_ID, meta.confirmed_build, meta.pending_build,
                    meta.generation};
  memcpy(dst, status, 16);
  memcpy(dst + 16, ids, 16);
  memcpy(dst + 32, active_hash, 32);
  memcpy(dst + 64, verified, 32);
}

void ota_buffer(uint32_t off, const uint8_t *data, unsigned n) {
  if (off <= sizeof package && n <= sizeof package - off)
    memcpy(package + off, data, n);
}
static int commit(metadata next) {
  if (!meta_save(&next)) {
    // A failed marker read may leave the commit ambiguous. Inhibit writes
    // until a fresh boot reselects and validates the journal.
    ready = false;
    return JOURNAL_FAILED;
  }
  meta = next;
  return 0;
}
static int command(const uint8_t *p, unsigned len) {
  unsigned cmd = p[1];
  if (len != (cmd == CONFIRM ? 8 : 4))
    return 1;
  if (!ready)
    return BAD_MODE;
  metadata next = meta;
  image_header h;
  if (cmd == ABORT || cmd == ROLLBACK) {
    if ((cmd == ABORT && mode == TRIAL) ||
        (cmd == ROLLBACK && meta.pending == SLOT_NONE))
      return BAD_MODE;
    if (meta.pending != SLOT_NONE) {
      next.pending = SLOT_NONE;
      next.pending_build = next.attempts = 0;
      next.reason = META_CANCELLED;
      if (commit(next))
        return JOURNAL_FAILED;
      if (mode == TRIAL)
        mode = DEFERRED;
    }
    staged = SLOT_NONE;
    checked = false;
    memset(verified, 0, 32);
    transfer = (transfer_status){0};
    return 0;
  }
  if (!gpio_get(BMCU_POWER_EN) || !gpio_get(RESET_N))
    return NO_POWER;
  if (cmd == VERIFY) {
    unsigned slot = staged != SLOT_NONE         ? staged
                    : meta.pending != SLOT_NONE ? meta.pending
                                                : active;
    checked = false;
    if (!slot_check(slot, &h))
      return BAD_READBACK;
    memcpy(verified, h.digest, 32);
    checked = true;
    return 0;
  }
  if (cmd == CONFIRM) {
    uint32_t build;
    memcpy(&build, p + 2, 4);
    if (mode != TRIAL || active != meta.pending || build != BUILD_ID ||
        meta.pending_build != build)
      return BAD_MODE;
    if (!slot_check(active, &h) || h.build != build ||
        memcmp(active_hash, h.digest, 32))
      return BAD_READBACK;
    next.confirmed = active;
    next.confirmed_build = build;
    next.pending = SLOT_NONE;
    next.attempts = next.pending_build = 0;
    next.reason = META_CONFIRMED;
    if (commit(next))
      return JOURNAL_FAILED;
    mode = NORMAL;
    return 0;
  }
  if (mode == TRIAL || mode == DEFERRED || meta.pending != SLOT_NONE)
    return BAD_MODE;
  if (mode == NORMAL &&
      (active != meta.confirmed || meta.confirmed_build != BUILD_ID))
    return BAD_MODE;
  if (cmd == REQUEST_RECOVERY) {
    if (mode != NORMAL || staged != SLOT_NONE || !slot_check(RESCUE, &h))
      return BAD_MODE;
    next.pending = RESCUE;
  } else if (cmd == INSTALL) {
    if (transfer.state != 2 || staged != SLOT_NONE)
      return BAD_STATE;
    if (transfer.total > sizeof package ||
        !image_staged_valid(package, transfer.total, 0))
      return INVALID_PACKAGE;
    memcpy(&h, package, sizeof h);
    if (h.build <= meta.confirmed_build && meta.confirmed != RESCUE)
      return BAD_BUILD;
    unsigned target = meta.confirmed == 0 ? 1 : 0;
    checked = false;
    memset(verified, 0, 32);
    if (!slot_write(target, package, transfer.total))
      return FLASH_FAILED;
    if (!slot_check(target, &h) ||
        memcmp(flash_view(slot_offset(target)), package, transfer.total))
      return BAD_READBACK;
    staged = target;
    return 0;
  } else if (cmd == ACTIVATE) {
    if (staged > 1 || !checked || staged == active || staged == meta.confirmed)
      return BAD_STATE;
    if (!slot_check(staged, &h) || memcmp(verified, h.digest, 32))
      return BAD_READBACK;
    next.pending = staged;
  } else
    return 7;
  next.pending_build = h.build;
  next.attempts = 0;
  next.reason = META_ACTIVATED;
  if (commit(next))
    return JOURNAL_FAILED;
  staged = SLOT_NONE;
  return 0;
}
int ota_command(const uint8_t *p, unsigned len) {
  last_error = command(p, len);
  return last_error;
}
