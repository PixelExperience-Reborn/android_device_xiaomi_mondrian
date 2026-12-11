/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;

/** Quick settings tile; the user adds it in the editor, it is not a default tile. */
public class DolbyTileService extends TileService implements DolbyController.Listener {
    private DolbyController mController;

    @Override
    public void onCreate() {
        super.onCreate();
        mController = DolbyController.get(this);
    }

    @Override
    public void onStartListening() {
        super.onStartListening();
        mController.addListener(this);
        update();
    }

    @Override
    public void onStopListening() {
        mController.removeListener(this);
        super.onStopListening();
    }

    @Override
    public void onClick() {
        if (mController.isAvailable()) {
            mController.setEnabled(!mController.isEnabled());
        }
    }

    @Override
    public void onDolbyChanged() {
        update();
    }

    private void update() {
        Tile tile = getQsTile();
        if (tile == null) {
            return;
        }
        tile.setLabel(getString(R.string.dolby_title));
        if (!mController.isAvailable()) {
            tile.setState(Tile.STATE_UNAVAILABLE);
            tile.setSubtitle(null);
        } else if (mController.isEnabled()) {
            tile.setState(Tile.STATE_ACTIVE);
            tile.setSubtitle(getString(DolbyController.profileTitle(mController.getProfile())));
        } else {
            tile.setState(Tile.STATE_INACTIVE);
            tile.setSubtitle(getString(R.string.dolby_off));
        }
        tile.updateTile();
    }
}
