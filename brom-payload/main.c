#include "common.h"
#include "payload_common.h"

#ifdef SOC_MT8167
// MT8167 BROM: byte helpers recv(buf,len)@0x5E99 (returns 0), send(buf,len)@0x5EB3.
// The MT8163 dword entry points are ARM crypto code here. Wrap them, big-endian
// on the wire (host uses p32_be). Proven from BROM dump 0x40-0xD884 (2026-11-28).
static int (*brom_recv)(void *, int) = (void*)0x5E99;
static int (*brom_send)(const void *, int) = (void*)0x5EB3;
// putc@0x72B4 buffers until a full USB packet; flush@0x7321 (ROM table 0xD2F0)
// sends the partial buffer, so every reply is flushed.
static void (*brom_flush)(void) = (void*)0x7321;
static int mt8167_send_dword(uint32_t v) {
  uint8_t b[4] = {(uint8_t)(v >> 24), (uint8_t)(v >> 16), (uint8_t)(v >> 8), (uint8_t)v};
  int r = brom_send(b, 4);
  brom_flush();
  return r;
}
static uint32_t mt8167_recv_dword(void) {
  uint8_t b[4]; brom_recv(b, 4);
  return ((uint32_t)b[0] << 24) | ((uint32_t)b[1] << 16) | ((uint32_t)b[2] << 8) | (uint32_t)b[3];
}
static int mt8167_send_data(const void *buf, int sz) { int r = brom_send(buf, sz); brom_flush(); return r; }
static int mt8167_recv_data(void *buf, int sz, int flags) { (void)flags; return brom_recv(buf, sz); }
int (*send_dword)() = (void*)mt8167_send_dword;
int (*recv_dword)() = (void*)mt8167_recv_dword;
int (*send_data)() = (void*)mt8167_send_data;
int (*recv_data)() = (void*)mt8167_recv_data;
#else
int (*send_dword)() = (void*)0xC047;
int (*recv_dword)() = (void*)0xC013;
// addr, sz
int (*send_data)() = (void*)0xC10F;
// addr, sz, flags (=0)
int (*recv_data)() = (void*)0xC089;
#endif

int main() {
    // Restore the pointer we overwrote
#ifdef SOC_MT8167
    // MT8167: derive the usbdl send-pointer slot from the ROM table at runtime
    // (0xD2E4 = [usbdl struct, recv, send]); writes 0x5EB3 to 0x1029AC.
    uint32_t *usbdl = (uint32_t*)0xD2E4;
    *(volatile uint32_t*)(usbdl[0] + 8) = usbdl[2];
    // Sync first, before UART/timer/eMMC init: if the host then times out on
    // its first eMMC command, the hang is in the init below, not the jump.
    {
        extern int payload_synced;
        send_dword(0xB1B2B3B4);
        payload_synced = 1;
    }
#else
    uint32_t *ptr_send = (void*)0x1028A8;
    *ptr_send = 0x5FE5;
#endif

    printf("Entered the payload\n");

    timer_init();

    struct msdc_host host = { 0 };
    host.ocr_avail = MSDC_OCR_AVAIL;

    mmc_init(&host);

    mmc_enable_8bit(&host);

    command_loop(&host);
}
