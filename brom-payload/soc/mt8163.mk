# SoC facts for the MT8163 payload target.
# Each value names whether the repository proves it or the value is inferred.

PL_ADDR := 0x201000          # proven: upstream Makefile at d6179b8 loads the payload here
DA_ADDR := 0x40001000        # proven: upstream Makefile at d6179b8 loads the preloader payload here
BROM_PAYLOAD_ADDR := 0x100a00 # inferred: MT8163-family BROM staging; not captured for this target
MSDC0_BASE := 0x11230000     # proven: upstream drivers/mt_sd.h REG_ADDR
CRYPTO_BASE := 0x10210000    # proven: upstream modules/common.py CRYPTO_BASE (karnak)
SRAM_START := 0x200000       # inferred: page containing PL_ADDR
SRAM_END := 0x240000         # inferred: conservative 256 KiB bank; no SRAM capture
PAYLOAD_MAX_BYTES := 0x3F000 # inferred: SRAM_END - PL_ADDR

# No SoC gate: this target uses the BROM dword transport directly.
SOC_DEFINE :=
