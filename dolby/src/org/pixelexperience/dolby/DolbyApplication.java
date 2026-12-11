/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.app.Application;
import android.content.ComponentName;
import android.content.pm.PackageManager;
import android.util.Log;

/** Starts the Dolby control with the persistent process, or hides it without the hardware. */
public class DolbyApplication extends Application {
    private static final String TAG = "MondrianDolby";

    private static final Class<?>[] COMPONENTS = {
            DolbyActivity.class,
            EqualizerActivity.class,
            DolbySummaryProvider.class,
            DolbyTileService.class,
    };

    @Override
    public void onCreate() {
        super.onCreate();
        boolean supported = DolbyController.isSupported();
        setComponentsEnabled(supported);
        if (!supported) {
            Log.i(TAG, DolbyController.PROP_DAX_SUPPORT + " is not set, Dolby control disabled");
            return;
        }
        DolbyController.get(this).start();
    }

    private void setComponentsEnabled(boolean enabled) {
        PackageManager pm = getPackageManager();
        int state = enabled
                ? PackageManager.COMPONENT_ENABLED_STATE_DEFAULT
                : PackageManager.COMPONENT_ENABLED_STATE_DISABLED;
        for (Class<?> component : COMPONENTS) {
            ComponentName name = new ComponentName(this, component);
            if (pm.getComponentEnabledSetting(name) != state) {
                pm.setComponentEnabledSetting(name, state, PackageManager.DONT_KILL_APP);
            }
        }
    }
}
