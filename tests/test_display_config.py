"""Display device config of the built-in panel (product/etc/displayconfig).

The stock HyperOS file for local display 4630946545580055170 comes from the OTA
(proprietary-files.txt). Display manager loads it from /product/etc/displayconfig
and takes the rest (brightness settings, auto-brightness levels) from the
overlays, which must fit the brightness map of the file.
"""
import os
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = "product/etc/displayconfig/display_id_4630946545580055170.xml"
STOCK = Path(os.environ["MONDRIAN_STOCK_FS"]) if os.environ.get("MONDRIAN_STOCK_FS") else None
CONFIG = ROOT / "overlay/FrameworksResMondrian/res/values/config.xml"


def overlay_float(name):
    for item in ET.parse(CONFIG).getroot().iter("item"):
        if item.get("name") == name:
            return float(item.text)
    raise KeyError(name)


class DisplayConfigTest(unittest.TestCase):
    def test_listed(self):
        entries = [line.split("|")[0] for line in (ROOT / "proprietary-files.txt").read_text().splitlines()
                   if line and not line.startswith("#")]
        self.assertIn(ENTRY, entries)

    def test_stable_id_of_the_panel(self):
        # DisplayDeviceConfig: display_id_<physical id>.xml; this id has the stable bit (1 << 62).
        self.assertTrue(4630946545580055170 >> 62 & 1)

    @unittest.skipUnless(STOCK, "needs the stock OS3.0.8.0 file system (MONDRIAN_STOCK_FS)")
    def test_overlay_brightness_fits_the_map(self):
        root = ET.parse(STOCK / ENTRY).getroot()
        values = [float(p.findtext("value")) for p in root.find("screenBrightnessMap").findall("point")]
        transition = float(root.find("highBrightnessMode").findtext("transitionPoint"))
        minimum = overlay_float("config_screenBrightnessSettingMinimumFloat")
        default = overlay_float("config_screenBrightnessSettingDefaultFloat")
        self.assertEqual(values[0], min(values))
        self.assertEqual(values[-1], 1.0)
        self.assertGreaterEqual(minimum, values[0])
        self.assertGreaterEqual(overlay_float("config_screenBrightnessDimFloat"), values[0])
        self.assertLess(default, transition)
        self.assertLessEqual(overlay_float("config_screenBrightnessSettingMaximumFloat"), values[-1])


if __name__ == "__main__":
    unittest.main()
