/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.media.audiofx.AudioEffect;
import android.util.Log;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.UUID;

/**
 * The Dolby Audio Processing (DAX3) effect of the stock vendor on the output mix.
 *
 * <p>The effect (libhwdap, processed on the ADSP) takes its commands through one parameter,
 * {@link #PARAM_VALUES}, with a little-endian payload: {@code [command, count, values...]}. A
 * read asks for {@code PARAM_VALUES + command} and gets the value in the first word. The Dolby
 * media service (vendor.dolby.hardware.dms) behind the effect keeps the tuning of every
 * profile and its endpoint (speaker, headphone) and stores the settings.
 */
final class DaxEffect {
    private static final String TAG = "MondrianDolby";

    /** Create by implementation UUID, whatever the type. */
    private static final UUID EFFECT_TYPE_NULL =
            UUID.fromString("ec7178ec-e5e1-4432-a3f4-4657e6795210");
    /** The "dap" effect of the stock audio_effects.xml. */
    static final UUID EFFECT_UUID_DAP = UUID.fromString("9d4921da-8225-4f29-aefa-39537a04bcaa");

    private static final int PARAM_VALUES = 5;
    /**
     * Effect parameter: the gain the signal got before the effect, an unsigned
     * 8.24 number. The stock AudioFlinger (EffectDapController) sends the volume
     * of the playing tracks in it.
     */
    private static final int PARAM_PREGAIN = 16;
    /** 0 dB for {@link #setPregain}. */
    static final int UNITY_GAIN = 1 << 24;

    private static final int CMD_ENABLE = 0;
    private static final int CMD_SET_PROFILE_PARAMETER = 0x01000000;
    private static final int CMD_SET_PROFILE_PORT_PARAMETER = 0x02000000;
    private static final int CMD_PROFILE_COUNT = 0x03000000;
    private static final int CMD_SAVE = 0x09000000;
    private static final int CMD_PROFILE = 0x0A000000;

    /** Port "internal_speaker" of the Dolby media service; it uses the speaker endpoint. */
    private static final int PORT_INTERNAL_SPEAKER = 0;

    /** Profile parameter: the 20 graphic equalizer band gains, in 1/16 dB. */
    static final int PARAM_GEQ_BAND_GAINS = 110;

    /*
     * Profile parameters of the stock Dolby media service (libdlbdsservice:
     * DsManager keeps one handler per id, from 100). The service clamps each
     * one to its range, so values out of range cannot reach the DSP. A profile
     * has an endpoint for the speaker, for headphones (wired, Bluetooth, USB)
     * and for other outputs, each with its own values in dax-default.xml:
     * setProfileParameter() writes to all of them, setSpeakerParameter() to the
     * speaker only.
     */
    /** Speaker virtualizer on/off; the service keeps it on the speaker endpoint. */
    static final int PARAM_SPEAKER_VIRTUALIZER = 102;
    /** Volume leveler on/off. */
    static final int PARAM_VOLUME_LEVELER_ENABLE = 103;
    /** Dialogue enhancer on/off. */
    static final int PARAM_DIALOGUE_ENHANCER_ENABLE = 105;
    /** Dialogue enhancer amount. */
    static final int PARAM_DIALOGUE_ENHANCER_AMOUNT = 108;
    /**
     * Bass enhancer on/off. The service also writes the same value to
     * {@link #PARAM_VIRTUAL_BASS_ENABLE}, which has to be written after it.
     */
    static final int PARAM_BASS_ENHANCER_ENABLE = 111;
    /** Virtual bass on/off; the service supports it on the speaker endpoint only. */
    static final int PARAM_VIRTUAL_BASS_ENABLE = 112;
    /** Volume leveler amount. */
    static final int PARAM_VOLUME_LEVELER_AMOUNT = 116;

    private final AudioEffect mEffect;
    private int mStatus = AudioEffect.SUCCESS;

    private DaxEffect(AudioEffect effect) {
        mEffect = effect;
    }

    /** Creates the effect on the output mix (session 0), or returns null if it cannot. */
    static DaxEffect create(int priority) {
        try {
            return new DaxEffect(new AudioEffect(EFFECT_TYPE_NULL, EFFECT_UUID_DAP, priority, 0));
        } catch (RuntimeException e) {
            Log.w(TAG, "Dolby effect not available: " + e);
            return null;
        }
    }

    void setControlStatusListener(AudioEffect.OnControlStatusChangeListener listener) {
        mEffect.setControlStatusListener(listener);
    }

    boolean hasControl() {
        try {
            return mEffect.hasControl();
        } catch (IllegalStateException e) {
            return false;
        }
    }

    /** True once a call reported that audioserver, and with it the effect, is gone. */
    boolean isDead() {
        return mStatus == AudioEffect.ERROR_DEAD_OBJECT || mStatus == AudioEffect.ERROR_NO_INIT;
    }

    void release() {
        mEffect.release();
    }

    /** Whether the Dolby media service has the processing on. */
    boolean getDmsEnabled(boolean fallback) {
        int value = getValue(CMD_ENABLE, fallback ? 1 : 0);
        return value > 0;
    }

    /** Turns the processing on or off, in the Dolby media service and in the framework. */
    boolean setEnabled(boolean enabled) {
        boolean ok = setValue(CMD_ENABLE, enabled ? 1 : 0);
        try {
            ok &= check("setEnabled", mEffect.setEnabled(enabled));
        } catch (IllegalStateException e) {
            mStatus = AudioEffect.ERROR_NO_INIT;
            ok = false;
        }
        return ok;
    }

    int getProfile(int fallback) {
        return getValue(CMD_PROFILE, fallback);
    }

    boolean setProfile(int profile) {
        return setValue(CMD_PROFILE, profile);
    }

    int getProfileCount(int fallback) {
        int count = getValue(CMD_PROFILE_COUNT, fallback);
        return count > 0 ? count : fallback;
    }

    /** Sets a profile parameter on every endpoint of the profile. */
    boolean setProfileParameter(int profile, int parameter, int[] values) {
        ByteBuffer buffer = ByteBuffer.allocate((values.length + 4) * 4)
                .order(ByteOrder.LITTLE_ENDIAN);
        buffer.putInt(CMD_SET_PROFILE_PARAMETER).putInt(values.length + 1)
                .putInt(profile).putInt(parameter);
        for (int value : values) {
            buffer.putInt(value);
        }
        return set("setProfileParameter " + parameter, buffer.array());
    }

    /** Sets a profile parameter on the speaker endpoint and leaves the others alone. */
    boolean setSpeakerParameter(int profile, int parameter, int value) {
        if (parameter == PARAM_SPEAKER_VIRTUALIZER) {
            // The service ignores this one in the command for a port; the command
            // for a profile writes it to the speaker endpoint only.
            return setProfileParameter(profile, parameter, new int[] {value});
        }
        ByteBuffer buffer = ByteBuffer.allocate(24).order(ByteOrder.LITTLE_ENDIAN);
        buffer.putInt(CMD_SET_PROFILE_PORT_PARAMETER).putInt(3)
                .putInt(profile).putInt(PORT_INTERNAL_SPEAKER).putInt(parameter).putInt(value);
        return set("setSpeakerParameter " + parameter, buffer.array());
    }

    /** Tells the effect the gain the signal got before it, see {@link #PARAM_PREGAIN}. */
    boolean setPregain(int gain) {
        try {
            return check("setPregain", mEffect.setParameter(PARAM_PREGAIN, gain));
        } catch (IllegalStateException e) {
            mStatus = AudioEffect.ERROR_NO_INIT;
            return false;
        }
    }

    /** Asks the Dolby media service to store the current settings. */
    boolean save() {
        try {
            return check("save", mEffect.setParameter(PARAM_VALUES, CMD_SAVE));
        } catch (IllegalStateException e) {
            mStatus = AudioEffect.ERROR_NO_INIT;
            return false;
        }
    }

    private boolean setValue(int command, int value) {
        ByteBuffer buffer = ByteBuffer.allocate(12).order(ByteOrder.LITTLE_ENDIAN);
        buffer.putInt(command).putInt(1).putInt(value);
        return set("set 0x" + Integer.toHexString(command), buffer.array());
    }

    private int getValue(int command, int fallback) {
        byte[] value = new byte[12];
        try {
            if (!check("get 0x" + Integer.toHexString(command),
                    mEffect.getParameter(PARAM_VALUES + command, value))) {
                return fallback;
            }
        } catch (IllegalStateException e) {
            mStatus = AudioEffect.ERROR_NO_INIT;
            return fallback;
        }
        return ByteBuffer.wrap(value).order(ByteOrder.LITTLE_ENDIAN).getInt(0);
    }

    private boolean set(String what, byte[] payload) {
        try {
            return check(what, mEffect.setParameter(PARAM_VALUES, payload));
        } catch (IllegalStateException e) {
            mStatus = AudioEffect.ERROR_NO_INIT;
            return false;
        }
    }

    private boolean check(String what, int status) {
        mStatus = status < 0 ? status : AudioEffect.SUCCESS;
        if (status < 0) {
            Log.w(TAG, "Dolby effect: " + what + " failed: " + status);
            return false;
        }
        return true;
    }
}
