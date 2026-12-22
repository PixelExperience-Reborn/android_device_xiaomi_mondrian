# SPDX-License-Identifier: Apache-2.0
"""High touch polling rate (touch/touch_polling.cpp).

goodix_core of the stock OS3.0.8.0 vendor_dlkm runs the controller in touch host
processing (THP) mode: raw frames go to touch_report, which computes the touches.
HyperOS raises the touch response through Touch_Game_Mode of /dev/xiaomi-touch:
while THP is on, xiaomi_touch hands the modes to touch_report through its THP
command queue (touch_thp_cmd) and touch_report switches to its game parameters.

High sets Touch_Game_Mode and sends the 480 Hz report rate command of goodix_core
(switch_report_rate, after "0" so the driver sends it again); Standard clears the
game mode and sends 240 Hz. THP and touch_report keep running. The choice is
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
        self.assertIn('kTouchDevice[] = "/dev/xiaomi-touch"', src)
        self.assertIn("kSetCurValue = _IO('T', 0)", src)
        self.assertIn("kTouchGameMode = 0;", src)

        # No coordinate mode: touch_report and THP are left alone.
        for gone in ("enable_touch_raw", "host_processing", "SetHostProcessing"):
            self.assertNotIn(gone, src)
        apply = src.split("void ApplyLocked(const char* reason) {", 1)[1].split("\n    }\n", 1)[0]
        # Only while the controller is awake; the game mode, then 240 Hz before 480 Hz, so the
        # driver sends 480 Hz again after a reset of the controller.
        self.assertIn("!mResumed.value_or(false)) return;", apply)
        order = ["SetGameMode(high)", 'WriteNode(kReportRateNode, "0")', 'if (high) ok = WriteNode(kReportRateNode, "1")']
        self.assertEqual([apply.index(s) for s in order], sorted(apply.index(s) for s in order))
        self.assertIn("int32_t request[kIoctlBufferWords] = {kTouchId, kTouchGameMode, on ? 1 : 0};", src)
        # A persist.sys. property of Settings (pe_touch_polling_prop, tests/test_pe_switch_properties.py).
        self.assertTrue(PROPERTY.startswith("persist.sys."))

    def test_nodes_belong_to_system(self):
        rc = read("rootdir/etc/init/touch_report.rc")
        boot = rc.split("on boot\n", 1)[1].split("\n\n", 1)[0]
        for node in (RATE_NODE, "/dev/xiaomi-touch"):
            self.assertIn(f"chown system system {node}", boot)
            self.assertIn(f"chmod 0664 {node}", boot)
        self.assertRegex(rc, r"(?m)^service touch_report /vendor/bin/touch_report$")

    def test_touch_report_keeps_running(self):
        rc = read("touch/touch_polling.rc")
        self.assertNotIn("stop touch_report", rc)
        self.assertNotIn("start touch_report", rc)
        self.assertNotIn("host_processing", rc)
        # touch_report sets no host-processing property in this build (no stock context maps one).
        props = ROOT / "sepolicy/source/property_contexts"
        self.assertNotIn("host_process", props.read_text() if props.exists() else "")

    def test_sepolicy(self):
        genfs = read("sepolicy/source/genfs_contexts")
        self.assertIn(f"genfscon sysfs {RATE_NODE[len('/sys'):]} u:object_r:vendor_sysfs_touch_report_rate:s0", genfs)
        self.assertIn(f"genfscon sysfs {SUSPEND_NODE[len('/sys'):]} u:object_r:sysfs_touch_suspend:s0",
                      genfs)
        # The raw frame nodes are touch_report's (host processing, as in stock), not touch_polling's.
        self.assertIn("genfscon sysfs /devices/virtual/touch/touch_dev/enable_touch_raw "
                      "u:object_r:sysfs_touch_hostprocess:s0", genfs)
        contexts = read("sepolicy/source/file_contexts")
        self.assertRegex(contexts, r"(?m)^/\(vendor\|system/vendor\)/bin/touch_polling\s+u:object_r:touch_polling_exec:s0$")
        te = read("sepolicy/vendor/touch_polling.te")
        for rule in (
            "type touch_polling, domain;",
            "type touch_polling_exec, exec_type, vendor_file_type, file_type;",
            "init_daemon_domain(touch_polling)",
            "type vendor_sysfs_touch_report_rate, sysfs_type, fs_type;",
            "get_prop(touch_polling, pe_touch_polling_prop)",
            "allow touch_polling vendor_sysfs_touch_report_rate:file rw_file_perms;",
            "allow touch_polling sysfs_touch_suspend:file r_file_perms;",
            "allow touch_polling touchfeature_device:chr_file rw_file_perms;",
            "allowxperm touch_polling touchfeature_device:chr_file ioctl 0x5400;",
        ):
            self.assertIn(rule, te)
        self.assertNotIn("vendor_sysfs_touch_raw", te)
        self.assertNotIn("sysfs_touch_hostprocess", te)
        self.assertNotIn("host_processing", te)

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
        self.assertIn(b"xiaomi_touch_dev_ioctl", touch)
        # The THP command queue that hands the modes to touch_report, and its game mode.
        self.assertIn(b"\0touch_thp_cmd\0", touch)
        self.assertIn(b"\0touch_thp_cmd_ready\0", touch)
        self.assertIn(b"game mode:%d", (Path(stock) / "vendor/bin/touch_report").read_bytes())
        # Both modules are loaded: neither is in the left-out list of BoardConfig.mk.
        board = read("BoardConfig.mk")
        miui = re.search(r"(?ms)^MONDRIAN_MIUI_DLKM := \\\n(.*?)\nBOARD_VENDOR_KERNEL_MODULES :=", board).group(1)
        self.assertNotIn("goodix_core", miui)
        self.assertNotIn("xiaomi_touch", miui)


if __name__ == "__main__":
    unittest.main()
