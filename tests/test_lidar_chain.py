import tempfile
import unittest
from pathlib import Path

from modules import lidar_chain
from modules.common import KAERU_MAGIC, BromError, Device
from tests.helpers import backup_dir, write_payload
from tests.sim.brom import SimulatedBrom
from tests.sim.emmc import build_image

SECTOR = 512
EXPDB_OFFSET = 0xF00000
TEE1_OFFSET = 0x400000
PRELOADER = Path(__file__).resolve().parent.parent / "bin" / "preloader.img"


def _pattern(length, seed=19):
    return bytes((index * 197 + seed) & 0xFF for index in range(length))


class LidarChainTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.backup = backup_dir()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.payload = write_payload(self.tmp.name)
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        # The pin is meant to accept exactly the signed 2019 preloader.
        self.preloader = PRELOADER.read_bytes()
        self.kaeru = _pattern(64 * SECTOR, seed=5)
        self.tee = _pattern(128 * SECTOR, seed=7)
        (self.bin / "preloader.img").write_bytes(self.preloader)
        (self.bin / "lidar-kaeru.bin").write_bytes(self.kaeru)
        (self.bin / "tee-payload.bin").write_bytes(self.tee)
        self.image = build_image(self.backup)
        self.brom = SimulatedBrom(self.image)

    def run_chain(self):
        device = Device(channel=self.brom)
        return lidar_chain.write_chain(
            device,
            payload_path=self.payload,
            bin_dir=self.bin,
            interactive=False,
        )

    def test_writes_are_ordered_and_verified(self):
        self.assertEqual(self.run_chain(), 0)

        writes = self.brom.writes
        self.assertTrue(writes)
        # The header clear is the first write and touches BOOT0 area 1 only.
        self.assertEqual(writes[0]["part"], 1)
        self.assertEqual(writes[0]["lba"], 0)
        self.assertTrue(writes[0]["data"].startswith(b"EMMC_BOOT"))

        expdb = EXPDB_OFFSET // SECTOR
        tee1 = TEE1_OFFSET // SECTOR
        first_expdb = next(i for i, w in enumerate(writes)
                           if w["part"] == 0 and w["lba"] == expdb)
        first_tee1 = next(i for i, w in enumerate(writes)
                          if w["part"] == 0 and w["lba"] == tee1)
        first_body = next(i for i, w in enumerate(writes)
                          if w["part"] == 1 and w["lba"] == 1)
        self.assertLess(first_expdb, first_tee1)
        self.assertLess(first_tee1, first_body)

        # Sector 0 of BOOT0 is written last, after the body.
        self.assertEqual(writes[-1]["part"], 1)
        self.assertEqual(writes[-1]["lba"], 0)
        self.assertEqual(writes[-1]["data"], self.preloader[:SECTOR])

        # Nothing is ever written to boot area 2.
        self.assertTrue(all(w["part"] in (0, 1) for w in writes))

        self.assertEqual(self.image.read(0, expdb, len(self.kaeru) // SECTOR),
                         self.kaeru)
        self.assertEqual(self.image.read(0, tee1, len(self.tee) // SECTOR),
                         self.tee)
        self.assertEqual(self.image.read(1, 0, 0x200000 // SECTOR),
                         self.preloader)

    def test_expdb_holding_kaeru_is_refused_before_any_write(self):
        first = EXPDB_OFFSET // SECTOR
        head = KAERU_MAGIC + b"\x00" * (SECTOR - len(KAERU_MAGIC))
        self.image.write(0, first, head)

        with self.assertRaises(BromError) as caught:
            self.run_chain()

        self.assertIn("Kaeru", str(caught.exception))
        self.assertEqual(self.brom.writes, [])

    def test_bad_boot0_is_refused_before_any_write(self):
        self.image.write(1, 0, b"\x00" * SECTOR)

        with self.assertRaises(BromError):
            self.run_chain()

        self.assertEqual(self.brom.writes, [])

    def test_missing_tee_payload_is_refused_before_any_write(self):
        (self.bin / "tee-payload.bin").unlink()

        with self.assertRaises(BromError) as caught:
            self.run_chain()

        self.assertIn("tee-payload.bin", str(caught.exception))
        self.assertEqual(self.brom.writes, [])

    def test_failed_partition_switch_is_refused(self):
        self.brom.switch_status = 1

        with self.assertRaises(BromError) as caught:
            self.run_chain()

        self.assertIn("partition switch", str(caught.exception))
        self.assertEqual(self.brom.writes, [])

    def test_unpinned_preloader_is_refused_before_any_write(self):
        (self.bin / "preloader.img").write_bytes(_pattern(0x200000, seed=3))

        with self.assertRaises(BromError) as caught:
            self.run_chain()

        self.assertIn("preloader.img", str(caught.exception))
        self.assertEqual(self.brom.writes, [])


if __name__ == "__main__":
    unittest.main()
