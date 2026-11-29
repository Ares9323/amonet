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
// PAYLOAD_DIAG builds send 0xD1A60000|step over USB after each init step,
// so the last word the host sees names the step that hangs.
void diag(uint32_t step);
void diag_word(uint32_t value);
