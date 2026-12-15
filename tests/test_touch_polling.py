# SPDX-License-Identifier: Apache-2.0
"""High touch polling rate (touch/touch_polling.cpp).

goodix_core of the stock OS3.0.8.0 vendor_dlkm reports touches at 240 Hz; its
switch_report_rate attribute (mode 0664, on the "goodix_ts" platform device) sends
the report rate command of the controller, "0" for 240 Hz and any other value for
480 Hz, but only when it differs from the last one the driver sent. The driver
resets the controller on every resume without sending it again, and xiaomi_touch
announces the end of each resume on suspend_state (0, with sysfs_notify).
touch_polling applies the choice of Settings (persist.sys.pe.touch_high_polling_rate,
pe_touch_polling_prop of sepolicy/system_ext: Settings sets it, vendor domains read
it) at start, when it changes and after every resume."""
import os
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROPERTY = "persist.sys.pe.touch_high_polling_rate"
RATE_NODE = "/sys/devices/platform/goodix_ts.0/switch_report_rate"
SUSPEND_NODE = "/sys/devices/virtual/touch/touch_dev/suspend_state"


def read(path):
    return (ROOT / path).read_text()


class TouchPollingTest(unittest.TestCase):
    def test_service_is_built_and_installed(self):
        bp = read("touch/Android.bp")
        self.assertIn('name: "touch_polling"', bp)
        self.assertIn("vendor: true", bp)
        self.assertIn('init_rc: ["touch_polling.rc"]', bp)
        self.assertRegex(read("device.mk"), r"PRODUCT_PACKAGES \+= \\\n    touch_polling\n")

    def test_service_starts_after_boot(self):
        rc = read("touch/touch_polling.rc")
        service = re.search(r"(?m)^service vendor\.touch_polling /vendor/bin/touch_polling\n((?:    .*\n)+)", rc)
        self.assertIsNotNone(service)
        lines = service.group(1).split("\n")
        self.assertIn("    user system", lines)
        self.assertIn("    disabled", lines)
        self.assertNotIn("    oneshot", lines)
        self.assertIn("on property:sys.boot_completed=1\n    start vendor.touch_polling\n", rc)

    def test_source_matches_nodes_and_property(self):
        src = read("touch/touch_polling.cpp")
        self.assertIn(f'kProperty[] = "{PROPERTY}"', src)
        self.assertIn(f'kReportRateNode[] = "{RATE_NODE}"', src)
        self.assertIn(f'kSuspendStateNode[] = "{SUSPEND_NODE}"', src)
        # 240 Hz first, so the driver sends 480 Hz again after a reset of the controller.
        apply = src.split("void ApplyLocked", 1)[1].split("\n    }\n", 1)[0]
        self.assertLess(apply.index('WriteReportRate("0")'), apply.index('WriteReportRate("1")'))
        # A persist.sys. property of Settings (pe_touch_polling_prop, tests/test_pe_switch_properties.py).
        self.assertTrue(PROPERTY.startswith("persist.sys."))

    def test_report_rate_node_belongs_to_system(self):
        rc = read("rootdir/etc/init/touch_report.rc")
        boot = rc.split("on boot\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn(f"chown system system {RATE_NODE}", boot)
        self.assertIn(f"chmod 0664 {RATE_NODE}", boot)

    def test_sepolicy(self):
        genfs = read("sepolicy/source/genfs_contexts")
        self.assertIn(f"genfscon sysfs {RATE_NODE[len('/sys'):]} u:object_r:vendor_sysfs_touch_report_rate:s0", genfs)
        self.assertIn(f"genfscon sysfs {SUSPEND_NODE[len('/sys'):]} u:object_r:vendor_sysfs_touch_suspend_state:s0",
                      genfs)
        contexts = read("sepolicy/source/file_contexts")
        self.assertRegex(contexts, r"(?m)^/\(vendor\|system/vendor\)/bin/touch_polling\s+u:object_r:touch_polling_exec:s0$")
        te = read("sepolicy/vendor/touch_polling.te")
        for rule in (
            "type touch_polling, domain;",
            "type touch_polling_exec, exec_type, vendor_file_type, file_type;",
            "init_daemon_domain(touch_polling)",
            "type vendor_sysfs_touch_report_rate, sysfs_type, fs_type;",
            "type vendor_sysfs_touch_suspend_state, sysfs_type, fs_type;",
            "get_prop(touch_polling, pe_touch_polling_prop)",
            "allow touch_polling vendor_sysfs_touch_report_rate:file rw_file_perms;",
            "allow touch_polling vendor_sysfs_touch_suspend_state:file r_file_perms;",
            # touch_report keeps reading the suspend state under its new label.
            "allow touchreport vendor_sysfs_touch_suspend_state:file rw_file_perms;",
        ):
            self.assertIn(rule, te)

    def test_settings_offers_it(self):
        config = ET.parse(ROOT / "overlay/SettingsResMondrian/res/values/config.xml").getroot()
        values = {e.get("name"): e.text for e in config if e.tag == "bool"}
        self.assertEqual(values.get("config_pe_supportsHighTouchPollingRate"), "true")

    def test_stock_driver(self):
        stock = os.environ.get("MONDRIAN_STOCK_FS")
        if not stock:
            self.skipTest("needs MONDRIAN_STOCK_FS (the extracted stock OS3.0.8.0)")
        modules = Path(stock) / "vendor_dlkm/lib/modules"
        goodix = (modules / "goodix_core.ko").read_bytes()
        for string in (b"\0switch_report_rate\0", b"\x00240HZ\x00", b"\x00480HZ\x00", b"brl_switch_report_rate"):
            self.assertIn(string, goodix)
        touch = (modules / "xiaomi_touch.ko").read_bytes()
        self.assertIn(b"\0suspend_state\0", touch)
        self.assertIn(b"xiaomi_touch_set_suspend_state", touch)
        # Both modules are loaded: neither is in the left-out list of BoardConfig.mk.
        board = read("BoardConfig.mk")
        miui = re.search(r"(?ms)^MONDRIAN_MIUI_DLKM := \\\n(.*?)\nBOARD_VENDOR_KERNEL_MODULES :=", board).group(1)
        self.assertNotIn("goodix_core", miui)
        self.assertNotIn("xiaomi_touch", miui)


if __name__ == "__main__":
    unittest.main()
