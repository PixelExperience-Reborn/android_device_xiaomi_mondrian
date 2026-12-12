/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import java.util.Locale;

/**
 * The 10-band graphic equalizer shown to the user and its mapping onto the 20 bands of the
 * Dolby graphic equalizer, the same for every Dolby profile.
 */
final class Equalizer {
    /** Bands shown to the user, in Hz. */
    static final int[] FREQUENCIES = {31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000};
    static final int BANDS = FREQUENCIES.length;

    static final float MIN_DB = -6f;
    static final float MAX_DB = 6f;
    static final float STEP_DB = 0.5f;

    /** Center frequencies of the Dolby graphic equalizer bands (dax-default.xml), in Hz. */
    static final int[] DAX_FREQUENCIES = {
            47, 141, 234, 328, 469, 656, 844, 1031, 1313, 1688,
            2250, 3000, 3750, 4688, 5813, 7125, 9000, 11250, 13875, 19688,
    };

    static final int PRESET_DEFAULT = 0;
    static final int PRESET_CUSTOM = 9;
    static final int PRESET_COUNT = 10;

    static final int[] PRESET_TITLES = {
            R.string.dolby_eq_preset_default,
            R.string.dolby_eq_preset_rock,
            R.string.dolby_eq_preset_jazz,
            R.string.dolby_eq_preset_pop,
            R.string.dolby_eq_preset_classical,
            R.string.dolby_eq_preset_hiphop,
            R.string.dolby_eq_preset_blues,
            R.string.dolby_eq_preset_electronic,
            R.string.dolby_eq_preset_metal,
            R.string.dolby_eq_preset_custom,
    };

    /** Gains of the built-in presets, in dB, per band of {@link #FREQUENCIES}. */
    private static final float[][] PRESET_GAINS = {
            {0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f},
            {4.5f, 3.5f, 2f, 0f, -1f, -0.5f, 1f, 2.5f, 3.5f, 4f},
            {3f, 2f, 1f, 1.5f, -1f, -1f, 0f, 1f, 2f, 3f},
            {-1f, 0f, 1.5f, 3f, 3.5f, 2.5f, 1f, 0f, -0.5f, -1f},
            {4f, 3f, 2f, 1f, -0.5f, -0.5f, 0f, 1.5f, 2.5f, 3.5f},
            {5f, 4.5f, 2f, 2.5f, -0.5f, -1f, 0.5f, -0.5f, 1.5f, 2.5f},
            {2.5f, 2f, 1f, 0f, -1f, 0f, 1.5f, 2f, 1f, 0f},
            {4.5f, 4f, 1f, 0f, -1.5f, 1.5f, 0.5f, 1.5f, 4f, 4.5f},
            {4f, 3f, 2.5f, 0.5f, -1f, 1f, 2f, 3f, 3.5f, 2.5f},
    };

    private Equalizer() {}

    /** Gains of a built-in preset; the default one for {@link #PRESET_CUSTOM}. */
    static float[] presetGains(int preset) {
        if (preset < 0 || preset >= PRESET_GAINS.length) {
            preset = PRESET_DEFAULT;
        }
        return PRESET_GAINS[preset].clone();
    }

    static float snap(float db) {
        float clamped = Math.max(MIN_DB, Math.min(MAX_DB, db));
        return Math.round(clamped / STEP_DB) * STEP_DB;
    }

    /**
     * Gains of the Dolby bands, in 1/16 dB, interpolated on a logarithmic frequency axis between
     * the user bands and held flat beyond the first and the last one. Like MiSound on HyperOS,
     * the mean of the bands is taken out so the equalizer shapes the sound without raising or
     * lowering its overall level.
     */
    static int[] toDaxBands(float[] gains) {
        int[] bands = new int[DAX_FREQUENCIES.length];
        int sum = 0;
        for (int i = 0; i < bands.length; i++) {
            bands[i] = Math.round(gainAt(gains, DAX_FREQUENCIES[i]) * 16f);
            sum += bands[i];
        }
        int mean = sum / bands.length;
        for (int i = 0; i < bands.length; i++) {
            bands[i] -= mean;
        }
        return bands;
    }

    private static float gainAt(float[] gains, int frequency) {
        if (frequency <= FREQUENCIES[0]) {
            return gains[0];
        }
        for (int i = 1; i < BANDS; i++) {
            if (frequency <= FREQUENCIES[i]) {
                double low = Math.log(FREQUENCIES[i - 1]);
                double t = (Math.log(frequency) - low) / (Math.log(FREQUENCIES[i]) - low);
                return (float) (gains[i - 1] + t * (gains[i] - gains[i - 1]));
            }
        }
        return gains[BANDS - 1];
    }

    static String encode(float[] gains) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < gains.length; i++) {
            if (i > 0) {
                out.append(',');
            }
            out.append(String.format(Locale.ROOT, "%.1f", gains[i]));
        }
        return out.toString();
    }

    /** Parses {@link #encode} output; the default gains if it is missing or broken. */
    static float[] decode(String value) {
        float[] gains = presetGains(PRESET_DEFAULT);
        if (value == null) {
            return gains;
        }
        String[] parts = value.split(",");
        if (parts.length != BANDS) {
            return gains;
        }
        try {
            for (int i = 0; i < BANDS; i++) {
                gains[i] = snap(Float.parseFloat(parts[i]));
            }
        } catch (NumberFormatException e) {
            return presetGains(PRESET_DEFAULT);
        }
        return gains;
    }

    /** "+1.5", "0", "−2": a gain for display. */
    static String gainLabel(float db) {
        if (Math.abs(db) < STEP_DB / 2) {
            return "0";
        }
        boolean whole = Math.abs(db - Math.round(db)) < 0.01f;
        String number = whole
                ? String.format(Locale.getDefault(), "%d", Math.abs(Math.round(db)))
                : String.format(Locale.getDefault(), "%.1f", Math.abs(db));
        return (db > 0 ? "+" : "−") + number;
    }
}
