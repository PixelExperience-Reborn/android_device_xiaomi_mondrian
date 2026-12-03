# SPDX-License-Identifier: Apache-2.0
"""Fingerprint under the display: mfp-daemon watches fod_press_status, which the
touch driver only reports with Touch_Fod_Enable on. xiaomi-touch-fod turns it on
(the left-out touchfeature HAL does it on MIUI). Values checked on a device:
ioctl 0x5400 on /dev/xiaomi-touch with {0, 10, 1}."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FingerprintTest(unittest.TestCase):
    def test_fod_helper_sets_touch_fod_enable(self):
        src = (ROOT / "fod/xiaomi-touch-fod.cpp").read_text()
        self.assertIn('"/dev/xiaomi-touch"', src)
        self.assertIn("_IO('T', 0)", src)
        self.assertRegex(src, r"kTouchFodEnable = 10;")
        self.assertRegex(src, r"\{kTouchId, kTouchFodEnable, 1\}")

    def test_fod_helper_is_installed_and_started(self):
        mk = (ROOT / "device.mk").read_text()
        self.assertRegex(mk, r"PRODUCT_PACKAGES \+= \\\n\s+xiaomi-touch-fod\n")
        self.assertIn("rootdir/etc/init/vendor.xiaomi-touch-fod.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/", mk)
        rc = (ROOT / "rootdir/etc/init/vendor.xiaomi-touch-fod.rc").read_text()
        self.assertIn("service vendor.xiaomi-touch-fod /vendor/bin/xiaomi-touch-fod", rc)
        self.assertRegex(rc, r"on property:sys.boot_completed=1\n\s+start vendor.xiaomi-touch-fod")

    def test_touch_node_has_its_own_label(self):
        # Generic "device" is neverallowed for domains; both users get the new type.
        # Hand-written: the generator rewrites sepolicy/vendor/file_contexts.
        fc = (ROOT / "sepolicy/source/file_contexts").read_text()
        self.assertRegex(fc, r"(?m)^/dev/xiaomi-touch\s+u:object_r:vendor_xiaomi_touch_device:s0$")
        te = (ROOT / "sepolicy/vendor/xiaomi_touch_fod.te").read_text()
        for domain in ("vendor_xiaomi_touch_fod", "touchreport"):
            self.assertIn(f"allow {domain} vendor_xiaomi_touch_device:chr_file rw_file_perms;", te)
        self.assertIn("init_daemon_domain(vendor_xiaomi_touch_fod)", te)
        self.assertIn("BOARD_VENDOR_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/source",
                      (ROOT / "BoardConfig.mk").read_text())


if __name__ == "__main__":
    unittest.main()
