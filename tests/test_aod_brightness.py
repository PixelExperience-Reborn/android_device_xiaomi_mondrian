# SPDX-License-Identifier: Apache-2.0
"""Panel brightness of the always-on display (display/aod_brightness.cpp).

The stock display driver takes the panel out of its low power mode on every resume with
the doze brightness it was last given through /dev/mi_display/disp_feature. Nothing but
the always-on display app of HyperOS gives it one, so without this service the panel
gets the brightness 0 after the first suspend in doze: black, while the system goes on
as if the always-on display were visible (fingerprint unlock included)."""
import os
import re
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEVICE = "/dev/mi_display/disp_feature"


def read(path):
    return (ROOT / path).read_text()


def ioc(direction, number, size):
    return direction << 30 | size << 16 | ord("D") << 8 | number


class AodBrightnessTest(unittest.TestCase):
    def test_service_is_built_and_installed(self):
        module = re.search(r'cc_binary \{\n    name: "aod_brightness",\n.*?\n\}\n', read("display/Android.bp"), re.S)
        self.assertIsNotNone(module)
        for line in ("vendor: true,", 'init_rc: ["aod_brightness.rc"],', 'srcs: ["aod_brightness.cpp"],',
                     '"android.frameworks.sensorservice-V1-ndk",', '"libbinder_ndk",'):
            self.assertIn(line, module.group(0))
        # libsensorndkbridge of this device is the stock one.
        self.assertNotIn("libsensorndkbridge", module.group(0))
        self.assertRegex(read("device.mk"), r"PRODUCT_PACKAGES \+= \\\n    aod_brightness\n")

    def test_service_starts_after_boot(self):
        rc = read("display/aod_brightness.rc")
        service = re.search(r"(?m)^service vendor\.aod_brightness /vendor/bin/aod_brightness\n((?:    .*\n)+)", rc)
        self.assertIsNotNone(service)
        options = [line.strip() for line in service.group(1).splitlines()]
        self.assertIn("user system", options)
        self.assertIn("disabled", options)
        self.assertNotIn("oneshot", options)
        self.assertIn("on property:sys.boot_completed=1\n    start vendor.aod_brightness\n", rc)
        # The device belongs to system.
        self.assertRegex(read("rootdir/etc/ueventd.odm.rc"), r"(?m)^/dev/mi_display/\*\s+0660\s+system\s+graphics$")

    def test_level_is_guarded(self):
        src = read("display/aod_brightness.cpp")
        self.assertIn(f'kDevice[] = "{DEVICE}"', src)
        # Never a doze level while the display is being turned on: the panel would stay in its
        # low power mode.
        apply = src.split("void ApplyDozeLevelLocked() {", 1)[1].split("\n    }\n", 1)[0]
        order = ["Set(kNormal);", "if (HasEvent(0)) return;", "Set(mLevel);"]
        self.assertEqual([apply.index(s) for s in order], sorted(apply.index(s) for s in order))
        self.assertEqual(src.count("Set(mLevel);"), 1)
        self.assertIn("if (mode == kPowerOn) Set(kNormal);", src)
        self.assertIn("if (value == 3 || value == 5) mListener(kLow);", src)
        self.assertIn("if (value == 4) mListener(kHigh);", src)

    def test_sepolicy(self):
        self.assertRegex(read("sepolicy/source/file_contexts"),
                         r"(?m)^/\(vendor\|system/vendor\)/bin/aod_brightness\s+u:object_r:aod_brightness_exec:s0$")
        rules = [line for line in read("sepolicy/vendor/aod_brightness.te").splitlines()
                 if line and not line.startswith("#")]
        self.assertEqual(rules, [
            "type aod_brightness, domain;",
            "type aod_brightness_exec, exec_type, vendor_file_type, file_type;",
            "init_daemon_domain(aod_brightness)",
            "allow aod_brightness vendor_displayfeature_device:chr_file rw_file_perms;",
            "binder_use(aod_brightness)",
            "allow aod_brightness fwk_sensor_service:service_manager find;",
            "binder_call(aod_brightness, system_server)",
            "binder_call(system_server, aod_brightness)",
        ])

    def test_stock_driver(self):
        stock = os.environ.get("MONDRIAN_STOCK_FS")
        if not stock:
            self.skipTest("needs MONDRIAN_STOCK_FS (the extracted stock OS3.0.8.0)")
        driver = (Path(stock) / "vendor_dlkm/lib/modules/msm_drm.ko").read_bytes()
        src = read("display/aod_brightness.cpp")
        for definition, request in (
            ("kSetDozeBrightness = _IOW('D', 0x02, DozeBrightnessRequest)", ioc(1, 0x02, 12)),
            ("kGetDozeBrightness = _IOR('D', 0x03, DozeBrightnessRequest)", ioc(2, 0x03, 12)),
            ("kRegisterEvent = _IOW('D', 0x07, EventRequest)", ioc(1, 0x07, 12)),
        ):
            self.assertIn(definition, src)
            self.assertIn(struct.pack("<I", request), driver)
        # The panel leaves its low power mode with one of the levels, or black without.
        for string in (b"enter DOZE LBM NOLP", b"enter DOZE HBM NOLP", b"enter DOZE --- NOLP",
                       b"doze_brightness_low", b"doze_brightness_high"):
            self.assertIn(string, driver)
        self.assertTrue((Path(stock) / "vendor/etc/sensors/config/sns_aod.json").exists())


if __name__ == "__main__":
    unittest.main()
