# SoC facts for the MT8167 payload target (Amazon Echo Plus 2nd Gen, codename Lidar).
# Each value names whether the repository proves it or the value is inferred.
# These mirror modules/device_descriptor.py; keep them in step.

PL_ADDR := 0x201000          # proven: BROM DA/payload staging (MT8167 printgpt capture)
DA_ADDR := 0x40001000        # inferred: MT8163-family preloader window; no MT8167 capture
BROM_PAYLOAD_ADDR := 0x100a00 # proven: BROM payload staging (MT8167 printgpt capture)
# The Kamakiri first stage is linked at the BROM DA staging address and must
# stay strictly inside the inferred 0xA00-byte window.
STAGE1_ADDR := $(BROM_PAYLOAD_ADDR)
STAGE1_MAX_BYTES := 0xA00    # inferred: donor loader refuses 0xA00 bytes or more
MSDC0_BASE := 0x11120000     # proven: mmc0 reg in the device's u-boot.dts and linux.dts (0x11230000 in stock-pvt.dts is an MT8163 leftover)
CRYPTO_BASE := 0x10210000    # inferred: same block as the BROM CQ_DMA address 0x10212c00 (MT8167 printgpt capture)
SRAM_START := 0x200000       # inferred: page containing PL_ADDR; no SRAM-start capture
SRAM_END := 0x240000         # inferred: one conservative 256 KiB bank; no SRAM capture
PAYLOAD_MAX_BYTES := 0x3F000 # inferred: SRAM_END - PL_ADDR

# Gate the SoC-specific BROM transport in stage1.c/main.c (byte-granular
# recv/send wrappers; the MT8163 dword entry points are crypto code on MT8167).
SOC_DEFINE := -DSOC_MT8167
