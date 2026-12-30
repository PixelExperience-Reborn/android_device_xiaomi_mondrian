"""vendor.prop and the hardware features of mondrian.

The properties come from the stock OS3.0.8.0.VMNCNXM vendor/build.prop:
the fingerprint under the display (FOD), the M11A panel for SurfaceFlinger
and the Dalvik heap. The platform ones live in sm8450-common.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANEL = (1440, 3200)
# Stock FOD: top-left corner and size of the sensor area, in panel pixels.
FOD_XY = (596, 2758)
FOD_SIZE = (248, 248)


def read_props(name):
    props = {}
    for line in (ROOT / name).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, sep, value = line.partition("=")
            assert sep and key not in props, line
            props[key] = value
    return props


class PropertiesTest(unittest.TestCase):
    def setUp(self):
        self.props = read_props("vendor.prop")

    def test_fod_area_is_the_stock_one_and_on_the_panel(self):
        xy = tuple(map(int, self.props["persist.vendor.sys.fp.fod.location.X_Y"].split(",")))
        size = tuple(map(int, self.props["persist.vendor.sys.fp.fod.size.width_height"].split(",")))
        self.assertEqual(xy, FOD_XY)
        self.assertEqual(size, FOD_SIZE)
        self.assertLessEqual(xy[0] + size[0], PANEL[0])
        self.assertLessEqual(xy[1] + size[1], PANEL[1])
        # The sensor is centred horizontally on the panel.
        self.assertEqual(xy[0] + size[0] // 2, PANEL[0] // 2)
        self.assertEqual(self.props["ro.hardware.fp.fod"], "true")

    def test_surfaceflinger_does_not_skip_frames_on_the_command_mode_panel(self):
        # As the stock product/etc/build.prop: with the previous present fence still
        # pending, SurfaceFlinger keeps composing instead of skipping the frame
        self.assertEqual(read_props("product.prop").get("debug.sf.disable_backpressure"), "1")
        self.assertNotIn("debug.sf.disable_backpressure", self.props)

    def test_surfaceflinger_latches_a_frame_the_gpu_is_still_drawing(self):
        # The stock pair (latch_unsignaled=1, auto_latch_unsignaled=0) means "always" to
        # the Qualcomm SurfaceFlinger, but "never" to the one of Android 17, which reads
        # only auto_latch_unsignaled.
        self.assertEqual(self.props.get("debug.sf.auto_latch_unsignaled"), "1")
        self.assertNotIn("debug.sf.latch_unsignaled", self.props)

    def test_build_identity_is_the_stock_one(self):
        product = read_props("product.prop")
        self.assertEqual(product["ro.build.fingerprint"],
                         "Redmi/mondrian/mondrian:15/AQ3A.250226.002/OS3.0.8.0.VMNCNXM:user/release-keys")
        self.assertEqual(product["ro.product.name"], "mondrian")
        for partition in ("bootimage", "odm", "system_ext", "vendor", "vendor_dlkm"):
            self.assertEqual(product[f"ro.product.{partition}.name"], "mondrian")
        # The build system writes these two itself; a second value fails the build.
        self.assertNotIn("ro.product.product.name", product)
        self.assertNotIn("ro.product.system.name", product)
        self.assertIn("\nPRODUCT_SYSTEM_NAME := mondrian\n", (ROOT / "aosp_mondrian.mk").read_text())
        # Expanded late (=, not :=): the versions and the tags are defined after BoardConfig.mk.
        self.assertIn("\nBUILD_FINGERPRINT = $(PRODUCT_BRAND)/$(PRODUCT_SYSTEM_NAME)/$(TARGET_DEVICE):"
                      "$(PLATFORM_VERSION)/$(BUILD_ID)/$(BUILD_NUMBER_FROM_FILE):"
                      "$(TARGET_BUILD_VARIANT)/$(BUILD_VERSION_TAGS)\n",
                      (ROOT / "BoardConfig.mk").read_text())
        # Android recognizes an update by the fingerprints of the partitions, which have to
        # differ from build to build: none of them is set here.
        for key in [*product, *self.props]:
            self.assertNotRegex(key, r"^ro\.[a-z_]+\.build\.fingerprint$")

    def test_memory_watermarks_are_the_stock_ones_of_mondrian(self):
        # The stock post_boot script sets 36 for ro.product.name mondrian only and 1
        # for any other name; the rc sets the stock value after the script.
        stock = (ROOT.parent / "proprietary_vendor_xiaomi_sm8450-common" / "proprietary" /
                 "vendor/bin/init.kernel.post_boot.sh")
        if stock.exists():
            self.assertRegex(stock.read_text(),
                             r'"mondrian"\)\n\s*echo 36 > /proc/sys/vm/watermark_scale_factor')
        rc = (ROOT / "rootdir/etc/init/init.mondrian.memory.rc").read_text()
        self.assertIn("on property:vendor.post_boot.parsed=1\n"
                      "    write /proc/sys/vm/watermark_scale_factor 36\n", rc)
        self.assertIn("rootdir/etc/init/init.mondrian.memory.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/",
                      (ROOT / "device.mk").read_text())

    def test_only_device_properties(self):
        for key in self.props:
            self.assertRegex(key, r"^(ro\.hardware\.fp\.|persist\.vendor\.sys\.fp\.|"
                                  r"ro\.surface_flinger\.|debug\.sf\.|dalvik\.vm\.heap|"
                                  r"ro\.vendor\.audio\.spk\.stereo$|"
                                  r"persist\.vendor\.audio\.voicecall\.speaker\.stereo$|"
                                  r"ro\.vendor\.audio\.dolby\.dax\.support$|"
                                  r"ro\.hardware\.camera$|persist\.vendor\.camera\.privapp\.list$|"
                                  r"ro\.media\.xml_variant\.profiles$)")

    def test_camera_provider_loads_the_xiaomi_hal_module(self):
        # camera.xiaomi.so wraps camera.qcom.so and runs the MIUI camera engine;
        # the stock value.
        self.assertEqual(self.props["ro.hardware.camera"], "xiaomi")

    def test_camcorder_profiles_of_the_soc(self):
        # frameworks/av MediaProfiles reads media_profiles<variant>.xml; the cape
        # file of the stock vendor has the 4K profiles, V1_0 stops at 1080p.
        self.assertEqual(self.props["ro.media.xml_variant.profiles"], "_cape")
        common = (ROOT.parent / "sm8450-common" / "proprietary-files.txt")
        if not common.exists():
            common = ROOT.parent / "android_device_xiaomi_sm8450-common" / "proprietary-files.txt"
        if common.exists():
            self.assertRegex(common.read_text(), r"(?m)^vendor/etc/media_profiles_cape\.xml\b")

    def test_dolby_dax_is_announced(self):
        # Read by the OMXStore of frameworks/av (the Dolby OMX plugin) and by
        # the control app; the stock value.
        self.assertEqual(self.props["ro.vendor.audio.dolby.dax.support"], "true")

    def test_board_config_appends_after_common(self):
        board = (ROOT / "BoardConfig.mk").read_text()
        include = board.index("include device/xiaomi/sm8450-common/BoardConfigCommon.mk")
        append = board.index("TARGET_VENDOR_PROP += $(DEVICE_PATH)/vendor.prop")
        self.assertLess(include, append)


class FeaturesTest(unittest.TestCase):
    def test_camera_and_sensor_features(self):
        device = (ROOT / "device.mk").read_text()
        copies = dict((dst, src) for src, dst in re.findall(
            r"frameworks/native/data/etc/([\w.\-]+\.xml):"
            r"\$\(TARGET_COPY_OUT_VENDOR\)/etc/permissions/([\w.\-]+\.xml)", device))
        for feature in ("camera.flash-autofocus", "camera.front", "camera.full", "camera.raw",
                        "sensor.accelerometer", "sensor.compass", "sensor.gyroscope",
                        "sensor.light", "sensor.proximity", "sensor.stepcounter",
                        "sensor.stepdetector"):
            name = f"android.hardware.{feature}.xml"
            self.assertEqual(copies.get(name), name)

    def test_consumer_ir_ships_with_its_hal(self):
        # ConsumerIrService stops system_server on the feature without the HAL
        # and on the declared HAL without the feature.
        device = (ROOT / "device.mk").read_text()
        name = "android.hardware.consumerir.xml"
        self.assertIn(f"frameworks/native/data/etc/{name}:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/{name}",
                      device)
        self.assertRegex(device, r"PRODUCT_PACKAGES \+= \\\n    android\.hardware\.ir-service\.xiaomi\n")


if __name__ == "__main__":
    unittest.main()
