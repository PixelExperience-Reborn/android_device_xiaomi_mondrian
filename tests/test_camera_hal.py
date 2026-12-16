# SPDX-License-Identifier: Apache-2.0
"""Camera HAL libraries that the stock CHI override finds without a file name.

com.qti.chi.override.so (stock OS3.0.8.0) looks up the MCX usecase extension
by the keyword "mcx.usecase.extension" among the files of /vendor/lib64 and
loads its CreateInstance. When nothing matches, the multi-camera usecase
("Factory fails to load Instance from shared library", "Failed to initialize
extension interface") and with it the logical rear camera the MIUI camera
opens fail to be created; the camera then stays open without frames and the
torch of its physical cameras is unavailable. A scan for file names in the
HAL does not show this dependency, so it is checked here.
"""
import hashlib
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = "vendor/lib64/com.qualcomm.qti.mcx.usecase.extension.so"
OVERRIDE = "vendor/lib64/hw/com.qti.chi.override.so"


def listed():
    entries = {}
    for line in (ROOT / "proprietary-files.txt").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        spec, _, digest = line.partition("|")
        entries[spec.split(";")[0].split(":")[0]] = digest
    return entries


class CameraHalTest(unittest.TestCase):
    def test_mcx_usecase_extension_is_listed(self):
        entries = listed()
        self.assertIn(OVERRIDE, entries)
        self.assertIn(EXTENSION, entries)
        self.assertRegex(entries[EXTENSION], r"^[0-9a-f]{64}$")

    def test_stock_override_finds_it_by_keyword(self):
        stock = os.environ.get("MONDRIAN_STOCK_FS")
        if not stock:
            self.skipTest("needs MONDRIAN_STOCK_FS (the extracted stock OS3.0.8.0)")
        override = (Path(stock) / OVERRIDE).read_bytes()
        self.assertIn(b"\0mcx.usecase.extension\0", override)
        self.assertIn(b"Cannot use keyword %s to find default shared library in directory: %s", override)
        self.assertIn(b"Factory fails to load Instance from shared library", override)
        extension = (Path(stock) / EXTENSION).read_bytes()
        self.assertIn(b"\0CreateInstance\0", extension)
        self.assertEqual(hashlib.sha256(extension).hexdigest(), listed()[EXTENSION])
        # The only file of the stock /vendor/lib64 the keyword matches.
        matches = [f for f in os.listdir(Path(stock) / "vendor/lib64") if "mcx.usecase.extension" in f]
        self.assertEqual(matches, [Path(EXTENSION).name])


if __name__ == "__main__":
    unittest.main()
