// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.TextView;
import java.util.Arrays;
import java.util.function.Supplier;

/** Compact style row with full-window preset and custom EQ pages. */
final class ShengToneControls {
    private static final int PAGE_HOME = 0;
    private static final int PAGE_STYLES = 1;
    private static final int PAGE_EDITOR = 2;

    private final AtmosActivity activity;
    private final AtmosApplication app;
    private final Supplier<ShengTone.State> current;
    private final LinearLayout card, row;
    private final TextView currentStyle;
    private ShengTone.State bound;
    private FrameLayout overlay;
    private FrameLayout pageBody;
    private TextView pageTitle;
    private int page = PAGE_HOME;
    private int editorPreset = Integer.MIN_VALUE;
    private int editorMin = Integer.MIN_VALUE, editorMax = Integer.MIN_VALUE;
    private int[] editorFrequencies = new int[0];
    private SeekBar[] sliders = new SeekBar[0];
    private TextView[] values = new TextView[0];
    private SeekBar tracking;
    private int touchStart;
    private android.window.OnBackInvokedCallback backCallback;
    private View contentRoot;
    private int previousAccessibilityImportance;
    private View previousFocus;

    ShengToneControls(AtmosActivity activity, LinearLayout card, AtmosApplication app,
            Supplier<ShengTone.State> current) {
        this.activity = activity;
        this.card = card;
        this.app = app;
        this.current = current;
        row = new LinearLayout(activity);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setMinimumHeight(activity.dp(68));
        row.setPadding(activity.dp(4), activity.dp(4), activity.dp(4), activity.dp(4));
        TextView title = activity.text(R.string.system_eq_style, 17, true);
        LinearLayout textColumn = new LinearLayout(activity);
        textColumn.setOrientation(LinearLayout.VERTICAL);
        textColumn.setGravity(Gravity.CENTER_VERTICAL);
        textColumn.addView(title, new LinearLayout.LayoutParams(-1, -2));
        currentStyle = activity.text(R.string.custom, 14, false);
        textColumn.addView(currentStyle, new LinearLayout.LayoutParams(-1, -2));
        row.addView(textColumn, new LinearLayout.LayoutParams(0, -2, 1));
        TextView mark = activity.text("›", 28, false);
        mark.setGravity(Gravity.CENTER);
        row.addView(mark, new LinearLayout.LayoutParams(activity.dp(36), activity.dp(48)));
        row.setContentDescription(activity.getString(R.string.system_eq_style) + ", "
                + activity.getString(R.string.system_eq_current_style, activity.getString(R.string.custom)));
        row.setClickable(true);
        row.setFocusable(true);
        row.setForeground(selectable());
        row.setOnClickListener(view -> {
            if (editable()) showPage(PAGE_STYLES);
            else closePage();
        });
        card.addView(row, new LinearLayout.LayoutParams(-1, -2));
        card.setVisibility(View.GONE);
    }

    private android.graphics.drawable.Drawable selectable() {
        android.util.TypedValue value = new android.util.TypedValue();
        activity.getTheme().resolveAttribute(android.R.attr.selectableItemBackground, value, true);
        return value.resourceId != 0 ? activity.getDrawable(value.resourceId) : null;
    }

    private ShengTone.State availableState() {
        AtmosApplication.State state = app.getState();
        if (!state.ready || state.failed || state.selectedEffect <= MiSoundAudition.OFF
                || state.selectedEffect == MiSoundAudition.HARMAN) return null;
        return state.tone;
    }

    private boolean editable() {
        return bound != null && bound == availableState();
    }

    void bind(ShengTone.State state) {
        // Activity supplies only effects allowed by its selection guard. Dolby EQ is also
        // supported when the controller publishes a ready, selected Dolby tone state.
        if (state == null) {
            AtmosApplication.State appState = app.getState();
            if (appState.ready && !appState.failed && appState.selectedEffect == MiSoundAudition.DOLBY)
                state = appState.tone;
        }
        bound = state;
        card.setVisibility(state == null ? View.GONE : View.VISIBLE);
        if (state == null) {
            closePage();
            tracking = null;
            return;
        }
        String label = state.preset == -1 ? activity.getString(R.string.custom)
                : state.preset >= 0 && state.preset < state.presets.length
                        ? presetName(state.presets[state.preset]) : activity.getString(R.string.custom);
        currentStyle.setText(label);
        row.setContentDescription(activity.getString(R.string.system_eq_style) + ", " + label);
        if (page == PAGE_STYLES) renderStyles();
        if (page == PAGE_EDITOR) renderEditor(state);
    }

    private void showPage(int target) {
        if (!editable()) {
            closePage();
            return;
        }
        page = target;
        if (overlay == null) createOverlay();
        if (target == PAGE_STYLES) renderStyles();
        else if (target == PAGE_EDITOR) renderEditor(bound);
        if (contentRoot == null) {
            contentRoot = activity.findViewById(android.R.id.content);
            if (contentRoot != null) {
                previousAccessibilityImportance = contentRoot.getImportantForAccessibility();
                previousFocus = contentRoot.findFocus();
                contentRoot.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            }
        }
        overlay.setVisibility(View.VISIBLE);
        overlay.bringToFront();
        overlay.requestFocus();
        registerBack();
    }

    private void createOverlay() {
        overlay = new FrameLayout(activity);
        overlay.setFocusableInTouchMode(true);
        overlay.setClickable(true);
        overlay.setOnTouchListener((view, event) -> true);
        overlay.setBackgroundColor(resolveColor(android.R.attr.colorBackground, Color.WHITE));
        overlay.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                int safeTypes = WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout();
                android.graphics.Insets safe = insets.getInsets(safeTypes);
                view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
            }
            return insets;
        });
        overlay.setOnKeyListener((view, keyCode, event) -> {
            if (keyCode == android.view.KeyEvent.KEYCODE_BACK
                    && event.getAction() == android.view.KeyEvent.ACTION_UP) {
                navigateBack();
                return true;
            }
            return false;
        });
        LinearLayout pageRoot = new LinearLayout(activity);
        pageRoot.setOrientation(LinearLayout.VERTICAL);
        overlay.addView(pageRoot, new FrameLayout.LayoutParams(-1, -1));

        LinearLayout header = new LinearLayout(activity);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(activity.dp(8), 0, activity.dp(20), 0);
        pageRoot.addView(header, new LinearLayout.LayoutParams(-1, activity.dp(64)));
        TextView back = activity.text("‹", 32, false);
        back.setGravity(Gravity.CENTER);
        back.setContentDescription(activity.getString(R.string.tone_editor_back));
        back.setClickable(true);
        back.setFocusable(true);
        back.setForeground(selectable());
        back.setOnClickListener(view -> navigateBack());
        header.addView(back, new LinearLayout.LayoutParams(activity.dp(52), -1));
        pageTitle = activity.text(R.string.system_eq, 20, true);
        pageTitle.setGravity(Gravity.CENTER_VERTICAL);
        header.addView(pageTitle, new LinearLayout.LayoutParams(0, -1, 1));
        pageBody = new FrameLayout(activity);
        pageRoot.addView(pageBody, new LinearLayout.LayoutParams(-1, 0, 1));

        FrameLayout decor = (FrameLayout) activity.getWindow().getDecorView();
        decor.addView(overlay, new FrameLayout.LayoutParams(-1, -1));
        overlay.setVisibility(View.GONE);
        overlay.post(overlay::requestApplyInsets);
    }

    private void renderStyles() {
        if (!editable() || pageBody == null) return;
        pageTitle.setText(R.string.system_eq_style);
        pageBody.removeAllViews();
        ScrollView scroll = new ScrollView(activity);
        scroll.setFillViewport(true);
        pageBody.addView(scroll, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout list = new LinearLayout(activity);
        list.setOrientation(LinearLayout.VERTICAL);
        list.setPadding(activity.dp(20), activity.dp(12), activity.dp(20), activity.dp(24));
        scroll.addView(list);
        addChoiceRow(list, activity.getString(R.string.custom), bound.preset == -1,
                0, () -> {
                    if (!editable()) { closePage(); return; }
                    app.setTonePreset(-1);
                    showPage(PAGE_EDITOR);
                });
        for (int i = 0; i < bound.presets.length; i++) {
            final int preset = i;
            addChoiceRow(list, presetName(bound.presets[i]), bound.preset == i, 0, () -> {
                if (!editable()) { closePage(); return; }
                app.setTonePreset(preset);
                closePage();
            });
        }
    }

    private void addChoiceRow(LinearLayout parent, String label, boolean selected,
            int description, Runnable action) {
        LinearLayout item = new LinearLayout(activity);
        item.setGravity(Gravity.CENTER_VERTICAL);
        item.setPadding(activity.dp(18), activity.dp(12), activity.dp(16), activity.dp(12));
        item.setBackground(rounded(resolveColor(android.R.attr.colorBackgroundFloating,
                resolveColor(android.R.attr.colorBackground, Color.WHITE))));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = activity.dp(10);
        parent.addView(item, params);
        LinearLayout labels = new LinearLayout(activity);
        labels.setOrientation(LinearLayout.VERTICAL);
        labels.setGravity(Gravity.CENTER_VERTICAL);
        TextView name = activity.text(label, 17, true);
        labels.addView(name, new LinearLayout.LayoutParams(-1, -2));
        if (description != 0) {
            TextView detail = activity.text(description, 13, false);
            LinearLayout.LayoutParams detailParams = new LinearLayout.LayoutParams(-1, -2);
            detailParams.topMargin = activity.dp(3);
            labels.addView(detail, detailParams);
        }
        item.addView(labels, new LinearLayout.LayoutParams(0, -2, 1));
        LinearLayout trailing = new LinearLayout(activity);
        trailing.setGravity(Gravity.CENTER_VERTICAL | Gravity.END);
        TextView mark = activity.text(selected ? "✓" : "", 22, true);
        mark.setGravity(Gravity.CENTER);
        trailing.addView(mark, new LinearLayout.LayoutParams(activity.dp(40), activity.dp(44)));
        item.addView(trailing, new LinearLayout.LayoutParams(-2, -2));
        item.setContentDescription(label + (description == 0 ? "" : ", "
                + activity.getString(description))
                + (selected ? ", " + activity.getString(R.string.tone_editor_selected) : ""));
        item.setClickable(true);
        item.setFocusable(true);
        item.setForeground(selectable());
        item.setOnClickListener(view -> action.run());
    }

    private void renderEditor(ShengTone.State state) {
        if (!editable() || state == null || pageBody == null) {
            closePage();
            return;
        }
        pageTitle.setText(R.string.tone_editor_eq);
        if (editorPreset != state.preset || editorMin != state.minLevel || editorMax != state.maxLevel
                || !Arrays.equals(editorFrequencies, state.frequenciesHz)) {
            editorPreset = state.preset;
            editorMin = state.minLevel;
            editorMax = state.maxLevel;
            editorFrequencies = state.frequenciesHz.clone();
            pageBody.removeAllViews();
            ScrollView scroll = new ScrollView(activity);
            scroll.setFillViewport(true);
            pageBody.addView(scroll, new FrameLayout.LayoutParams(-1, -1));
            LinearLayout content = new LinearLayout(activity);
            content.setOrientation(LinearLayout.VERTICAL);
            content.setPadding(activity.dp(24), activity.dp(12), activity.dp(24), activity.dp(24));
            scroll.addView(content);
            sliders = new SeekBar[state.frequenciesHz.length];
            values = new TextView[sliders.length];
            for (int band = 0; band < sliders.length; band++) addBand(content, band, state);
            TextView flat = activity.text(R.string.tone_editor_flat, 16, true);
            flat.setGravity(Gravity.CENTER);
            flat.setMinHeight(activity.dp(56));
            flat.setClickable(true);
            flat.setFocusable(true);
            flat.setForeground(selectable());
            LinearLayout.LayoutParams resetParams = new LinearLayout.LayoutParams(-1, -2);
            resetParams.topMargin = activity.dp(20);
            content.addView(flat, resetParams);
            flat.setOnClickListener(view -> { if (editable()) app.resetTone(); });
        }
        for (int i = 0; i < sliders.length; i++) {
            if (sliders[i] != tracking) {
                sliders[i].setProgress(state.levels[i] - state.minLevel);
                showLevel(i, state, state.levels[i]);
            }
        }
    }

    private void addBand(LinearLayout content, int index, ShengTone.State state) {
        LinearLayout line = new LinearLayout(activity);
        line.setGravity(Gravity.CENTER_VERTICAL);
        line.setPadding(0, activity.dp(14), 0, 0);
        TextView frequency = activity.text(
                activity.getString(R.string.system_eq_frequency, state.frequenciesHz[index]), 17, true);
        line.addView(frequency, new LinearLayout.LayoutParams(0, -2, 1));
        values[index] = activity.text("", 15, false);
        line.addView(values[index]);
        content.addView(line);
        SeekBar bar = sliders[index] = new SeekBar(activity);
        activity.slider(bar);
        bar.setMax(state.maxLevel - state.minLevel);
        bar.setContentDescription(frequency.getText());
        LinearLayout.LayoutParams sliderParams = new LinearLayout.LayoutParams(-1, activity.dp(52));
        content.addView(bar, sliderParams);
        final int band = index;
        bar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar seekBar, int progress, boolean fromUser) {
                int level = state.minLevel + progress;
                showLevel(band, bound, level);
                if (fromUser) applyBand(band, seekBar, level);
            }
            @Override public void onStartTrackingTouch(SeekBar seekBar) {
                tracking = seekBar;
                touchStart = seekBar.getProgress();
            }
            @Override public void onStopTrackingTouch(SeekBar seekBar) {
                if (tracking != seekBar) return;
                tracking = null;
                if (seekBar.getProgress() != touchStart)
                    applyBand(band, seekBar, state.minLevel + seekBar.getProgress());
            }
        });
        showLevel(index, state, state.levels[index]);
        bar.setProgress(state.levels[index] - state.minLevel);
    }

    private void applyBand(int band, SeekBar view, int level) {
        if (editable() && page == PAGE_EDITOR && band < sliders.length && sliders[band] == view)
            app.setToneBand(band, level);
    }

    private void showLevel(int index, ShengTone.State state, int level) {
        if (state == null || index >= values.length) return;
        values[index].setText(activity.getString(R.string.system_eq_gain, level / 100.0));
        sliders[index].setStateDescription(values[index].getText());
    }

    private String presetName(String name) {
        if (name == null) return "";
        String key = name.trim().toLowerCase(java.util.Locale.ROOT).replace(' ', '_').replace('-', '_');
        int resource;
        switch (key) {
            case "normal": resource = R.string.eq_preset_normal; break;
            case "classical": resource = R.string.eq_preset_classical; break;
            case "dance": resource = R.string.eq_preset_dance; break;
            case "flat": resource = R.string.eq_preset_flat; break;
            case "folk": resource = R.string.eq_preset_folk; break;
            case "heavy_metal": resource = R.string.eq_preset_heavy_metal; break;
            case "hip_hop": resource = R.string.eq_preset_hip_hop; break;
            case "jazz": resource = R.string.eq_preset_jazz; break;
            case "pop": resource = R.string.eq_preset_pop; break;
            case "rock": resource = R.string.eq_preset_rock; break;
            default: return name;
        }
        return activity.getString(resource);
    }

    private GradientDrawable rounded(int color) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setColor(color);
        drawable.setCornerRadius(activity.dp(24));
        return drawable;
    }

    private int resolveColor(int attr, int fallback) {
        android.util.TypedValue value = new android.util.TypedValue();
        activity.getTheme().resolveAttribute(attr, value, true);
        if (value.resourceId != 0) {
            try { return activity.getColor(value.resourceId); } catch (RuntimeException ignored) { }
        }
        return value.type >= android.util.TypedValue.TYPE_FIRST_COLOR_INT
                && value.type <= android.util.TypedValue.TYPE_LAST_COLOR_INT ? value.data : fallback;
    }

    private void registerBack() {
        if (Build.VERSION.SDK_INT >= 33 && backCallback == null) {
            backCallback = this::navigateBack;
            activity.getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_OVERLAY, backCallback);
        }
    }

    private void unregisterBack() {
        if (Build.VERSION.SDK_INT >= 33 && backCallback != null) {
            activity.getOnBackInvokedDispatcher().unregisterOnBackInvokedCallback(backCallback);
            backCallback = null;
        }
    }

    private void navigateBack() {
        if (page == PAGE_EDITOR && editable()) showPage(PAGE_STYLES);
        else closePage();
    }

    private void closePage() {
        page = PAGE_HOME;
        tracking = null;
        editorPreset = Integer.MIN_VALUE;
        editorMin = editorMax = Integer.MIN_VALUE;
        editorFrequencies = new int[0];
        if (overlay != null) overlay.setVisibility(View.GONE);
        if (contentRoot != null) {
            contentRoot.setImportantForAccessibility(previousAccessibilityImportance);
            contentRoot = null;
            View focus = previousFocus;
            previousFocus = null;
            if (focus != null) focus.post(focus::requestFocus);
        }
        unregisterBack();
    }
}
