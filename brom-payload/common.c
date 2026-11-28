#include "common.h"

#ifdef SOC_MT8167
// MT8167 UART0 is at 0x11005000 (stock DTS serial@11005000; the BROM UART
// code references it at 0xD0CC). 0x11002000 is the MT8163 UART0: polling its
// LSR on MT8167 can stall the payload on its first printf.
#define UART_BASE 0x11005000u
#else
#define UART_BASE 0x11002000u
#endif

void low_uart_put(int ch) {
    volatile uint32_t *uart_reg0 = (volatile uint32_t*)(UART_BASE + 0x14);
    volatile uint32_t *uart_reg1 = (volatile uint32_t*)UART_BASE;
    // Bounded wait: debug output must never be able to stall the payload.
    uint32_t spins = 100000;

    while ( !((*uart_reg0) & 0x20) && --spins )
    {}

    *uart_reg1 = ch;
}

void _putchar(char character)
{
    if (character == '\n')
        low_uart_put('\r');
    low_uart_put(character);
}
