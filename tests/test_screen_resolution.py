# SPDX-License-Identifier: Apache-2.0
"""Screen resolution and partial update (Settings > Display > Screen resolution).

The resolution is a forced display size of the window manager (the ScreenResolution
app of packages/apps/ScreenResolution), with the density following it
(config_densityFollowsForcedSize). Partial update: the panel timings of the DTBO
declare it (tools/stock_kernel.py of sm8450-common), and display/display_partial_update
applies the switch of the app (persist.sys.pe.partial_update, pe_partial_update_prop of
sepolicy/system_ext: the app sets it as the system uid, vendor domains read it) to the
stock composer through
controlPartialUpdate of its IDisplayConfig AIDL service, again after every restart
of the composer."""
import os
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROPERTY = "persist.sys.pe.partial_update"
INSTANCE = "vendor.qti.hardware.display.config.IDisplayConfig/default"


def read(path):
    return (ROOT / path).read_text()


def bools(path):
    return {e.get("name"): e.text for e in ET.parse(ROOT / path).getroot() if e.tag == "bool"}


class ScreenResolutionTest(unittest.TestCase):
    def test_packages(self):
        packages = re.search(r"(?m)^PRODUCT_PACKAGES \+= \\\n    ScreenResolution \\\n"
                             r"    ScreenResolutionResMondrian \\\n    display_partial_update\n", read("device.mk"))
        self.assertIsNotNone(packages)

    def test_density_follows_the_forced_size(self):
        values = bools("overlay/FrameworksResMondrian/res/values/config.xml")
        self.assertEqual(values.get("config_densityFollowsForcedSize"), "true")

    def test_partial_update_section_is_shown(self):
        manifest = ET.parse(ROOT / "overlay/ScreenResolutionResMondrian/AndroidManifest.xml").getroot()
        overlay = manifest.find("overlay")
        self.assertEqual(overlay.get("{http://schemas.android.com/apk/res/android}targetPackage"),
                         "org.pixelexperience.screenresolution")
        values = bools("overlay/ScreenResolutionResMondrian/res/values/config.xml")
        self.assertEqual(values.get("config_partialUpdateAvailable"), "true")
        # MIUI Camera 5.3 follows the live display metrics (miuicamera/patches/0006), so the
        # resolution in use is not published in persist.sys.miui_resolution.
        self.assertNotIn("config_publishMiuiResolution", values)

    def test_service_is_built_and_started_with_the_composer(self):
        bp = read("display/Android.bp")
        self.assertIn('name: "display_partial_update"', bp)
        self.assertIn("vendor: true", bp)
        self.assertIn('init_rc: ["display_partial_update.rc"]', bp)
        self.assertIn('"libbinder_ndk"', bp)
        rc = read("display/display_partial_update.rc")
        service = re.search(r"(?m)^service vendor\.display_partial_update /vendor/bin/display_partial_update\n"
                            r"((?:    .*\n)+)", rc)
        self.assertIsNotNone(service)
        lines = service.group(1).split("\n")
        self.assertIn("    user system", lines)
        self.assertIn("    disabled", lines)
        self.assertNotIn("    oneshot", lines)
        self.assertIn("on property:init.svc.vendor.qti.hardware.display.composer=running\n"
                      "    start vendor.display_partial_update\n", rc)

    def test_composer_service_name(self):
        # The service of the rc trigger is the stock composer (sm8450-common labels its binary).
        stock = os.environ.get("MONDRIAN_STOCK_FS")
        if not stock:
            self.skipTest("needs MONDRIAN_STOCK_FS (the extracted stock OS3.0.8.0)")
        rc = (Path(stock) / "vendor/etc/init/vendor.qti.hardware.display.composer-service.rc").read_text()
        self.assertRegex(rc, r"(?m)^service vendor\.qti\.hardware\.display\.composer "
                             r"/vendor/bin/hw/vendor\.qti\.hardware\.display\.composer-service")
        # The composer declares the AIDL IDisplayConfig (version 5) that the service calls.
        manifest = (Path(stock) / "vendor/etc/vintf/manifest/vendor.qti.hardware.display.composer-service.xml")
        hal = re.search(r'<hal format="aidl">\s*<name>vendor\.qti\.hardware\.display\.config</name>'
                        r'\s*<version>(\d+)</version>\s*<fqname>IDisplayConfig/default</fqname>', manifest.read_text())
        self.assertIsNotNone(hal)
        self.assertGreaterEqual(int(hal.group(1)), 1)

    def test_source(self):
        src = read("display/display_partial_update.cpp")
        self.assertIn(f'kProperty[] = "{PROPERTY}"', src)
        self.assertIn(f'kInstance[] = "{INSTANCE}"', src)
        self.assertIn('kDescriptor[] = "vendor.qti.hardware.display.config.IDisplayConfig"', src)
        # controlPartialUpdate is the 12th method of IDisplayConfig (version 1 and later),
        # DisplayType.PRIMARY is 1 (INVALID is 0).
        self.assertIn("kControlPartialUpdate = FIRST_CALL_TRANSACTION + 11;", src)
        self.assertIn("kDisplayPrimary = 1;", src)
        apply = src.split("static bool Apply", 1)[1].split("\n    }\n", 1)[0]
        self.assertLess(apply.index("AParcel_writeInt32(in, kDisplayPrimary)"),
                        apply.index("AParcel_writeBool(in, enable)"))
        self.assertIn("AParcel_readStatusHeader", apply)
        # Off until the user turns it on.
        self.assertIn("GetBoolProperty(kProperty, false)", src)
        self.assertIn("Set(false);", src)
        # Applied again after a restart of the composer.
        self.assertIn("AIBinder_linkToDeath", src)
        self.assertTrue(PROPERTY.startswith("persist.sys."))

    def test_sepolicy(self):
        contexts = read("sepolicy/source/file_contexts")
        self.assertRegex(contexts, r"(?m)^/\(vendor\|system/vendor\)/bin/display_partial_update\s+"
                                   r"u:object_r:display_partial_update_exec:s0$")
        te = read("sepolicy/vendor/display_partial_update.te")
        for rule in (
            "type display_partial_update, domain;",
            "type display_partial_update_exec, exec_type, vendor_file_type, file_type;",
            "init_daemon_domain(display_partial_update)",
            "get_prop(display_partial_update, pe_partial_update_prop)",
            "binder_use(display_partial_update)",
            "allow display_partial_update vendor_hal_vnddisplayconfig_service:service_manager find;",
            "binder_call(display_partial_update, hal_graphics_composer_server)",
        ):
            self.assertIn(rule, te)


if __name__ == "__main__":
    unittest.main()
