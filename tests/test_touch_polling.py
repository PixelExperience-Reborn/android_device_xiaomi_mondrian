# SPDX-License-Identifier: Apache-2.0
"""High touch polling rate (touch/touch_polling.cpp).

goodix_core of the stock OS3.0.8.0 vendor_dlkm runs the controller in touch host
processing (THP) mode: raw frames go to touch_report, which computes the touches,
and the report rate command (switch_report_rate) leaves them at 240 Hz. The driver
ties 480 Hz to the coordinate mode: enable_touch_raw of xiaomi_touch turns THP off
(goodix_htc_enable(0): raw frames off, coordinates on) and its game mode work
(Touch_Game_Mode, skipped while THP is on) sends the game command with the report
rate, again from the stored modes after every resume.

High stops touch_report (vendor.pe.touch.host_processing=0, touch_polling.rc),
turns THP off, sets Touch_Game_Mode through /dev/xiaomi-touch and sends the report
rate; Standard undoes it in reverse and starts touch_report. The choice is
persist.sys.pe.touch_high_polling_rate (pe_touch_polling_prop of sepolicy/system_ext:
Settings sets it, vendor domains read it); it is applied at start, when it changes
and after every resume (suspend_state of xiaomi_touch, 0 with sysfs_notify)."""
import os
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROPERTY = "persist.sys.pe.touch_high_polling_rate"
RATE_NODE = "/sys/devices/platform/goodix_ts.0/switch_report_rate"
SUSPEND_NODE = "/sys/devices/virtual/touch/touch_dev/suspend_state"
RAW_NODE = "/sys/devices/virtual/touch/touch_dev/enable_touch_raw"
HOST_PROPERTY = "vendor.pe.touch.host_processing"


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
        self.assertIn(f'kTouchRawNode[] = "{RAW_NODE}"', src)
        self.assertIn(f'kHostProcessingProperty[] = "{HOST_PROPERTY}"', src)
        self.assertIn('kTouchDevice[] = "/dev/xiaomi-touch"', src)
        self.assertIn("kSetCurValue = _IO('T', 0)", src)
        self.assertIn("kTouchGameMode = 0;", src)

        def body(name):
            return src.split(f"bool {name}() {{", 1)[1].split("\n    }\n", 1)[0]

        high = body("ApplyHighLocked")
        # touch_report stops before THP goes off; then the game mode and 240 Hz before 480 Hz,
        # so the driver sends 480 Hz again after a reset of the controller.
        order = ["SetHostProcessing(false)", 'WriteNode(kTouchRawNode, "0")', "SetGameMode(true)",
                 'WriteNode(kReportRateNode, "0")', 'WriteNode(kReportRateNode, "1")']
        self.assertEqual([high.index(s) for s in order], sorted(high.index(s) for s in order))
        # A failed switch to coordinates gives the touches back to THP.
        self.assertIn("RestoreHostProcessingLocked();", high.split('WriteNode(kTouchRawNode, "0")', 1)[1])
        standard = body("ApplyStandardLocked")
        order = ["SetGameMode(false)", 'WriteNode(kReportRateNode, "0")', "RestoreHostProcessingLocked()"]
        self.assertEqual([standard.index(s) for s in order], sorted(standard.index(s) for s in order))
        restore = body("RestoreHostProcessingLocked")
        self.assertLess(restore.index('WriteNode(kTouchRawNode, "1")'), restore.index("SetHostProcessing(true)"))
        # A persist.sys. property of Settings (pe_touch_polling_prop, tests/test_pe_switch_properties.py).
        self.assertTrue(PROPERTY.startswith("persist.sys."))

    def test_nodes_belong_to_system(self):
        rc = read("rootdir/etc/init/touch_report.rc")
        boot = rc.split("on boot\n", 1)[1].split("\n\n", 1)[0]
        for node in (RATE_NODE, "/sys/class/touch/touch_dev/enable_touch_raw", "/dev/xiaomi-touch"):
            self.assertIn(f"chown system system {node}", boot)
            self.assertIn(f"chmod 0664 {node}", boot)
        self.assertRegex(rc, r"(?m)^service touch_report /vendor/bin/touch_report$")

    def test_touch_report_follows_the_service(self):
        rc = read("touch/touch_polling.rc")
        self.assertIn(f"on property:{HOST_PROPERTY}=0\n    stop touch_report\n", rc)
        self.assertIn(f"on property:{HOST_PROPERTY}=1\n    start touch_report\n", rc)

    def test_sepolicy(self):
        genfs = read("sepolicy/source/genfs_contexts")
        self.assertIn(f"genfscon sysfs {RATE_NODE[len('/sys'):]} u:object_r:vendor_sysfs_touch_report_rate:s0", genfs)
        self.assertIn(f"genfscon sysfs {SUSPEND_NODE[len('/sys'):]} u:object_r:vendor_sysfs_touch_suspend_state:s0",
                      genfs)
        self.assertIn(f"genfscon sysfs {RAW_NODE[len('/sys'):]} u:object_r:vendor_sysfs_touch_raw:s0", genfs)
        props = read("sepolicy/source/property_contexts")
        self.assertRegex(props, rf"(?m)^{re.escape(HOST_PROPERTY)}\s+u:object_r:vendor_pe_touch_host_processing_prop:s0"
                                r" exact enum 0 1$")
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
            "type vendor_sysfs_touch_raw, sysfs_type, fs_type;",
            "vendor_internal_prop(vendor_pe_touch_host_processing_prop)",
            "set_prop(touch_polling, vendor_pe_touch_host_processing_prop)",
            "allow touch_polling vendor_sysfs_touch_raw:file rw_file_perms;",
            "allow touch_polling vendor_xiaomi_touch_device:chr_file rw_file_perms;",
            "allowxperm touch_polling vendor_xiaomi_touch_device:chr_file ioctl 0x5400;",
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
        # The THP switch the coordinate mode uses and the game mode work tied to the report rate.
        for string in (b"\0goodix_htc_enable\0", b"\0goodix_set_game_work", b"brl_game", b"goodix_set_cur_value"):
            self.assertIn(string, goodix)
        touch = (modules / "xiaomi_touch.ko").read_bytes()
        self.assertIn(b"\0suspend_state\0", touch)
        self.assertIn(b"xiaomi_touch_set_suspend_state", touch)
        self.assertIn(b"\0enable_touch_raw\0", touch)
        self.assertIn(b"enable_touchraw_store", touch)
        self.assertIn(b"xiaomi_touch_dev_ioctl", touch)
        # Both modules are loaded: neither is in the left-out list of BoardConfig.mk.
        board = read("BoardConfig.mk")
        miui = re.search(r"(?ms)^MONDRIAN_MIUI_DLKM := \\\n(.*?)\nBOARD_VENDOR_KERNEL_MODULES :=", board).group(1)
        self.assertNotIn("goodix_core", miui)
        self.assertNotIn("xiaomi_touch", miui)


if __name__ == "__main__":
    unittest.main()
