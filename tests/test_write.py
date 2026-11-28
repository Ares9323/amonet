import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modules import lidar_brom
from modules.common import KAERU_MAGIC, Device
from tests.helpers import backup_dir, run_cli, write_payload
from tests.sim.brom import SimulatedBrom
from tests.sim.emmc import build_image

TEE1_DIGEST = "aa2b92914cf3dc8dcfebc958b99d752cb98bb20a79bf48570639587c838ad75e"
TEE1_OFFSET = 0x400000
MISC_OFFSET = 0x1900000


def _pattern(length, seed=7):
    return bytes((index * 131 + seed) & 0xFF for index in range(length))


class WriteTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.backup = backup_dir()
        cls.tee1 = (cls.backup / "stock-boot-chain-backup" / "tee1.bin").read_bytes()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.payload = write_payload(self.tmp.name)
        self.image = build_image(self.backup)
        self.broms = []

    def _open_simulated(self, directory):
        brom = SimulatedBrom(self.image)
        self.broms.append(brom)
        return Device(channel=brom)

    def _run(self, *argv):
        """Run the CLI against this test's shared image, one BROM per call."""
        with mock.patch.object(
            lidar_brom, "_simulated_device", side_effect=self._open_simulated
        ):
            return run_cli(
                ["--simulate", str(self.backup), "--payload", self.payload, *argv]
            )

    def _run_interrupting(self, block, *argv):
        """Run the CLI with the simulator dropping the chunk at ``block``."""

        def open_device(directory):
            brom = SimulatedBrom(self.image, interrupt_at=block)
            self.broms.append(brom)
            return Device(channel=brom)

        with mock.patch.object(
            lidar_brom, "_simulated_device", side_effect=open_device
        ):
            return run_cli(
                ["--simulate", str(self.backup), "--payload", self.payload, *argv]
            )

    def _input(self, name, data):
        path = Path(self.tmp.name) / name
        path.write_bytes(data)
        return str(path)

    def _writes(self):
        return [write for brom in self.broms for write in brom.writes]

    def _assert_device_never_opened(self):
        self.assertEqual(
            self.broms, [], "a refusal must not handshake or load the payload"
        )

    def test_pattern_over_misc_round_trips(self):
        pattern = _pattern(0x80000)
        path = self._input("pattern.bin", pattern)
        digest = hashlib.sha256(pattern).hexdigest()

        code, out, err = self._run(
            "write", "--area", "misc", "--input", path, "--approve-write"
        )

        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "WROTE misc {} {}".format(len(pattern), digest))
        first = MISC_OFFSET // 512
        self.assertEqual(self.image.read(0, first, len(pattern) // 512), pattern)

        code, out, err = self._run("read", "--area", "misc")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "PASS misc {}".format(digest))

    def test_rewriting_tee1_leaves_its_digest_unchanged(self):
        first = TEE1_OFFSET // 512
        count = len(self.tee1) // 512
        before = hashlib.sha256(self.image.read(0, first, count)).hexdigest()
        self.assertEqual(before, TEE1_DIGEST)

        path = self._input("tee1.bin", self.tee1)
        code, out, err = self._run(
            "write", "--area", "tee1", "--input", path, "--approve-write"
        )

        self.assertEqual(code, 0, err)
        self.assertTrue(self._writes())
        after = hashlib.sha256(self.image.read(0, first, count)).hexdigest()
        self.assertEqual(after, TEE1_DIGEST)

    def test_boot_area_2_is_refused_before_any_transfer(self):
        path = self._input("one.bin", _pattern(512))

        code, out, err = self._run(
            "write", "--area", "boot1", "--input", path, "--approve-write"
        )

        self.assertEqual(code, 2, err)
        self.assertIn("boot1", err)
        self.assertIn("not writable", err)
        self._assert_device_never_opened()

    def test_empty_input_is_refused_before_the_device_opens(self):
        path = self._input("empty.bin", b"")

        code, out, err = self._run(
            "write", "--area", "misc", "--input", path, "--approve-write"
        )

        self.assertEqual(code, 2, err)
        self.assertIn("is empty", err)
        self._assert_device_never_opened()

    def test_unaligned_input_length_is_refused_before_any_transfer(self):
        path = self._input("odd.bin", _pattern(513))

        code, out, err = self._run(
            "write", "--area", "misc", "--input", path, "--approve-write"
        )

        self.assertEqual(code, 2, err)
        self.assertIn("multiple of 512", err)
        self._assert_device_never_opened()

    def test_oversized_input_is_refused_before_any_transfer(self):
        path = self._input("too-big.bin", _pattern(0x16000 + 512))

        code, out, err = self._run(
            "write", "--area", "gpt", "--input", path, "--approve-write"
        )

        self.assertEqual(code, 2, err)
        self.assertIn("overrun area gpt", err)
        self._assert_device_never_opened()

    def test_unknown_area_is_refused_before_the_device_opens(self):
        path = self._input("one.bin", _pattern(512))

        code, out, err = self._run(
            "write", "--area", "no-such-area", "--input", path, "--approve-write"
        )

        self.assertEqual(code, 2, err)
        self.assertIn("unknown area no-such-area", err)
        self._assert_device_never_opened()

    def test_write_without_approval_is_refused_before_the_device_opens(self):
        path = self._input("pattern.bin", _pattern(512))

        code, out, err = self._run("write", "--area", "misc", "--input", path)

        self.assertEqual(code, 2, err)
        self.assertIn("--approve-write", err)
        self._assert_device_never_opened()

    def test_interrupt_hook_needs_the_simulator(self):
        path = self._input("pattern.bin", _pattern(512))

        code, out, err = run_cli(
            [
                "--payload",
                self.payload,
                "write",
                "--area",
                "misc",
                "--input",
                path,
                "--approve-write",
                "--simulate-interrupt",
                "1",
            ]
        )

        self.assertEqual(code, 2, err)
        self.assertIn("--simulate-interrupt requires --simulate", err)
        self._assert_device_never_opened()

    def test_interrupted_write_reports_area_and_sector_then_converges(self):
        data = _pattern(256 * 512)
        path = self._input("misc.bin", data)
        first = MISC_OFFSET // 512
        interrupt = first + 100

        code, out, err = self._run(
            "write",
            "--area",
            "misc",
            "--input",
            path,
            "--approve-write",
            "--simulate-interrupt",
            str(interrupt),
        )

        self.assertEqual(code, 1, err)
        self.assertEqual(out.strip(), "")
        self.assertIn(
            "write interrupted: area=misc sector={}".format(interrupt), err
        )
        self.assertEqual(self.image.read(0, first, 100), data[:100 * 512])
        self.assertNotEqual(
            self.image.read(0, interrupt, 1), data[100 * 512:101 * 512]
        )

        code, out, err = self._run(
            "write", "--area", "misc", "--input", path, "--approve-write"
        )

        self.assertEqual(code, 0, err)
        written = self.image.read(0, first, 256)
        self.assertEqual(written, data)
        self.assertEqual(
            hashlib.sha256(written).hexdigest(), hashlib.sha256(data).hexdigest()
        )

    def test_write_over_an_expdb_holding_kaeru_is_refused(self):
        first = 0xF00000 // 512
        head = KAERU_MAGIC + b"\x00" * (512 - len(KAERU_MAGIC))
        self.image.write(0, first, head)
        data = _pattern(4096)
        path = self._input("expdb.bin", data)

        for argv in (("--area", "expdb"), ("--offset", hex(0xF00000))):
            with self.subTest(argv=argv):
                code, out, err = self._run(
                    "write", *argv, "--input", path, "--approve-write"
                )

                self.assertEqual(code, 2, err)
                self.assertIn("Kaeru", err)
                self.assertEqual(self._writes(), [])
                self.assertEqual(self.image.read(0, first, 1), head)

    def test_readback_mismatch_fails_the_write(self):
        data = _pattern(4096)
        path = self._input("misc.bin", data)
        original = Device.emmc_write_blocks

        def drop_chunk(device, block, chunk):
            original(device, block, b"\x00" * len(chunk))

        with mock.patch.object(Device, "emmc_write_blocks", drop_chunk):
            code, out, err = self._run(
                "write", "--area", "misc", "--input", path, "--approve-write"
            )

        self.assertEqual(code, 1, err)
        self.assertIn("readback differs", err)
        self.assertEqual(out.strip(), "")

    def test_absolute_offset_write_round_trips_through_read(self):
        data = _pattern(4096, seed=29)
        path = self._input("expdb.bin", data)
        digest = hashlib.sha256(data).hexdigest()

        code, out, err = self._run(
            "write",
            "--offset",
            hex(0xF00000),
            "--input",
            path,
            "--approve-write",
        )

        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "WROTE 0xf00000 4096 {}".format(digest))
        self.assertEqual(self.image.read(0, 0xF00000 // 512, 8), data)

        code, out, err = self._run(
            "read", "--offset", hex(0xF00000), "--length", "4096"
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "PASS 0xf00000+0x1000 {}".format(digest))

    def test_boot0_area_relative_offsets_write_where_asked(self):
        body = _pattern(1024, seed=11)
        head = _pattern(512, seed=53)
        body_path = self._input("boot0-body.bin", body)
        head_path = self._input("boot0-head.bin", head)

        code, out, err = self._run(
            "write",
            "--area",
            "boot0",
            "--offset",
            "0x200",
            "--input",
            body_path,
            "--approve-write",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.strip(),
            "WROTE boot0@0x200 1024 {}".format(hashlib.sha256(body).hexdigest()),
        )

        code, out, err = self._run(
            "write", "--area", "boot0", "--input", head_path, "--approve-write"
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.strip(),
            "WROTE boot0 512 {}".format(hashlib.sha256(head).hexdigest()),
        )

        self.assertEqual(self.image.read(1, 1, 2), body)
        self.assertEqual(self.image.read(1, 0, 1), head)
        self.assertTrue(self._writes())
        self.assertTrue(all(write["part"] == 1 for write in self._writes()))

    def test_interrupted_boot0_write_reports_the_absolute_block(self):
        data = _pattern(8 * 512, seed=71)
        path = self._input("boot0.bin", data)

        code, out, err = self._run(
            "write",
            "--area",
            "boot0",
            "--offset",
            "0x200",
            "--input",
            path,
            "--approve-write",
            "--simulate-interrupt",
            "3",
        )

        self.assertEqual(code, 1, err)
        self.assertIn("write interrupted: area=boot0 sector=3", err)
        # --offset 0x200 starts at block 1; stopping before block 3 leaves the
        # two blocks before it on the image.
        self.assertEqual(self.image.read(1, 1, 2), data[:1024])
        self.assertNotEqual(self.image.read(1, 3, 1), data[2 * 512:3 * 512])

        code, out, err = self._run(
            "write",
            "--area",
            "boot0",
            "--offset",
            "0x200",
            "--input",
            path,
            "--approve-write",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(self.image.read(1, 1, 8), data)

    def test_unaligned_area_relative_offset_is_refused(self):
        path = self._input("one.bin", _pattern(512))

        code, out, err = self._run(
            "write",
            "--area",
            "boot0",
            "--offset",
            "0x100",
            "--input",
            path,
            "--approve-write",
        )

        self.assertEqual(code, 2, err)
        self.assertIn("not a multiple of 512", err)
        self._assert_device_never_opened()

    def test_out_of_range_interrupt_block_is_refused(self):
        path = self._input("one.bin", _pattern(512))
        first = MISC_OFFSET // 512

        code, out, err = self._run(
            "write",
            "--area",
            "misc",
            "--input",
            path,
            "--approve-write",
            "--simulate-interrupt",
            str(first - 1),
        )

        self.assertEqual(code, 2, err)
        self.assertIn("outside the write range", err)
        self._assert_device_never_opened()

    def test_offset_form_interrupt_reports_offset_and_sector(self):
        data = _pattern(4 * 512)
        path = self._input("expdb.bin", data)
        first = 0xF00000 // 512
        interrupt = first + 2

        code, out, err = self._run(
            "write",
            "--offset",
            hex(0xF00000),
            "--input",
            path,
            "--approve-write",
            "--simulate-interrupt",
            str(interrupt),
        )

        self.assertEqual(code, 1, err)
        self.assertIn(
            "write interrupted: offset=0xf00000 sector={}".format(interrupt), err
        )
        self.assertEqual(self.image.read(0, first, 2), data[:1024])

    def test_device_side_interruption_reports_area_and_sector(self):
        data = _pattern(128 * 512)
        path = self._input("misc.bin", data)
        first = MISC_OFFSET // 512
        interrupt = first + 64

        code, out, err = self._run_interrupting(
            interrupt,
            "write",
            "--area",
            "misc",
            "--input",
            path,
            "--approve-write",
        )

        self.assertEqual(code, 1, err)
        self.assertIn(
            "write interrupted: area=misc sector={}".format(interrupt), err
        )
        self.assertEqual(self.image.read(0, first, 64), data[:64 * 512])
        self.assertNotEqual(self.image.read(0, interrupt, 1), data[64 * 512:65 * 512])

        code, out, err = self._run(
            "write", "--area", "misc", "--input", path, "--approve-write"
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(self.image.read(0, first, 128), data)


if __name__ == "__main__":
    unittest.main()
