#include "transfer.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint64_t now;
static void send(uint8_t *p, unsigned n, unsigned expected) {
  unsigned c = 0xffff;
  for (unsigned i = 0; i < n; i++) {
    c ^= p[i] << 8;
    for (unsigned j = 0; j < 8; j++)
      c = (c & 32768) ? ((c * 2) ^ 0x1021) : c * 2;
  }
  p[n] = c;
  p[n + 1] = c >> 8;
  transfer_process(p, n + 2, ++now);
  assert(transfer.error == expected);
}
int main(void) {
  uint8_t p[FRAME_MAX] = {16, 1, 0, 0, 8, 0};
  send(p, 6, 0);
  for (unsigned i = 0; i < 32768; i++) {
    unsigned offset = i * 16;
    p[0] = 32;
    p[1] = i;
    p[2] = i >> 8;
    for (int j = 0; j < 4; j++)
      p[j + 3] = offset >> (8 * j);
    p[7] = 16;
    for (int j = 0; j < 16; j++)
      p[8 + j] = (offset + j) & 255;
    send(p, 24, 0);
    send(p, 24, 0);
    assert(transfer.received == offset + 16);
  }
  p[0] = 16;
  p[1] = 2;
  send(p, 2, 0);
  assert(transfer.progress == 100 && transfer.state == 2);
  for (int i = 0; i < 32; i++)
    printf("%02x", transfer.digest[i]);
  puts("");
  srand(1234);
  for (unsigned i = 0; i < 100000; i++) {
    unsigned n = rand() % 60;
    for (int j = 0; j < FRAME_MAX; j++)
      p[j] = rand();
    p[0] = (rand() & 1) ? 16 : 32;
    if (n >= 2 && n <= FRAME_MAX - 2) {
      unsigned c = 0xffff;
      for (unsigned j = 0; j < n; j++) {
        c ^= p[j] << 8;
        for (unsigned k = 0; k < 8; k++)
          c = c & 32768 ? (c * 2) ^ 0x1021 : c * 2;
      }
      p[n] = c;
      p[n + 1] = c >> 8;
      n += 2;
    }
    transfer_process(p, n, ++now);
    assert(transfer.received <= transfer.total && transfer.total <= 524288 &&
           transfer.progress <= 100);
  }
  return 0;
}
