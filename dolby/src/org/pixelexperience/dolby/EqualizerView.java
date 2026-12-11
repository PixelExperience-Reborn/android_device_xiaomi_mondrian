/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.dolby;

import android.content.Context;
import android.content.res.ColorStateList;
import android.content.res.TypedArray;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.os.Bundle;
import android.util.AttributeSet;
import android.util.TypedValue;
import android.view.HapticFeedbackConstants;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewParent;
import android.widget.SeekBar;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.view.ViewCompat;
import androidx.core.view.accessibility.AccessibilityNodeInfoCompat;
import androidx.core.view.accessibility.AccessibilityNodeInfoCompat.AccessibilityActionCompat;
import androidx.core.view.accessibility.AccessibilityNodeInfoCompat.RangeInfoCompat;
import androidx.customview.widget.ExploreByTouchHelper;

import java.util.List;

/**
 * The graphic equalizer: one vertical slider per band from -6 to +6 dB, joined by the response
 * curve. A thumb is dragged directly; a tap elsewhere on a band sets it, and a drag that does
 * not start on a thumb scrolls the page.
 */
public class EqualizerView extends View {
    /** Called on every change made by the user, with a copy of the gains. */
    public interface Listener {
        void onGainsChanged(float[] gains);
    }

    private static final float DISABLED_ALPHA = 0.38f;

    private final float[] mGains = new float[Equalizer.BANDS];
    private final String[] mFrequencyLabels = new String[Equalizer.BANDS];

    private final Paint mTrackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint mActivePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint mThumbPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint mCurvePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint mFillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint mZeroPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint mLabelPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint mValuePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path mCurve = new Path();
    private final Path mFill = new Path();
    private final float[] mPointsX = new float[Equalizer.BANDS];
    private final float[] mPointsY = new float[Equalizer.BANDS];

    private final int mAccentColor;
    private final int mSecondaryColor;
    private final float mAxisWidth;
    private final float mEndPadding;
    private final float mValueRowHeight;
    private final float mFrequencyRowHeight;
    private final float mThumbRadius;
    private final float mActiveThumbRadius;
    private final float mGrabDistance;
    private final int mTouchSlop;

    private final AccessibilityHelper mAccessibilityHelper;

    private Listener mListener;
    private int mTrackingBand = -1;
    private int mPendingBand = -1;
    private float mDownX;
    private float mDownY;

    public EqualizerView(Context context) {
        this(context, null);
    }

    public EqualizerView(Context context, @Nullable AttributeSet attrs) {
        super(context, attrs);
        mAccentColor = themeColor(context, android.R.attr.colorAccent, 0xFF1A73E8);
        mSecondaryColor = themeColor(context, android.R.attr.textColorSecondary, 0x99000000);

        mAxisWidth = dp(36);
        mEndPadding = dp(4);
        mValueRowHeight = dp(28);
        mFrequencyRowHeight = dp(28);
        mThumbRadius = dp(9);
        mActiveThumbRadius = dp(12);
        mGrabDistance = dp(28);
        mTouchSlop = ViewConfiguration.get(context).getScaledTouchSlop();

        mTrackPaint.setStyle(Paint.Style.STROKE);
        mTrackPaint.setStrokeCap(Paint.Cap.ROUND);
        mTrackPaint.setStrokeWidth(dp(6));
        mTrackPaint.setColor(withAlpha(mSecondaryColor, 0.2f));

        mActivePaint.setStyle(Paint.Style.STROKE);
        mActivePaint.setStrokeCap(Paint.Cap.ROUND);
        mActivePaint.setStrokeWidth(dp(6));
        mActivePaint.setColor(mAccentColor);

        mThumbPaint.setStyle(Paint.Style.FILL);
        mThumbPaint.setColor(mAccentColor);

        mCurvePaint.setStyle(Paint.Style.STROKE);
        mCurvePaint.setStrokeWidth(dp(2));
        mCurvePaint.setStrokeJoin(Paint.Join.ROUND);
        mCurvePaint.setColor(withAlpha(mAccentColor, 0.6f));

        mFillPaint.setStyle(Paint.Style.FILL);
        mFillPaint.setColor(withAlpha(mAccentColor, 0.1f));

        mZeroPaint.setStyle(Paint.Style.STROKE);
        mZeroPaint.setStrokeWidth(dp(1));
        mZeroPaint.setColor(withAlpha(mSecondaryColor, 0.4f));
        mZeroPaint.setPathEffect(new DashPathEffect(new float[] {dp(4), dp(4)}, 0));

        mLabelPaint.setTextSize(sp(12));
        mLabelPaint.setColor(mSecondaryColor);

        mValuePaint.setTextSize(sp(11));
        mValuePaint.setTextAlign(Paint.Align.CENTER);

        for (int i = 0; i < Equalizer.BANDS; i++) {
            int frequency = Equalizer.FREQUENCIES[i];
            mFrequencyLabels[i] = frequency >= 1000
                    ? context.getString(R.string.dolby_eq_khz_short, frequency / 1000)
                    : Integer.toString(frequency);
        }

        mAccessibilityHelper = new AccessibilityHelper();
        ViewCompat.setAccessibilityDelegate(this, mAccessibilityHelper);
        setFocusable(true);
    }

    public void setListener(@Nullable Listener listener) {
        mListener = listener;
    }

    /** Shows the gains, unless the user is moving a slider. */
    public void setGains(float[] gains) {
        if (mTrackingBand >= 0 || gains == null || gains.length != Equalizer.BANDS) {
            return;
        }
        boolean changed = false;
        for (int i = 0; i < Equalizer.BANDS; i++) {
            if (mGains[i] != gains[i]) {
                mGains[i] = gains[i];
                changed = true;
            }
        }
        if (changed) {
            invalidate();
            mAccessibilityHelper.invalidateRoot();
        }
    }

    @Override
    public void setEnabled(boolean enabled) {
        super.setEnabled(enabled);
        setAlpha(enabled ? 1f : DISABLED_ALPHA);
        if (!enabled) {
            stopTracking();
            mPendingBand = -1;
        }
        mAccessibilityHelper.invalidateRoot();
    }

    @Override
    protected void onDraw(@NonNull Canvas canvas) {
        float top = graphTop();
        float bottom = graphBottom();
        float zeroY = yFor(0f);
        boolean rtl = getLayoutDirection() == LAYOUT_DIRECTION_RTL;

        // The scale: +6, 0 and -6 dB next to the graph, the units on the label rows.
        mLabelPaint.setTextAlign(rtl ? Paint.Align.LEFT : Paint.Align.RIGHT);
        float axisX = rtl ? getWidth() - mAxisWidth + dp(8) : mAxisWidth - dp(8);
        float textOffset = mLabelPaint.getTextSize() * 0.35f;
        canvas.drawText(Equalizer.gainLabel(Equalizer.MAX_DB), axisX, top + textOffset, mLabelPaint);
        canvas.drawText(Equalizer.gainLabel(0f), axisX, zeroY + textOffset, mLabelPaint);
        canvas.drawText(Equalizer.gainLabel(Equalizer.MIN_DB), axisX, bottom + textOffset,
                mLabelPaint);
        canvas.drawText(getContext().getString(R.string.dolby_eq_db_unit), axisX,
                rowBaseline(0f, mValueRowHeight), mLabelPaint);
        canvas.drawText(getContext().getString(R.string.dolby_eq_hz_unit), axisX,
                rowBaseline(getHeight() - mFrequencyRowHeight, mFrequencyRowHeight), mLabelPaint);

        canvas.drawLine(xFor(0), zeroY, xFor(Equalizer.BANDS - 1), zeroY, mZeroPaint);

        for (int i = 0; i < Equalizer.BANDS; i++) {
            mPointsX[i] = xFor(i);
            mPointsY[i] = yFor(mGains[i]);
        }
        buildCurve(top, bottom, zeroY);
        canvas.drawPath(mFill, mFillPaint);
        canvas.drawPath(mCurve, mCurvePaint);

        mLabelPaint.setTextAlign(Paint.Align.CENTER);
        float valueBaseline = rowBaseline(0f, mValueRowHeight);
        float frequencyBaseline =
                rowBaseline(getHeight() - mFrequencyRowHeight, mFrequencyRowHeight);
        for (int i = 0; i < Equalizer.BANDS; i++) {
            float x = mPointsX[i];
            float y = mPointsY[i];
            canvas.drawLine(x, top, x, bottom, mTrackPaint);
            if (Math.abs(y - zeroY) > 0.5f) {
                canvas.drawLine(x, zeroY, x, y, mActivePaint);
            }
            canvas.drawCircle(x, y, i == mTrackingBand ? mActiveThumbRadius : mThumbRadius,
                    mThumbPaint);

            boolean tracking = i == mTrackingBand;
            mValuePaint.setColor(tracking ? mAccentColor : mSecondaryColor);
            mValuePaint.setTypeface(tracking ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
            canvas.drawText(Equalizer.gainLabel(mGains[i]), x, valueBaseline, mValuePaint);
            canvas.drawText(mFrequencyLabels[i], x, frequencyBaseline, mLabelPaint);
        }
    }

    /** A smooth curve through the thumbs (Catmull-Rom as cubic Bézier) and its fill to 0 dB. */
    private void buildCurve(float top, float bottom, float zeroY) {
        mCurve.reset();
        mCurve.moveTo(mPointsX[0], mPointsY[0]);
        int last = Equalizer.BANDS - 1;
        for (int i = 0; i < last; i++) {
            int prev = Math.max(i - 1, 0);
            int next = Math.min(i + 2, last);
            float c1x = mPointsX[i] + (mPointsX[i + 1] - mPointsX[prev]) / 6f;
            float c1y = clamp(mPointsY[i] + (mPointsY[i + 1] - mPointsY[prev]) / 6f, top, bottom);
            float c2x = mPointsX[i + 1] - (mPointsX[next] - mPointsX[i]) / 6f;
            float c2y = clamp(mPointsY[i + 1] - (mPointsY[next] - mPointsY[i]) / 6f, top, bottom);
            mCurve.cubicTo(c1x, c1y, c2x, c2y, mPointsX[i + 1], mPointsY[i + 1]);
        }
        mFill.set(mCurve);
        mFill.lineTo(mPointsX[last], zeroY);
        mFill.lineTo(mPointsX[0], zeroY);
        mFill.close();
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (!isEnabled()) {
            return false;
        }
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: {
                int band = bandAt(event.getX());
                if (band < 0) {
                    return false;
                }
                mDownX = event.getX();
                mDownY = event.getY();
                mPendingBand = band;
                if (Math.abs(event.getY() - yFor(mGains[band])) <= mGrabDistance) {
                    startTracking(band);
                }
                return true;
            }
            case MotionEvent.ACTION_MOVE:
                if (mTrackingBand >= 0) {
                    setGainFromUser(mTrackingBand, gainFor(event.getY()));
                }
                return true;
            case MotionEvent.ACTION_UP:
                if (mTrackingBand >= 0) {
                    stopTracking();
                } else if (mPendingBand >= 0 && Math.hypot(event.getX() - mDownX,
                        event.getY() - mDownY) < mTouchSlop) {
                    setGainFromUser(mPendingBand, gainFor(event.getY()));
                    performClick();
                }
                mPendingBand = -1;
                return true;
            case MotionEvent.ACTION_CANCEL:
                stopTracking();
                mPendingBand = -1;
                return true;
            default:
                return super.onTouchEvent(event);
        }
    }

    @Override
    public boolean performClick() {
        return super.performClick();
    }

    private void startTracking(int band) {
        mTrackingBand = band;
        ViewParent parent = getParent();
        if (parent != null) {
            parent.requestDisallowInterceptTouchEvent(true);
        }
        invalidate();
    }

    private void stopTracking() {
        if (mTrackingBand < 0) {
            return;
        }
        mTrackingBand = -1;
        ViewParent parent = getParent();
        if (parent != null) {
            parent.requestDisallowInterceptTouchEvent(false);
        }
        invalidate();
    }

    private void setGainFromUser(int band, float gain) {
        gain = Equalizer.snap(gain);
        if (mGains[band] == gain) {
            return;
        }
        mGains[band] = gain;
        performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
        invalidate();
        mAccessibilityHelper.invalidateVirtualView(band);
        if (mListener != null) {
            mListener.onGainsChanged(mGains.clone());
        }
    }

    private float graphTop() {
        return mValueRowHeight + mActiveThumbRadius;
    }

    private float graphBottom() {
        return getHeight() - mFrequencyRowHeight - mActiveThumbRadius;
    }

    private float columnWidth() {
        return (getWidth() - mAxisWidth - mEndPadding) / Equalizer.BANDS;
    }

    /** Band 0 is the lowest frequency, on the left (on the right in RTL). */
    private float xFor(int band) {
        float offset = mAxisWidth + columnWidth() * (band + 0.5f);
        return getLayoutDirection() == LAYOUT_DIRECTION_RTL ? getWidth() - offset : offset;
    }

    private int bandAt(float x) {
        if (getLayoutDirection() == LAYOUT_DIRECTION_RTL) {
            x = getWidth() - x;
        }
        float column = columnWidth();
        if (column <= 0 || x < mAxisWidth) {
            return -1;
        }
        int band = (int) ((x - mAxisWidth) / column);
        return band < Equalizer.BANDS ? band : -1;
    }

    private float yFor(float gain) {
        float top = graphTop();
        float bottom = graphBottom();
        return top + (Equalizer.MAX_DB - gain) / (Equalizer.MAX_DB - Equalizer.MIN_DB)
                * (bottom - top);
    }

    private float gainFor(float y) {
        float top = graphTop();
        float bottom = graphBottom();
        if (bottom <= top) {
            return 0f;
        }
        return Equalizer.MAX_DB - (y - top) / (bottom - top)
                * (Equalizer.MAX_DB - Equalizer.MIN_DB);
    }

    private float rowBaseline(float rowTop, float rowHeight) {
        Paint.FontMetrics metrics = mLabelPaint.getFontMetrics();
        return rowTop + (rowHeight - metrics.ascent - metrics.descent) / 2f;
    }

    private String bandDescription(int band) {
        int frequency = Equalizer.FREQUENCIES[band];
        return frequency >= 1000
                ? getContext().getString(R.string.dolby_eq_khz, frequency / 1000)
                : getContext().getString(R.string.dolby_eq_hz, frequency);
    }

    private String gainDescription(float gain) {
        return getContext().getString(R.string.dolby_eq_db, Equalizer.gainLabel(gain));
    }

    @Override
    protected boolean dispatchHoverEvent(MotionEvent event) {
        return mAccessibilityHelper.dispatchHoverEvent(event) || super.dispatchHoverEvent(event);
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        return mAccessibilityHelper.dispatchKeyEvent(event) || super.dispatchKeyEvent(event);
    }

    @Override
    protected void onFocusChanged(boolean gainFocus, int direction,
            @Nullable Rect previouslyFocusedRect) {
        super.onFocusChanged(gainFocus, direction, previouslyFocusedRect);
        mAccessibilityHelper.onFocusChanged(gainFocus, direction, previouslyFocusedRect);
    }

    private float dp(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value,
                getResources().getDisplayMetrics());
    }

    private float sp(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, value,
                getResources().getDisplayMetrics());
    }

    private static float clamp(float value, float min, float max) {
        return Math.max(min, Math.min(max, value));
    }

    private static int withAlpha(int color, float alpha) {
        return Color.argb(Math.round(Color.alpha(color) * alpha), Color.red(color),
                Color.green(color), Color.blue(color));
    }

    private static int themeColor(Context context, int attr, int fallback) {
        TypedArray array = context.obtainStyledAttributes(new int[] {attr});
        try {
            ColorStateList colors = array.getColorStateList(0);
            return colors != null ? colors.getDefaultColor() : fallback;
        } finally {
            array.recycle();
        }
    }

    /** Each band is a slider for TalkBack and switch access. */
    private final class AccessibilityHelper extends ExploreByTouchHelper {
        private final Rect mBounds = new Rect();

        AccessibilityHelper() {
            super(EqualizerView.this);
        }

        @Override
        protected int getVirtualViewAt(float x, float y) {
            int band = bandAt(x);
            return band >= 0 ? band : INVALID_ID;
        }

        @Override
        protected void getVisibleVirtualViews(List<Integer> virtualViewIds) {
            for (int i = 0; i < Equalizer.BANDS; i++) {
                virtualViewIds.add(i);
            }
        }

        @Override
        @SuppressWarnings("deprecation")
        protected void onPopulateNodeForVirtualView(int band,
                @NonNull AccessibilityNodeInfoCompat node) {
            float gain = mGains[band];
            node.setClassName(SeekBar.class.getName());
            node.setContentDescription(bandDescription(band));
            node.setStateDescription(gainDescription(gain));
            node.setRangeInfo(RangeInfoCompat.obtain(RangeInfoCompat.RANGE_TYPE_FLOAT,
                    Equalizer.MIN_DB, Equalizer.MAX_DB, gain));
            float half = columnWidth() / 2f;
            float x = xFor(band);
            mBounds.set(Math.round(x - half), Math.round(graphTop() - mActiveThumbRadius),
                    Math.round(x + half), Math.round(graphBottom() + mActiveThumbRadius));
            node.setBoundsInParent(mBounds);
            node.setEnabled(isEnabled());
            if (isEnabled()) {
                if (gain < Equalizer.MAX_DB) {
                    node.addAction(AccessibilityNodeInfoCompat.ACTION_SCROLL_FORWARD);
                }
                if (gain > Equalizer.MIN_DB) {
                    node.addAction(AccessibilityNodeInfoCompat.ACTION_SCROLL_BACKWARD);
                }
                node.addAction(AccessibilityActionCompat.ACTION_SET_PROGRESS);
            }
        }

        @Override
        protected boolean onPerformActionForVirtualView(int band, int action,
                @Nullable Bundle arguments) {
            if (!isEnabled()) {
                return false;
            }
            float gain = mGains[band];
            if (action == AccessibilityNodeInfoCompat.ACTION_SCROLL_FORWARD) {
                gain += Equalizer.STEP_DB;
            } else if (action == AccessibilityNodeInfoCompat.ACTION_SCROLL_BACKWARD) {
                gain -= Equalizer.STEP_DB;
            } else if (action == AccessibilityActionCompat.ACTION_SET_PROGRESS.getId()
                    && arguments != null && arguments.containsKey(
                            AccessibilityNodeInfoCompat.ACTION_ARGUMENT_PROGRESS_VALUE)) {
                gain = arguments.getFloat(
                        AccessibilityNodeInfoCompat.ACTION_ARGUMENT_PROGRESS_VALUE);
            } else {
                return false;
            }
            setGainFromUser(band, gain);
            return true;
        }
    }
}
