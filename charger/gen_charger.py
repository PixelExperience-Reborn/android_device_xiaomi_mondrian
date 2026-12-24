#!/usr/bin/env python3
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
"""Draws the off-mode charging screen of mondrian (1440x3200).

The charger mode of the health AIDL HAL (android.hardware.health-service.qti
--charger, healthd_mode_charger of Android 17) reads its animation from
/vendor/etc/res/values/charger/animation.txt and its images from
/vendor/etc/res/images/charger/. The screen is black; a ring in the middle
shows the battery level, the level in percent is drawn by the charger in the
middle of the ring with percent_font.png, and a bolt sits under it.

battery_scale.png holds one frame per percent (0 to 100), interleaved by rows
as minui reads multi-frame images, with the frame count in its "Frames" text
chunk. animation.txt gives frame k the levels k-3 to k: at level L the
charger shows the frames L to L+3, so the tip of the ring creeps forward by
3 % while charging, then starts again (a full battery shows the full ring).

percent_font.png is a minui font: 96 cells (ASCII 0x20 to 0x7f) in a row, a
regular and a bold row, 8-bit gray used as alpha. Only the digits and "%" are
drawn; they come from Inter Display Medium (SIL Open Font License 1.1).

Usage: gen_charger.py --font InterDisplay-Medium.otf --out charger/
"""
import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

SS = 4                      # supersampling of the drawing
SIZE = 600                  # frame of the ring, centred on the screen
RADIUS = 272                # centre line of the ring
STROKE = 24
BOLT_Y = 158                # centre of the bolt under the level
BOLT_SCALE = 1.45

BLACK = (0, 0, 0)
TRACK = (40, 40, 40)
CHARGE = (112, 220, 140)    # charging green
UNKNOWN = (150, 150, 150)
HOT = (255, 138, 101)

FIRST_FRAME_REPEATS = 2
NUM_CYCLES = 8              # about 10 s of light, then the screen goes off
FRAME_MS = 250
FULL_FRAME_MS = 1000
CREEP = 3

FONT_PX = 150               # Inter Display Medium: digits about 110 px high


def canvas():
    img = Image.new("RGB", (SIZE * SS, SIZE * SS), BLACK)
    return img, ImageDraw.Draw(img)


def finish(img):
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def ring(draw, colour, fraction=1.0):
    c, r, w = SIZE * SS / 2, RADIUS * SS, STROKE * SS
    box = (c - r - w / 2, c - r - w / 2, c + r + w / 2, c + r + w / 2)
    if fraction >= 1.0:
        draw.ellipse(box, outline=colour, width=w)
        return
    if fraction <= 0.0:
        return
    start, end = -90.0, -90.0 + 360.0 * fraction
    draw.arc(box, start, end, fill=colour, width=w)
    for angle in (start, end):  # round caps
        a = math.radians(angle)
        x, y = c + r * math.cos(a), c + r * math.sin(a)
        draw.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=colour)


def bolt(draw, colour, cy, scale=1.0):
    c = SIZE * SS / 2
    k = SS * scale
    points = [(9, -36), (-17, 5), (-1, 5), (-9, 36), (17, -5), (1, -5)]
    draw.polygon([(c + x * k, c + cy * SS + y * k) for x, y in points], fill=colour)


def thermometer(draw, colour):
    c = SIZE * SS / 2
    s = SS
    draw.rounded_rectangle((c - 16 * s, c - 92 * s, c + 16 * s, c + 30 * s), radius=16 * s,
                           fill=colour)
    draw.ellipse((c - 34 * s, c + 12 * s, c + 34 * s, c + 80 * s), fill=colour)
    draw.rounded_rectangle((c - 6 * s, c - 78 * s, c + 6 * s, c + 40 * s), radius=6 * s,
                           fill=BLACK)
    draw.ellipse((c - 20 * s, c + 26 * s, c + 20 * s, c + 66 * s), fill=BLACK)
    draw.rounded_rectangle((c - 6 * s, c - 30 * s, c + 6 * s, c + 40 * s), radius=6 * s,
                           fill=colour)
    draw.ellipse((c - 14 * s, c + 32 * s, c + 14 * s, c + 60 * s), fill=colour)


def level_frame(level):
    img, draw = canvas()
    ring(draw, TRACK)
    ring(draw, CHARGE, level / 100.0)
    bolt(draw, CHARGE, BOLT_Y, BOLT_SCALE)
    return finish(img)


def fail_image():
    img, draw = canvas()
    ring(draw, TRACK)
    bolt(draw, UNKNOWN, 0, scale=2.2)
    return finish(img)


def overheat_image():
    img, draw = canvas()
    ring(draw, HOT)
    thermometer(draw, HOT)
    return finish(img)


def save_frames(frames, path):
    stack = np.stack([np.asarray(f, dtype=np.uint8) for f in frames])  # n, h, w, 3
    n, h, w, _ = stack.shape
    rows = stack.transpose(1, 0, 2, 3).reshape(h * n, w, 3)  # row y of frame i at y*n+i
    info = PngInfo()
    info.add_text("Frames", str(n))
    Image.fromarray(rows, "RGB").save(path, pnginfo=info, optimize=True)


def font_image(font_path):
    font = ImageFont.truetype(str(font_path), FONT_PX * SS)
    digits = "0123456789"
    top = min(font.getbbox(d)[1] for d in digits)
    bottom = max(font.getbbox(d)[3] for d in digits)
    cap = bottom - top
    cell_w = max(font.getbbox(d)[2] - font.getbbox(d)[0] for d in digits) + 8 * SS
    cell_h = int(cap * 1.5)
    cell_w -= cell_w % SS
    cell_h -= cell_h % SS
    sheet = Image.new("L", (96 * cell_w, 2 * cell_h), 0)
    baseline_shift = (cell_h - cap) / 2 - top  # digits centred in the cell

    def put(ch, glyph_font, shift_y, left=None):
        x0 = (ord(ch) - 0x20) * cell_w
        l, t, r, b = glyph_font.getbbox(ch)
        x = x0 + ((cell_w - (r - l)) / 2 if left is None else left) - l
        for row in (0, cell_h):
            ImageDraw.Draw(sheet).text((x, row + shift_y), ch, font=glyph_font, fill=255)

    for d in digits:
        put(d, font, baseline_shift)
    # "%" follows the last digit closely: smaller, on the baseline of the digits, at the
    # start of its cell.
    pct_px = int(FONT_PX * SS * 0.62)
    while True:
        pct = ImageFont.truetype(str(font_path), pct_px)
        l, t, r, b = pct.getbbox("%")
        if r - l <= cell_w - 12 * SS:
            break
        pct_px -= SS
    digit_baseline = baseline_shift + bottom
    put("%", pct, digit_baseline - b, left=0)
    w, h = sheet.size
    return sheet.resize((w // SS, h // SS), Image.LANCZOS)


def animation_txt(levels):
    lines = [
        "# SPDX-FileCopyrightText: PixelExperience-Reborn",
        "# SPDX-License-Identifier: Apache-2.0",
        "# Off-mode charging of mondrian, drawn by charger/gen_charger.py.",
        "",
        "# animation: num_cycles, first_frame_repeats, animation_file",
        f"animation: {NUM_CYCLES} {FIRST_FRAME_REPEATS} charger/battery_scale",
        "",
        "# percent_display: text_percent_pos_x, text_percent_pos_y, color_r, color_g, color_b, "
        "color_a, font_file",
        "percent_display: c c 255 255 255 255 charger/percent_font",
        "",
        "fail: charger/battery_fail",
        "overheat: charger/battery_overheat",
        "",
        f"# frame: disp_time min_level max_level (frame k: the ring at k %, shown from level "
        f"k-{CREEP})",
    ]
    for k in levels:
        ms = FULL_FRAME_MS if k == 100 else FRAME_MS
        lines.append(f"frame: {ms} {max(0, k - CREEP)} {k}")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--font", required=True, type=Path, help="InterDisplay-Medium.otf")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    images = args.out / "images"
    images.mkdir(parents=True, exist_ok=True)
    levels = list(range(0, 101))
    save_frames([level_frame(k) for k in levels], images / "battery_scale.png")
    fail_image().save(images / "battery_fail.png", optimize=True)
    overheat_image().save(images / "battery_overheat.png", optimize=True)
    font_image(args.font).save(images / "percent_font.png", optimize=True)
    (args.out / "animation.txt").write_text(animation_txt(levels))


if __name__ == "__main__":
    main()
