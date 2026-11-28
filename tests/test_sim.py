import struct
import unittest

from modules.common import Device
from tests.helpers import backup_dir
from tests.sim.brom import SimulatedBrom
from tests.sim.emmc import build_image


class SimulatorTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.image = build_image(backup_dir())

    def new_device(self):
        brom = SimulatedBrom(self.image)
        device = Device(channel=brom)
        device.handshake()
        return device, brom

    def load_payload(self, device):
        device.write32(0x201000, [0x11111111, 0x22222222])
        device.write32(0x1028A8, 0x201000, status_check=False)
        device.wait_payload()

    def test_handshake_and_hardware_code(self):
        device, brom = self.new_device()
        self.assertEqual(device.get_hw_code(), 0x8167)

    def test_read32_and_write32_echo(self):
        device, brom = self.new_device()
        self.assertEqual(device.read32(0x10206060, 1), 0)
        device.write32(0x10007008, 0x1971)
        device.write32(0x10210000, [0x1F, 0x12000])

    def test_ext_csd_carries_both_geometry_sizes(self):
        device, brom = self.new_device()
        self.load_payload(device)

        ext = device.read_ext_csd()

        self.assertEqual(len(ext), 512)
        self.assertEqual(struct.unpack_from("<I", ext, 212)[0], 7650410496 // 512)
        self.assertEqual(ext[226], 2097152 // (128 * 1024))

    def test_payload_load_is_recorded(self):
        device, brom = self.new_device()
        self.assertFalse(brom.payload_loaded)
        self.load_payload(device)
        self.assertTrue(brom.payload_loaded)

    def test_gpt_sector_comes_from_the_reviewed_image(self):
        device, brom = self.new_device()
        self.load_payload(device)

        sector = device.emmc_read(1)

        expected = (backup_dir() / "stock-boot-chain-backup" / "gpt.bin")
        self.assertEqual(sector, expected.read_bytes()[512:1024])

    def test_writes_are_recorded(self):
        device, brom = self.new_device()
        self.load_payload(device)

        device.emmc_write(7, b"Z" * 512)

        self.assertEqual(brom.writes[-1]["part"], 0)
        self.assertEqual(brom.writes[-1]["lba"], 7)
        self.assertEqual(brom.writes[-1]["data"], b"Z" * 512)

    def test_bad_payload_magic_is_rejected(self):
        device, brom = self.new_device()
        self.load_payload(device)

        with self.assertRaises(ValueError):
            brom.write(struct.pack(">I", 0xDEADBEEF))


if __name__ == "__main__":
    unittest.main()
