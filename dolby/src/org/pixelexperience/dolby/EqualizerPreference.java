/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.content.Context;
import android.util.AttributeSet;

import androidx.annotation.NonNull;
import androidx.preference.Preference;
import androidx.preference.PreferenceViewHolder;

import java.util.Arrays;

/** Hosts the {@link EqualizerView} in the preference list. */
public class EqualizerPreference extends Preference {
    private float[] mGains = new float[Equalizer.BANDS];
    private EqualizerView.Listener mListener;

    public EqualizerPreference(Context context, AttributeSet attrs) {
        super(context, attrs);
        setLayoutResource(R.layout.dolby_equalizer_preference);
        setSelectable(false);
        setPersistent(false);
    }

    public void setListener(EqualizerView.Listener listener) {
        mListener = listener;
    }

    /** Rebinds only on a change, so a drag in progress is not interrupted. */
    public void setGains(float[] gains) {
        if (!Arrays.equals(mGains, gains)) {
            mGains = gains.clone();
            notifyChanged();
        }
    }

    @Override
    public void onBindViewHolder(@NonNull PreferenceViewHolder holder) {
        super.onBindViewHolder(holder);
        holder.setDividerAllowedAbove(false);
        holder.setDividerAllowedBelow(false);
        EqualizerView view = (EqualizerView) holder.findViewById(R.id.dolby_equalizer);
        view.setEnabled(isEnabled());
        view.setGains(mGains);
        view.setListener(gains -> {
            mGains = gains;
            if (mListener != null) {
                mListener.onGainsChanged(gains.clone());
            }
        });
    }
}
