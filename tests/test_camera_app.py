# SPDX-License-Identifier: Apache-2.0
"""The camera app of mondrian: MIUI Camera 5.3 of the Xiaomi 12 (cupid) instead of AOSP Camera2.

miuicamera/proprietary-files.txt pins the APK in the official cupid OTA of
miuicamera/ota-source.json; vendor/xiaomi/mondrian/miuicamera applies the smali
patches of miuicamera/patches with miuicamera/tools/patch_miuicamera.py and
installs the result, signed with the platform certificate, in system_ext/priv-app;
it overrides Camera2, and Aperture (vendor/aosp, PE_A17_PORT_APERTURE) is not
installed. device.mk adds what the app needs from the system: the vendor
libraries of its uses-native-library list (public.libraries.txt), its privileged
permissions, the hidden API allowlist and the adaptive icon overlay.
"""
import importlib.util
import json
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
APK = "product/priv-app/MiuiCamera/MiuiCamera.apk"
APK_SHA256 = "4594f26de9976d34283bdfc7986c8bc759a8c9edc9a8b395b4c644128f1dc6af"
# The resource name of the app icon in the APK.
ICON = "ic_launcher_camera_cv"
# The signature|privileged permissions of the Android 17 framework that the app
# requests (the cupid product/etc/permissions/privapp-permissions-product.xml grants
# the same ones and a MediaTek one).
PRIVILEGED = {
    "android.permission.INTERACT_ACROSS_USERS", "android.permission.LOG_COMPAT_CHANGE",
    "android.permission.READ_COMPAT_CHANGE_CONFIG", "android.permission.START_ACTIVITIES_FROM_BACKGROUND",
    "android.permission.SYSTEM_CAMERA", "android.permission.TURN_SCREEN_ON",
    "android.permission.WRITE_MEDIA_STORAGE", "android.permission.WRITE_SECURE_SETTINGS",
}
# Its uses-native-library entries that exist in the stock vendor and odm.
NATIVE_LIBRARIES = {"libSNPE.so", "libOpenCL.so", "libcdsprpc.so", "libmialgo_ai_vision.so",
                    "libmialgo_utils.so", "libxmi_slow_motion_mein.so", "libmiocr.so"}
PATCHES = ["0001-ICustomCaptureResult-add-the-readout-timestamp.patch",
           "0002-Assume-that-mod_device-is-global.patch",
           "0003-Support-third-party-galleries.patch",
           "0004-Use-android.provider.action.REVIEW.patch",
           "0005-Start-the-gallery-as-a-new-task.patch",
           "0006-Use-live-logical-display-metrics.patch"]


def _patcher():
    spec = importlib.util.spec_from_file_location("patch_miuicamera", CONFIGS / "tools/patch_miuicamera.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
        self.assertRegex(self.device, r"(?m)^\s+MiuiCamera \\$")
        # The stock OS3.0.8.0 app is gone from the device list.
        self.assertNotIn("MiuiCamera.apk", (ROOT / "proprietary-files.txt").read_text())

    def test_apk_is_pinned_in_its_own_list(self):
        lines = [line for line in (CONFIGS / "proprietary-files.txt").read_text().splitlines()
                 if line and not line.startswith("#")]
        self.assertEqual(lines, [f"{APK}|{APK_SHA256}"])
        self.assertRegex((CONFIGS / "proprietary-files.txt").read_text(), r"(?m)^# === .+ ===$")

    def test_ota_source(self):
        source = json.loads((CONFIGS / "ota-source.json").read_text())
        common = ROOT.parent / "android_device_xiaomi_sm8450-common" / "proprietary/ota-source.json"
        ota = source["ota"]
        self.assertTrue(ota["file"].startswith("cupid_global-ota_full-OS2.0.209.0.VLCMIXM-"))
        self.assertTrue(ota["urls"])
        for url in ota["urls"]:
            self.assertTrue(url.startswith("https://") and url.endswith("/" + ota["file"]), url)
        self.assertEqual(set(ota["payload_metadata"]), {"offset", "size", "sha256"})
        self.assertRegex(ota["payload_metadata"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertIsInstance(ota["size"], int)
        # Only the product image is read.
        self.assertEqual(set(source["partitions"]), {"product"})
        self.assertRegex(source["partitions"]["product"]["sha256"], r"^[0-9a-f]{64}$")
        if common.is_file():
            self.assertEqual(set(json.loads(common.read_text())["ota"]) - {"post_security_patch_level"},
                             set(ota) - {"post_security_patch_level"})

    def test_patcher_and_patches_are_soong_modules(self):
        bp = (CONFIGS / "Android.bp").read_text()
        self.assertRegex(bp, r'python_binary_host \{\n    name: "miuicamera-patcher",\n'
                             r'    main: "tools/patch_miuicamera.py",')
        self.assertRegex(bp, r'filegroup \{\n    name: "miuicamera-smali-patches",\n'
                             r'    srcs: \["patches/\*\.patch"\],')

    def test_patches_parse_and_name_smali_files(self):
        patcher = _patcher()
        self.assertEqual(sorted(p.name for p in (CONFIGS / "patches").glob("*.patch")), PATCHES)
        dexes = set()
        for name in PATCHES:
            text = (CONFIGS / "patches" / name).read_text()
            with self.subTest(patch=name):
                self.assertTrue(text.startswith("MiuiCamera: "))
                self.assertIn("\nOrigin: ", text)
                # Authorship lines are not kept: no addresses, no sign-offs.
                self.assertNotRegex(text, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}")
                self.assertNotRegex(text, r"(?mi)^(signed-off-by|from|author):")
                files = patcher.parse_patch(text, name)
                dexes |= {patcher.dex_for(target) for target, _ in files}
        self.assertEqual(dexes, {"classes.dex", "classes4.dex", "classes5.dex"})

    def test_patcher_needs_a_unique_context(self):
        patcher = _patcher()
        hunks = [("a\nb\n", "a\nc\n")]
        self.assertEqual(patcher.replace_hunks("x\na\nb\n", hunks, "t"), "x\na\nc\n")
        for text in ("a\nb\na\nb\n", "a\nd\n"):
            with self.assertRaises(patcher.PatchError):
                patcher.replace_hunks(text, hunks, "t")
        self.assertEqual(patcher.DEX_APIS[39], 28)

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
        # The app (platform_app, a core domain) may not map vendor_file: the libraries
        # carry the stock same_process_hal_file label, exactly once. The Qualcomm sm8450
        # policy (device/qcom/sepolicy_vndr/sm8450, directories of TARGET_BOARD_PLATFORM taro)
        # labels the Qualcomm ones (libOpenCL, libcdsprpc); sm8450-common
        # tools/gen_bringup_sepolicy.py writes the rest with their dependencies.
        policies = [ROOT / "sepolicy/vendor/file_contexts"]
        common = [d / "sepolicy/vendor/file_contexts" for d in (ROOT.parent / "android_device_xiaomi_sm8450-common",
                                                                ROOT.parent / "sm8450-common") if d.is_dir()]
        vndr = os.environ.get("PE_QCOM_SEPOLICY_VNDR")
        qcom = next((d for d in ([Path(vndr)] if vndr else []) + [ROOT.parents[1].parent / "qcom/sepolicy_vndr/sm8450",
                     ROOT.parent / "device_qcom_sepolicy_vndr_sm8450", ROOT / ".ci/sepolicy_vndr"]
                     if (d / "SEPolicy.mk").is_file()), None)
        qcom_dirs = ("generic/vendor/common", "qva/vendor/ssg", "qva/vendor/common", "generic/vendor/taro",
                     "qva/vendor/taro")
        if common and qcom:
            policies += common + [qcom / d / "file_contexts" for d in qcom_dirs if (qcom / d / "file_contexts").is_file()]
        labels = [line.split() for policy in policies for line in policy.read_text().splitlines()
                  if line.strip() and not line.startswith("#")]
        for lib in NATIVE_LIBRARIES:
            if lib.startswith(("libmi", "libxmi")) or len(policies) > 1:  # the rest: common tree and Qualcomm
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
        overlay = CONFIGS / "MiuiCameraOverlay"
        self.assertRegex(self.device, r"(?m)^\s+MiuiCameraOverlay$")
        bp = (overlay / "Android.bp").read_text()
        self.assertIn('name: "MiuiCameraOverlay"', bp)
        self.assertIn("system_ext_specific: true", bp)
        self.assertNotRegex(bp, r"(vendor|device_specific|soc_specific|proprietary):")
        manifest = ET.parse(overlay / "AndroidManifest.xml").getroot()
        self.assertNotIn("miui", manifest.get("package"))
        target = manifest.find("overlay")
        self.assertEqual(target.get(ANDROID + "targetPackage"), PACKAGE)
        self.assertEqual(target.get(ANDROID + "isStatic"), "true")
        self.assertEqual(manifest.find("application").get(ANDROID + "hasCode"), "false")
        drawables = {f"@drawable/{p.stem}" for p in (overlay / "res").glob("drawable/*.xml")}
        icons = {p.stem: p for p in (overlay / "res").glob("mipmap-anydpi/*.xml")}
        # The icon of the app and the HyperOS icon of its other launcher entries.
        self.assertEqual(set(icons), {ICON, "ic_launcher_camera"})
        for path in (overlay / "res").glob("mipmap-*/*.xml"):
            with self.subTest(icon=str(path.relative_to(overlay))):
                root = ET.parse(path).getroot()
                self.assertEqual(root.tag, "adaptive-icon")
                layers = {e.tag: e.get(ANDROID + "drawable") for e in root}
                self.assertEqual(set(layers), {"background", "foreground", "monochrome"})
                self.assertLessEqual(set(layers.values()), drawables)

    def test_icon_overlay_names_the_app_icon(self):
        apk = Path(os.environ.get("MIUICAMERA_APK", "/nonexistent"))
        if not apk.is_file():
            self.skipTest("needs MIUICAMERA_APK (the pinned MIUI Camera 5.3 APK)")
        with zipfile.ZipFile(apk) as z:
            arsc, axml = z.read("resources.arsc"), z.read("AndroidManifest.xml")
        icon = _application_icon(axml)
        kind, name, overlayable = _resource(arsc, icon)
        self.assertEqual((kind, name), ("mipmap", ICON))
        # No <overlayable> at all: a preinstalled overlay may replace any resource.
        self.assertFalse(overlayable)
        off, chunks = struct.unpack_from("<H", arsc, 2)[0], []
        while off < len(arsc):
            kind, header, size = struct.unpack_from("<HHI", arsc, off)
            p = off + header
            while kind == 0x0200 and p < off + size:
                chunks.append(struct.unpack_from("<H", arsc, p)[0])
                p += struct.unpack_from("<I", arsc, p + 4)[0]
            off += size
        self.assertIn(0x0201, chunks)
        self.assertNotIn(0x0204, chunks)

    def test_global_configuration(self):
        product = (ROOT / "product.prop").read_text()
        self.assertRegex(product, r"(?m)^ro\.product\.mod_device=mondrian_global$")
        self.assertRegex(product, r"(?m)^ro\.com\.google\.lens\.oem_camera_package=com\.android\.camera$")
        self.assertRegex(product, r"(?m)^ro\.miui\.notch=1$")
        # The HyperOS version of the stock camera is not claimed.
        self.assertNotRegex(product, r"(?m)^ro\.(miui\.ui|mi\.os)\.version\.")
        # In product.prop (loaded by init), as in the stock system/build.prop: its label is a
        # system property that vendor_init, which loads vendor.prop, may not set.
        self.assertRegex(product, r"(?m)^persist\.vendor\.camera\.privapp\.list=com\.android\.camera$")
        self.assertNotIn("persist.vendor.camera.privapp.list", (ROOT / "vendor.prop").read_text())

    def test_stock_camera_workarounds_are_gone(self):
        for gone in ("MiuiCameraIconOverlay", "PermissionDeclaration"):
            self.assertFalse((CONFIGS / gone).exists(), gone)
            self.assertNotIn(gone, self.device)
        self.assertFalse((ROOT / "sepolicy/system_ext/private/priv_app.te").exists())

    def test_camera_features_are_declared(self):
        for feature in ("camera.flash-autofocus", "camera.front", "camera.full", "camera.raw"):
            self.assertRegex(self.device, rf"android\.hardware\.{re.escape(feature)}\.xml")


if __name__ == "__main__":
    unittest.main()
