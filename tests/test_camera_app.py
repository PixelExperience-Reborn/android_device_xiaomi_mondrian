# SPDX-License-Identifier: Apache-2.0
"""The camera app of mondrian: the HyperOS camera app instead of AOSP Camera2.

proprietary-files.txt installs the stock MiuiCamera (com.android.camera) in
system_ext/priv-app with the Xiaomi signature; it overrides Camera2, and
Aperture (vendor/aosp, PE_A17_PORT_APERTURE) is not installed. device.mk adds
what the app needs from the system: the vendor libraries of its
uses-native-library list (public.libraries.txt), its privileged permissions
and the hidden API allowlist.
"""
import os
import re
import struct
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "miuicamera"
PACKAGE = "com.android.camera"
ANDROID = "{http://schemas.android.com/apk/res/android}"
# The resource name of the app icon in the stock APK (obfuscated by its build).
ICON = "f9l"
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


def _strings(data, off):
    """The strings of a string pool chunk."""
    _, header, _, count, _, flags, start, _ = struct.unpack_from("<HHIIIIII", data, off)
    out = []
    for o in struct.unpack_from(f"<{count}I", data, off + header):
        p = off + start + o
        if flags & 0x100:  # UTF-8: character and byte lengths, one or two bytes each
            p += 2 if data[p] & 0x80 else 1
            n = data[p]
            n, p = (((n & 0x7f) << 8) | data[p + 1], p + 2) if n & 0x80 else (n, p + 1)
            out.append(data[p:p + n].decode("utf-8"))
        else:
            n = struct.unpack_from("<H", data, p)[0]
            out.append(data[p + 2:p + 2 + 2 * n].decode("utf-16-le"))
    return out


def _application_icon(axml):
    """The android:icon resource id of <application> in a compiled manifest."""
    off, strings = struct.unpack_from("<H", axml, 2)[0], None
    while off < len(axml):
        kind, _, size = struct.unpack_from("<HHI", axml, off)
        if kind == 0x0001:
            strings = _strings(axml, off)
        elif kind == 0x0102 and strings[struct.unpack_from("<I", axml, off + 20)[0]] == "application":
            start, attr_size, count = struct.unpack_from("<HHH", axml, off + 24)
            for i in range(count):
                a = off + 16 + start + i * attr_size
                if strings[struct.unpack_from("<I", axml, a + 4)[0]] == "icon":
                    return struct.unpack_from("<I", axml, a + 16)[0]
        off += size
    raise AssertionError("no application icon")


def _resource(arsc, resid):
    """(type name, entry name, overlayable) of a resource of the app package."""
    off = struct.unpack_from("<H", arsc, 2)[0]
    while off < len(arsc):
        kind, header, size = struct.unpack_from("<HHI", arsc, off)
        if kind == 0x0200 and struct.unpack_from("<I", arsc, off + 8)[0] == resid >> 24:
            type_strings, _, key_strings = struct.unpack_from("<III", arsc, off + 268)
            types, keys = _strings(arsc, off + type_strings), _strings(arsc, off + key_strings)
            name, overlayable, p = None, False, off + header
            while p < off + size:
                ckind, cheader, csize = struct.unpack_from("<HHI", arsc, p)
                if ckind == 0x0201 and arsc[p + 8] == (resid >> 16) & 0xff and name is None:
                    count, entries = struct.unpack_from("<II", arsc, p + 12)
                    flags, entry = arsc[p + 9], resid & 0xffff
                    if not flags & 3 and entry < count:  # dense entry offsets
                        o = struct.unpack_from("<I", arsc, p + cheader + 4 * entry)[0]
                        if o != 0xffffffff:
                            name = keys[struct.unpack_from("<I", arsc, p + entries + o + 4)[0]]
                elif ckind == 0x0204:  # <overlayable>: policy chunks listing resource ids
                    q = p + cheader
                    while q < p + csize:
                        _, qheader, qsize = struct.unpack_from("<HHI", arsc, q)
                        count = struct.unpack_from("<I", arsc, q + 12)[0]
                        overlayable |= resid in struct.unpack_from(f"<{count}I", arsc, q + qheader)
                        q += qsize
                p += csize
            return types[((resid >> 16) & 0xff) - 1], name, overlayable
        off += size
    raise AssertionError(f"no package for {resid:#x}")


class CameraAppTest(unittest.TestCase):
    device = (ROOT / "device.mk").read_text()

    def test_miui_camera_replaces_the_aosp_and_aperture_apps(self):
        self.assertNotRegex(self.device, r"(?m)^PE_A17_PORT_APERTURE\s*:?=\s*true")
        self.assertRegex(self.device, r"(?m)^\s+MiuiCamera( \\)?$")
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

    def test_icon_overlay(self):
        overlay = CONFIGS / "MiuiCameraIconOverlay"
        self.assertRegex(self.device, r"(?m)^\s+MiuiCameraIconOverlay( \\)?$")
        bp = (overlay / "Android.bp").read_text()
        self.assertIn('name: "MiuiCameraIconOverlay"', bp)
        # Not vendor/odm: the platform enforces <overlayable> on those whatever the target SDK.
        self.assertIn("system_ext_specific: true", bp)
        self.assertNotRegex(bp, r"(vendor|device_specific|soc_specific|proprietary):")
        manifest = ET.parse(overlay / "AndroidManifest.xml").getroot()
        target = manifest.find("overlay")
        self.assertEqual(target.get(ANDROID + "targetPackage"), PACKAGE)
        self.assertEqual(target.get(ANDROID + "isStatic"), "true")
        # The icon is not in the app's <overlayable> list, which applies to Q+ overlays.
        self.assertLess(int(manifest.find("uses-sdk").get(ANDROID + "targetSdkVersion")), 29)
        self.assertEqual(manifest.find("application").get(ANDROID + "hasCode"), "false")
        icons = list((overlay / "res").glob("mipmap-anydpi*/*.xml"))
        self.assertEqual([p.name for p in icons], [ICON + ".xml"])
        layers = {e.tag: e.get(ANDROID + "drawable") for e in ET.parse(icons[0]).getroot()}
        self.assertEqual(set(layers), {"background", "foreground", "monochrome"})
        names = {f"@{p.parent.name.split('-')[0]}/{p.stem}" for p in (overlay / "res").glob("drawable*/*.xml")}
        names |= {f"@color/{c.get('name')}" for f in (overlay / "res").glob("values*/*.xml")
                  for c in ET.parse(f).getroot().iter("color")}
        for layer in layers.values():
            self.assertIn(layer, names)

    def test_icon_overlay_names_the_stock_icon(self):
        stock = os.environ.get("MONDRIAN_STOCK_FS")
        apk = Path(stock or "/nonexistent") / "product/priv-app/MiuiCamera/MiuiCamera.apk"
        if not apk.is_file():
            self.skipTest("needs MONDRIAN_STOCK_FS (the extracted stock OS3.0.8.0)")
        with zipfile.ZipFile(apk) as z:
            arsc, axml = z.read("resources.arsc"), z.read("AndroidManifest.xml")
        icon = _application_icon(axml)
        kind, name, overlayable = _resource(arsc, icon)
        self.assertEqual((kind, name), ("mipmap", ICON))
        self.assertFalse(overlayable)

    def test_hyperos_version_code_matches_stock(self):
        # The camera only takes the Xiaomi vendor tags (video sizes, frame rates, beauty
        # version) into account when it sees a HyperOS version code.
        prop = re.search(r"(?m)^ro\.miui\.ui\.version\.code=(\S+)$", (ROOT / "product.prop").read_text())
        self.assertIsNotNone(prop)
        self.assertNotRegex((ROOT / "product.prop").read_text(), r"(?m)^ro\.miui\.ui\.version\.name=")
        stock = os.environ.get("MONDRIAN_STOCK_FS")
        if not stock:
            self.skipTest("needs MONDRIAN_STOCK_FS (the extracted stock OS3.0.8.0)")
        build = (Path(stock) / "product/etc/build.prop").read_text(errors="replace")
        self.assertIn(f"\nro.miui.ui.version.code={prop[1]}\n", build)

    def test_permission_declaration(self):
        # In the Chinese configuration the camera declares its permissions on first start
        # through the HyperOS Security app (frameworks/base MiuiCameraRedirect sends it here)
        # and closes unless the answer is RESULT_FIRST_USER (accepted).
        app = CONFIGS / "PermissionDeclaration"
        self.assertRegex(self.device, r"(?m)^\s+MondrianPermissionDeclaration$")
        bp = (app / "Android.bp").read_text()
        self.assertIn('name: "MondrianPermissionDeclaration"', bp)
        self.assertIn("system_ext_specific: true", bp)
        self.assertIn('sdk_version: "current"', bp)
        manifest = ET.parse(app / "AndroidManifest.xml").getroot()
        package = manifest.get("package")
        self.assertNotIn("miui", package)
        activities = manifest.find("application").findall("activity")
        self.assertEqual(len(activities), 1)
        self.assertEqual(activities[0].get(ANDROID + "exported"), "true")
        filters = activities[0].findall("intent-filter")
        actions = {a.get(ANDROID + "name") for f in filters for a in f.findall("action")}
        self.assertEqual(actions, {"miui.intent.action.SYSTEM_PERMISSION_DECLARE",
                                   "miui.intent.action.SYSTEM_PERMISSION_DECLARE_NEW"})
        categories = {c.get(ANDROID + "name") for f in filters for c in f.findall("category")}
        self.assertEqual(categories, {"android.intent.category.DEFAULT"})
        name = activities[0].get(ANDROID + "name")
        src = app / "src" / Path(*package.split(".")) / f"{name.lstrip('.')}.java"
        code = src.read_text()
        for extra in ("all_purpose", "runtime_perm", "runtime_perm_desc", "show_locked"):
            self.assertIn(f'"{extra}"', code)
        self.assertIn("RESULT_ACCEPTED = RESULT_FIRST_USER", code)
        self.assertIn("RESULT_DECLINED = 666", code)
        self.assertIn("FLAG_SYSTEM", code)
        defaults = {s.get("name") for s in ET.parse(app / "res/values/strings.xml").getroot()}
        for values in sorted((app / "res").glob("values-*/strings.xml")):
            with self.subTest(values=values.parent.name):
                self.assertEqual({s.get("name") for s in ET.parse(values).getroot()}, defaults)

    def test_camera_features_are_declared(self):
        for feature in ("camera.flash-autofocus", "camera.front", "camera.full", "camera.raw"):
            self.assertRegex(self.device, rf"android\.hardware\.{re.escape(feature)}\.xml")


if __name__ == "__main__":
    unittest.main()
