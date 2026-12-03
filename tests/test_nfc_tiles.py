# SPDX-License-Identifier: Apache-2.0
"""NFC in the mondrian Quick Settings editor and initial layouts."""
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


CONFIG = Path(__file__).resolve().parents[1] / "overlay/SystemUIResMondrian/res/values/config.xml"


class NfcTileTest(unittest.TestCase):
    def setUp(self):
        self.resources = ET.parse(CONFIG).getroot()

    def tiles(self, name):
        value = self.resources.findtext(f"string[@name='{name}']")
        self.assertIsNotNone(value, name)
        return [spec.strip() for spec in value.split(",")]

    def test_nfc_is_available_once_in_the_editor(self):
        stock = self.tiles("quick_settings_tiles_stock")
        self.assertEqual(stock.count("nfc"), 1)
        self.assertEqual(len(stock), len(set(stock)))

    def test_nfc_is_absent_from_both_initial_layouts(self):
        stock = set(self.tiles("quick_settings_tiles_stock"))
        for name in ("quick_settings_tiles_default", "quick_settings_tiles_default_split"):
            with self.subTest(resource=name):
                tiles = self.tiles(name)
                self.assertNotIn("nfc", tiles)
                self.assertEqual(len(tiles), len(set(tiles)))
                self.assertLessEqual(set(tiles), stock)
