import json
import tempfile
import unittest

from modules import lidar_brom
from modules.common import Device
from tests.helpers import backup_dir, run_cli, write_payload
from tests.sim.brom import SimulatedBrom
from tests.sim.emmc import build_image


class IdentityTest(unittest.TestCase):

    def test_identity_reports_reviewed_hardware(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = write_payload(tmp)
            code, out, err = run_cli(
                [
                    "--simulate",
                    str(backup_dir()),
                    "--payload",
                    payload,
                    "identity",
                ]
            )

        self.assertEqual(code, 0, err)
        self.assertEqual(
            json.loads(out),
            {
                "hwcode": "0x8167",
                "user_bytes": 7650410496,
                "boot1_bytes": 2097152,
                "sector_bytes": 512,
            },
        )

    def test_session_loads_the_payload_after_the_hwcode_gate(self):
        brom = SimulatedBrom(build_image(backup_dir()))
        device = Device(channel=brom)

        with tempfile.TemporaryDirectory() as tmp:
            descriptor = lidar_brom._open_session(device, write_payload(tmp))

        self.assertEqual(descriptor.hwcode.value, 0x8167)
        self.assertTrue(brom.payload_loaded)


if __name__ == "__main__":
    unittest.main()
