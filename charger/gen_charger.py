#!/usr/bin/env python3
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
"""Draws the off-mode charging screen of mondrian (1440x3200).

The charger mode of the health AIDL HAL (android.hardware.health-service.qti
--charger, healthd_mode_charger of Android 17) reads its animation from
/vendor/etc/res/values/charger/animation.txt and its images from
/vendor/etc/res/images/charger/. Both the animation frame and the level in
percent are drawn centred on the screen, so each frame holds a battery above
its centre and the charger writes the level under it.

The battery is upright and rounded, with ten bars of 10 % inside: the bars of
the charge are filled (red under 20 %, green from bottom to top above), the
outline never changes. While charging, a pulse rises from the filled bars to
the top, about every 1.5 s; a full battery stands still.

battery_scale.png holds the frames, interleaved by rows as minui reads
multi-frame images, with their count in its "Frames" text chunk. For each ten
percent there is a still frame (the first of a cycle, shown longer) and the
steps of the pulse; animation.txt gives them the levels of that ten.

percent_font.png is a minui font: 96 cells (ASCII 0x20 to 0x7f) in a row, a
regular and a bold row, 8-bit gray used as alpha. Only the digits and "%" are
drawn; they come from Inter Display Medium (SIL Open Font License 1.1).

Usage: gen_charger.py --font InterDisplay-Medium.otf --out charger/
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

SS = 4                      # supersampling of the drawing
WIDTH, HEIGHT = 440, 1840   # frame, centred on the screen; the level is written at its centre
BODY_W, BODY_H, BODY_R = 400, 720, 72
STROKE = 13
CAP_W, CAP_H, CAP_R = 150, 36, 14
BODY_BOTTOM = HEIGHT // 2 - 160   # above the level (font cells 169 px high)
INSET = STROKE + 13         # outline to bars
BARS, BAR_GAP, BAR_R = 10, 10, 10

BLACK = (0, 0, 0)
OUTLINE = (226, 226, 226)
EMPTY = (30, 30, 30)
LOW = (255, 92, 92)         # under 20 %
GREEN_BOTTOM = (38, 186, 98)
GREEN_TOP = (122, 236, 152)
UNKNOWN = (120, 120, 120)
WARN = (255, 184, 64)
HOT = (255, 122, 84)
PULSE = (0.62, 0.30, 0.12)  # head of the pulse and its trail, share of the pulse colour

FIRST_FRAME_REPEATS = 2
NUM_CYCLES = 7              # about 10 s of light, then the screen goes off
STEP_MS = 90                # one bar of the pulse
CYCLE_MS = 1500

FONT_PX = 150               # Inter Display Medium: digits about 110 px high


def canvas():
    img = Image.new("RGB", (WIDTH * SS, HEIGHT * SS), BLACK)
    return img, ImageDraw.Draw(img)


def finish(img):
    return img.resize((WIDTH, HEIGHT), Image.LANCZOS)


def body_box():
    x0 = (WIDTH - BODY_W) / 2
    return x0, BODY_BOTTOM - BODY_H, x0 + BODY_W, BODY_BOTTOM


def battery(draw, outline):
    s = SS
    x0, y0, x1, y1 = body_box()
    draw.rounded_rectangle((x0 * s, y0 * s, x1 * s, y1 * s), radius=BODY_R * s, outline=outline,
                           width=STROKE * s)
    cx = WIDTH / 2
    draw.rounded_rectangle(((cx - CAP_W / 2) * s, (y0 - CAP_H) * s, (cx + CAP_W / 2) * s,
                            (y0 + STROKE) * s), radius=CAP_R * s, fill=outline)
    # the cap is round on top only
    draw.rectangle(((cx - CAP_W / 2) * s, (y0 - CAP_H / 2) * s, (cx + CAP_W / 2) * s,
                    (y0 + STROKE) * s), fill=outline)


def bar_boxes():
    x0, y0, x1, y1 = body_box()
    top, bottom = y0 + INSET, y1 - INSET
    h = (bottom - top - (BARS - 1) * BAR_GAP) / BARS
    boxes = []
    for i in range(BARS):  # from the bottom
        b = bottom - i * (h + BAR_GAP)
        boxes.append((x0 + INSET, b - h, x1 - INSET, b))
    return boxes


def cavity_mask():
    x0, y0, x1, y1 = body_box()
    mask = Image.new("L", (WIDTH * SS, HEIGHT * SS), 0)
    r = BODY_R - INSET
    ImageDraw.Draw(mask).rounded_rectangle(((x0 + INSET) * SS, (y0 + INSET) * SS,
                                            (x1 - INSET) * SS, (y1 - INSET) * SS),
                                           radius=r * SS, fill=255)
    return mask


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def bar_colour(state, i):
    if state < 2:
        return LOW
    return mix(GREEN_BOTTOM, GREEN_TOP, i / (BARS - 1))


def battery_frame(state, head=None, outline=OUTLINE):
    """state: filled bars; head: bar of the pulse (None for the still frame)."""
    img, draw = canvas()
    battery(draw, outline)
    bars = Image.new("RGB", img.size, BLACK)
    bd = ImageDraw.Draw(bars)
    for i, (x0, y0, x1, y1) in enumerate(bar_boxes()):
        colour = EMPTY
        if i < state:
            colour = bar_colour(state, i)
        elif head is not None and 0 <= head - i < len(PULSE):
            light = mix(bar_colour(state, i), (255, 255, 255), 0.35)
            colour = mix(EMPTY, light, PULSE[head - i])
        bd.rounded_rectangle((x0 * SS, y0 * SS, x1 * SS, y1 * SS), radius=BAR_R * SS, fill=colour)
    img.paste(bars, (0, 0), cavity_mask())
    return finish(img)


def symbol_frame(outline, symbol):
    img, draw = canvas()
    battery(draw, outline)
    x0, y0, x1, y1 = body_box()
    symbol(draw, WIDTH / 2 * SS, (y0 + y1) / 2 * SS, SS)
    return finish(img)


def exclamation(draw, cx, cy, s):
    draw.rounded_rectangle((cx - 18 * s, cy - 120 * s, cx + 18 * s, cy + 40 * s), radius=18 * s,
                           fill=WARN)
    draw.ellipse((cx - 22 * s, cy + 74 * s, cx + 22 * s, cy + 118 * s), fill=WARN)


def thermometer(draw, cx, cy, s):
    draw.rounded_rectangle((cx - 26 * s, cy - 150 * s, cx + 26 * s, cy + 40 * s), radius=26 * s,
                           fill=HOT)
    draw.ellipse((cx - 54 * s, cy + 14 * s, cx + 54 * s, cy + 122 * s), fill=HOT)
    draw.rounded_rectangle((cx - 10 * s, cy - 130 * s, cx + 10 * s, cy + 50 * s), radius=10 * s,
                           fill=BLACK)
    draw.ellipse((cx - 34 * s, cy + 34 * s, cx + 34 * s, cy + 102 * s), fill=BLACK)
    draw.rounded_rectangle((cx - 10 * s, cy - 60 * s, cx + 10 * s, cy + 50 * s), radius=10 * s,
                           fill=HOT)
    draw.ellipse((cx - 22 * s, cy + 46 * s, cx + 22 * s, cy + 90 * s), fill=HOT)


def frames():
    """(image, disp_time, min_level, max_level) in the order of animation.txt."""
    out = []
    for state in range(BARS):
        lo, hi = state * 10, state * 10 + 9
        steps = list(range(state, BARS + 1))  # the head leaves the top bar on the last step
        still = (CYCLE_MS - STEP_MS * len(steps)) // FIRST_FRAME_REPEATS
        out.append((battery_frame(state), still, lo, hi))
        out += [(battery_frame(state, head), STEP_MS, lo, hi) for head in steps]
    out.append((battery_frame(BARS), CYCLE_MS // FIRST_FRAME_REPEATS, 100, 100))
    return out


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
    pct_px = int(FONT_PX * SS * 0.66)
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


def animation_txt(timeline):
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
        "# frame: disp_time min_level max_level (for each ten percent: the still battery, then "
        "the steps of the pulse)",
    ]
    lines += [f"frame: {ms} {lo} {hi}" for _, ms, lo, hi in timeline]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--font", required=True, type=Path, help="InterDisplay-Medium.otf")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    images = args.out / "images"
    images.mkdir(parents=True, exist_ok=True)
    timeline = frames()
    save_frames([image for image, *_ in timeline], images / "battery_scale.png")
    symbol_frame(UNKNOWN, exclamation).save(images / "battery_fail.png", optimize=True)
    symbol_frame(HOT, thermometer).save(images / "battery_overheat.png", optimize=True)
    font_image(args.font).save(images / "percent_font.png", optimize=True)
    (args.out / "animation.txt").write_text(animation_txt(timeline))


if __name__ == "__main__":
    main()
