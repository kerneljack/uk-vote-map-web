"""The vendored MapLibre GL JS files must be byte-for-byte the release we verified.

MapLibre GL JS 6.15.0 (published 2026-10-18). Hashes were computed from the npm tarball
(whose sha512 matched the registry's dist.integrity: sha512-kxFetbvU...u3qfcg==) and compared with
jsDelivr's independently listed values on 2026-11-14. Changing a file or the version means redoing that check.
Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import hashlib
import unittest
from pathlib import Path

VENDOR = Path(__file__).resolve().parent.parent / "site" / "vendor" / "maplibre-gl-6.15.0"

SHA256 = {
    "maplibre-gl.mjs": "41198b23679a7d8892183408bbef2eabdc74745beb90261f6be0f660b7aeb2fd",
    "maplibre-gl-worker.mjs": "1c69066368331aae63967ed24a9affcf962cf55fcc6d8f532a8b040f736dbcfa",
    "maplibre-gl.css": "a90798a1953017790e590f7e1bd35ff103a8a4263972cb47290b78adf86f8c20",
    "LICENSE.txt": "ee5fc05a0677eaf69601d2c7db0d9ecd6cc27c3abc1d0733bc9ed34707cf8ef2",
}


class VendoredMapLibre(unittest.TestCase):
    def test_every_vendored_file_has_exactly_the_verified_hash(self):
        for name, expected in SHA256.items():
            path = VENDOR / name
            self.assertTrue(path.is_file(), f"{name} is missing from {VENDOR}")
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected, name)

    def test_nothing_unverified_is_hiding_in_the_vendor_folder(self):
        present = sorted(p.name for p in VENDOR.iterdir()) if VENDOR.is_dir() else []
        self.assertEqual(present, sorted([*SHA256, "SOURCE.md"]),
                         "every file in the vendor folder must be one we verified (plus SOURCE.md)")

    def test_the_licence_text_travels_with_the_library(self):
        text = (VENDOR / "LICENSE.txt").read_text(encoding="utf-8") if (VENDOR / "LICENSE.txt").exists() else ""
        self.assertIn("BSD", text)
        self.assertIn("MapLibre", text)


if __name__ == "__main__":
    unittest.main()
