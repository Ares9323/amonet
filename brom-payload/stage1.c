/*
 * Kamakiri v1 first stage.
 *
 * The BROM's DA path writes this program to STAGE1_ADDR and points its usbdl
 * send slot at it. On entry the BROM's receive pointer still belongs to the
 * old download agent, so the original send pointer is copied back from the
 * usbdl structure before the host may send the next frame.
 *
 * This file is original to this fork; it speaks the wire protocol recorded in
 * the Kamakiri v1 reference but shares no code with it.
 */

#include "common.h"

/*
 * BROM USB transport.
 *
 * MT8163 exposes dword-granular download-agent entry points; the stage calls
 * them directly. MT8167 (Echo Plus 2nd Gen, Lidar) holds unrelated ARM crypto
 * code at those addresses, so it hangs there. The MT8167 BROM instead exposes
 * byte helpers recv(buf,len)@0x5E99 (returns 0) and send(buf,len)@0x5EB3; the
 * dword/data primitives are wrapped over them, big-endian to match the host
 * (modules send every word with p32_be). Proven from the on-device BROM dump
 * 0x40-0xD884 (2026-11-28), ROM table 0xD2E4.
 */
#ifdef SOC_MT8167
static int (*brom_recv)(void *, int) = (void *)0x5E99;
static int (*brom_send)(const void *, int) = (void *)0x5EB3;
/* putc@0x72B4 only transmits a full 64/512-byte USB packet; flush@0x7321
 * (ROM table 0xD2F0) sends the partial buffer. Without it a 4-byte reply
 * never leaves the device. */
static void (*brom_flush)(void) = (void *)0x7321;
static int s1_send_dword(uint32_t v) {
  uint8_t b[4] = {(uint8_t)(v >> 24), (uint8_t)(v >> 16), (uint8_t)(v >> 8), (uint8_t)v};
  int r = brom_send(b, 4);
  brom_flush();
  return r;
}
static uint32_t s1_recv_dword(void) {
  uint8_t b[4];
  brom_recv(b, 4);
  return ((uint32_t)b[0] << 24) | ((uint32_t)b[1] << 16) | ((uint32_t)b[2] << 8) | (uint32_t)b[3];
}
static int s1_recv_data(void *buf, uint32_t size, int flags) {
  (void)flags;
  return brom_recv(buf, (int)size);
}
#define send_dword s1_send_dword
#define recv_dword s1_recv_dword
#define recv_data s1_recv_data
#else
int (*send_dword)() = (void *)0xC047;
int (*recv_dword)() = (void *)0xC013;
int (*recv_data)() = (void *)0xC089;
#endif

/*
 * The BROM call that entered this stage is the usbdl send hook. The donor
 * stage hands the pending response back to the BROM before it speaks, which
 * clears the transfer the host is still waiting on. 0x6C7D is the donor's
 * pointer on the same hwcode 0x8167 / subcode 0x8a00 BROM.
 */
static void (*send_usb_response)(int, int, int) = (void *)0x6C7D;

#define BROM_USBDL_PTR 0xD2E4u
#define WATCHDOG_BASE 0x10007000u
#define STAGE1_READY 0xA1A2A3A4u
#define PROTOCOL_MAGIC 0xF00DD00Du
#define WRITE_ADDRESS 0x4000u
#define JUMP_ADDRESS 0x4001u
#define KICK_WATCHDOG 0x3001u

static void kick_watchdog(void) {
  volatile uint32_t *reg = (volatile uint32_t *)WATCHDOG_BASE;

  reg[8 / 4] = 0x1971;
}

void main(void) {
  uint32_t *usbdl = (uint32_t *)BROM_USBDL_PTR;

  /* Give the BROM back the send pointer the DA trick replaced. */
  *(volatile uint32_t *)(usbdl[0] + 8) = usbdl[2];

  send_usb_response(1, 0, 1);
  send_dword(STAGE1_READY);

  for (;;) {
    uint32_t cmd;

    if (recv_dword() != PROTOCOL_MAGIC)
      break;

    cmd = recv_dword();
    if (cmd == WRITE_ADDRESS) {
      uint32_t address = recv_dword();
      uint32_t size = recv_dword();

      if (recv_data((void *)address, size, 0) == 0)
        send_dword(0xD0D0D0D0);
      else
        send_dword(0xF0F0F0F0);
    } else if (cmd == JUMP_ADDRESS) {
      void (*entry)(void) = (void *)recv_dword();

      entry();
    } else if (cmd == KICK_WATCHDOG) {
      kick_watchdog();
    } else {
      break;
    }
  }

  for (;;) {
  }
}
