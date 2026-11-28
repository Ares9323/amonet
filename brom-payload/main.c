#include "common.h"
#include "payload_common.h"

#ifdef SOC_MT8167
// MT8167 BROM byte transport shared with stage1.c (mt8167_brom.h). It is
// big-endian on the wire because the host sends every word with p32_be.
#include "mt8167_brom.h"
int (*send_dword)() = (void*)brom_send_dword;
int (*recv_dword)() = (void*)brom_recv_dword;
int (*send_data)() = (void*)brom_send_data;
int (*recv_data)() = (void*)brom_recv_data;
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
    // Announce that main() is running before any hardware init, so the host can
    // tell a hang in the init below from a payload that never started. This is
    // not the readiness word: command_loop() sends 0xB1B2B3B4 once the eMMC
    // answers, and an init failure sends PAYLOAD_INIT_ERROR instead.
    send_dword(PAYLOAD_ENTRY_MARKER);
#else
    uint32_t *ptr_send = (void*)0x1028A8;
    *ptr_send = 0x5FE5;
#endif

    printf("Entered the payload\n");

    /* timer_init() has no failure return; its GPT4 clock only feeds the
     * bounded MSDC polls, so a bad clock shows up as those polls timing out. */
    timer_init();

    struct msdc_host host = { 0 };
    host.ocr_avail = MSDC_OCR_AVAIL;

#ifdef SOC_MT8167
    if (mmc_init(&host) != 0) {
        printf("eMMC init failed\n");
        send_dword(PAYLOAD_INIT_ERROR);
        while (1) {
        }
    }
    /* A non-zero here means the card refused 8-bit and the helper already put
     * the bus back to 1-bit; the payload stays usable, so do not abort. */
    (void)mmc_enable_8bit(&host);
#else
    mmc_init(&host);

    mmc_enable_8bit(&host);
#endif

    command_loop(&host);
}
