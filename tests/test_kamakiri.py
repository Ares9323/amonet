"""The Lidar loader must use the Kamakiri v1 transport and not the GCPU path."""

import tempfile
import unittest

from modules import lidar_brom
from modules.common import Device
from modules.device_descriptor import TRANSPORT_KAMAKIRI
from tests.helpers import backup_dir, write_payload
from tests.sim.brom import SimulatedBrom
from tests.sim.emmc import build_image


class KamakiriTransportTest(unittest.TestCase):

    def test_lidar_loader_sends_the_kamakiri_sequence(self):
        brom = SimulatedBrom(build_image(backup_dir()))
        device = Device(channel=brom)

        with tempfile.TemporaryDirectory() as tmp:
            descriptor = lidar_brom._open_session(device, write_payload(tmp))

        self.assertEqual(descriptor.transport, TRANSPORT_KAMAKIRI)
        self.assertEqual(brom.linecode_requests, 1)
        # Donor order: the three priming writes, then the window walk.
        self.assertEqual(
            brom.da_pointer_writes[:6],
            [0xD7AC + 5, 0xD7AC + 6, 0xD7AC + 7,
             0xD7AC - 2, 0xD7AC - 3, 0xD7AC - 4],
        )
        self.assertTrue(brom.stage1_written)
        self.assertTrue(brom.stage1_online)
        self.assertEqual(brom.staged_payload, b"\x01\x02\x03\x04")
        self.assertTrue(brom.payload_loaded)
        self.assertFalse(brom.gcpu_touched)


if __name__ == "__main__":
    unittest.main()
