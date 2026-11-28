"""Guard against a MediaTek download agent reaching the host tool or its output.

``test_modules_have_no_download_agent`` and
``test_payload_binary_has_no_download_agent`` look for DA names and strings.
``test_no_file_shares_a_download_agent_digest`` compares sha256 digests: when
``MTKCLIENT_DIR`` is set, it hashes every file under
``<MTKCLIENT_DIR>/mtkclient/Loader``, and no module, test file or built payload
may share a digest with one. The digest test skips with a printed reason when
``MTKCLIENT_DIR`` is unset, because the vendor DA files are not in this repo.
"""

import hashlib
import os
import shutil
import subprocess
import unittest
from pathlib import Path

FORK = Path(__file__).resolve().parents[1]
MODULES = FORK / "modules"
TESTS = FORK / "tests"
PAYLOAD_DIR = FORK / "brom-payload"
PAYLOAD = PAYLOAD_DIR / "build" / "mt8167" / "payload.bin"

BANNED = (
    "MTK_AllInOne_DA",
    "DA_BROM",
    "Download Agent",
    "xflash",
)


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _built_payload():
    """Return the built MT8167 payload, building it when a toolchain exists."""
    if PAYLOAD.exists():
        return PAYLOAD
    if shutil.which("arm-none-eabi-gcc") is None:
        return None
    subprocess.run(
        ["make", "SOC=mt8167"],
        cwd=str(PAYLOAD_DIR),
        check=True,
        capture_output=True,
    )
    return PAYLOAD if PAYLOAD.exists() else None


class NoDownloadAgentTest(unittest.TestCase):

    def test_modules_have_no_download_agent(self):
        for path in sorted(MODULES.glob("*.py")):
            text = path.read_text(encoding="utf-8").lower()
            for literal in BANNED:
                with self.subTest(path=path.name, literal=literal):
                    self.assertNotIn(literal.lower(), text)

    def test_payload_binary_has_no_download_agent(self):
        payload = _built_payload()
        if payload is None:
            self.skipTest("payload not built and no arm toolchain on PATH")
        data = payload.read_bytes().lower()
        for literal in BANNED:
            with self.subTest(literal=literal):
                self.assertNotIn(literal.lower().encode("ascii"), data)

    def test_no_file_shares_a_download_agent_digest(self):
        root = os.environ.get("MTKCLIENT_DIR")
        if not root:
            self.skipTest(
                "MTKCLIENT_DIR is not set; no vendor DA files to compare digests with"
            )

        loader = Path(root) / "mtkclient" / "Loader"
        if not loader.is_dir():
            self.skipTest("no mtkclient/Loader directory under MTKCLIENT_DIR")

        da_digests = {_sha256(path) for path in loader.rglob("*") if path.is_file()}
        if not da_digests:
            self.skipTest("no files under {}".format(loader))

        candidates = sorted(MODULES.glob("*.py")) + sorted(TESTS.rglob("*.py"))
        payload = _built_payload()
        if payload is not None:
            candidates.append(payload)

        for path in candidates:
            with self.subTest(path=str(path.relative_to(FORK))):
                self.assertNotIn(_sha256(path), da_digests)


if __name__ == "__main__":
    unittest.main()
