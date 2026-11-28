"""Shared fixtures for the simulated-BROM suite."""

import contextlib
import io
import unittest
from pathlib import Path

from modules import lidar_brom
from tests.sim.emmc import resolve_backup_dir

# The simulator only needs a well-formed blob to mark the payload load; it does
# not execute the payload. test_payload_build covers the source build.
PAYLOAD_BYTES = b"\x01\x02\x03\x04"
# The simulator does not execute stage1; it only checks the DA write and the
# pointer hand-off, so a short marker is enough.
STAGE1_BYTES = b"\xA1" * 64


def backup_dir():
    """Return LIDAR_BACKUP_DIR, or skip the test with a reason naming it."""
    try:
        return resolve_backup_dir()
    except FileNotFoundError as exc:
        raise unittest.SkipTest(str(exc)) from None


def write_payload(directory):
    """Write the fixture payload and stage1 into ``directory``; return payload."""
    path = Path(directory) / "payload.bin"
    path.write_bytes(PAYLOAD_BYTES)
    (Path(directory) / "stage1.bin").write_bytes(STAGE1_BYTES)
    return str(path)


def run_cli(argv):
    """Call ``lidar_brom.main`` and return ``(code, stdout, stderr)``."""
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = lidar_brom.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()
