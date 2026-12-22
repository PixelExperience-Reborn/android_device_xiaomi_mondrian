"""VINTF of mondrian: the stock camera provider, the camera services the
CHI override registers and the services of the MIUI camera HAL extension
(camera.xiaomi.so), and the stock Dolby services (the Dolby media service,
the Dolby Vision Codec2 store, the OMX service of the Dolby audio decoders),
checked with the rules of sm8450-common's VINTF test (FCM level 7, the
framework matrix extension, servers in the lists)."""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sibling(*names):
    """A sibling tree: next to this one (device/xiaomi/* in the source tree,
    android_device_xiaomi_* side by side) or in .ci/ (checked out by CI)."""
    for base in (ROOT.parent, ROOT / ".ci"):
        for name in names:
            if (base / name).is_dir():
                return base / name
    return None


COMMON = sibling("sm8450-common", "android_device_xiaomi_sm8450-common")
if COMMON is None:
    raise unittest.SkipTest("needs the sm8450-common tree next to this one or in .ci/")
_spec = importlib.util.spec_from_file_location("sm8450_vintf", COMMON / "tests/test_vintf.py")
common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(common)

SERVERS = {
    "android.hardware.camera.provider": ["vendor/bin/hw/vendor.qti.camera.provider@2.7-service_64",
                                         "vendor/lib64/hw/camera.qcom.so"],
    "vendor.qti.hardware.camera.aon": [
        "vendor/lib64/hw/com.qti.chi.override.so",
        "vendor/lib64/vendor.qti.hardware.camera.aon@1.0-service-impl.so"],
    "vendor.qti.hardware.camera.postproc": [
        "vendor/lib64/hw/com.qti.chi.override.so",
        "vendor/lib64/vendor.qti.hardware.camera.postproc@1.0-service-impl.so"],
    # Registered by the MIUI camera HAL extension (ro.hardware.camera=xiaomi)
    # inside the camera provider.
    "vendor.xiaomi.hardware.bgservice": [
        "vendor/bin/hw/vendor.qti.camera.provider@2.7-service_64", "vendor/lib64/hw/camera.xiaomi.so",
        "vendor/lib64/vendor.xiaomi.hardware.bgservice@1.0-impl.so"],
    "vendor.xiaomi.hardware.campostproc": [
        "vendor/bin/hw/vendor.qti.camera.provider@2.7-service_64", "vendor/lib64/hw/camera.xiaomi.so",
        "vendor/lib64/vendor.xiaomi.hardware.campostproc@1.0-service-impl.so"],
    # IComponentStore/dolby; IComponentStore/default is sm8450-common's.
    "android.hardware.media.c2": ["vendor/bin/hw/dolbycodec2", "vendor/lib/c2.dolby.store.so"],
    # The AOSP OMX service (BUILT) with the Dolby OMX plugin.
    "android.hardware.media.omx": ["vendor/lib/libstagefrightdolby.so"],
    "vendor.dolby.hardware.dms": ["vendor/bin/hw/vendor.dolby.hardware.dms@2.0-service",
                                  "vendor/lib64/vendor.dolby.hardware.dms@2.0-impl.so"],
    # IVibrator/vibratorfeature, the stock HyperOS vibrator HAL.
    "android.hardware.vibrator": ["vendor/bin/hw/vendor.xiaomi.hardware.vibratorfeature.service",
                                  "vendor/lib64/vendor.hardware.vibratorfeature.IVibratorExt-V1-ndk_platform.so"],
}
# Declared HALs whose service is built from AOSP 17 (PRODUCT_PACKAGES of device.mk).
BUILT = {
    "android.hardware.media.omx": ["android.hardware.media.omx@1.0-service"],
}


class MondrianVintfTest(common.VintfTest):
    MANIFEST = ROOT / "vintf/manifest.xml"
    FCM = ROOT / "vintf/framework_compatibility_matrix.xml"

    def setUp(self):
        # The servers are looked up in both lists: this tree is the device one.
        common.DEVICE = ROOT
        super().setUp()
        common.SERVERS.update(SERVERS)
        _, common_instances = common.manifest_instances(common.VintfTest.MANIFEST)
        self.all_instances = self.instances + common_instances

    # Declared by the VINTF fragment of a HAL built from source, not by
    # vintf/manifest.xml: the NXP extension of android.hardware.nfc-service.nxp
    # (hardware/nxp/nfc, aidl/1.0/nfc-service-nxp.xml). The build's VINTF check
    # needs it in the framework matrix.
    FROM_FRAGMENTS = {("aidl", "vendor.nxp.nxpnfc_aidl", "INxpNfc", "default")}
    # The Dolby Vision store keeps its stock instance name, which the AOSP
    # matrices do not accept (as the stock system matrix of OS3.0.8.0 does).
    # So does the HyperOS vibrator HAL ("vibratorfeature"; the AOSP matrices accept "default").
    ANDROID_EXTENSIONS = frozenset({("hidl", "android.hardware.media.c2", "IComponentStore", "dolby"),
                                    ("aidl", "android.hardware.vibrator", "IVibrator", "vibratorfeature")})

    # The vendor.xiaomi services sm8450-common leaves out that mondrian declares:
    # those of the MIUI camera HAL extension, which the HyperOS camera app uses.
    MIUI_CAMERA = frozenset({"vendor.xiaomi.hardware.bgservice", "vendor.xiaomi.hardware.campostproc"})
    # The vibrator HAL sm8450-common leaves to the device: the stock HyperOS one here.
    HYPEROS_VIBRATOR = ("aidl", "android.hardware.vibrator", "IVibrator", "vibratorfeature")

    def test_left_out_stays_out(self):
        instances = self.instances
        try:
            self.instances = [i for i in instances if i[1] not in self.MIUI_CAMERA
                              and (i[0], i[1], i[3], i[4]) != self.HYPEROS_VIBRATOR]
            super().test_left_out_stays_out()
        finally:
            self.instances = instances
        self.assertEqual({i[1] for i in instances if i[1] in self.MIUI_CAMERA}, self.MIUI_CAMERA)

    def test_vibrator_is_the_hyperos_hal(self):
        # Only the stock instance: a "default" one would be taken first by the framework.
        vibrators = {(f, i, x) for f, n, _, i, x in self.all_instances if n == "android.hardware.vibrator"}
        self.assertEqual(vibrators, {("aidl", "IVibrator", "vibratorfeature")})
        device = (ROOT / "device.mk").read_text()
        rc = "rootdir/etc/init/vendor.xiaomi.hardware.vibratorfeature.service.rc"
        self.assertIn(f"device/xiaomi/mondrian/{rc}:$(TARGET_COPY_OUT_VENDOR)/etc/init/", device)
        self.assertRegex((ROOT / rc).read_text(),
                         r"(?m)^service \S+ /vendor/bin/hw/vendor\.xiaomi\.hardware\.vibratorfeature\.service$")
        self.assertIn("android.hardware.vibrator.IVibrator/vibratorfeature u:object_r:hal_vibrator_service:s0",
                      (ROOT / "sepolicy/vendor/service_contexts").read_text())
        self.assertIn(r"vendor\.xiaomi\.hardware\.vibratorfeature\.service    u:object_r:hal_vibrator_default_exec:s0",
                      (ROOT / "sepolicy/vendor/file_contexts").read_text())
        # /mnt/vendor/persist/haptics: vendor_persist_haptics_file of the Qualcomm policy (stock label).
        self.assertIn("vendor_persist_haptics_file:dir r_dir_perms",
                      (ROOT / "sepolicy/vendor/hal_vibrator_hyperos.te").read_text())

    def test_framework_matrix_extension_matches_the_manifest(self):
        declared = {(f, n, i, x) for f, n, _, i, x in self.instances
                    if not n.startswith("android.") or (f, n, i, x) in self.ANDROID_EXTENSIONS}
        in_fcm = {(f, n, i, x) for f, n, i, _, xs in self.fcm for x in xs}
        self.assertEqual(declared | self.FROM_FRAGMENTS, in_fcm)
        fragment_names = {n for _, n, _, _ in self.FROM_FRAGMENTS}
        for fmt, name, interface, versions, instances in self.fcm:
            if name.startswith("android."):
                self.assertTrue({(fmt, name, interface, x) for x in instances} <= self.ANDROID_EXTENSIONS, name)
            if name in fragment_names:
                continue
            for v in versions:
                ver = common.version_range(v, fmt)
                self.assertEqual(ver[1], ver[2], (name, v))
                self.assertIn((fmt, name, (ver[0], ver[1])),
                              {(f, n, vv) for f, n, vv, _, _ in self.instances})

    def test_no_duplicate_instances(self):
        self.assertEqual(len(self.all_instances), len(set(self.all_instances)))

    def test_camera_provider_is_legacy_1_only(self):
        cams = [i for i in self.instances if i[1] == "android.hardware.camera.provider"]
        self.assertEqual(cams, [("hidl", "android.hardware.camera.provider", (2, 7),
                                 "ICameraProvider", "legacy/1")])

    def test_device_matrix_has_no_vendor_ndk(self):
        self.skipTest("the device matrix is sm8450-common's")

    def test_aosp_built_servers_are_in_the_product(self):
        device = (ROOT / "device.mk").read_text()
        for name in {n for _, n, _, _, _ in self.instances} & set(BUILT):
            for module in BUILT[name]:
                self.assertRegex(device, rf"(?m)^\s+{re.escape(module)}( \\)?$", (name, module))

    def test_dolby_vision_store_is_the_stock_service(self):
        # The stock rc starts dolbycodec2, which registers IComponentStore/dolby.
        self.assertIn(("hidl", "android.hardware.media.c2", (1, 0), "IComponentStore", "dolby"),
                      self.instances)
        self.assertIn("vendor/etc/init/vendor.dolby.media.c2@1.0-service.rc", self.listed)
        self.assertIn("vendor/etc/init/vendor.dolby.hardware.dms@2.0-service.rc", self.listed)

    def test_board_wiring(self):
        board = (ROOT / "BoardConfig.mk").read_text()
        self.assertIn("DEVICE_MANIFEST_FILE += $(DEVICE_PATH)/vintf/manifest.xml", board)
        self.assertIn("DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += "
                      "$(DEVICE_PATH)/vintf/framework_compatibility_matrix.xml", board)

    def test_kernel_is_kept_and_uffd_gc_is_explicit(self):
        self.skipTest("set in sm8450-common")


if __name__ == "__main__":
    unittest.main()
