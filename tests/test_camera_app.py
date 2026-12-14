# SPDX-License-Identifier: Apache-2.0
"""The camera app of mondrian: the HyperOS camera app instead of AOSP Camera2.

proprietary-files.txt installs the stock MiuiCamera (com.android.camera) in
system_ext/priv-app with the Xiaomi signature; it overrides Camera2, and
Aperture (vendor/aosp, PE_A17_PORT_APERTURE) is not installed. device.mk adds
what the app needs from the system: the vendor libraries of its
uses-native-library list (public.libraries.txt), its privileged permissions
and the hidden API allowlist.
"""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "miuicamera"
PACKAGE = "com.android.camera"
# The signature|privileged permissions of the Android 17 framework that the app
# requests (stock product/etc/permissions/privapp-permissions-product.xml grants
# the same ones).
PRIVILEGED = {
    "android.permission.INTERACT_ACROSS_USERS", "android.permission.LOG_COMPAT_CHANGE",
    "android.permission.MANAGE_USB", "android.permission.READ_COMPAT_CHANGE_CONFIG",
    "android.permission.START_ACTIVITIES_FROM_BACKGROUND", "android.permission.SYSTEM_CAMERA",
    "android.permission.TURN_SCREEN_ON", "android.permission.WRITE_MEDIA_STORAGE",
    "android.permission.WRITE_SECURE_SETTINGS",
}
# Its uses-native-library entries that exist in the stock vendor and odm.
NATIVE_LIBRARIES = {"libSNPE.so", "libOpenCL.so", "libcdsprpc.so", "libmialgo_ai_vision.so",
                    "libmialgo_utils.so", "libxmi_slow_motion_mein.so", "libmiocr.so"}


class CameraAppTest(unittest.TestCase):
    device = (ROOT / "device.mk").read_text()

    def test_miui_camera_replaces_the_aosp_and_aperture_apps(self):
        self.assertNotRegex(self.device, r"(?m)^PE_A17_PORT_APERTURE\s*:?=\s*true")
        self.assertRegex(self.device, r"(?m)^\s+MiuiCamera$")
        apk = re.search(r"(?m)^\S+:system_ext/priv-app/MiuiCamera/MiuiCamera\.apk;(\S+)\|",
                        (ROOT / "proprietary-files.txt").read_text())
        self.assertIsNotNone(apk)
        self.assertEqual(set(apk[1].split(";")), {"PRESIGNED", "OVERRIDES=Camera2"})

    def test_configuration_is_installed(self):
        for source, installed in (("public.libraries.txt", "$(TARGET_COPY_OUT_VENDOR)/etc/public.libraries.txt"),
                                  ("privapp-permissions-miuicamera.xml",
                                   "$(TARGET_COPY_OUT_SYSTEM_EXT)/etc/permissions/"),
                                  ("hiddenapi-miuicamera.xml", "$(TARGET_COPY_OUT_SYSTEM_EXT)/etc/sysconfig/")):
            with self.subTest(source=source):
                self.assertTrue((CONFIGS / source).is_file())
                self.assertIn(f"device/xiaomi/mondrian/miuicamera/{source}:{installed}", self.device)

    def test_vendor_public_libraries(self):
        entries = [line.split() for line in (CONFIGS / "public.libraries.txt").read_text().splitlines()
                   if line.strip() and not line.startswith("#")]
        self.assertEqual({entry[0] for entry in entries}, NATIVE_LIBRARIES)
        for entry in entries:
            self.assertEqual(entry[1:], ["64"], entry)

    def test_vendor_public_libraries_are_labelled_for_apps(self):
        # The app (priv_app, a core domain) may not map vendor_file: the libraries
        # carry the stock same_process_hal_file label (written by
        # sm8450-common tools/gen_bringup_sepolicy.py with their dependencies).
        policies = [ROOT / "sepolicy/vendor/file_contexts"]
        policies += [d / "sepolicy/vendor/file_contexts" for d in (ROOT.parent / "android_device_xiaomi_sm8450-common",
                                                                   ROOT.parent / "sm8450-common") if d.is_dir()]
        labels = [line.split() for policy in policies for line in policy.read_text().splitlines()
                  if line.strip() and not line.startswith("#")]
        for lib in NATIVE_LIBRARIES:
            if lib.startswith(("libmi", "libxmi")) or len(policies) > 1:  # the rest are the common tree's
                with self.subTest(lib=lib):
                    part = "odm" if lib == "libmiocr.so" else "vendor"
                    hits = [ctx for rx, ctx in labels if re.fullmatch(rx, f"/{part}/lib64/{lib}")]
                    self.assertEqual(hits, ["u:object_r:same_process_hal_file:s0"])

    def test_privileged_permissions(self):
        root = ET.parse(CONFIGS / "privapp-permissions-miuicamera.xml").getroot()
        apps = root.findall("privapp-permissions")
        self.assertEqual([app.get("package") for app in apps], [PACKAGE])
        self.assertEqual({p.get("name") for p in apps[0].findall("permission")}, PRIVILEGED)
        self.assertEqual(apps[0].findall("deny-permission"), [])

    def test_hidden_api_allowlist(self):
        root = ET.parse(CONFIGS / "hiddenapi-miuicamera.xml").getroot()
        self.assertEqual([e.get("package") for e in root.findall("hidden-api-whitelisted-app")], [PACKAGE])

    def test_camera_features_are_declared(self):
        for feature in ("camera.flash-autofocus", "camera.front", "camera.full", "camera.raw"):
            self.assertRegex(self.device, rf"android\.hardware\.{re.escape(feature)}\.xml")


if __name__ == "__main__":
    unittest.main()
