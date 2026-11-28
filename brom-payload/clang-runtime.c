/*
 * Minimal ARM EABI runtime helpers for the clang fallback build.
 *
 * clang generates calls to these routines for byte clearing and integer
 * division on ARM, but a bare-metal clang install ships no libgcc or
 * compiler-rt for armv7a-none-eabi. This file is original to the fork and is
 * linked only in the clang build; the GNU cross build keeps using libgcc.
 */

#include <stddef.h>
#include <stdint.h>

void __aeabi_memclr4(void *dst, size_t n) {
  uint32_t *p = (uint32_t *)dst;

  while (n >= 4) {
    *p++ = 0;
    n -= 4;
  }
}

void __aeabi_memclr8(void *dst, size_t n) { __aeabi_memclr4(dst, n); }

uint32_t __aeabi_uidiv(uint32_t numerator, uint32_t denominator) {
  uint32_t quotient = 0;
  uint32_t remainder = 0;
  int bit;

  for (bit = 31; bit >= 0; bit--) {
    remainder = (remainder << 1) | ((numerator >> bit) & 1u);
    if (remainder >= denominator) {
      remainder -= denominator;
      quotient |= 1u << bit;
    }
  }
  return quotient;
}

static volatile uint64_t uldiv_quotient;
static volatile uint64_t uldiv_remainder;

__attribute__((used, noinline)) void runtime_uldivmod(uint64_t numerator,
                                                      uint64_t denominator) {
  uint64_t quotient = 0;
  uint64_t remainder = 0;
  int bit;

  if (denominator == 0) {
    uldiv_quotient = 0;
    uldiv_remainder = numerator;
    return;
  }

  for (bit = 0; bit < 64; bit++) {
    remainder = (remainder << 1) | (numerator >> 63);
    numerator <<= 1;
    quotient <<= 1;
    if (remainder >= denominator) {
      remainder -= denominator;
      quotient |= 1;
    }
  }

  uldiv_quotient = quotient;
  uldiv_remainder = remainder;
}

/* r0:r1 / r2:r3 -> quotient r0:r1, remainder r2:r3. */
__attribute__((naked)) void __aeabi_uldivmod(void) {
  __asm__ volatile("push {r4, lr}\n"
                   "bl runtime_uldivmod\n"
                   "ldr r0, =uldiv_quotient\n"
                   "ldm r0, {r0, r1}\n"
                   "ldr r2, =uldiv_remainder\n"
                   "ldm r2, {r2, r3}\n"
                   "pop {r4, pc}\n");
}
