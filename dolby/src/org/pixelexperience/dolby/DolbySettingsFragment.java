/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.content.Intent;
import android.os.Bundle;

import androidx.preference.Preference;

import com.android.settingslib.widget.MainSwitchPreference;
import com.android.settingslib.widget.SelectorWithWidgetPreference;
import com.android.settingslib.widget.SettingsBasePreferenceFragment;

/** Dolby Atmos: on/off, the sound mode and the way to the equalizer. */
public class DolbySettingsFragment extends SettingsBasePreferenceFragment
        implements DolbyController.Listener {
    private static final String KEY_ENABLE = "dolby_enable";
    private static final String KEY_UNAVAILABLE = "dolby_unavailable";
    private static final String KEY_PROFILE_PREFIX = "dolby_profile_";
    private static final String KEY_EQUALIZER = "dolby_equalizer";

    private DolbyController mController;
    private MainSwitchPreference mEnable;
    private Preference mUnavailable;
    private final SelectorWithWidgetPreference[] mProfiles =
            new SelectorWithWidgetPreference[DolbyController.PROFILES.length];
    private Preference mEqualizer;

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
    }
}
