#include "image.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

// Supply an unaligned and precisely bounded range to the firmware verifier.
int main(void) {
  unsigned role, expected;
  size_t length;
  while (scanf("%u %u %zu", &role, &expected, &length) == 3) {
    assert(getchar() == '\n');
    uint8_t *buf = malloc(length + 1);
    assert(buf && fread(buf + 1, 1, length, stdin) == length);
    assert(image_staged_valid(buf + 1, length, role) == expected);
    free(buf);
  }
  return 0;
}
