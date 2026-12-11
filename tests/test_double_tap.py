# SPDX-License-Identifier: Apache-2.0
"""Double tap to wake, with the screen off and on the always-on display.

The stock goodix_core (vendor_dlkm of OS3.0.8.0) keeps the touch controller in
its gesture mode while the panel is off or in doze; with the double tap gesture
armed, its gesture handler reports KEY_WAKEUP (143, WAKEUP in Generic.kl), a wake
key for the window manager. The gesture is armed by the driver's
double_tap_enable attribute (mode 0664, on its "goodix_ts" platform device, id 0,
no parent), which sets the same flag and queues the same gesture work as the
stock touch feature mode 14 through /dev/xiaomi-touch. The Qualcomm power HAL
writes it on setMode(DOUBLE_TAP_TO_WAKE), which PowerManagerService sends from
Settings.Secure.DOUBLE_TAP_TO_WAKE when config_supportDoubleTapWake is set."""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = "/sys/devices/platform/goodix_ts.0/double_tap_enable"


def read(path):
    return (ROOT / path).read_text()


class DoubleTapToWakeTest(unittest.TestCase):
    def test_power_hal_node(self):
        board = read("BoardConfig.mk")
        self.assertIn(f"$(call soong_config_set,qti_power,tap_to_wake_node,{NODE})", board)
        # The driver comes with the stock vendor_dlkm modules, not left out.
        miui = re.search(r"MONDRIAN_MIUI_DLKM := \\\n((?:.*\\\n)*.*\n)", board).group(1)
        self.assertNotIn("goodix", miui)

    def test_framework_supports_it(self):
        config = ET.parse(ROOT / "overlay/FrameworksResMondrian/res/values/config.xml").getroot()
        values = {e.get("name"): e.text for e in config if e.tag == "bool"}
        self.assertEqual(values.get("config_supportDoubleTapWake"), "true")
        # Double tap to sleep on the lock screen, under the same switch (SystemUI)
        self.assertEqual(values.get("config_supportDoubleTapSleep"), "true")

    def test_power_hal_may_write_it(self):
        rc = read("rootdir/etc/init/touch_report.rc")
        boot = rc.split("on boot\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn(f"chown system system {NODE}", boot)
        self.assertIn(f"chmod 0664 {NODE}", boot)
        genfs = read("sepolicy/source/genfs_contexts")
        self.assertIn(f"genfscon sysfs {NODE[len('/sys'):]} "
                      "u:object_r:vendor_sysfs_touch_double_tap:s0", genfs)
        touch = read("sepolicy/vendor/xiaomi_touch.te")
        self.assertIn("type vendor_sysfs_touch_double_tap, sysfs_type, fs_type;", touch)
        self.assertIn("allow hal_power_default vendor_sysfs_touch_double_tap:file rw_file_perms;", touch)


if __name__ == "__main__":
    unittest.main()
