/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.content.Context;
import android.util.AttributeSet;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.preference.PreferenceViewHolder;

import com.android.settingslib.widget.SliderPreference;

/**
 * The slider of Settings with its value under the title. The value follows the finger, while the
 * preference itself changes when the slider is released.
 */
public class AmountPreference extends SliderPreference {
    public AmountPreference(Context context, AttributeSet attrs) {
        super(context, attrs);
    }

    @Override
    public CharSequence getSummary() {
        return format(getValue());
    }

    @Override
    public void onBindViewHolder(@NonNull PreferenceViewHolder holder) {
        super.onBindViewHolder(holder);
        TextView summary = (TextView) holder.findViewById(android.R.id.summary);
        // Set directly: a new bind would put the slider back to the preference's value.
        setExtraChangeListener((slider, value, fromUser) -> {
            if (fromUser) {
                summary.setText(format((int) value));
            }
        });
    }

    private String format(int value) {
        return getContext().getString(R.string.dolby_amount_value, value, getMax());
    }
}
