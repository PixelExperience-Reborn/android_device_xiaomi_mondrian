#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The SELinux policy of the Xiaomi services of mondrian (sepolicy/vendor, contexts in
sepolicy/source): the labels of the stock OS3.0.8.0 policy, every type declared here, and the
rules the services need on Android 17 (the properties vendor_init loads, the panel-info script)."""

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "sepolicy/source"
VENDOR = ROOT / "sepolicy/vendor"
LABEL = re.compile(r"u:object_r:([\w-]+):s0")

# Labels of this tree that the stock policy does not have: our own daemons and HAL, and the
# goodix_ts nodes of the double tap and the report rate.
OURS = {
    "hal_fingerprint_mondrian_exec", "touch_polling_exec", "display_partial_update_exec",
    "aod_brightness_exec",
    "vendor_sysfs_touch_double_tap", "vendor_sysfs_touch_report_rate",
}
# Labelled here also by genfscon, where the stock policy has file_contexts only.
GENFS_FROM_FILE_CONTEXTS = {
    "/devices/virtual/touch/tp_dev/fod_status",
    "/devices/virtual/thermal/thermal_message/thermal_max_brightness",
    "/devices/virtual/thermal/thermal_message/wifi_limit",
    "/devices/virtual/thermal/thermal_message/flash_state",
}
# Labels of the platform policy used here (not declared in this tree).
PLATFORM = {"hal_nfc_default_exec", "sysfs_wakeup"}
# Wakeup sources labelled here for the kernel wakelock stats of system_suspend that the stock
# policy leaves as sysfs (its genfscon has only the goodix_ts one).
WAKEUP_NOT_IN_STOCK = {
    "/devices/platform/soc/990000.spi/spi_master/spi0/spi0.0/wakeup",
    "/devices/platform/soc/soc:fingerprint_goodix/wakeup",
    "/devices/platform/soc/c42d000.qcom,spmi/spmi-0/0-00/c42d000.qcom,spmi:qcom,pmk8350@0:pon_hlos@1300/"
    "c42d000.qcom,spmi:qcom,pmk8350@0:pon_hlos@1300:pwrkey-bark/wakeup",
    "/devices/platform/soc/c42d000.qcom,spmi/spmi-0/0-00/c42d000.qcom,spmi:qcom,pmk8350@0:pon_hlos@1300/"
    "c42d000.qcom,spmi:qcom,pmk8350@0:pon_hlos@1300:pwrkey-resin-bark/wakeup",
}


def entries(path):
    """(key, label) of a contexts file; for genfs_contexts the key is "fs path"."""
    out = []
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split()
        key = " ".join(fields[1:3]) if fields[0] == "genfscon" else fields[0]
        out.append((key, LABEL.search(line).group(1)))
    return out


def declared():
    te = "".join(p.read_text() for p in VENDOR.glob("*.te"))
    return (set(re.findall(r"(?m)^type ([\w-]+)", te)) |
            set(re.findall(r"(?m)^vendor_\w+_prop\((\w+)\)", te)))


def stock_root():
    stock = os.environ.get("MONDRIAN_STOCK_FS")
    if not stock:
        raise unittest.SkipTest("needs MONDRIAN_STOCK_FS (the extracted stock OS3.0.8.0)")
    return Path(stock)


class LabelsTest(unittest.TestCase):
    def test_types_are_declared_here(self):
        types = declared()
        for name in ("file_contexts", "genfs_contexts", "property_contexts"):
            for key, label in entries(SOURCE / name):
                if label in PLATFORM:
                    continue
                with self.subTest(context=key):
                    self.assertIn(label, types)

    def test_file_contexts_are_the_stock_ones(self):
        stock = stock_root()
        labels = {}
        for path in (stock / "vendor/etc/selinux/vendor_file_contexts",
                     stock / "system_ext/etc/selinux/system_ext_file_contexts"):
            labels.update(entries(path))
        for key, label in entries(SOURCE / "file_contexts"):
            if label in OURS or label == "hal_nfc_default_exec":
                continue
            with self.subTest(path=key):
                self.assertEqual(labels.get(key), label)

    def test_genfs_contexts_are_the_stock_ones(self):
        stock = stock_root()
        cil = (stock / "vendor/etc/selinux/vendor_sepolicy.cil").read_text()
        genfs = {f"{fs} {path}": label for fs, path, label in
                 re.findall(r'\(genfscon (\w+) "?([^" ]+)"? \(u object_r ([\w-]+) ', cil)}
        file_contexts = dict(entries(stock / "vendor/etc/selinux/vendor_file_contexts"))
        for key, label in entries(SOURCE / "genfs_contexts"):
            if label in OURS:
                continue
            path = key.split(" ", 1)[1]
            if path in WAKEUP_NOT_IN_STOCK:
                continue
            with self.subTest(node=key):
                if path in GENFS_FROM_FILE_CONTEXTS:
                    self.assertEqual(file_contexts.get("/sys" + path), label)
                    continue
                # A genfscon path is a prefix: one entry here may stand for several of the stock
                # policy (touch_thp_), and then all of those have its label.
                covered = {stock_label for stock_key, stock_label in genfs.items()
                           if stock_key.startswith(key)}
                self.assertEqual(covered, {label})

    def test_property_contexts_are_the_stock_ones(self):
        stock = dict(entries(stock_root() / "vendor/etc/selinux/vendor_property_contexts"))
        for key, label in entries(SOURCE / "property_contexts"):
            with self.subTest(prefix=key):
                self.assertEqual(stock.get(key), label)


class PropertiesTest(unittest.TestCase):
    def label_of(self, prop):
        """The label init gives prop: an exact match, else the longest prefix ending in a dot."""
        best = None
        for key, label in entries(SOURCE / "property_contexts"):
            if prop == key or (key.endswith(".") and prop.startswith(key)):
                if prop == key:
                    return label
                if best is None or len(key) > len(best[0]):
                    best = (key, label)
        return best[1] if best else None

    def test_vendor_init_loads_the_fingerprint_props(self):
        props = [line.split("=", 1)[0] for line in (ROOT / "vendor.prop").read_text().splitlines()
                 if line.startswith(("persist.vendor.sys.fp.", "ro.hardware.fp."))]
        self.assertTrue(props)
        for prop in props:
            with self.subTest(prop=prop):
                self.assertEqual(self.label_of(prop), "vendor_fp_prop")
        self.assertIn("set_prop(vendor_init, vendor_fp_prop)", (VENDOR / "property.te").read_text())

    def test_fod_readers(self):
        self.assertEqual(self.label_of("persist.vendor.sys.fp.fod.location.X_Y"), "vendor_fp_prop")
        self.assertIn("get_prop(hal_sensors_default, vendor_fp_prop)",
                      (VENDOR / "property.te").read_text())
        self.assertIn("get_prop(hal_fingerprint_mondrian, vendor_fp_prop)",
                      (VENDOR / "hal_fingerprint_mondrian.te").read_text())
        daemon = (VENDOR / "vendor_mfp-daemon.te").read_text()
        for rule in ("set_prop(vendor_mfp-daemon, vendor_fp_prop)",
                     "set_prop(vendor_mfp-daemon, vendor_fp_info_prop)",
                     "get_prop(vendor_mfp-daemon, vendor_panel_info_prop)"):
            self.assertIn(rule, daemon)

    def test_panel_info(self):
        # vendor.panel.display is not under the vendor.panel.display. prefix of vendor_fp_prop.
        self.assertEqual(self.label_of("vendor.panel.display"), "vendor_panel_info_prop")
        rc = (ROOT / "rootdir/etc/init/touch_report.rc").read_text()
        self.assertRegex(rc, r"(?m)^service panel-info-sh /vendor/bin/sh /vendor/etc/init\.panel_info\.sh$")
        self.assertRegex((ROOT / "proprietary-files.txt").read_text(),
                         r"(?m)^vendor/etc/init\.panel_info\.sh\|[0-9a-f]{64}$")
        self.assertIn("set_prop(vendor_qti_init_shell, vendor_panel_info_prop)",
                      (VENDOR / "vendor_qti_init_shell.te").read_text())


class DomainsTest(unittest.TestCase):
    def test_display_feature(self):
        te = (VENDOR / "mi_display.te").read_text()
        for domain in ("hal_graphics_composer_default", "hal_light_default"):
            with self.subTest(domain=domain):
                self.assertIn(f"allow {domain} vendor_displayfeature_device:chr_file", te)
                self.assertIn(f"allow {domain} vendor_sysfs_displayfeature:file rw_file_perms;", te)

    def test_dolby_service_clients(self):
        te = (VENDOR / "hal_dms_default.te").read_text()
        for rule in ("hal_attribute_hwservice(hal_dms, hal_dms_hwservice)",
                     "binder_call(hal_dms_client, hal_dms_server)",
                     "binder_call(hal_dms_server, hal_dms_client)",
                     "hal_client_domain(hal_audio_default, hal_dms)",
                     "hal_client_domain(mediacodec, hal_dms)"):
            self.assertIn(rule, te)

    def test_no_android12_leftovers(self):
        for path in VENDOR.glob("*.te"):
            rules = [line for line in path.read_text().splitlines() if not line.startswith("#")]
            text = "\n".join(rules)
            with self.subTest(file=path.name):
                for name in ("hal_configstore_default", "ion_device", "log_prop",
                             "mnt_user_file", "storage_file"):
                    self.assertNotIn(name, text)


if __name__ == "__main__":
    unittest.main()
