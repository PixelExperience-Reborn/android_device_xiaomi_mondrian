/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.os.Bundle;

import androidx.preference.PreferenceCategory;

import com.android.settingslib.widget.SelectorWithWidgetPreference;
import com.android.settingslib.widget.SettingsBasePreferenceFragment;

/** The graphic equalizer and its presets; moving a band selects the custom preset. */
public class EqualizerFragment extends SettingsBasePreferenceFragment
        implements DolbyController.Listener {
    private static final String KEY_GRAPH = "dolby_eq_graph";
    private static final String KEY_PRESETS = "dolby_eq_presets";
    private static final String KEY_PRESET_PREFIX = "dolby_eq_preset_";

    private DolbyController mController;
    private EqualizerPreference mGraph;
    private final SelectorWithWidgetPreference[] mPresets =
            new SelectorWithWidgetPreference[Equalizer.PRESET_COUNT];

    @Override
    public void onCreatePreferences(Bundle savedInstanceState, String rootKey) {
        setPreferencesFromResource(R.xml.dolby_equalizer, rootKey);
        mController = DolbyController.get(requireContext());

        mGraph = findPreference(KEY_GRAPH);
        mGraph.setListener(gains -> mController.setCustomEqGains(gains));

        PreferenceCategory presets = findPreference(KEY_PRESETS);
        for (int i = 0; i < Equalizer.PRESET_COUNT; i++) {
            int preset = i;
            SelectorWithWidgetPreference preference =
                    new SelectorWithWidgetPreference(presets.getContext());
            preference.setKey(KEY_PRESET_PREFIX + preset);
            preference.setTitle(Equalizer.PRESET_TITLES[preset]);
            preference.setPersistent(false);
            preference.setOnClickListener(p -> mController.setEqPreset(preset));
            presets.addPreference(preference);
            mPresets[i] = preference;
        }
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
        boolean active = mController.isAvailable() && mController.isEnabled();
        mGraph.setGains(mController.getEqGains());
        mGraph.setEnabled(active);
        int selected = mController.getEqPreset();
        for (int i = 0; i < mPresets.length; i++) {
            mPresets[i].setChecked(i == selected);
            mPresets[i].setEnabled(active);
        }
    }
}
