// Host only. Simulate a failed ROM call before, within and after each page/sector.
#include "storage.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static uint8_t flash[524288], image[SLOT_SIZE];
static struct { unsigned scratch[2]; } wd, *watchdog_hw = &wd;
static metadata record;
static unsigned target, operations, fail_at, fraction;

bool meta_load(metadata *m) {
  *m = record;
  return true;
}

static bool operation(uint32_t offset, const uint8_t *page) {
  unsigned n = page ? 256 : 4096;
  unsigned base = slot_offset(target);
  assert(offset % n == 0 && offset >= base && offset <= base + SLOT_SIZE - n);
  assert(target != record.confirmed && target != wd.scratch[0]);
  bool fail = ++operations == fail_at;
  if (fail)
    n = n * fraction / 2;
  if (!page)
    memset(flash + offset, 255, n);
  else {
    for (unsigned i = 0; i < n; ++i) {
      assert(flash[offset + i] == 255);
      flash[offset + i] = page[i];
    }
  }
  return !fail;
}

#include "writer.h"

int main(void) {
  unsigned cases = 0;
  memset(image, 0x35, sizeof image);
  const unsigned sizes[] = {257, 4096, 4097, 38460, SLOT_SIZE};
  for (target = 0; target < 2; ++target) {
    record.confirmed = wd.scratch[0] = 1 - target;
    record.pending = SLOT_NONE;
    assert(!slot_write(record.confirmed, image, 257));
    assert(!slot_write(target, image, 256));
    assert(!slot_write(target, image, SLOT_SIZE + 1));
    assert(!slot_write(target, image, UINT32_MAX));
    assert(!slot_write(RESCUE, image, 257));
    record.pending = target;
    assert(!slot_write(target, image, 257));
    record.pending = SLOT_NONE;
    wd.scratch[0] = target;
    assert(!slot_write(target, image, 257));
    wd.scratch[0] = 1 - target;
    uint8_t *slot = flash + slot_offset(target);
    for (unsigned i = 0; i < sizeof sizes / sizeof *sizes; ++i) {
      unsigned n = sizes[i];
      unsigned total = (n + 4095) / 4096 + (n + 255) / 256;
      for (fail_at = 1; fail_at <= total; ++fail_at) {
        for (fraction = 0; fraction <= 2; ++fraction) {
          operations = 0;
          memset(slot, 0x77, SLOT_SIZE);
          assert(!slot_write(target, image, n));
          assert(operations == fail_at);
          assert(record.pending == SLOT_NONE && record.confirmed != target);
          if (fail_at != total || fraction != 2)
            assert(memcmp(slot, image, 256));
          ++cases;
        }
      }
      operations = fail_at = 0;
      assert(slot_write(target, image, n));
      assert(operations == total && !memcmp(slot, image, n));
      for (unsigned j = n; j % 256; ++j)
        assert(slot[j] == 255);
    }
  }
  printf("PASS %u simulated slot write cuts, both slots, protected offsets and padding\n", cases);
}
