"""Audio configuration of mondrian (rootdir/etc/audio/sku_cape).

The stock OS3.0.8.0 sku_cape files without the MiSound effect and without the
Qualcomm Bluetooth audio HAL; the Dolby effects (DAP on the ADSP, game DAP,
VQE) are the stock ones. Everything they load must be shipped: the AOSP effect
libraries and policy files by sm8450-common's PRODUCT_PACKAGES, the stock ones
by the proprietary lists.
"""
import os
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
SKU = ROOT / "rootdir/etc/audio/sku_cape"
STOCK = Path(os.environ["MONDRIAN_STOCK_FS"]) if os.environ.get("MONDRIAN_STOCK_FS") else None
NS = {"e": "http://schemas.android.com/audio/audio_effects_conf/v2_0"}
# The stock Dolby effects: name -> (library, uuid of the effect descriptor in it).
DOLBY = {
    "dap": ("libhwdap.so", "9d4921da-8225-4f29-aefa-39537a04bcaa"),
    "gamedap": ("libswgamedap.so", "3783c334-d3a0-4d13-874f-0032e5fb80e2"),
    "vqe": ("libswvqe.so", "64a0f614-7fa4-48b8-b081-d59dc954616f"),
}
# AOSP 17 vendor modules: installed name -> module name.
AOSP_FILES = {
    "libbundlewrapper.so": "libbundlewrapper", "libreverbwrapper.so": "libreverbwrapper",
    "libvisualizer.so": "libvisualizer", "libdownmix.so": "libdownmix", "libldnhncr.so": "libldnhncr",
    "libdynproc.so": "libdynproc", "libeffectproxy.so": "libeffectproxy",
    # sm8450-common installs the AOSP policy files as vendor modules (aosp_*).
    "/vendor/etc/r_submix_audio_policy_configuration.xml": "aosp_r_submix_audio_policy_configuration.xml",
    "/vendor/etc/default_volume_tables.xml": "aosp_default_volume_tables.xml",
}


def listed():
    paths = set()
    for lst in (COMMON / "proprietary-files.txt", ROOT / "proprietary-files.txt"):
        for line in lst.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                paths.add(line.split("|")[0].split(";")[0].lstrip("-"))
    return paths


class AudioConfigTest(unittest.TestCase):
    def setUp(self):
        self.listed = listed()
        self.common = (COMMON / "common.mk").read_text()

    def built(self, module):
        return re.search(rf"(?m)^\s+{re.escape(module)}( \\)?$", self.common) is not None

    def test_installed_to_sku_cape(self):
        device = (ROOT / "device.mk").read_text()
        for name in ("audio_effects.xml", "audio_policy_configuration.xml"):
            self.assertIn(f"device/xiaomi/mondrian/rootdir/etc/audio/sku_cape/{name}:"
                          f"$(TARGET_COPY_OUT_VENDOR)/etc/audio/sku_cape/{name}", device)
            self.assertNotIn(f"vendor/etc/audio/sku_cape/{name}", self.listed)

    def test_adsp_misound_resources_are_shipped(self):
        # The ADSP opens them through audioadsprpcd when the speaker and
        # headphone graphs start; a missing one faults the audio PD.
        for name in ("hrtf5c.bin", "misound_res_headphone.bin", "misound_res_spk.bin"):
            self.assertIn(f"vendor/lib/rfsa/adsp/{name}", self.listed)

    def test_no_misound(self):
        for name in ("audio_effects.xml", "audio_policy_configuration.xml"):
            text = (SKU / name).read_text()
            code = re.sub(r"<!--.*?-->", "", text, flags=re.S)
            self.assertIsNone(re.search(r"(?i)misound", code), name)

    def test_dolby_effects_are_the_stock_ones(self):
        root = ET.parse(SKU / "audio_effects.xml").getroot()
        libraries = {lib.get("name"): lib.get("path") for lib in root.find("e:libraries", NS)}
        effects = {e.get("name"): (e.get("library"), e.get("uuid"))
                   for e in root.find("e:effects", NS) if e.tag.endswith("}effect")}
        for name, (path, uuid) in DOLBY.items():
            with self.subTest(effect=name):
                self.assertEqual(libraries.get(name), path)
                self.assertEqual(effects.get(name), (name, uuid))
        # The Dolby media service the effects connect to.
        for path in ("vendor/bin/hw/vendor.dolby.hardware.dms@2.0-service", "vendor/etc/dolby/dax-default.xml",
                     "vendor/lib64/libdapparamstorage.so", "vendor/lib64/libqtigefar.so"):
            self.assertIn(path, self.listed)
        # Dolby processes no audio policy stream by itself: the control app attaches DAP.
        self.assertIsNone(re.search(r'apply effect="(dap|gamedap|vqe)"',
                                    (SKU / "audio_effects.xml").read_text()))

    def test_effect_libraries_are_shipped(self):
        root = ET.parse(SKU / "audio_effects.xml").getroot()
        libraries = {lib.get("name"): lib.get("path") for lib in root.find("e:libraries", NS)}
        for path in libraries.values():
            with self.subTest(path=path):
                if path in AOSP_FILES:
                    self.assertTrue(self.built(AOSP_FILES[path]))
                else:
                    self.assertIn(f"vendor/lib64/soundfx/{path}", self.listed)
        used = {e.get("library") for e in root.find("e:effects", NS).iter()
                if e.get("library")}
        self.assertLessEqual(used, set(libraries))

    def test_policy_includes_are_shipped(self):
        text = (SKU / "audio_policy_configuration.xml").read_text()
        ET.fromstring(text.encode())
        for target in re.findall(r'<xi:include href="([^"]+)"', text):
            with self.subTest(target=target):
                if target in AOSP_FILES:
                    self.assertTrue(self.built(AOSP_FILES[target]))
                else:
                    self.assertIn(target.lstrip("/"), self.listed)
        self.assertNotIn("bluetooth_qti", text)

    def test_bluetooth_audio(self):
        # A2DP is offloaded through the primary module (stock PAL); hearing
        # aids go to the "bluetooth" module, audio.bluetooth.default with the
        # AIDL Bluetooth Audio provider of sm8450-common.
        root = ET.fromstring((SKU / "audio_policy_configuration.xml").read_bytes())
        modules = {m.get("name"): m for m in root.iter("module")}
        self.assertIn("bluetooth", modules)

        def device_types(module):
            return {d.get("type") for d in module.iter("devicePort")}

        self.assertEqual(device_types(modules["bluetooth"]), {"AUDIO_DEVICE_OUT_HEARING_AID"})
        self.assertTrue({"AUDIO_DEVICE_OUT_BLUETOOTH_A2DP", "AUDIO_DEVICE_OUT_BLUETOOTH_SCO"}
                        <= device_types(modules["primary"]))
        sinks = {r.get("sink") for r in modules["bluetooth"].iter("route")}
        self.assertEqual(sinks, {"BT Hearing Aid Out"})
        for module in ("audio.bluetooth.default", "android.hardware.bluetooth.audio-impl"):
            self.assertRegex(self.common, rf"(?m)^\s+{re.escape(module)}:64( \\)?$", module)

    def test_policy_engine_configuration(self):
        # The AOSP 17 default engine reads /vendor/etc/audio_policy_engine_configuration.xml:
        # the product strategies are written here, the volume curves are the stock ones.
        engine = ROOT / "rootdir/etc/audio"
        device_mk = (ROOT / "device.mk").read_text()
        text = (engine / "audio_policy_engine_configuration.xml").read_text()
        ET.fromstring(text.encode())
        includes = re.findall(r'<xi:include href="([^"]+)"', text)
        self.assertEqual(includes, ["audio_policy_engine_product_strategies.xml",
                                    "audio_policy_engine_stream_volumes.xml",
                                    "audio_policy_engine_default_stream_volumes.xml"])
        for name in ("audio_policy_engine_configuration.xml", includes[0]):
            self.assertIn(f"device/xiaomi/mondrian/rootdir/etc/audio/{name}:"
                          f"$(TARGET_COPY_OUT_VENDOR)/etc/{name}", device_mk)
        for name in includes[1:]:
            self.assertIn(f"vendor/etc/{name}", self.listed)

    def test_product_strategies_are_the_aosp_17_ones(self):
        # The built-in strategies of the AOSP 17 engine (EngineDefaultConfig.h), in order;
        # the ids come from these names, so an unknown name would fail the parse.
        root = ET.parse(ROOT / "rootdir/etc/audio/audio_policy_engine_product_strategies.xml").getroot()
        strategies = root.findall("ProductStrategy")
        self.assertEqual([s.get("name") for s in strategies], [
            "STRATEGY_PHONE", "STRATEGY_SONIFICATION", "STRATEGY_ENFORCED_AUDIBLE",
            "STRATEGY_ACCESSIBILITY", "STRATEGY_SONIFICATION_RESPECTFUL", "STRATEGY_ASSISTANT",
            "STRATEGY_MEDIA", "STRATEGY_DTMF", "STRATEGY_CALL_ASSISTANT",
            "STRATEGY_TRANSMITTED_THROUGH_SPEAKER"])
        streams = [g.get("streamType") for s in strategies for g in s.findall("AttributesGroup")]
        self.assertEqual(len(streams), len(set(streams)))
        self.assertEqual(len(streams), 13)
        media = next(s for s in strategies if s.get("name") == "STRATEGY_MEDIA")
        music = media.find("AttributesGroup")
        self.assertEqual(music.get("streamType"), "AUDIO_STREAM_MUSIC")
        # The default attributes (no usage) belong to media, as in the engine.
        self.assertTrue(any(len(a) == 0 for a in music.findall("Attributes")))
        speaker = next(s for s in strategies if s.get("name") == "STRATEGY_TRANSMITTED_THROUGH_SPEAKER")
        values = {e.get("value") for e in speaker.iter() if e.get("value")}
        self.assertEqual(values, {"AUDIO_FLAG_BEACON", "AUDIO_CONTENT_TYPE_ULTRASOUND",
                                  "AUDIO_USAGE_SPEAKER_CLEANUP", "AUDIO_USAGE_NOTIFICATION_VIBRATION",
                                  "AUDIO_USAGE_RINGTONE_VIBRATION"})

    @unittest.skipUnless(STOCK, "needs the stock OS3.0.8.0 file system (MONDRIAN_STOCK_FS)")
    def test_volume_groups_of_the_strategies_have_stock_curves(self):
        stock = ET.parse(STOCK / "vendor/etc/audio_policy_engine_stream_volumes.xml").getroot()
        curves = {g.findtext("name") for g in stock.iter("volumeGroup")}
        root = ET.parse(ROOT / "rootdir/etc/audio/audio_policy_engine_product_strategies.xml").getroot()
        groups = {g.get("volumeGroup") for g in root.iter("AttributesGroup")}
        # call_assistant has no stock curves: the engine gives it its default ones.
        self.assertEqual(groups - curves, {"call_assistant"})
        self.assertEqual(curves - groups, set())

    def test_no_haptic_output(self):
        # Audio-coupled haptics need a vibrator HAL with external control; the stock
        # vibratorfeature HAL has none and drives the haptics itself. A haptic output took the
        # sounds with a haptic channel (the default ringtone, the alarms) to the haptics device with
        # their haptics muted, Telecom did not vibrate, and ringtones stayed silent until a touch.
        root = ET.parse(SKU / "audio_policy_configuration.xml").getroot()
        masks = [p.get("channelMasks", "") for p in root.iter("profile")]
        self.assertEqual([m for m in masks if "HAPTIC" in m], [])

    def test_routes_name_existing_ports(self):
        root = ET.parse(SKU / "audio_policy_configuration.xml").getroot()
        ports = {m.get("name") for m in root.iter("mixPort")}
        ports |= {d.get("tagName") for d in root.iter("devicePort")}
        for route in root.iter("route"):
            self.assertIn(route.get("sink"), ports)
            for source in route.get("sources").split(","):
                self.assertIn(source.strip(), ports, route.get("sink"))

    def test_only_the_cape_sku(self):
        skus = {m[1] for p in self.listed for m in [re.match(r"vendor/etc/audio/(sku_[^/]+)/", p)] if m}
        self.assertEqual(skus, {"sku_cape"})


if __name__ == "__main__":
    unittest.main()
