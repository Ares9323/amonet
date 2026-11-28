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
 * MT8163 exposes dword-granular download-agent entry points, which the stage
 * calls directly. MT8167 (Echo Plus 2nd Gen, Lidar) holds unrelated ARM crypto
 * code at those addresses, so it hangs there; its byte helpers live in
 * mt8167_brom.h, shared with the eMMC payload.
 */
#ifdef SOC_MT8167
#include "mt8167_brom.h"
#define send_dword brom_send_dword
#define recv_dword brom_recv_dword
#define recv_data(buf, size, flags) brom_recv_data(buf, (int)(size), flags)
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
