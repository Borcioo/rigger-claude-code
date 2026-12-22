"""pin.json against the release table of the pinned shellwise version, copied here literally."""

import json
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
PIN = PLUGIN / "pin.json"

VERSION = "0.3.1"
# target -> (asset name, SHA-256); the lines of the v0.3.1 release's SHA256SUMS. Linux takes the static musl
# build, which needs no glibc of a given version.
TABLE = {
    "x86_64-pc-windows-msvc": (
        "shellwise-v0.3.1-x86_64-pc-windows-msvc.zip",
        "96a4289af8ee0a20b6f82c371960ab9801f825871eef5bc2c76cff06d62dd3aa",
    ),
    "x86_64-unknown-linux-musl": (
        "shellwise-v0.3.1-x86_64-unknown-linux-musl.tar.gz",
        "7e9fea1b7b9967b645f71e2d6f0fc1eba855c8d4edb1074b4afacf67285a6bbb",
    ),
    "aarch64-unknown-linux-musl": (
        "shellwise-v0.3.1-aarch64-unknown-linux-musl.tar.gz",
        "65c6c6740a710e0fe9b0c2a5c4ddbfa89d8ef7f8e570cfe881fd0fe5d707eb02",
    ),
    "aarch64-apple-darwin": (
        "shellwise-v0.3.1-aarch64-apple-darwin.tar.gz",
        "f6f681a7b43a9da6bc4fbafce288ac2fb6ba8d9b1e85253c507282d3699ebe73",
    ),
    "x86_64-apple-darwin": (
        "shellwise-v0.3.1-x86_64-apple-darwin.tar.gz",
        "e526e8df5d9a0dc7d6823bcf20a2693d1797e668f4b891b4d30db7743af16294",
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
