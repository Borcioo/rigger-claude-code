"""pin.json against the release table of the pinned shellwise version, copied here literally."""

import json
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
PIN = PLUGIN / "pin.json"

VERSION = "0.3.0"
# target -> (asset name, SHA-256); the lines of the v0.3.0 release's SHA256SUMS. Linux takes the static musl
# build, which needs no glibc of a given version.
TABLE = {
    "x86_64-pc-windows-msvc": (
        "shellwise-v0.3.0-x86_64-pc-windows-msvc.zip",
        "694fe098a216e7a82f30db205964a26e358ac2350f32fdda86dd2312e0377e13",
    ),
    "x86_64-unknown-linux-musl": (
        "shellwise-v0.3.0-x86_64-unknown-linux-musl.tar.gz",
        "0e6a22b310bed8a923c68d461e068fc74fc7750c50df0421320a1a848f44bc2a",
    ),
    "aarch64-unknown-linux-musl": (
        "shellwise-v0.3.0-aarch64-unknown-linux-musl.tar.gz",
        "b187322c2a37244350a27f3fe1c36d3d9a828623252d5023cd53e1bf44d49360",
    ),
    "aarch64-apple-darwin": (
        "shellwise-v0.3.0-aarch64-apple-darwin.tar.gz",
        "2cbd8f413ce7613a70148fae2bde49429ffbd2f46066c24dc4a1489c01c680f9",
    ),
    "x86_64-apple-darwin": (
        "shellwise-v0.3.0-x86_64-apple-darwin.tar.gz",
        "d7141e53eace09d7742fd60387dae473ee72b013c1f48ad7942fbfc39e6bcfa0",
    ),
}


def load_pin():
    return json.loads(PIN.read_bytes().decode("utf-8"))


class PinTests(unittest.TestCase):
    def test_format_and_version(self):
        data = load_pin()
        self.assertEqual(data["format"], 1)
        self.assertEqual(data["version"], VERSION)
        self.assertEqual(sorted(data), ["assets", "format", "version"])

    def test_exactly_the_five_targets(self):
        self.assertEqual(sorted(load_pin()["assets"]), sorted(TABLE))

    def test_each_target_has_its_asset_name_and_hash(self):
        assets = load_pin()["assets"]
        self.assertEqual(len(assets), 5)
        for target, (name, sha) in TABLE.items():
            with self.subTest(target=target):
                self.assertEqual(assets[target], {"name": name, "sha256": sha})

    def test_hashes_are_64_lower_case_hex(self):
        assets = load_pin()["assets"]
        self.assertEqual(len(assets), 5)
        for target, asset in assets.items():
            with self.subTest(target=target):
                self.assertRegex(asset["sha256"], r"\A[0-9a-f]{64}\Z")

    def test_file_is_lf_utf8(self):
        raw = PIN.read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        raw.decode("utf-8")
        self.assertTrue(raw.endswith(b"\n"))


if __name__ == "__main__":
    unittest.main()
