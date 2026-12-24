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
        fields, frames = animation()
        repeats = int(fields["animation"].split()[1])
        self.assertTrue(all(ms > 0 for ms, _, _ in frames))
        for level in range(0, 101):
            matching = [i for i, (_, lo, hi) in enumerate(frames) if lo <= level <= hi]
            self.assertTrue(matching, level)
            # healthd starts each cycle on the first matching frame and steps through the
            # following ones: the frames of a level are one run, the still one first
            self.assertEqual(matching, list(range(matching[0], matching[-1] + 1)), level)
            cycle = frames[matching[0]][0] * repeats + sum(frames[i][0] for i in matching[1:])
            self.assertLessEqual(cycle, 2000, level)
        # ten bars of ten percent: the frames of a ten do not change inside it
        tens = {(lo, hi) for _, lo, hi in frames}
        self.assertEqual(tens, {(t * 10, t * 10 + 9) for t in range(10)} | {(100, 100)})

    def test_frames_fit_in_memory(self):
        # minui keeps every frame decoded as 32-bit pixels
        width, height, _, _, text = png(CHARGER / "images/battery_scale.png")
        self.assertLess(width * height * 4, 300 * 1024 * 1024)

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
        # the level is written at the centre of the screen, under the battery of the frame
        gen = (CHARGER / "gen_charger.py").read_text()
        margin = int(re.search(r"^BODY_BOTTOM = HEIGHT // 2 - (\d+)", gen, re.M).group(1))
        self.assertGreaterEqual(margin, height // 4 + 40)
        self.assertLess(4 * (width // 96), SCREEN[0] // 2)  # "100%"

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
