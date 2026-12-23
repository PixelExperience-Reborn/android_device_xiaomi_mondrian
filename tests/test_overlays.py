# SPDX-License-Identifier: Apache-2.0
"""Runtime resource overlays of mondrian (overlay/, odm), checked with the
rules of sm8450-common's overlay test, plus the values of the device: the
1440x3200 panel, automatic brightness, the power profile and both models
(Redmi K60 in China, POCO F5 Pro elsewhere, chosen by ro.boot.hwc)."""
import importlib.util
import re
import unittest
import xml.etree.ElementTree as ET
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
_spec = importlib.util.spec_from_file_location("sm8450_overlays", COMMON / "tests/test_overlays.py")
common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(common)

FRAMEWORKS = ROOT / "overlay/FrameworksResMondrian/res"


def value(path, name):
    for element in ET.parse(path).getroot():
        if element.get("name") == name:
            items = element.findall("item")
            return [i.text for i in items] if len(element) else element.text
    raise KeyError(name)


class MondrianOverlayTest(unittest.TestCase):
    def test_device_overlays(self):
        found = common.check_tree(self, ROOT, "device_specific", ROOT / "device.mk", 700, 800)
        self.assertEqual(set(found), {
            "FrameworksResMondrian", "FrameworksResMondrianGlobal", "SettingsProviderResMondrian",
            "SettingsProviderResMondrianCN", "SettingsResMondrian", "SystemUIResMondrian",
            "ScreenResolutionResMondrian", "WifiResMondrian", "WifiResMondrianCN"})
        # Region overlays apply over the default ones.
        for name, region in [("FrameworksResMondrianGlobal", "GL"), ("SettingsProviderResMondrianCN", "CN"),
                             ("WifiResMondrianCN", "CN")]:
            attrs = found[name][1]
            self.assertEqual(attrs["requiredSystemPropertyValue"], region)
            base = found[name.replace("Global", "").replace("CN", "")][1]
            self.assertGreater(int(attrs["priority"]), int(base["priority"]))
            self.assertEqual(attrs["targetPackage"], base["targetPackage"])

    def test_brightness_range(self):
        config = FRAMEWORKS / "values/config.xml"
        low, high, default, dim = (float(value(config, f"config_screenBrightness{n}Float"))
                                   for n in ("SettingMinimum", "SettingMaximum", "SettingDefault", "Dim"))
        self.assertTrue(0 < low <= default <= high <= 1.0)
        self.assertTrue(0 < dim <= default)

    def test_automatic_brightness_curve(self):
        # Simple mapping strategy: N lux levels, N + 1 backlight values in 1..255
        # (BrightnessSynchronizer), lux strictly and backlight weakly increasing.
        config = FRAMEWORKS / "values/config.xml"
        lux = [int(v) for v in value(config, "config_autoBrightnessLevels")]
        backlight = [int(v) for v in value(config, "config_autoBrightnessLcdBacklightValues")]
        self.assertEqual(len(backlight), len(lux) + 1)
        self.assertEqual(lux, sorted(set(lux)))
        self.assertEqual(backlight, sorted(backlight))
        self.assertTrue(1 <= backlight[0] and backlight[-1] == 255)
        levels = [int(v) for v in value(config, "config_ambientThresholdLevels")]
        for name in ("config_ambientBrighteningThresholds", "config_ambientDarkeningThresholds"):
            self.assertEqual(len(value(config, name)), len(levels) + 1, name)

    def test_panel_geometry(self):
        config = FRAMEWORKS / "values/config.xml"
        cutout = value(config, "config_mainBuiltInDisplayCutout")
        self.assertRegex(cutout, r"^M 0,0 H -\d+ V \d+ H \d+ V 0 H 0 Z$")
        height = int(re.search(r"V (\d+)", cutout)[1])
        dimens = FRAMEWORKS / "values/dimens.xml"
        portrait = int(value(dimens, "status_bar_height_portrait").removesuffix("px"))
        self.assertGreaterEqual(portrait, height, "the status bar must cover the camera cutout")
        self.assertEqual(value(config, "config_defaultPeakRefreshRate"), "120")
        # The always-on display runs at 60 Hz at most (DisplayModeDirector doze vote).
        self.assertEqual(value(config, "config_maxRefreshRateInDoze"), "60")

    def test_udfps_sensor(self):
        # The AIDL fingerprint HAL reports the sensor; the HIDL-only sensor props must not be
        # set (the framework ignores them for AIDL HALs).
        config = FRAMEWORKS / "values/config.xml"
        with self.assertRaises(KeyError):
            value(config, "config_udfps_sensor_props")
        # Screen-off unlock: SystemUI wakes from doze on the sensor of sensors/UdfpsSubHal.cpp.
        sensor_type = value(config, "config_dozeUdfpsLongPressSensorType")
        subhal = (ROOT / "sensors/UdfpsSubHal.cpp").read_text()
        self.assertIn(f'kStringType[] = "{sensor_type}";', subhal)
        self.assertEqual(value(config, "config_screen_off_udfps_enabled"), "true")
        self.assertEqual(value(config, "config_screen_off_udfps_default_on"), "true")

    def test_keyguard_indications_below_the_sensor(self):
        # The lock screen and always-on display indications fit between the fingerprint sensor
        # (vendor.prop) and the bottom of the 3200 px panel at 560 dpi. Heights in dp, measured
        # from the bottom of the screen; a line takes 1.4 times the text size.
        dp = 560 / 160
        prop = (ROOT / "vendor.prop").read_text()
        top = int(re.search(r"persist\.vendor\.sys\.fp\.fod\.location\.X_Y=\d+,(\d+)", prop)[1])
        size = int(re.search(r"persist\.vendor\.sys\.fp\.fod\.size\.width_height=\d+,(\d+)", prop)[1])
        sensor = (3200 - (top + size)) / dp
        handle = 18  # top of the gesture handle
        burn_in = 15  # default_burn_in_prevention_offset of SystemUI, up and down on the AOD

        dimens = ROOT / "overlay/SystemUIResMondrian/res/values/dimens.xml"
        text = float(value(dimens, "keyguard_indication_area_text_size").removesuffix("sp"))
        margin = float(value(dimens, "keyguard_indication_margin_bottom").removesuffix("dp"))
        row = float(value(dimens, "keyguard_indication_text_min_height").removesuffix("dp"))
        line = 1.4 * text

        # Lock screen: the bottom row (at least its minimum height, growing upwards), one or
        # two lines centred in it, no burn-in.
        for lines in (1, 2):
            height = max(row, lines * line)
            centre = margin + height / 2
            self.assertGreaterEqual(centre - lines * line / 2, handle, lines)
            self.assertLessEqual(centre + lines * line / 2, sensor, lines)
        # Always-on display: the top row, one line, moved against burn-in.
        self.assertGreaterEqual(margin - burn_in, 0)
        self.assertLessEqual(margin + line + burn_in, sensor)

    def test_power_profiles_differ_only_in_battery(self):
        cn = (FRAMEWORKS / "xml/power_profile.xml").read_text()
        gl = (ROOT / "overlay/FrameworksResMondrianGlobal/res/xml/power_profile.xml").read_text()
        ET.fromstring(cn), ET.fromstring(gl)
        self.assertIn('name="battery.capacity">5500<', cn)
        self.assertIn('name="battery.capacity">5160<', gl)
        strip = lambda t: re.sub(r"<!--.*?-->", "", t, flags=re.S).replace(">5160<", ">5500<")
        self.assertEqual(strip(cn), strip(gl))

    def test_model_names(self):
        names = {}
        for d in ("SettingsProviderResMondrian", "SettingsProviderResMondrianCN"):
            names[d] = value(ROOT / f"overlay/{d}/res/values/defaults.xml", "def_device_name_simple")
        self.assertEqual(names, {"SettingsProviderResMondrian": "POCO F5 Pro",
                                 "SettingsProviderResMondrianCN": "Redmi K60"})
        for d, ssid in (("WifiResMondrian", "POCO F5 Pro"), ("WifiResMondrianCN", "Redmi K60")):
            self.assertEqual(value(ROOT / f"overlay/{d}/res/values/config.xml",
                                   "wifi_tether_configure_ssid_default"), ssid)

    def test_primitive_emulation(self):
        # Sizes of the waveforms of Xiaomi's vibrator HAL, by effect id: one signed 8-bit
        # sample per byte, played at 24 kHz.
        samples = {0: 381, 2: 304, 3: 252, 4: 681, 5: 243}
        effects = {"click": 0, "tick": 2, "thud": 3, "pop": 4, "heavy_click": 5}
        listed = (ROOT / "proprietary-files.txt").read_text()
        table = value(FRAMEWORKS / "values/config.xml", "config_vibratorPrimitiveEmulation")
        primitives = {}
        for item in table:
            primitive, effect, duration = item.split(":")
            effect_id = effects[effect]
            self.assertIn(f"vendor/firmware/{effect_id}_seqbinwav_P_RTP.bin|", listed)
            self.assertEqual(int(duration), -(-samples[effect_id] * 1000 // 24000), item)
            wave = ROOT / f"proprietary/vendor/firmware/{effect_id}_seqbinwav_P_RTP.bin"
            if wave.is_file():
                self.assertEqual(wave.stat().st_size, samples[effect_id])
            primitives[primitive] = effect
        # Every primitive of VibrationEffect.Composition but NOOP, so that the haptics of
        # SystemUI and the launcher find all they need and do not fall back to raw patterns.
        self.assertEqual(set(primitives), {"click", "thud", "spin", "quick_rise", "slow_rise",
                                           "quick_fall", "tick", "low_tick"})
        self.assertEqual(primitives["click"], "click")
        self.assertEqual(primitives["tick"], "tick")
        self.assertEqual(primitives["low_tick"], "tick")
        self.assertEqual(primitives["thud"], "thud")

    def test_vibration_intensity_levels(self):
        # Sliders with three levels instead of switches, in Settings.
        self.assertEqual(value(ROOT / "overlay/SettingsResMondrian/res/values/config.xml",
                               "config_vibration_supported_intensity_levels"), "3")
        # Alerts default to the strongest level, which plays their patterns unscaled.
        for name in ("config_defaultRingVibrationIntensity",
                     "config_defaultNotificationVibrationIntensity",
                     "config_defaultAlarmVibrationIntensity"):
            self.assertEqual(value(FRAMEWORKS / "values/config.xml", name), "3", name)
        # Touch and media keep the framework's medium default.
        for name in ("config_defaultHapticFeedbackIntensity",
                     "config_defaultMediaVibrationIntensity"):
            with self.assertRaises(KeyError, msg=name):
                value(FRAMEWORKS / "values/config.xml", name)


if __name__ == "__main__":
    unittest.main()
