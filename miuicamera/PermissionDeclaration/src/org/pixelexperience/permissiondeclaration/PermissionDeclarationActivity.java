/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.permissiondeclaration;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextUtils;
import android.text.style.StyleSpan;
import android.util.Log;

/**
 * Shows the permission declaration of a system app, the HyperOS camera, and returns the user's
 * answer to it, in place of the HyperOS Security app.
 *
 * <p>The camera starts it for a result with miui.intent.action.SYSTEM_PERMISSION_DECLARE(_NEW)
 * and these extras: {@link #EXTRA_ALL_PURPOSE}, the purpose of the app; {@link #EXTRA_RUNTIME_PERM}
 * and {@link #EXTRA_RUNTIME_PERM_DESC}, the permissions it will ask for and what each is for;
 * {@link #EXTRA_SHOW_LOCKED}, whether it was opened over the lock screen. It takes
 * {@link #RESULT_ACCEPTED} as the user's consent, which it keeps so that it does not ask again,
 * and {@link #RESULT_DECLINED} as a refusal, on which it closes. The runtime permissions
 * themselves are asked by the camera afterwards, with the system dialogs.
 */
public final class PermissionDeclarationActivity extends Activity {
    private static final String TAG = "PermissionDeclaration";

    static final String EXTRA_ALL_PURPOSE = "all_purpose";
    static final String EXTRA_RUNTIME_PERM = "runtime_perm";
    static final String EXTRA_RUNTIME_PERM_DESC = "runtime_perm_desc";
    static final String EXTRA_SHOW_LOCKED = "show_locked";

    /** The answers of the HyperOS Security app. */
    static final int RESULT_ACCEPTED = RESULT_FIRST_USER;
    static final int RESULT_DECLINED = 666;

    private AlertDialog mDialog;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        final ApplicationInfo caller = systemCaller();
        if (caller == null) {
            // Only system apps declare their permissions here, and only for a result.
            Log.w(TAG, "Not started for a result by a system app: " + getCallingPackage());
            setResult(RESULT_CANCELED);
            finish();
            return;
        }

        final Intent intent = getIntent();
        if (intent.getBooleanExtra(EXTRA_SHOW_LOCKED, false)) {
            setShowWhenLocked(true);
        }

        final PackageManager pm = getPackageManager();
        final CharSequence label = caller.loadLabel(pm);
        mDialog = new AlertDialog.Builder(this)
                .setIcon(caller.loadIcon(pm))
                .setTitle(getString(R.string.declaration_title, label))
                .setMessage(message(intent, label))
                .setPositiveButton(R.string.declaration_accept,
                        (dialog, which) -> answer(RESULT_ACCEPTED))
                .setNegativeButton(R.string.declaration_decline,
                        (dialog, which) -> answer(RESULT_DECLINED))
                // Back declines, as the Disagree button does; a touch outside does nothing.
                .setOnCancelListener(dialog -> answer(RESULT_DECLINED))
                .create();
        mDialog.setCanceledOnTouchOutside(false);
        mDialog.show();
    }

    @Override
    protected void onDestroy() {
        // Recreated on a configuration change, the activity shows the declaration again.
        if (mDialog != null) {
            mDialog.setOnCancelListener(null);
            mDialog.dismiss();
            mDialog = null;
        }
        super.onDestroy();
    }

    private void answer(int result) {
        setResult(result);
        finish();
    }

    /** The application of the caller when it is a system app that waits for a result. */
    private ApplicationInfo systemCaller() {
        final String callingPackage = getCallingPackage();
        if (callingPackage == null) {
            return null;
        }
        try {
            final ApplicationInfo info = getPackageManager().getApplicationInfo(callingPackage,
                    PackageManager.ApplicationInfoFlags.of(0));
            return (info.flags & ApplicationInfo.FLAG_SYSTEM) != 0 ? info : null;
        } catch (PackageManager.NameNotFoundException e) {
            return null;
        }
    }

    /** The purpose of the app, then each permission in bold with what it is for. */
    private CharSequence message(Intent intent, CharSequence label) {
        final SpannableStringBuilder text = new SpannableStringBuilder();
        final String purpose = intent.getStringExtra(EXTRA_ALL_PURPOSE);
        text.append(TextUtils.isEmpty(purpose)
                ? getString(R.string.declaration_message, label) : purpose);

        final String[] permissions = intent.getStringArrayExtra(EXTRA_RUNTIME_PERM);
        final String[] descriptions = intent.getStringArrayExtra(EXTRA_RUNTIME_PERM_DESC);
        if (permissions == null) {
            return text;
        }
        for (int i = 0; i < permissions.length; i++) {
            if (TextUtils.isEmpty(permissions[i])) {
                continue;
            }
            text.append("\n\n");
            final int start = text.length();
            text.append(permissions[i]);
            text.setSpan(new StyleSpan(Typeface.BOLD), start, text.length(),
                    Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            if (descriptions != null && i < descriptions.length
                    && !TextUtils.isEmpty(descriptions[i])) {
                text.append('\n').append(descriptions[i]);
            }
        }
        return text;
    }
}
