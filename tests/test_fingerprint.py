# SPDX-License-Identifier: Apache-2.0
"""Fingerprint under the display. Android 17 only takes AIDL fingerprint HALs, and
without one the framework has no sensor (Settings falls back to a rear sensor). The
AIDL HAL of fingerprint/ reports the Goodix sensor under the display and drives the
stock mfp-daemon (fingerprint HIDL 2.1 + IXiaomiFingerprint::extCmd): extCmd 4 tells
the FodEngine of the daemon the fingerprint state, without which it logs "skip enable
lhbm as fingerprint is idle"; Touch_Fod_Enable (ioctl 0x5400 {0, 10, value} on
/dev/xiaomi-touch) makes the touch driver report the finger in fod_press_status, also
with the panel off. The sensors sub-HAL of sensors/ turns that node into the UDFPS
sensor SystemUI wakes from doze on (screen-off unlock)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FP = ROOT / "fingerprint"
HAL = "android.hardware.biometrics.fingerprint-service.mondrian"


def read(path):
    return (ROOT / path).read_text()


class FingerprintHalTest(unittest.TestCase):
    def test_hal_is_built_installed_and_declared(self):
        bp = (FP / "Android.bp").read_text()
        self.assertIn(f'name: "{HAL}"', bp)
        self.assertIn("vendor: true", bp)
        self.assertIn('relative_install_path: "hw"', bp)
        for lib in ("android.hardware.biometrics.fingerprint-V5-ndk",
                    "android.hardware.biometrics.common-V4-ndk",
                    "android.hardware.keymaster-V4-ndk",
                    "android.hardware.biometrics.fingerprint@2.1",
                    "android.hardware.biometrics.common.thread"):
            self.assertIn(f'"{lib}"', bp)
        for src in re.findall(r'"(\w+\.cpp)"', bp):
            self.assertTrue((FP / src).is_file(), src)
        self.assertIn(f"    {HAL} \\\n", read("device.mk"))

        rc = (FP / f"{HAL}.rc").read_text()
        self.assertIn(f"service vendor.fingerprint-mondrian /vendor/bin/hw/{HAL}", rc)
        self.assertRegex(rc, r"\n\s+user system\n")
        self.assertIn("interface aidl android.hardware.biometrics.fingerprint.IFingerprint/default", rc)

        xml = (FP / f"{HAL}.xml").read_text()
        self.assertIn("<name>android.hardware.biometrics.fingerprint</name>", xml)
        self.assertIn("<version>5</version>", xml)
        self.assertIn("<fqname>IFingerprint/default</fqname>", xml)

    def test_colleague_helper_is_gone(self):
        self.assertFalse((ROOT / "fod").exists())
        self.assertFalse((ROOT / "rootdir/etc/init/vendor.xiaomi-touch-fod.rc").exists())
        self.assertNotIn("xiaomi-touch-fod", read("device.mk"))

    def test_sensor_props(self):
        src = (FP / "Fingerprint.cpp").read_text()
        self.assertIn("FingerprintSensorType::UNDER_DISPLAY_OPTICAL", src)
        self.assertIn("SensorStrength::STRONG", src)
        self.assertIn("props.halControlsIllumination = true;", src)
        self.assertIn("props.halHandlesDisplayTouches = false;", src)
        self.assertIn("props.supportsDetectInteraction = true;", src)
        self.assertIn("SensorLocationData::underDisplayLocation", src)
        # The place of the sensor comes from the stock props; the defaults are their values.
        prop = read("vendor.prop")
        x, y = re.search(r"persist\.vendor\.sys\.fp\.fod\.location\.X_Y=(\d+),(\d+)", prop).groups()
        w, h = re.search(r"persist\.vendor\.sys\.fp\.fod\.size\.width_height=(\d+),(\d+)", prop).groups()
        self.assertIn('"persist.vendor.sys.fp.fod.location.X_Y"', src)
        self.assertIn('"persist.vendor.sys.fp.fod.size.width_height"', src)
        self.assertIn(f"kDefaultLeft = {x};", src)
        self.assertIn(f"kDefaultTop = {y};", src)
        self.assertEqual(w, h)
        self.assertIn(f"kDefaultSize = {w};", src)

    def test_daemon_extension_and_fod_engine_states(self):
        daemon = (FP / "MfpDaemon.cpp").read_text()
        self.assertIn('"vendor.xiaomi.hardware.fingerprintextension@1.0::IXiaomiFingerprint"', daemon)
        self.assertIn("kExtCmdTransaction = 1;", daemon)
        header = (FP / "MfpDaemon.h").read_text()
        for name, value in (("kFingerprintState", 4), ("kEnrollStart", 1), ("kEnrollStop", 2),
                            ("kAuthStart", 3), ("kAuthStop", 4)):
            self.assertIn(f"constexpr int32_t {name} = {value};", header)
        session = (FP / "Session.cpp").read_text()
        # A detection authenticates as well: the detect state (7) of the FodEngine does not
        # light the panel under the finger.
        self.assertIn("op == Op::kEnroll ? ext::kEnrollStart : ext::kAuthStart", session)
        self.assertIn("op == Op::kEnroll ? ext::kEnrollStop : ext::kAuthStop", session)
        self.assertIn('StringPrintf("/data/vendor_de/%d/fpdata", userId)', session)

    def test_touch_fod_mode(self):
        src = (FP / "FodTouch.cpp").read_text()
        self.assertIn('"/dev/xiaomi-touch"', src)
        self.assertIn("_IO('T', 0)", src)
        self.assertIn("kTouchFodEnable = 10;", src)
        # xiaomi_touch copies 1024 bytes from the argument.
        self.assertIn("kIoctlBufferWords = 1024 / sizeof(int32_t);", src)
        self.assertIn("{kTouchId, kTouchFodEnable, enabled ? 1 : 0}", src)
        self.assertEqual(hex(ord("T") << 8), "0x5400")

    def test_fod_mode_follows_the_screen_off_unlock_setting(self):
        # mfp-daemon captures as soon as the touch driver reports a finger, so with the
        # screen fully off the FOD mode is what "Unlock with screen off" has to gate. Without
        # UI over the sensor (NO_UI, AOD) only the operation context counts: SystemUI sets
        # isHardwareIgnoringTouches there when the screen is off and the setting is off.
        session = (FP / "Session.cpp").read_text()
        body = session[session.index("void Session::updateFodTouch()"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("mDisplayState == DisplayState::NO_UI", body)
        self.assertIn("mDisplayState == DisplayState::AOD || mIsAod", body)
        self.assertIn(
            "noUi ? mHardwareIgnoringTouches : (mIgnoreDisplayTouches || mHardwareIgnoringTouches)",
            body)
        self.assertIn("mFodTouch->set(!mClosed && isCapture(mOp) && !ignoring);", body)
        self.assertNotIn("|| noUi)", body)
        self.assertIn(".isHardwareIgnoringTouches;", session)
        # Both the context of the operation and its changes reach the touch driver.
        self.assertRegex(session, r"onContextChanged\(const OperationContext& context\) \{\n"
                                  r"    setContext\(context\);")

    def test_lockout(self):
        src = (FP / "LockoutTracker.h").read_text()
        self.assertIn("kFailuresForTimed = 5;", src)
        self.assertIn("kFailuresForPermanent = 20;", src)
        self.assertIn("kTimedMs = 30 * 1000;", src)


class UdfpsSensorTest(unittest.TestCase):
    def test_sub_hal_is_built_and_loaded_after_the_stock_ones(self):
        bp = read("sensors/Android.bp")
        self.assertIn('name: "sensors.mondrian.udfps"', bp)
        self.assertIn('"android.hardware.sensors@2.X-multihal.header"', bp)
        self.assertEqual(read("sensors/hals.conf").splitlines(),
                         ["sensors.ssc.so", "sensors.touch.detect.so", "sensors.mondrian.udfps.so"])
        mk = read("device.mk")
        self.assertIn("    sensors.mondrian.udfps\n", mk)
        self.assertIn("sensors/hals.conf:$(TARGET_COPY_OUT_VENDOR)/etc/sensors/hals.conf", mk)
        # The stock hals.conf is no longer extracted.
        self.assertNotIn("vendor/etc/sensors/hals.conf", read("proprietary-files.txt"))

    def test_sensor(self):
        src = read("sensors/UdfpsSubHal.cpp")
        self.assertIn('"/sys/class/touch/touch_dev/fod_press_status"', src)
        self.assertIn("SensorFlagBits::WAKE_UP", src)
        self.assertIn("SensorFlagBits::ONE_SHOT_MODE", src)
        self.assertIn("info.minDelay = -1;", src)
        self.assertIn("*version = SUB_HAL_2_1_VERSION;", src)
        self.assertIn("POLLPRI", src)


class FingerprintSepolicyTest(unittest.TestCase):
    def test_contexts(self):
        fc = read("sepolicy/source/file_contexts")
        self.assertRegex(fc, r"(?m)^/dev/xiaomi-touch\s+u:object_r:touchfeature_device:s0$")
        self.assertIn(r"/bin/hw/android\.hardware\.biometrics\.fingerprint-service\.mondrian "
                      "u:object_r:hal_fingerprint_mondrian_exec:s0", fc)
        self.assertNotIn("xiaomi-touch-fod", fc)
        genfs = read("sepolicy/source/genfs_contexts")
        self.assertIn("genfscon sysfs /devices/virtual/touch/touch_dev/fod_press_status "
                      "u:object_r:sysfs_tp_fodstatus:s0", genfs)
        self.assertIn("BOARD_VENDOR_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/source", read("BoardConfig.mk"))

    def test_rules(self):
        hal = read("sepolicy/vendor/hal_fingerprint_mondrian.te")
        self.assertIn("hal_server_domain(hal_fingerprint_mondrian, hal_fingerprint)", hal)
        self.assertIn("init_daemon_domain(hal_fingerprint_mondrian)", hal)
        self.assertIn("allow hal_fingerprint_mondrian vendor_hal_fingerprint_hwservice_xiaomi:hwservice_manager find;", hal)
        self.assertIn("binder_call(hal_fingerprint_mondrian, vendor_mfp-daemon)", hal)
        self.assertIn("binder_call(vendor_mfp-daemon, hal_fingerprint_mondrian)", hal)
        self.assertIn("allowxperm hal_fingerprint_mondrian touchfeature_device:chr_file ioctl 0x5400;", hal)
        self.assertIn("allow touchreport touchfeature_device:chr_file rw_file_perms;",
                      read("sepolicy/vendor/touchreport.te"))
        touch = read("sepolicy/vendor/xiaomi_touch.te")
        for domain in ("vendor_mfp-daemon", "hal_sensors_default"):
            self.assertIn(f"allow {domain} sysfs_tp_fodstatus:file r_file_perms;", touch)
        self.assertFalse((ROOT / "sepolicy/vendor/xiaomi_touch_fod.te").exists())


if __name__ == "__main__":
    unittest.main()


class FingerprintIconTest(unittest.TestCase):
    # The panel of mondrian: 1440 x 3200 pixels, 69.5 x 154.5 mm (the physical
    # dimensions of the panel in its device tree)
    PANEL_PX = (1440, 3200)
    PANEL_UM = (69500, 154500)
    SENSOR_PX = 248  # persist.vendor.sys.fp.fod.size.width_height
    ICON_UM = 6000  # udfps_icon_size of SystemUI

    def test_pixel_pitch_sizes_the_icon_inside_the_sensor(self):
        dimens = read("overlay/SystemUIResMondrian/res/values/dimens.xml")
        m = re.search(r'<item name="pixel_pitch" format="float" type="dimen">([\d.]+)</item>', dimens)
        self.assertIsNotNone(m, "without pixel_pitch SystemUI draws the icon thousands of pixels wide")
        pitch = float(m.group(1))
        for px, um in zip(self.PANEL_PX, self.PANEL_UM):
            self.assertAlmostEqual(pitch, um / px, delta=0.05)
        icon = int(self.ICON_UM / pitch)
        # As UdfpsOverlayInteractor: the padding around the icon in the sensor
        padding = (self.SENSOR_PX - icon) // 2
        self.assertGreater(icon, 0)
        self.assertGreater(padding, 0)
        self.assertEqual((icon, padding), (124, 62))

    def test_sensor_ring_with_the_screen_off_unlock(self):
        # The ring shows with the screen off only where the sensor unlocks from there: the
        # long-press sensor of the sub-HAL and screen-off unlock on by default
        sysui = read("overlay/SystemUIResMondrian/res/values/config.xml")
        self.assertIn('<bool name="config_udfpsSensorRing">true</bool>', sysui)
        fw = read("overlay/FrameworksResMondrian/res/values/config.xml")
        self.assertIn('<bool name="config_screen_off_udfps_enabled">true</bool>', fw)
        self.assertIn('<bool name="config_screen_off_udfps_default_on">true</bool>', fw)
        self.assertIn(
            '<string name="config_dozeUdfpsLongPressSensorType" translatable="false">'
            "org.pixelexperience.sensor.udfps</string>", fw)

