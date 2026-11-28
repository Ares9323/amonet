"""Write the Lidar boot chain from BROM.

Inputs: the extracted release directory (``bin/preloader.img``,
``bin/lidar-kaeru.bin``, ``bin/tee-payload.bin``) and the source-built payload
under ``brom-payload/build/mt8167``. Outputs: expdb, tee1 and BOOT0 area 1
written and verified by readback, then a reboot.

Order matters. Every image is read, size-checked and pinned before the first
write. Then the preloader header is cleared first so an interrupted install
can re-enter BROM, expdb and tee1 go next, and the preloader body is written
before its first sector, so a partial write never leaves a valid header in
front of a broken body. Boot area 2, RPMB and misc are never touched. An
install is refused before the first write when expdb already holds Kaeru.
"""

import argparse
import hashlib
import sys
from pathlib import Path

try:
    from .common import BLOCKS_PER_WRITE, KAERU_MAGIC, BromError, Device
    from .device_descriptor import LIDAR, UnsupportedDeviceError
    from .gpt import parse_gpt_compat
    from .lidar_brom import open_session
    from .logger import log
except ImportError:
    from common import BLOCKS_PER_WRITE, KAERU_MAGIC, BromError, Device
    from device_descriptor import LIDAR, UnsupportedDeviceError
    from gpt import parse_gpt_compat
    from lidar_brom import open_session
    from logger import log


TOPDIR = Path(__file__).resolve().parent.parent
DEFAULT_PAYLOAD = TOPDIR / "brom-payload" / "build" / "mt8167" / "payload.bin"
DEFAULT_BIN = TOPDIR / "bin"

SECTOR_BYTES = 512
# The preloader header region upstream clears: the EMMC_BOOT record plus the
# first sectors of the preloader. Clearing it lets a stalled install fall back
# into BROM instead of booting a half-written chain.
CLEAR_SECTORS = 8
EMMC_BOOT = b"EMMC_BOOT"
BRLYT = b"BRLYT"

# The Amazon-signed 2019 preloader. Any other generation can fail the RPMB
# check and brick the boot chain, so the install refuses a different image.
PRELOADER_SHA256 = "fb987ad9cd2af5e4d86e6476f1f154e555795d915d247a23110b80ed0363de45"


def _read_blocks(device, first, count):
    return b"".join(device.emmc_read(first + offset) for offset in range(count))


def _check_size(data, limit, name):
    if not data:
        raise BromError("{} is empty".format(name))
    if len(data) % SECTOR_BYTES:
        raise BromError("{} is not a whole number of sectors".format(name))
    if len(data) > limit:
        raise BromError(
            "{} is 0x{:x} bytes, over the 0x{:x} byte partition".format(
                name, len(data), limit
            )
        )


def _write_verified(device, first, data, label):
    """Write whole sectors at ``first`` in the current area and read them back."""
    blocks = len(data) // SECTOR_BYTES
    done = 0
    while done < blocks:
        count = min(BLOCKS_PER_WRITE, blocks - done)
        chunk = data[done * SECTOR_BYTES:(done + count) * SECTOR_BYTES]
        device.emmc_write_blocks(first + done, chunk)
        written = _read_blocks(device, first + done, count)
        if written != chunk:
            raise BromError(
                "{} readback differs at sector {}".format(label, first + done)
            )
        done += count
        device.kick_watchdog()

    log("Wrote {} = 0x{:X} bytes".format(label, len(data)))


def _write_area(device, part, first, data, label):
    device.emmc_switch(part)
    try:
        _write_verified(device, first, data, label)
    finally:
        device.emmc_switch(0)


def _check_gpt(device):
    """Parse the GPT and return it after checking expdb and tee1 exist."""
    device.emmc_switch(0)
    data = _read_blocks(device, 1, 33)
    parts, _, _ = parse_gpt_compat(data)
    for name in ("expdb", "tee1"):
        if name not in parts:
            raise BromError("bad gpt, missing {}".format(name))
    return parts


def _check_expdb_unused(device, first):
    """Refuse to install over an expdb that already holds Kaeru."""
    device.emmc_switch(0)
    head = _read_blocks(device, first, 1)[:len(KAERU_MAGIC)]
    if head == KAERU_MAGIC:
        raise BromError("expdb already holds Kaeru; refusing to overwrite it")


def _check_boot0(device):
    """Check BOOT0 area 1 carries the eMMC header and an MTK preloader."""
    device.emmc_switch(1)
    try:
        header = device.emmc_read(0)
        if header[:len(EMMC_BOOT)] != EMMC_BOOT:
            raise BromError("BOOT0 area 1 does not start with EMMC_BOOT")
        if device.emmc_read(1)[:len(BRLYT)] != BRLYT:
            raise BromError("BOOT0 area 1 preloader does not start with BRLYT")
    finally:
        device.emmc_switch(0)


def _clear_preloader_header(device):
    header = EMMC_BOOT + b"\x00" * (CLEAR_SECTORS * SECTOR_BYTES - len(EMMC_BOOT))
    _write_area(device, 1, 0, header, "boot0 header clear")


def _flash_preloader(device, data):
    device.emmc_switch(1)
    try:
        # Body first, sector 0 last: an interruption then leaves no valid
        # header in front of a partial body.
        _write_verified(device, 1, data[SECTOR_BYTES:], "boot0 body")
        _write_verified(device, 0, data[:SECTOR_BYTES], "boot0 header")
    finally:
        device.emmc_switch(0)


def _read_bin(bin_dir, name):
    path = Path(bin_dir) / name
    try:
        return path.read_bytes()
    except OSError as exc:
        raise BromError("cannot read {}: {}".format(path, exc)) from exc


def write_chain(device, *, payload_path=DEFAULT_PAYLOAD, bin_dir=DEFAULT_BIN,
                interactive=True):
    """Install the Lidar chain on an open BROM channel and reboot."""
    payload_path = Path(payload_path)
    bin_dir = Path(bin_dir)

    descriptor = open_session(device, payload_path, interactive=interactive)
    if descriptor is not LIDAR:
        raise BromError("unsupported target 0x{:04x}".format(descriptor.hwcode.value))
    log("Detected {} - ({})".format(descriptor.model, descriptor.codename))
    device.kick_watchdog()

    log("Check GPT")
    gpt = _check_gpt(device)
    _check_expdb_unused(device, gpt["expdb"][0])

    log("Check boot0")
    _check_boot0(device)

    # Read and validate every image before the first write. A missing or
    # wrong-sized file after the BOOT0 header is cleared and expdb is
    # overwritten strands the unit in BROM, because a rerun is then refused
    # by _check_expdb_unused.
    log("Validate chain images")
    expdb = _read_bin(bin_dir, "lidar-kaeru.bin")
    _check_size(expdb, gpt["expdb"][1] * SECTOR_BYTES, "lidar-kaeru.bin")
    tee = _read_bin(bin_dir, "tee-payload.bin")
    _check_size(tee, gpt["tee1"][1] * SECTOR_BYTES, "tee-payload.bin")
    preloader = _read_bin(bin_dir, "preloader.img")
    _check_size(
        preloader,
        descriptor.boot_area_bytes.value,
        "preloader.img",
    )
    digest = hashlib.sha256(preloader).hexdigest()
    if digest != PRELOADER_SHA256:
        raise BromError(
            "preloader.img sha256 {} is not the pinned 2019 build {}".format(
                digest, PRELOADER_SHA256
            )
        )

    log("Clear preloader header")
    _clear_preloader_header(device)

    log("Flash expdb")
    _write_area(device, 0, gpt["expdb"][0], expdb, "expdb")

    log("Flash tee1")
    _write_area(device, 0, gpt["tee1"][0], tee, "tee1")

    log("Flash preloader")
    _flash_preloader(device, preloader)

    log("Reboot")
    device.reboot()
    print("AMONET LIDAR CHAIN WRITTEN")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="lidar_chain",
        description="Write the Lidar boot chain from BROM and verify it.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="do not wait for Enter before the payload load",
    )
    parser.add_argument("--port", metavar="DEVICE", help="USB serial port")
    parser.add_argument(
        "--payload",
        metavar="FILE",
        default=str(DEFAULT_PAYLOAD),
        help="source-built MT8167 payload (default: %(default)s)",
    )
    parser.add_argument(
        "--bin",
        metavar="DIR",
        default=str(DEFAULT_BIN),
        help="directory holding preloader.img and the chain images (default: %(default)s)",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)

    device = None
    try:
        if args.port:
            device = Device(port=args.port, usb_control=True)
        else:
            device = Device(usb_control=True)
            device.find_device()
        return write_chain(
            device,
            payload_path=args.payload,
            bin_dir=args.bin,
            interactive=not args.yes,
        )
    except UnsupportedDeviceError as exc:
        print("refused: {}".format(exc), file=sys.stderr)
        return 2
    except (BromError, OSError, RuntimeError, ValueError) as exc:
        print("error: {}".format(exc), file=sys.stderr)
        return 1
    finally:
        if device is not None:
            device.close()


if __name__ == "__main__":
    sys.exit(main())
