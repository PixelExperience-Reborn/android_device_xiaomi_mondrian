# SPDX-License-Identifier: Apache-2.0
"""Face unlock of mondrian: the face engine of the stock firmware (com.miui.face).

miuiface/proprietary-files.txt pins the APK in the stock OTA; vendor/xiaomi/
mondrian/miuiface adds the miui.* compat classes of miuiface/compat with
miuiface/tools/pack_miuiface.py and installs it, signed with the platform
certificate, in system_ext. frameworks/base drives it through the face HAL it
builds into FaceService when config_faceMiuiEngine is true; the overlay gives
the engine's vendor hints and errors their texts, SELinux lets the engine
register its service and system_server find it.
"""
import importlib.util
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FACE = ROOT / "miuiface"
APK = "product/app/Biometric/Biometric.apk"
APK_SHA256 = "e6d45d367567482302d67df6f0d424847c5661071130260099280b153c167750"
OVERLAY = ROOT / "overlay/FrameworksResMondrian/res"
SEPOLICY = ROOT / "sepolicy/system_ext/private"
# The vendor codes of the face HAL (MiuiFaceCodes in frameworks/base): nine hints, one error.
VENDOR_HINTS, VENDOR_ERRORS = 9, 1


def _packer():
    spec = importlib.util.spec_from_file_location("pack_miuiface", FACE / "tools/pack_miuiface.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _array(path, name):
    for array in ET.parse(path).getroot().iter("string-array"):
        if array.get("name") == name:
            return [item.text for item in array.iter("item")]
    return None


class FaceUnlockTest(unittest.TestCase):
    def test_apk_is_pinned_in_its_own_list(self):
        entries = [line for line in (FACE / "proprietary-files.txt").read_text().splitlines()
                   if line and not line.startswith("#")]
        self.assertEqual(entries, [f"{APK}|{APK_SHA256}"])

    def test_tool_and_compat_classes_are_soong_modules(self):
        bp = (FACE / "Android.bp").read_text()
        self.assertIn('name: "miuiface-packer"', bp)
        self.assertIn('main: "tools/pack_miuiface.py"', bp)
        self.assertRegex(bp, r'filegroup \{\n    name: "miuiface-compat-smali",\n'
                             r'    srcs: \["compat/\*\*/\*\.smali"\],')

    def test_compat_classes_define_what_the_engine_reads(self):
        build = (FACE / "compat/miui/os/Build.smali").read_text()
        parser = (FACE / "compat/miui/util/FeatureParser.smali").read_text()
        self.assertIn(".class public final Lmiui/os/Build;", build)
        self.assertIn(".field public static final DEVICE:Ljava/lang/String;", build)
        self.assertIn("sget-object v0, Landroid/os/Build;->DEVICE:Ljava/lang/String;", build)
        self.assertIn(".field public static final IS_INTERNATIONAL_BUILD:Z = true", build)
        self.assertIn(".field public static final IS_TABLET:Z = false", build)
        self.assertIn(".method public static getRegion()Ljava/lang/String;", build)
        self.assertIn(".class public final Lmiui/util/FeatureParser;", parser)
        self.assertIn(".method public static getStringArray(Ljava/lang/String;)[Ljava/lang/String;", parser)
        self.assertIn('const-string v0, "support_face_unlock_region_global"', parser)
        self.assertIn('const-string p0, "ALL"', parser)

    def test_packer_refuses_other_apks(self):
        packer = _packer()
        with tempfile.TemporaryDirectory() as temp:
            apk = Path(temp) / "other.apk"
            with zipfile.ZipFile(apk, "w") as z:
                z.writestr("classes.dex", b"dex\n039\0")
            with self.assertRaises(packer.PackError):
                packer.build_apk(apk, Path(temp) / "out.apk", [], "smali", Path(temp) / "work",
                                 expected_sha256=APK_SHA256)
            with self.assertRaises(packer.PackError):
                packer.build_apk(apk, apk, [], "smali", Path(temp) / "work")

    def test_packer_checks_the_compat_members(self):
        packer = _packer()

        class Fake:
            def __init__(self, classes, types=(), fields=None, methods=None, field_refs=(), method_refs=()):
                self.classes, self.types = set(classes), set(types)
                self.fields, self.methods = fields or {}, methods or {}
                self.field_refs, self.method_refs = list(field_refs), list(method_refs)

        build = "Lmiui/os/Build;"
        engine = Fake({"Lcom/miui/face/App;"}, {build}, field_refs=[(build, "DEVICE", "Ljava/lang/String;")],
                      method_refs=[(build, "getRegion", "()Ljava/lang/String;")])
        good = Fake({build}, fields={(build, "DEVICE", "Ljava/lang/String;"): 0x19},
                    methods={(build, "getRegion", "()Ljava/lang/String;"): 0x9})
        packer.check_compat(engine, good)
        with self.assertRaisesRegex(packer.PackError, "getRegion"):
            packer.check_compat(engine, Fake({build}, fields=good.fields))
        with self.assertRaisesRegex(packer.PackError, "static"):
            packer.check_compat(engine, Fake({build}, fields={(build, "DEVICE", "Ljava/lang/String;"): 0x1},
                                             methods=good.methods))
        with self.assertRaisesRegex(packer.PackError, "replace"):
            packer.check_compat(engine, Fake({build, "Lcom/miui/face/App;"}))

    @unittest.skipUnless(os.environ.get("MIUIFACE_APK") and os.environ.get("ANDROID_SMALI"),
                         "needs MIUIFACE_APK (the pinned engine APK) and ANDROID_SMALI (google-smali)")
    def test_packer_builds_the_pinned_apk(self):
        packer = _packer()
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "MiuiFace.apk"
            packer.build_apk(Path(os.environ["MIUIFACE_APK"]), out, sorted((FACE / "compat").rglob("*.smali")),
                             os.environ["ANDROID_SMALI"], Path(temp) / "work", APK_SHA256)
            with zipfile.ZipFile(out) as z:
                names = z.namelist()
                self.assertEqual(names[names.index("classes.dex") + 1], "classes2.dex")
                self.assertFalse([n for n in names if n.upper().startswith("META-INF/CERT")])
                self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED
                                    for i in z.infolist() if i.filename.startswith("lib/")))

    def test_package_and_feature_are_installed(self):
        device = (ROOT / "device.mk").read_text()
        self.assertRegex(device, r"PRODUCT_PACKAGES \+= \\\n    MiuiFace\n")
        self.assertIn("frameworks/native/data/etc/android.hardware.biometrics.face.xml:"
                      "$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.biometrics.face.xml", device)

    def test_engine_loads_opencl_of_the_vendor(self):
        libraries = (ROOT / "miuicamera/public.libraries.txt").read_text().split()
        self.assertIn("libOpenCL.so", libraries)

    def test_overlay_enables_the_engine(self):
        config = ET.parse(OVERLAY / "values/config.xml").getroot()
        values = {e.get("name"): e.text for e in config.iter("bool")}
        self.assertEqual(values.get("config_faceMiuiEngine"), "true")

    def test_settings_enroll_with_the_engine_preview(self):
        # The engine holds the front camera: the enrollment screen gives it its preview surface
        # instead of opening the camera, and there is no attention detection.
        config = ET.parse(ROOT / "overlay/SettingsResMondrian/res/values/config.xml").getroot()
        values = {e.get("name"): e.text for e in config.iter("bool")}
        self.assertEqual(values.get("config_face_enroll_sensor_draws_preview"), "true")
        self.assertEqual(values.get("config_face_attention_supported"), "false")
        self.assertEqual(values.get("config_face_intro_show_require_eyes"), "false")
        self.assertEqual(values.get("config_face_intro_show_less_secure"), "true")

    def test_vendor_messages_have_texts(self):
        for values in ("values", "values-ru"):
            hints = _array(OVERLAY / values / "strings.xml", "face_acquired_vendor")
            errors = _array(OVERLAY / values / "strings.xml", "face_error_vendor")
            self.assertEqual(len(hints), VENDOR_HINTS, values)
            self.assertEqual(len(errors), VENDOR_ERRORS, values)
            self.assertTrue(all(text and text.strip('"') for text in hints + errors), values)

    def test_sepolicy(self):
        self.assertRegex((SEPOLICY / "service.te").read_text(),
                         r"(?m)^type miui_face_service, service_manager_type;$")
        self.assertRegex((SEPOLICY / "service_contexts").read_text(),
                         r"(?m)^miui\.face\.FaceService\s+u:object_r:miui_face_service:s0$")
        self.assertRegex((SEPOLICY / "system_app.te").read_text(),
                         r"(?m)^add_service\(system_app, miui_face_service\)$")
        self.assertRegex((SEPOLICY / "system_server.te").read_text(),
                         r"(?m)^allow system_server miui_face_service:service_manager find;$")


if __name__ == "__main__":
    unittest.main()
