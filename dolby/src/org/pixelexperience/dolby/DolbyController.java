/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioDeviceAttributes;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemProperties;
import android.service.quicksettings.TileService;
import android.util.Log;

import java.util.ArrayList;
import java.util.List;

/**
 * Owns the Dolby effect of the process and the user's Dolby settings.
 *
 * <p>The state (on/off, profile, equalizer) is kept in device protected storage and applied to
 * the effect whenever it is created: at boot, when control comes back and after an audioserver
 * restart. On the first start the on/off state and the profile are taken from the Dolby media
 * service. The controller also follows the media volume, which the effect needs to know (see
 * {@link #applyPregain}). Every method runs on the main thread.
 */
public final class DolbyController {
    private static final String TAG = "MondrianDolby";

    static final String PROP_DAX_SUPPORT = "ro.vendor.audio.dolby.dax.support";

    /** The Dolby profiles offered, as HyperOS does: Dynamic, Movie, Music, Voice. */
    static final int PROFILE_DYNAMIC = 0;
    static final int PROFILE_MOVIE = 1;
    static final int PROFILE_MUSIC = 2;
    static final int PROFILE_VOICE = 8;
    static final int[] PROFILES = {PROFILE_DYNAMIC, PROFILE_MOVIE, PROFILE_MUSIC, PROFILE_VOICE};

    /** Profiles of the stock dax-default.xml, all of which take the equalizer. */
    private static final int DEFAULT_PROFILE_COUNT = 9;

    /**
     * Settings of the phone speakers in each sound mode. They go to the speaker
     * endpoint of the profile only: headphones and other outputs have their own
     * values in the stock dax-default.xml (no volume leveler on headphones in
     * Dynamic and Music, another dialogue enhancer amount) and keep them, as on
     * HyperOS. The defaults, in the order of {@link #PROFILES}, are the stock
     * speaker values, except the bass enhancer: off in every stock profile, on
     * here for Dynamic and Music while the volume leaves room for it, see
     * {@link #isLoud}.
     */
    public enum Tune {
        BASS("bass", DaxEffect.PARAM_BASS_ENHANCER_ENABLE, 1, 1, 0, 1, 0),
        VIRTUALIZER("virtualizer", DaxEffect.PARAM_SPEAKER_VIRTUALIZER, 1, 0, 1, 0, 0),
        DIALOGUE("dialogue", DaxEffect.PARAM_DIALOGUE_ENHANCER_ENABLE, 1, 1, 1, 0, 1),
        DIALOGUE_AMOUNT("dialogue_amount", DaxEffect.PARAM_DIALOGUE_ENHANCER_AMOUNT, 16,
                3, 6, 6, 6),
        LEVELER("leveler", DaxEffect.PARAM_VOLUME_LEVELER_ENABLE, 1, 1, 1, 1, 1),
        LEVELER_AMOUNT("leveler_amount", DaxEffect.PARAM_VOLUME_LEVELER_AMOUNT, 10, 0, 0, 2, 0);

        final String key;
        final int parameter;
        final int max;
        private final int[] mDefaults;

        Tune(String key, int parameter, int max, int... defaults) {
            this.key = key;
            this.parameter = parameter;
            this.max = max;
            mDefaults = defaults;
        }

        int defaultValue(int profile) {
            for (int i = 0; i < PROFILES.length; i++) {
                if (PROFILES[i] == profile) {
                    return mDefaults[i];
                }
            }
            return mDefaults[0];
        }

        int clamp(int value) {
            return Math.max(0, Math.min(max, value));
        }
    }

    /** Virtual bass of the stock speaker endpoints, in the order of {@link #PROFILES}. */
    private static final int[] VIRTUAL_BASS = {1, 0, 1, 1};

    private static final AudioAttributes MEDIA =
            new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build();

    private static final String PREFS = "dolby";
    private static final String KEY_ENABLED = "enabled";
    private static final String KEY_PROFILE = "profile";
    private static final String KEY_EQ_PRESET = "eq_preset";
    private static final String KEY_EQ_CUSTOM = "eq_custom";
    private static final String KEY_TUNE_PREFIX = "tune_";

    /** Above any other client, so the effect stays under our control. */
    private static final int EFFECT_PRIORITY = Integer.MAX_VALUE;

    private static final long RETRY_FIRST_MS = 1000;
    private static final long RETRY_MAX_MS = 30000;
    private static final long SERVER_UP_DELAY_MS = 500;
    private static final long EQ_APPLY_DELAY_MS = 40;
    private static final long SAVE_DELAY_MS = 1500;

    private static final int GAIN_UNKNOWN = -1;

    static final Uri SUMMARY_URI =
            Uri.parse("content://org.pixelexperience.dolby.summary/getDynamicSummary/dolby");

    /** Notified on the main thread when the state or the availability changes. */
    public interface Listener {
        void onDolbyChanged();
    }

    private static DolbyController sInstance;

    private final Context mContext;
    private final SharedPreferences mPrefs;
    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private final List<Listener> mListeners = new ArrayList<>();

    private final Runnable mConnect = this::connect;
    private final Runnable mApplyEq = this::applyEq;
    private final Runnable mSave = this::save;
    private final Runnable mApplyTunes = this::applyTunes;

    private AudioManager mAudio;
    private DaxEffect mEffect;
    private boolean mHasControl;
    private boolean mStarted;
    /** Last gain the effect was told, or {@link #GAIN_UNKNOWN}. */
    private int mPregain = GAIN_UNKNOWN;
    private boolean mLoud;
    private long mRetryDelay = RETRY_FIRST_MS;
    private int mProfileCount = DEFAULT_PROFILE_COUNT;

    private final AudioManager.AudioServerStateCallback mServerCallback =
            new AudioManager.AudioServerStateCallback() {
                @Override
                public void onAudioServerDown() {
                    Log.i(TAG, "audioserver down, releasing the Dolby effect");
                    mHandler.removeCallbacks(mConnect);
                    releaseEffect();
                    notifyChanged(true);
                }

                @Override
                public void onAudioServerUp() {
                    Log.i(TAG, "audioserver up, restoring the Dolby effect");
                    mRetryDelay = RETRY_FIRST_MS;
                    mHandler.removeCallbacks(mConnect);
                    mHandler.postDelayed(mConnect, SERVER_UP_DELAY_MS);
                }
            };

    private final BroadcastReceiver mVolumeReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (intent.getIntExtra(AudioManager.EXTRA_VOLUME_STREAM_TYPE, -1)
                    == AudioManager.STREAM_MUSIC) {
                onMediaVolumeChanged();
            }
        }
    };

    public static synchronized DolbyController get(Context context) {
        if (sInstance == null) {
            sInstance = new DolbyController(context.getApplicationContext());
        }
        return sInstance;
    }

    static boolean isSupported() {
        return SystemProperties.getBoolean(PROP_DAX_SUPPORT, false);
    }

    static SharedPreferences prefs(Context context) {
        return context.createDeviceProtectedStorageContext()
                .getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private DolbyController(Context context) {
        mContext = context;
        mPrefs = prefs(context);
    }

    /** Creates the effect and keeps it; called once by the application at process start. */
    void start() {
        if (mStarted || !isSupported()) {
            return;
        }
        mStarted = true;
        mAudio = mContext.getSystemService(AudioManager.class);
        if (mAudio != null) {
            try {
                mAudio.setAudioServerStateCallback(mContext.getMainExecutor(), mServerCallback);
            } catch (RuntimeException e) {
                Log.w(TAG, "No audioserver state callback: " + e);
            }
            // Both come from AudioService: the volume, and the output it applies to.
            IntentFilter filter = new IntentFilter(AudioManager.VOLUME_CHANGED_ACTION);
            filter.addAction(AudioManager.STREAM_DEVICES_CHANGED_ACTION);
            mContext.registerReceiver(mVolumeReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        }
        connect();
    }

    public void addListener(Listener listener) {
        if (!mListeners.contains(listener)) {
            mListeners.add(listener);
        }
    }

    public void removeListener(Listener listener) {
        mListeners.remove(listener);
    }

    /** Whether the effect is there to be controlled. */
    public boolean isAvailable() {
        return mEffect != null;
    }

    public boolean isEnabled() {
        return mPrefs.getBoolean(KEY_ENABLED, false);
    }

    public void setEnabled(boolean enabled) {
        if (enabled == isEnabled() && mPrefs.contains(KEY_ENABLED)) {
            return;
        }
        mPrefs.edit().putBoolean(KEY_ENABLED, enabled).apply();
        if (mEffect != null) {
            if (enabled) {
                mEffect.setProfile(getProfile());
            }
            mEffect.setEnabled(enabled);
            mPregain = GAIN_UNKNOWN;
            applyPregain();
            checkEffect();
        }
        notifyChanged(true);
    }

    public int getProfile() {
        return validProfile(mPrefs.getInt(KEY_PROFILE, PROFILE_DYNAMIC));
    }

    public void setProfile(int profile) {
        profile = validProfile(profile);
        if (profile == getProfile() && mPrefs.contains(KEY_PROFILE)) {
            return;
        }
        mPrefs.edit().putInt(KEY_PROFILE, profile).apply();
        if (mEffect != null) {
            mEffect.setProfile(profile);
            checkEffect();
        }
        notifyChanged(true);
    }

    public int getEqPreset() {
        int preset = mPrefs.getInt(KEY_EQ_PRESET, Equalizer.PRESET_DEFAULT);
        return preset >= 0 && preset < Equalizer.PRESET_COUNT ? preset : Equalizer.PRESET_DEFAULT;
    }

    /** Gains of the selected preset, or the user's own ones for the custom preset. */
    public float[] getEqGains() {
        int preset = getEqPreset();
        if (preset == Equalizer.PRESET_CUSTOM) {
            return Equalizer.decode(mPrefs.getString(KEY_EQ_CUSTOM, null));
        }
        return Equalizer.presetGains(preset);
    }

    public void setEqPreset(int preset) {
        if (preset < 0 || preset >= Equalizer.PRESET_COUNT || preset == getEqPreset()) {
            return;
        }
        mPrefs.edit().putInt(KEY_EQ_PRESET, preset).apply();
        scheduleEqApply();
        notifyChanged(false);
    }

    /** Sets the user's own gains, which selects the custom preset. */
    public void setCustomEqGains(float[] gains) {
        if (gains == null || gains.length != Equalizer.BANDS) {
            return;
        }
        float[] snapped = new float[Equalizer.BANDS];
        for (int i = 0; i < Equalizer.BANDS; i++) {
            snapped[i] = Equalizer.snap(gains[i]);
        }
        mPrefs.edit()
                .putInt(KEY_EQ_PRESET, Equalizer.PRESET_CUSTOM)
                .putString(KEY_EQ_CUSTOM, Equalizer.encode(snapped))
                .apply();
        scheduleEqApply();
        notifyChanged(false);
    }

    /** A setting of a sound mode, see {@link Tune}. */
    public int getTune(int profile, Tune tune) {
        profile = validProfile(profile);
        return tune.clamp(mPrefs.getInt(tuneKey(profile, tune), tune.defaultValue(profile)));
    }

    public void setTune(int profile, Tune tune, int value) {
        profile = validProfile(profile);
        value = tune.clamp(value);
        String key = tuneKey(profile, tune);
        if (mPrefs.contains(key) && value == getTune(profile, tune)) {
            return;
        }
        mPrefs.edit().putInt(key, value).apply();
        scheduleTunesApply();
        notifyChanged(false);
    }

    /** Whether a setting of the mode differs from its default. */
    public boolean isTuned(int profile) {
        profile = validProfile(profile);
        for (Tune tune : Tune.values()) {
            if (getTune(profile, tune) != tune.defaultValue(profile)) {
                return true;
            }
        }
        return false;
    }

    /** Back to the defaults of the mode. */
    public void resetTunes(int profile) {
        profile = validProfile(profile);
        SharedPreferences.Editor editor = mPrefs.edit();
        for (Tune tune : Tune.values()) {
            editor.remove(tuneKey(profile, tune));
        }
        editor.apply();
        scheduleTunesApply();
        notifyChanged(false);
    }

    private static String tuneKey(int profile, Tune tune) {
        return KEY_TUNE_PREFIX + tune.key + "_" + profile;
    }

    private static int validProfile(int profile) {
        for (int p : PROFILES) {
            if (p == profile) {
                return profile;
            }
        }
        return PROFILE_DYNAMIC;
    }

    private void onMediaVolumeChanged() {
        if (mEffect == null) {
            return;
        }
        applyPregain();
        boolean loud = isLoud();
        if (loud != mLoud) {
            mLoud = loud;
            for (int i = 0; i < PROFILES.length; i++) {
                applyBass(i);
            }
        }
        checkEffect();
    }

    /**
     * Tells the effect how far the media volume lowers the signal ahead of it.
     * AudioFlinger applies the volume while mixing and the effect runs after
     * that, on the DSP, so without this the volume leveler takes a low volume
     * for a quiet recording. On HyperOS the patched AudioFlinger does this
     * (EffectDapController); AOSP has nothing of the kind.
     */
    private void applyPregain() {
        int gain = mediaGain();
        // As the stock: silence is not reported.
        if (mEffect == null || gain <= 0 || gain == mPregain) {
            return;
        }
        if (mEffect.setPregain(gain)) {
            mPregain = gain;
        }
    }

    /** Gain of the media volume on the current output (unsigned 8.24), or GAIN_UNKNOWN. */
    private int mediaGain() {
        if (mAudio == null) {
            return GAIN_UNKNOWN;
        }
        try {
            List<AudioDeviceAttributes> devices = mAudio.getDevicesForAttributes(MEDIA);
            if (devices.isEmpty()) {
                return GAIN_UNKNOWN;
            }
            AudioDeviceAttributes device = devices.get(0);
            if (mAudio.getDeviceVolumeBehavior(device)
                    != AudioManager.DEVICE_VOLUME_BEHAVIOR_VARIABLE) {
                // The output applies the volume itself (Bluetooth absolute volume, HDMI).
                return DaxEffect.UNITY_GAIN;
            }
            float db = mAudio.getStreamVolumeDb(AudioManager.STREAM_MUSIC,
                    mAudio.getStreamVolume(AudioManager.STREAM_MUSIC), device.getType());
            return (int) Math.round(
                    Math.min(1.0, Math.pow(10.0, db / 20.0)) * DaxEffect.UNITY_GAIN);
        } catch (RuntimeException e) {
            Log.w(TAG, "Media volume not known: " + e);
            return GAIN_UNKNOWN;
        }
    }

    /**
     * Whether the media volume is above two thirds, the threshold HyperOS uses
     * between its speaker tunings for low and high volume. Up there the signal
     * has no room left for the 12 dB the vendor tuning gives the bass enhancer
     * below 200 Hz: the regulator that protects the speakers would answer by
     * turning the sound down, so the bass enhancer stays off.
     */
    private boolean isLoud() {
        return mAudio != null && mAudio.getStreamVolume(AudioManager.STREAM_MUSIC) * 3
                > mAudio.getStreamMaxVolume(AudioManager.STREAM_MUSIC) * 2;
    }

    private void connect() {
        mHandler.removeCallbacks(mConnect);
        releaseEffect();
        DaxEffect effect = DaxEffect.create(EFFECT_PRIORITY);
        if (effect == null) {
            Log.w(TAG, "Dolby effect not created, retrying in " + mRetryDelay + " ms");
            mHandler.postDelayed(mConnect, mRetryDelay);
            mRetryDelay = Math.min(mRetryDelay * 2, RETRY_MAX_MS);
            notifyChanged(true);
            return;
        }
        mEffect = effect;
        effect.setControlStatusListener((e, granted) -> mHandler.post(() -> {
            if (mEffect != effect) {
                return;
            }
            Log.i(TAG, "Dolby effect control " + (granted ? "granted" : "lost"));
            // The control of a new effect is reported too, after connect() applied everything.
            if (granted && !mHasControl) {
                applyAll();
            }
            mHasControl = granted;
            notifyChanged(true);
        }));
        adoptServiceState(effect);
        mProfileCount = effect.getProfileCount(DEFAULT_PROFILE_COUNT);
        mHasControl = effect.hasControl();
        applyAll();
        if (mEffect != null) {
            mRetryDelay = RETRY_FIRST_MS;
            Log.i(TAG, "Dolby effect ready: " + (isEnabled() ? "on" : "off")
                    + ", profile " + getProfile() + ", equalizer preset " + getEqPreset());
        }
        notifyChanged(true);
    }

    /** On the first start the Dolby media service has the state of the device. */
    private void adoptServiceState(DaxEffect effect) {
        SharedPreferences.Editor editor = mPrefs.edit();
        boolean changed = false;
        if (!mPrefs.contains(KEY_ENABLED)) {
            editor.putBoolean(KEY_ENABLED, effect.getDmsEnabled(false));
            changed = true;
        }
        if (!mPrefs.contains(KEY_PROFILE)) {
            editor.putInt(KEY_PROFILE, validProfile(effect.getProfile(PROFILE_DYNAMIC)));
            changed = true;
        }
        if (changed) {
            editor.apply();
        }
    }

    private void applyAll() {
        if (mEffect == null) {
            return;
        }
        mHandler.removeCallbacks(mApplyEq);
        mHandler.removeCallbacks(mApplyTunes);
        mLoud = isLoud();
        mEffect.setProfile(getProfile());
        applyEqBands();
        applyTuneParameters();
        mEffect.setEnabled(isEnabled());
        mPregain = GAIN_UNKNOWN;
        applyPregain();
        checkEffect();
    }

    private void scheduleTunesApply() {
        if (!mHandler.hasCallbacks(mApplyTunes)) {
            mHandler.postDelayed(mApplyTunes, EQ_APPLY_DELAY_MS);
        }
    }

    private void applyTunes() {
        if (mEffect == null) {
            return;
        }
        applyTuneParameters();
        checkEffect();
        mHandler.removeCallbacks(mSave);
        mHandler.postDelayed(mSave, SAVE_DELAY_MS);
    }

    /**
     * Writes the speaker settings of every offered mode, so a mode change in the
     * service needs nothing more.
     */
    private void applyTuneParameters() {
        for (int i = 0; i < PROFILES.length; i++) {
            for (Tune tune : Tune.values()) {
                if (tune != Tune.BASS) {
                    mEffect.setSpeakerParameter(PROFILES[i], tune.parameter,
                            getTune(PROFILES[i], tune));
                }
            }
            applyBass(i);
            if (mEffect.isDead()) {
                return;
            }
        }
    }

    /**
     * Writes the bass enhancer of one mode, by index of {@link #PROFILES}. The
     * service copies its value to the virtual bass, so the stock value of the
     * virtual bass is written after it.
     */
    private void applyBass(int index) {
        int bass = mLoud ? 0 : getTune(PROFILES[index], Tune.BASS);
        mEffect.setSpeakerParameter(PROFILES[index], DaxEffect.PARAM_BASS_ENHANCER_ENABLE, bass);
        mEffect.setSpeakerParameter(PROFILES[index], DaxEffect.PARAM_VIRTUAL_BASS_ENABLE,
                VIRTUAL_BASS[index]);
    }

    private void scheduleEqApply() {
        if (!mHandler.hasCallbacks(mApplyEq)) {
            mHandler.postDelayed(mApplyEq, EQ_APPLY_DELAY_MS);
        }
    }

    private void applyEq() {
        if (mEffect == null) {
            return;
        }
        applyEqBands();
        checkEffect();
        mHandler.removeCallbacks(mSave);
        mHandler.postDelayed(mSave, SAVE_DELAY_MS);
    }

    /** The equalizer applies to every profile, so it follows a profile change. */
    private void applyEqBands() {
        int[] bands = Equalizer.toDaxBands(getEqGains());
        for (int profile = 0; profile < mProfileCount; profile++) {
            if (!mEffect.setProfileParameter(profile, DaxEffect.PARAM_GEQ_BAND_GAINS, bands)
                    && mEffect.isDead()) {
                return;
            }
        }
    }

    private void save() {
        if (mEffect != null) {
            mEffect.save();
            checkEffect();
        }
    }

    /** Reconnects when a call found the effect gone with audioserver. */
    private void checkEffect() {
        if (mEffect != null && mEffect.isDead()) {
            Log.w(TAG, "Dolby effect lost, reconnecting");
            releaseEffect();
            mHandler.removeCallbacks(mConnect);
            mHandler.postDelayed(mConnect, mRetryDelay);
            mRetryDelay = Math.min(mRetryDelay * 2, RETRY_MAX_MS);
        }
    }

    private void releaseEffect() {
        if (mEffect != null) {
            try {
                mEffect.release();
            } catch (RuntimeException e) {
                Log.w(TAG, "Dolby effect release: " + e);
            }
            mEffect = null;
        }
        mHasControl = false;
        mPregain = GAIN_UNKNOWN;
    }

    private void notifyChanged(boolean outside) {
        for (Listener listener : new ArrayList<>(mListeners)) {
            listener.onDolbyChanged();
        }
        if (!outside) {
            return;
        }
        mContext.getContentResolver().notifyChange(SUMMARY_URI, null);
        try {
            TileService.requestListeningState(mContext,
                    new ComponentName(mContext, DolbyTileService.class));
        } catch (RuntimeException e) {
            Log.w(TAG, "Tile not refreshed: " + e);
        }
    }

    /** Text for Settings and the tile: "On · Music" or "Off". */
    static CharSequence summary(Context context) {
        SharedPreferences prefs = prefs(context);
        if (!prefs.contains(KEY_ENABLED)) {
            return null;
        }
        if (!prefs.getBoolean(KEY_ENABLED, false)) {
            return context.getString(R.string.dolby_off);
        }
        int profile = validProfile(prefs.getInt(KEY_PROFILE, PROFILE_DYNAMIC));
        return context.getString(R.string.dolby_on_profile,
                context.getString(profileTitle(profile)));
    }

    static int profileTitle(int profile) {
        switch (profile) {
            case PROFILE_MOVIE:
                return R.string.dolby_profile_movie;
            case PROFILE_MUSIC:
                return R.string.dolby_profile_music;
            case PROFILE_VOICE:
                return R.string.dolby_profile_voice;
            default:
                return R.string.dolby_profile_dynamic;
        }
    }
}
