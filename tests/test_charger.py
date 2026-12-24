# SPDX-License-Identifier: Apache-2.0
"""Off-mode charging screen (charger/).

The charger mode of the health AIDL HAL (healthd_mode_charger, Android 17)
parses /vendor/etc/res/values/charger/animation.txt and loads the images it
names from /vendor/etc/res/images/ with minui: the animation as an RGB or gray
PNG whose rows interleave the frames, with the count in a "Frames" text chunk
that must match the frame lines, and the percent font as an 8-bit gray PNG of
96 cells by two rows. A missing or mismatched image leaves the charger with
nothing to draw."""
import re
import struct
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHARGER = ROOT / "charger"
SCREEN = (1440, 3200)


def png(path):
    """Width, height, bit depth, colour type and text chunks of a PNG."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    pos, text, header = 8, {}, None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBB", body[:10])
        elif kind == b"tEXt":
            key, _, value = body.partition(b"\0")
            text[key.decode()] = value.decode()
        elif kind == b"zTXt":
            key, _, rest = body.partition(b"\0")
            text[key.decode()] = zlib.decompress(rest[1:]).decode()
        pos += 12 + length
    return (*header, text)


def animation():
    lines = [l.split("#")[0].strip() for l in (CHARGER / "animation.txt").read_text().splitlines()]
    lines = [l for l in lines if l]
    fields = {}
    frames = []
    for line in lines:
        key, _, rest = line.partition(": ")
        if key == "frame":
            frames.append(tuple(int(v) for v in rest.split()))
        else:
            fields[key] = rest
    return fields, frames


class ChargerScreenTest(unittest.TestCase):
    def test_description_parses_like_healthd(self):
        fields, frames = animation()
        self.assertEqual(set(fields), {"animation", "percent_display", "fail", "overheat"})
        cycles, repeats, scale = fields["animation"].split()
        self.assertGreater(int(cycles), 0)
        self.assertGreater(int(repeats), 0)
        self.assertEqual(scale, "charger/battery_scale")
        self.assertRegex(fields["percent_display"], r"^c c (\d+ ){4}charger/percent_font$")
        self.assertEqual(fields["fail"], "charger/battery_fail")
        self.assertEqual(fields["overheat"], "charger/battery_overheat")
        for name in ("battery_scale", "battery_fail", "battery_overheat", "percent_font"):
            self.assertTrue((CHARGER / "images" / f"{name}.png").is_file(), name)

    def test_every_level_has_a_frame(self):
        _, frames = animation()
        self.assertEqual(len(frames), 101)
        for level in range(0, 101):
            matching = [i for i, (_, lo, hi) in enumerate(frames) if lo <= level <= hi]
            # The animation starts on the frame of the level itself (ring at that level).
            self.assertTrue(matching, level)
            self.assertEqual(matching[0], level)
        self.assertTrue(all(ms > 0 for ms, _, _ in frames))

    def test_animation_image_matches_frames(self):
        _, frames = animation()
        width, height, depth, colour, text = png(CHARGER / "images/battery_scale.png")
        self.assertEqual(int(text["Frames"]), len(frames))
        self.assertEqual(height % len(frames), 0)
        self.assertEqual(depth, 8)
        self.assertIn(colour, (0, 2))  # gray or RGB: minui has no alpha for these
        self.assertLessEqual(width, SCREEN[0])
        self.assertLessEqual(height // len(frames), SCREEN[1])

    def test_single_images(self):
        for name in ("battery_fail", "battery_overheat"):
            width, height, depth, colour, _ = png(CHARGER / f"images/{name}.png")
            self.assertEqual(depth, 8, name)
            self.assertIn(colour, (0, 2), name)
            self.assertLessEqual(width, SCREEN[0], name)

    def test_percent_font(self):
        width, height, depth, colour, _ = png(CHARGER / "images/percent_font.png")
        self.assertEqual((depth, colour), (8, 0))  # alpha mask
        self.assertEqual(width % 96, 0)
        self.assertEqual(height % 2, 0)
        # "100%" fits inside the ring of the animation frame
        frame = png(CHARGER / "images/battery_scale.png")[0]
        self.assertLess(4 * (width // 96), frame - 120)

    def test_installed_on_vendor(self):
        bp = (CHARGER / "Android.bp").read_text()
        modules = dict(re.findall(r'name: "(\w+)",\s*vendor: true,\s*src: "([^"]+)"', bp))
        self.assertEqual(modules["mondrian_charger_animation"], "animation.txt")
        self.assertIn('relative_install_path: "res/values/charger"', bp)
        for name in ("battery_scale", "battery_fail", "battery_overheat", "percent_font"):
            self.assertEqual(modules[f"mondrian_charger_{name}"], f"images/{name}.png")
            self.assertIn(f'"mondrian_charger_{name}",', bp)
        self.assertEqual(bp.count('relative_install_path: "res/images/charger"'), 4)
        device = (ROOT / "device.mk").read_text()
        self.assertIn("    mondrian_charger_animation\n", device)

    def test_charger_service_draws_the_ui(self):
        rc = (ROOT.parent / "android_device_xiaomi_sm8450-common/health/"
              "android.hardware.health-service.qti.rc")
        if not rc.exists():
            self.skipTest("sm8450-common is not checked out next to this tree")
        service = rc.read_text()
        self.assertRegex(service, r"service vendor\.charger \S+ --charger\n\s+class charger")
        self.assertIn("graphics", service)
        self.assertIn("input", service)


if __name__ == "__main__":
    unittest.main()
