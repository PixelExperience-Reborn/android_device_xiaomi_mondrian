/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.content.Intent;
import android.os.Bundle;

import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.SeekBarPreference;
import androidx.preference.TwoStatePreference;

import com.android.settingslib.widget.MainSwitchPreference;
import com.android.settingslib.widget.SelectorWithWidgetPreference;
import com.android.settingslib.widget.SettingsBasePreferenceFragment;

/** Dolby Atmos: on/off, the sound mode, its settings and the way to the equalizer. */
public class DolbySettingsFragment extends SettingsBasePreferenceFragment
        implements DolbyController.Listener {
    private static final String KEY_ENABLE = "dolby_enable";
    private static final String KEY_UNAVAILABLE = "dolby_unavailable";
    private static final String KEY_PROFILE_PREFIX = "dolby_profile_";
    private static final String KEY_EQUALIZER = "dolby_equalizer";
    private static final String KEY_MODE = "dolby_mode";
    private static final String KEY_TUNE_PREFIX = "dolby_tune_";
    private static final String KEY_MODE_RESET = "dolby_mode_reset";

    private static final DolbyController.Tune[] SWITCHES = {
            DolbyController.Tune.BASS,
            DolbyController.Tune.VIRTUALIZER,
            DolbyController.Tune.DIALOGUE,
            DolbyController.Tune.LEVELER,
    };
    private static final DolbyController.Tune[] AMOUNTS = {
            DolbyController.Tune.DIALOGUE_AMOUNT,
            DolbyController.Tune.LEVELER_AMOUNT,
    };
    /** The switch each amount depends on, by index of {@link #AMOUNTS}. */
    private static final DolbyController.Tune[] AMOUNT_SWITCHES = {
            DolbyController.Tune.DIALOGUE,
            DolbyController.Tune.LEVELER,
    };

    private DolbyController mController;
    private MainSwitchPreference mEnable;
    private Preference mUnavailable;
    private final SelectorWithWidgetPreference[] mProfiles =
            new SelectorWithWidgetPreference[DolbyController.PROFILES.length];
    private Preference mEqualizer;
    private PreferenceCategory mMode;
    private final TwoStatePreference[] mSwitches = new TwoStatePreference[SWITCHES.length];
    private final SeekBarPreference[] mAmounts = new SeekBarPreference[AMOUNTS.length];
    private Preference mModeReset;

    @Override
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {
        setPreferencesFromResource(R.xml.dolby_settings, rootKey);
        mController = DolbyController.get(requireContext());

        mEnable = findPreference(KEY_ENABLE);
        mEnable.setOnPreferenceChangeListener((preference, value) -> {
            mController.setEnabled((Boolean) value);
            return true;
        });
        mUnavailable = findPreference(KEY_UNAVAILABLE);

        for (int i = 0; i < mProfiles.length; i++) {
            int profile = DolbyController.PROFILES[i];
            mProfiles[i] = findPreference(KEY_PROFILE_PREFIX + profile);
            mProfiles[i].setOnClickListener(preference -> mController.setProfile(profile));
        }

        mEqualizer = findPreference(KEY_EQUALIZER);
        mEqualizer.setIntent(new Intent(requireContext(), EqualizerActivity.class));

        mMode = findPreference(KEY_MODE);
        for (int i = 0; i < SWITCHES.length; i++) {
            DolbyController.Tune tune = SWITCHES[i];
            mSwitches[i] = findPreference(KEY_TUNE_PREFIX + tune.key);
            mSwitches[i].setOnPreferenceChangeListener((preference, value) -> {
                mController.setTune(mController.getProfile(), tune, (Boolean) value ? 1 : 0);
                return true;
            });
        }
        for (int i = 0; i < AMOUNTS.length; i++) {
            DolbyController.Tune tune = AMOUNTS[i];
            mAmounts[i] = findPreference(KEY_TUNE_PREFIX + tune.key);
            mAmounts[i].setMin(0);
            mAmounts[i].setMax(tune.max);
            mAmounts[i].setUpdatesContinuously(false);
            mAmounts[i].setOnPreferenceChangeListener((preference, value) -> {
                mController.setTune(mController.getProfile(), tune, (Integer) value);
                return true;
            });
        }
        mModeReset = findPreference(KEY_MODE_RESET);
        mModeReset.setOnPreferenceClickListener(preference -> {
            mController.resetTunes(mController.getProfile());
            return true;
        });
    }

    @Override
    public void onResume() {
        super.onResume();
        mController.addListener(this);
        update();
    }

    @Override
    public void onPause() {
        mController.removeListener(this);
        super.onPause();
    }

    @Override
    public void onDolbyChanged() {
        update();
    }

    private void update() {
        boolean available = mController.isAvailable();
        boolean enabled = mController.isEnabled();
        boolean active = available && enabled;

        mEnable.setChecked(enabled);
        mEnable.setEnabled(available);
        mUnavailable.setVisible(!available);

        int profile = mController.getProfile();
        for (int i = 0; i < mProfiles.length; i++) {
            mProfiles[i].setChecked(DolbyController.PROFILES[i] == profile);
            mProfiles[i].setEnabled(active);
        }

        mEqualizer.setSummary(Equalizer.PRESET_TITLES[mController.getEqPreset()]);
        mEqualizer.setEnabled(active);

        mMode.setTitle(getString(R.string.dolby_mode_category,
                getString(DolbyController.profileTitle(profile))));
        for (int i = 0; i < SWITCHES.length; i++) {
            mSwitches[i].setChecked(mController.getTune(profile, SWITCHES[i]) != 0);
            mSwitches[i].setEnabled(active);
        }
        for (int i = 0; i < AMOUNTS.length; i++) {
            mAmounts[i].setValue(mController.getTune(profile, AMOUNTS[i]));
            mAmounts[i].setEnabled(active && mController.getTune(profile, AMOUNT_SWITCHES[i]) != 0);
        }
        mModeReset.setEnabled(active && mController.isTuned(profile));
    }
}
