#pragma once

#include "libc.h"

#include "drivers/types.h"
#include "drivers/core.h"
#include "drivers/mt_sd.h"
#include "drivers/errno.h"
#include "drivers/mmc.h"
#include "drivers/timer.h"

void hex_dump(const void* data, size_t size);
void command_loop(struct msdc_host *host);

/* USB sync words. command_loop() sends PAYLOAD_READY once the eMMC answers.
 * MT8167 also sends PAYLOAD_ENTRY_MARKER as soon as main() runs (before any
 * hardware init) and PAYLOAD_INIT_ERROR instead of PAYLOAD_READY when the eMMC
 * init fails. The host accepts PAYLOAD_READY alone for the MT8163 payloads. */
#define PAYLOAD_READY        0xB1B2B3B4u
#define PAYLOAD_ENTRY_MARKER 0xE1710001u
#define PAYLOAD_INIT_ERROR   0xE1710BADu
