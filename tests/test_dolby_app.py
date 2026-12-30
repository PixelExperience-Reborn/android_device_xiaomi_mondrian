# SPDX-License-Identifier: Apache-2.0
"""MondrianDolby: the control of the stock Dolby effect (dolby/).

A persistent, direct boot aware platform app holds the "dap" effect on the
output mix, offers Settings > Sound > Dolby Atmos through Settings injection
and a quick settings tile the user adds in the editor (not a default tile).
"""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "dolby"
SRC = APP / "src/org/pixelexperience/dolby"
ANDROID = "{http://schemas.android.com/apk/res/android}"
LOCALES = ("values", "values-ru", "values-es")


def attr(element, name):
    return element.get(ANDROID + name)


class DolbyAppTest(unittest.TestCase):
    def setUp(self):
        self.manifest = ET.parse(APP / "AndroidManifest.xml").getroot()
        self.application = self.manifest.find("application")
        self.blueprint = (APP / "Android.bp").read_text()

    def component(self, tag, name):
        for element in self.application.findall(tag):
            if attr(element, "name") == name:
                return element
        self.fail(f"{tag} {name} missing")

    @staticmethod
    def meta(element):
        return {attr(m, "name"): attr(m, "value") or attr(m, "resource")
                for m in element.findall("meta-data")}

    def test_installed_as_platform_system_app(self):
        self.assertRegex((ROOT / "device.mk").read_text(), r"(?m)^\s+MondrianDolby \\$")
        self.assertIn('name: "MondrianDolby"', self.blueprint)
        self.assertIn('certificate: "platform"', self.blueprint)
        self.assertIn("system_ext_specific: true", self.blueprint)
        self.assertIn("platform_apis: true", self.blueprint)

    def test_process_holds_the_effect_from_boot(self):
        for name in ("persistent", "directBootAware", "defaultToDeviceProtectedStorage"):
            self.assertEqual(attr(self.application, name), "true", name)
        permissions = {attr(p, "name") for p in self.manifest.findall("uses-permission")}
        self.assertIn("android.permission.MODIFY_AUDIO_SETTINGS", permissions)

    def test_effect_uuid_is_the_stock_dap(self):
        effects = ET.parse(ROOT / "rootdir/etc/audio/sku_cape/audio_effects.xml").getroot()
        dap = [e for e in effects.iter() if e.tag.split("}")[-1] == "effect"
               and e.get("name") == "dap"]
        self.assertEqual(len(dap), 1)
        source = (SRC / "DaxEffect.java").read_text()
        self.assertIn(f'UUID.fromString("{dap[0].get("uuid")}")', source)

    def test_control_is_disabled_without_dolby_support(self):
        self.assertRegex((ROOT / "vendor.prop").read_text(),
                         r"(?m)^ro\.vendor\.audio\.dolby\.dax\.support=true$")
        self.assertIn('"ro.vendor.audio.dolby.dax.support"',
                      (SRC / "DolbyController.java").read_text())

    def test_app_reads_the_dolby_property_when_enforcing(self):
        # ro.vendor.audio.* is vendor_audio_prop in the Qualcomm policy; without the
        # rule the app reads false and hides Settings > Sound > Dolby Atmos.
        policy = (ROOT / "sepolicy/vendor/platform_app.te").read_text()
        self.assertRegex(policy, r"(?m)^get_prop\(platform_app_all, vendor_audio_prop\)$")

    def test_settings_entry_in_sound(self):
        activity = self.component("activity", ".DolbyActivity")
        self.assertEqual(attr(activity, "exported"), "true")
        actions = {attr(a, "name") for a in activity.iter("action")}
        self.assertIn("com.android.settings.action.IA_SETTINGS", actions)
        self.assertIn("android.service.quicksettings.action.QS_TILE_PREFERENCES", actions)
        meta = self.meta(activity)
        self.assertEqual(meta["com.android.settings.category"],
                         "com.android.settings.category.ia.sound")
        self.assertEqual(meta["com.android.settings.group_key"], "audio_category")
        self.assertEqual(meta["com.android.settings.title"], "@string/dolby_title")
        int(meta["com.android.settings.order"])

    def test_summary_uri_reaches_the_provider(self):
        uri = self.meta(self.component("activity", ".DolbyActivity"))[
            "com.android.settings.summary_uri"]
        match = re.fullmatch(r"content://([\w.]+)/getDynamicSummary/\w+", uri)
        self.assertIsNotNone(match, uri)
        provider = self.component("provider", ".DolbySummaryProvider")
        self.assertEqual(attr(provider, "authorities"), match.group(1))
        self.assertEqual(attr(provider, "exported"), "true")
        self.assertIn(f'Uri.parse("{uri}")', (SRC / "DolbyController.java").read_text())
        self.assertIn('"getDynamicSummary"', (SRC / "DolbySummaryProvider.java").read_text())

    def test_tile_is_toggleable_and_bound_by_systemui_only(self):
        service = self.component("service", ".DolbyTileService")
        self.assertEqual(attr(service, "permission"),
                         "android.permission.BIND_QUICK_SETTINGS_TILE")
        actions = {attr(a, "name") for a in service.iter("action")}
        self.assertEqual(actions, {"android.service.quicksettings.action.QS_TILE"})
        self.assertEqual(self.meta(service).get("android.service.quicksettings.TOGGLEABLE_TILE"),
                         "true")
        for name in ("android.service.quicksettings.ACTIVE_TILE",
                     "android.service.quicksettings.BOOLEAN_TILE"):
            self.assertNotIn(name, self.meta(service))

    def test_tile_is_not_a_default_tile(self):
        config = ET.parse(ROOT / "overlay/SystemUIResMondrian/res/values/config.xml").getroot()
        for name in ("quick_settings_tiles_default", "quick_settings_tiles_default_split"):
            with self.subTest(resource=name):
                tiles = config.findtext(f"string[@name='{name}']")
                self.assertIsNotNone(tiles)
                self.assertNotIn("custom(", tiles)
                self.assertNotIn("dolby", tiles.lower())

    def test_components_exist(self):
        for tag in ("activity", "provider", "service"):
            for element in self.application.findall(tag):
                name = attr(element, "name").lstrip(".")
                self.assertTrue((SRC / f"{name}.java").is_file(), name)
        self.assertTrue((SRC / "DolbyApplication.java").is_file())

    def test_strings_are_translated(self):
        def names(locale):
            root = ET.parse(APP / "res" / locale / "strings.xml").getroot()
            return {s.get("name") for s in root.iter("string")
                    if s.get("translatable") != "false"}

        default = names("values")
        used = set()
        for path in list(APP.rglob("*.java")) + list(APP.rglob("*.xml")):
            for pair in re.findall(r"R\.string\.(\w+)|@string/(\w+)", path.read_text()):
                used.update(name for name in pair if name)
        self.assertTrue(used)
        self.assertLessEqual(used, default | {"dolby_title"})
        for locale in LOCALES[1:]:
            with self.subTest(locale=locale):
                self.assertEqual(names(locale), default)

    def test_profile_parameters_are_the_stock_service_ids(self):
        # DsManager of the stock libdlbdsservice keeps one handler per id from
        # 100; MiSound names 101-116 the same way.
        expected = {
            "PARAM_SPEAKER_VIRTUALIZER": 102,
            "PARAM_VOLUME_LEVELER_ENABLE": 103,
            "PARAM_DIALOGUE_ENHANCER_ENABLE": 105,
            "PARAM_DIALOGUE_ENHANCER_AMOUNT": 108,
            "PARAM_GEQ_BAND_GAINS": 110,
            "PARAM_BASS_ENHANCER_ENABLE": 111,
            "PARAM_VIRTUAL_BASS_ENABLE": 112,
            "PARAM_VOLUME_LEVELER_AMOUNT": 116,
        }
        source = (SRC / "DaxEffect.java").read_text()
        for name, value in expected.items():
            with self.subTest(name=name):
                self.assertRegex(source, rf"static final int {name} = {value};")

    def test_mode_settings(self):
        source = (SRC / "DolbyController.java").read_text()
        tunes = dict(re.findall(
            r"^\s+([A-Z_]+)\(\"\w+\", DaxEffect\.PARAM_\w+, (\d+(?:,\s*\d+){4})\)",
            source, re.M))
        self.assertEqual(set(tunes), {"BASS", "VIRTUALIZER", "DIALOGUE", "DIALOGUE_AMOUNT",
                                      "LEVELER", "LEVELER_AMOUNT"})
        values = {name: [int(v) for v in re.split(r",\s*", text)] for name, text in tunes.items()}
        # max, then Dynamic, Movie, Music, Voice. The stock speaker endpoints,
        # with the bass enhancer on for Dynamic and Music.
        self.assertEqual(values["BASS"], [1, 1, 0, 1, 0])
        self.assertEqual(values["VIRTUALIZER"], [1, 0, 1, 0, 0])
        self.assertEqual(values["DIALOGUE"], [1, 1, 1, 0, 1])
        self.assertEqual(values["DIALOGUE_AMOUNT"], [16, 3, 6, 6, 6])
        self.assertEqual(values["LEVELER"], [1, 1, 1, 1, 1])
        self.assertEqual(values["LEVELER_AMOUNT"], [10, 0, 0, 2, 0])
        self.assertIn("VIRTUAL_BASS = {1, 0, 1, 1};", source)
        self.assertIn("static final int[] PROFILES = {PROFILE_DYNAMIC, PROFILE_MOVIE, "
                      "PROFILE_MUSIC, PROFILE_VOICE};", source)
        fragment = (SRC / "DolbySettingsFragment.java").read_text()
        screen = (APP / "res/xml/dolby_settings.xml").read_text()
        for tune in tunes:
            with self.subTest(tune=tune):
                self.assertIn(f"DolbyController.Tune.{tune}", fragment)
                self.assertIn(f'android:key="dolby_tune_{tune.lower()}"', screen)

    def test_strength_sliders_are_the_settings_ones(self):
        # The slider of Settings in Android 17, not the SeekBarPreference of androidx.
        self.assertIn('"SettingsLibSliderPreference"', self.blueprint)
        screen = ET.parse(APP / "res/xml/dolby_settings.xml").getroot()
        self.assertEqual(list(screen.iter("SeekBarPreference")), [])
        app = "{http://schemas.android.com/apk/res-auto}"
        sliders = {attr(e, "key"): e for e in
                   screen.iter("org.pixelexperience.dolby.AmountPreference")}
        self.assertEqual(set(sliders), {"dolby_tune_dialogue_amount", "dolby_tune_leveler_amount"})
        for key, slider in sliders.items():
            with self.subTest(key=key):
                self.assertEqual(slider.get(app + "seekBarIncrement"), "1")
                # No bubble over the slider: the value is under the title.
                self.assertIsNone(slider.get(app + "showSeekBarValue"))
        source = (SRC / "AmountPreference.java").read_text()
        self.assertIn("extends SliderPreference {", source)
        # The value stays readable while the slider rests, and follows the finger.
        self.assertIn("R.string.dolby_amount_value", source)
        self.assertIn("setExtraChangeListener(", source)

    def test_mode_settings_leave_other_outputs_at_stock(self):
        # The command for a profile writes to the headphone and "other" endpoints
        # too, whose stock values differ. Only the equalizer goes to all of them.
        source = (SRC / "DolbyController.java").read_text()
        self.assertEqual(re.findall(r"\.setProfileParameter\(\w+, ([\w.]+)", source),
                         ["DaxEffect.PARAM_GEQ_BAND_GAINS"])
        effect = (SRC / "DaxEffect.java").read_text()
        self.assertIn("CMD_SET_PROFILE_PORT_PARAMETER = 0x02000000;", effect)
        self.assertIn("PORT_INTERNAL_SPEAKER = 0;", effect)
        # The service ignores the speaker virtualizer in the command for a port.
        self.assertRegex(effect, r"if \(parameter == PARAM_SPEAKER_VIRTUALIZER\) \{[^}]*"
                                 r"return setProfileParameter\(")

    def test_virtual_bass_follows_the_bass_enhancer(self):
        # The service copies the bass enhancer to the virtual bass.
        source = (SRC / "DolbyController.java").read_text()
        body = source[source.index("private void applyBass("):]
        self.assertLess(body.index("PARAM_BASS_ENHANCER_ENABLE"),
                        body.index("PARAM_VIRTUAL_BASS_ENABLE"))

    def test_effect_knows_the_media_volume(self):
        # EffectDapController of the stock AudioFlinger sends parameter 16.
        effect = (SRC / "DaxEffect.java").read_text()
        self.assertIn("PARAM_PREGAIN = 16;", effect)
        self.assertIn("UNITY_GAIN = 1 << 24;", effect)
        source = (SRC / "DolbyController.java").read_text()
        for action in ("VOLUME_CHANGED_ACTION", "STREAM_DEVICES_CHANGED_ACTION"):
            self.assertIn(f"AudioManager.{action}", source)

    def test_audioserver_restart_is_seen(self):
        # AudioService refuses setAudioServerStateCallback() without this one.
        permissions = {attr(p, "name") for p in self.manifest.findall("uses-permission")}
        self.assertIn("android.permission.MODIFY_AUDIO_ROUTING", permissions)
        self.assertIn("setAudioServerStateCallback(",
                      (SRC / "DolbyController.java").read_text())

    def test_no_lineage_or_miui_code(self):
        forbidden = re.compile(r"vendor/lineage|org\.lineageos|vendor\.lineage|"
                               r"lineage_mondrian|com\.miui|com\.xiaomi|import miui\.")
        for path in APP.rglob("*"):
            if path.is_file():
                with self.subTest(path=path.relative_to(ROOT)):
                    self.assertIsNone(forbidden.search(path.read_text()))


if __name__ == "__main__":
    unittest.main()
