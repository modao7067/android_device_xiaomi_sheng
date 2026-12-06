// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.res.Configuration;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.ClipDrawable;
import android.graphics.drawable.LayerDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toolbar;
import java.util.Locale;

public final class AtmosActivity extends Activity {
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final int[] modes = {0, 1, 2, 8, 3};
    private final int[] modeLabels = {R.string.dynamic, R.string.movie, R.string.music, R.string.voice, R.string.custom};
    private final int[] modeDescriptions = {R.string.dynamic_description, R.string.movie_description,
            R.string.music_description, R.string.voice_description, R.string.custom_description};
    private AtmosApplication controller;
    private MonetSwitch dialog;
    private static final int[] EFFECT_TITLES = {R.string.effect_off, R.string.effect_xiaomi,
            R.string.effect_harman, R.string.app_name, R.string.effect_oreality, R.string.effect_histen, R.string.effect_viper, R.string.effect_bose};
    private TextView effectValue;
    private android.app.Dialog selectionPage;
    private android.app.Dialog effectPicker;
    private int pickerHint, pickerHistenHint, pickerViperHint, pickerBoseHint, pickerSelection;
    // A picker shortcut to the earphone option in OReality, not a second independent DSP.
    private static final int SPATIAL_SHORTCUT = -10;
    private int pickerSpatialHint;
    private boolean pickerSpatialOn;
    private String pickerSpatialKey;
    private HistenStatus pickerHistenStatus;
    private int checkedEffect = MiSoundAudition.UNKNOWN;
    private TextView listenStatus, spatialStatus;
    private LinearLayout spatialCard;
    private MonetSwitch spatialSwitch;
    private MiSoundAudition audition;
    private TextView modeDescription, toneValue, eqHint, amountValue;
    private RadioGroup profiles;
    private final RadioButton[] modeButtons = new RadioButton[5];
    private final SeekBar[] bands = new SeekBar[5];
    private final TextView[] bandValues = new TextView[5];
    private SeekBar amount;
    private Button reset;
    private LinearLayout toneRow, dolbyColumns;
    private ShengToneControls systemTone;
    private boolean updating, dragging, dark;
    private int accent, onAccent, surface, background, secondary, primary, outline, tonal, onTonal;
    private long seen = -1;
    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            if (checkedEffect == MiSoundAudition.XIAOMI) controller.refreshSpeakerScene();
            audition.refreshBoseAvailability();
            updateSpatial();
            if (!dragging && (seen != controller.getState().version
                    || (checkedEffect == MiSoundAudition.BOSE && shownBoseProgram != currentBoseProgram()))) update();
            if (effectPicker != null && effectPicker.isShowing()
                    && (pickerHint != controller.oRealityRouteHint() || pickerHistenHint != controller.histenRouteHint()
                        || pickerViperHint != controller.viperRouteHint() || pickerBoseHint != controller.boseAvailabilityHint()
                        || pickerSpatialHint != controller.spatialHint() || !java.util.Objects.equals(pickerSpatialKey, controller.spatialKey())
                        || pickerSpatialOn != controller.spatialWanted(controller.spatialKey()) || pickerHistenStatus != controller.getState().histen || pickerSelection != checkedEffect)) {
                effectPicker.dismiss();
                showEffects();
            }
            handler.postDelayed(this, 400);
        }
    };
    int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private int color(int attr) {
        TypedValue value = new TypedValue(); getTheme().resolveAttribute(attr, value, true);
        return value.resourceId == 0 ? value.data : getColor(value.resourceId);
    }
    private LinearLayout column() {
        LinearLayout layout = new LinearLayout(this); layout.setOrientation(LinearLayout.VERTICAL); return layout;
    }
    private GradientDrawable shape(int fill) {
        GradientDrawable drawable = new GradientDrawable(); drawable.setColor(fill); drawable.setCornerRadius(dp(24)); return drawable;
    }
    private int disabled(int value) { return blend(surface, value, .38f); }
    private int blend(int a, int b, float fraction) {
        return 0xff000000 | (Math.round(((a >> 16)&255)*(1-fraction)+((b >> 16)&255)*fraction)<<16)
                | (Math.round(((a >> 8)&255)*(1-fraction)+((b >> 8)&255)*fraction)<<8)
                | Math.round((a&255)*(1-fraction)+(b&255)*fraction);
    }
    private ColorStateList colors(int enabled) {
        return new ColorStateList(new int[][]{new int[]{-android.R.attr.state_enabled},new int[]{}},
                new int[]{disabled(enabled),enabled});
    }
    void roundedButton(Button button) {
        button.setAllCaps(false); button.setTextColor(colors(onTonal));
        button.setTextSize(16); button.setMinHeight(dp(52));
        button.setBackgroundTintList(null);
        StateListDrawable fills = new StateListDrawable();
        fills.addState(new int[]{-android.R.attr.state_enabled},shape(blend(surface,primary,.12f)));
        fills.addState(new int[]{},shape(tonal));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf((accent&0xffffff)|0x20000000),fills,shape(0xffffffff)));
        button.setPadding(dp(20),dp(8),dp(20),dp(8));
    }
    private void profileButton(RadioButton button) {
        button.setButtonDrawable(null); button.setGravity(Gravity.CENTER_VERTICAL);
        button.setPaddingRelative(dp(16),dp(8),dp(16),dp(8));
        button.setTextColor(new ColorStateList(new int[][]{new int[]{-android.R.attr.state_enabled},
                new int[]{android.R.attr.state_checked},new int[]{}},new int[]{disabled(primary),onTonal,primary}));
        StateListDrawable fills = new StateListDrawable();
        fills.addState(new int[]{-android.R.attr.state_enabled},shape(surface));
        fills.addState(new int[]{android.R.attr.state_checked},shape(tonal));
        fills.addState(new int[]{},shape(surface));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf((accent&0xffffff)|0x18000000),fills,shape(0xffffffff)));
    }
    void slider(SeekBar bar) {
        LayerDrawable track = new LayerDrawable(new android.graphics.drawable.Drawable[]{
                shape(tonal), new ClipDrawable(shape(accent),Gravity.START,ClipDrawable.HORIZONTAL)});
        track.setId(0,android.R.id.background); track.setId(1,android.R.id.progress);
        for (int i=0;i<2;i++) {track.setLayerHeight(i,dp(10));track.setLayerGravity(i,Gravity.CENTER_VERTICAL);}
        bar.setProgressDrawable(track);
        GradientDrawable handle = shape(accent); handle.setSize(dp(4),dp(36));
        handle.setCornerRadius(dp(2)); bar.setThumb(handle); bar.setThumbOffset(dp(2));
        bar.setThumbTintList(colors(accent));
        bar.setProgressTintList(colors(accent));
        bar.setProgressBackgroundTintList(colors(tonal));
        bar.setMinHeight(dp(48)); bar.setSplitTrack(false);
    }
    private LinearLayout sceneCard;
    private TextView sceneLabel, sceneValue;
    private android.app.Dialog curePresets;
    private ViperCure.Selection shownCure;
    private static final int[] CURE_PRESETS = {R.string.cure_preset_one, R.string.cure_preset_two, R.string.cure_preset_three};

    private void showCurePresets() {
        ViperCure.Selection displayed = shownCure;
        if (displayed == null || controller.getState().cure != displayed) return;
        String[] labels = new String[CURE_PRESETS.length];
        for (int i = 0; i < labels.length; i++) labels[i] = getString(CURE_PRESETS[i]);
        openChoices(R.string.cure_preset, labels, displayed.strength, null, i -> controller.setCureStrength(displayed, i));
        curePresets = selectionPage;
    }

    private android.app.Dialog bosePrograms;
    private int shownBoseProgram = -1;
    // K90 Classic speaker DAP programs, in controller ID order (not separate effects).
    private static final int[] BOSE_PROGRAMS = {R.string.bose_default, R.string.bose_bass, R.string.bose_clear_voice};

    private int currentBoseProgram() {
        AtmosApplication.State state = controller.getState();
        if (checkedEffect != MiSoundAudition.BOSE || state.selectedEffect != MiSoundAudition.BOSE
                || !state.ready || state.failed || controller.boseAvailabilityHint() != 0) return -1;
        int program = controller.getBoseProgram();
        return program >= 0 && program < BOSE_PROGRAMS.length ? program : -1;
    }

    private void showBosePrograms() {
        int selected = currentBoseProgram();
        if (selected < 0) return;
        String[] labels = new String[BOSE_PROGRAMS.length];
        for (int i = 0; i < labels.length; i++) labels[i] = getString(BOSE_PROGRAMS[i]);
        openChoices(R.string.bose_program, labels, selected, null, i -> {
            if (currentBoseProgram() >= 0) controller.setBoseProgram(i);
        });
        bosePrograms = selectionPage;
    }

    private static final int[] SCENE_IDS = {AtmosApplication.SCENE_AUTO, AtmosApplication.SCENE_MUSIC, AtmosApplication.SCENE_MOVIE};
    private static final int[] SCENE_LABELS = {R.string.scene_auto, R.string.music, R.string.movie};
    private static int sceneIndex(int id) {
        for (int i = 0; i < SCENE_IDS.length; i++) if (SCENE_IDS[i] == id) return i;
        return -1;
    }
    private void showSceneChoices() {
        int selected = sceneIndex(controller.getState().miScene);
        if (selected < 0) return;
        String[] labels = new String[SCENE_IDS.length];
        for (int i = 0; i < labels.length; i++) labels[i] = getString(SCENE_LABELS[i]);
        openChoices(R.string.sound_mode, labels, selected, null, i -> controller.setSpeakerScene(SCENE_IDS[i]));
    }
    private void showToneDialog() {
        String[] labels = getResources().getStringArray(R.array.tone_labels);
        openChoices(R.string.dolby_tone, labels, controller.getState().ieq, null,
                index -> controller.setParameter(StockDms.IEQ, index));
    }
    TextView text(int resource, int size, boolean bold) {
        TextView view = new TextView(this); view.setText(resource); view.setTextSize(size);
        view.setTextColor(bold ? primary : secondary);
        if (bold) view.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        return view;
    }
    TextView text(String label, int size, boolean bold) {
        TextView view = text(R.string.sound_effects_title, size, bold);
        view.setText(label);
        return view;
    }
    private LinearLayout card(LinearLayout parent) {
        LinearLayout card = column(); card.setPadding(dp(24), dp(22), dp(24), dp(22));
        card.setBackground(shape(surface));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2); params.bottomMargin = dp(16);
        parent.addView(card, params); return card;
    }
    void heading(LinearLayout parent, int label) {
        TextView title = text(label, 20, true);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2); params.bottomMargin = dp(12);
        parent.addView(title, params);
    }
    @Override public void onCreate(Bundle saved) {
        setTheme(R.style.ShengDolbyTheme);
        super.onCreate(saved);
        controller = (AtmosApplication) ((CompatibilityApplication) getApplication()).controller();
        dark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        accent = color(android.R.attr.colorAccent);
        primary = color(android.R.attr.textColorPrimary);
        secondary = color(android.R.attr.textColorSecondary);
        onAccent = getColor(dark ? android.R.color.system_accent1_800 : android.R.color.system_accent1_0);
        surface = getColor(dark ? android.R.color.system_neutral1_900 : android.R.color.system_neutral1_100);
        background = getColor(dark ? android.R.color.system_neutral1_1000 : android.R.color.system_neutral1_50);
        outline = getColor(dark ? android.R.color.system_neutral2_400 : android.R.color.system_neutral2_500);
        tonal = getColor(dark ? android.R.color.system_accent1_800 : android.R.color.system_accent1_100);
        onTonal = getColor(dark ? android.R.color.system_accent1_100 : android.R.color.system_accent1_900);
        LinearLayout root = column(); root.setBackgroundColor(background);
        getWindow().setDecorFitsSystemWindows(false);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom); return insets;
        });
        Toolbar toolbar = new Toolbar(this); toolbar.setTitle(R.string.sound_effects_title);
        toolbar.setTitleTextColor(primary); toolbar.setNavigationIcon(R.drawable.ic_arrow_back);
        toolbar.setNavigationContentDescription(R.string.back);
        toolbar.setNavigationOnClickListener(view -> finish());
        root.addView(toolbar, new LinearLayout.LayoutParams(-1, dp(64)));
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout outer = column(); outer.setGravity(Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        outer.setPadding(dp(24), dp(8), dp(24), dp(24)); scroll.addView(outer);
        int width = getResources().getConfiguration().screenWidthDp;
        LinearLayout content = column();
        outer.addView(content, new LinearLayout.LayoutParams(width > 936 ? dp(888) : -1, -2));
        LinearLayout power = card(content);
        LinearLayout effectRow = new LinearLayout(this);
        effectRow.setGravity(Gravity.CENTER_VERTICAL);
        effectRow.setMinimumHeight(dp(56));
        effectRow.addView(text(R.string.effect_picker_label, 18, true), new LinearLayout.LayoutParams(0, -2, 1));
        effectValue = text(R.string.waiting, 16, false);
        effectRow.addView(effectValue);
        TextView arrow = text(R.string.effect_picker_next, 22, false);
        arrow.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        arrow.setPaddingRelative(dp(12), 0, 0, 0);
        effectRow.addView(arrow);
        effectRow.setFocusable(true);
        effectRow.setOnClickListener(v -> showEffects());
        power.addView(effectRow);
        drawSelection(MiSoundAudition.UNKNOWN);
        listenStatus = text(R.string.waiting, 14, false);
        listenStatus.setPadding(0, dp(12), 0, 0);
        listenStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        power.addView(listenStatus);
        spatialCard = card(content);
        spatialSwitch = new MonetSwitch(this, false, accent, onAccent, tonal, outline, ColorStateList.valueOf(primary));
        spatialSwitch.setText(R.string.spatial_title);
        spatialSwitch.setOnClickListener(v -> controller.setSpatialWanted((String) spatialSwitch.getTag(), spatialSwitch.isChecked()));
        spatialStatus = text(R.string.disabled, 14, false);
        spatialCard.addView(spatialSwitch);
        spatialCard.addView(spatialStatus);
        sceneCard = card(content);
        LinearLayout sceneRow = new LinearLayout(this);
        sceneRow.setGravity(Gravity.CENTER_VERTICAL);
        sceneRow.setMinimumHeight(dp(56));
        sceneLabel = text(R.string.sound_mode, 18, true);
        sceneRow.addView(sceneLabel, new LinearLayout.LayoutParams(0, -2, 1));
        sceneValue = text(R.string.waiting, 16, false);
        sceneRow.addView(sceneValue);
        sceneRow.setFocusable(true);
        sceneRow.setOnClickListener(v -> {
            if (checkedEffect == MiSoundAudition.BOSE) showBosePrograms();
            else if (checkedEffect == MiSoundAudition.VIPER) showCurePresets();
            else if (checkedEffect == MiSoundAudition.XIAOMI) showSceneChoices();
        });
        sceneCard.addView(sceneRow);
        sceneCard.setVisibility(View.GONE);
        createToneControls(content);
        LinearLayout columns = new LinearLayout(this);
        dolbyColumns = columns;
        boolean wide = width >= 840;
        columns.setOrientation(wide ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL); content.addView(columns);
        LinearLayout left = column(), right = column();
        LinearLayout.LayoutParams leftParams = new LinearLayout.LayoutParams(wide ? 0 : -1, -2, wide ? 0.9f : 0);
        leftParams.rightMargin = wide ? dp(16) : 0;
        columns.addView(left, leftParams);
        columns.addView(right, new LinearLayout.LayoutParams(wide ? 0 : -1, -2, wide ? 1.1f : 0));
        LinearLayout modeCard = card(left); heading(modeCard, R.string.sound_mode);
        profiles = new RadioGroup(this); modeCard.addView(profiles);
        for (int i = 0; i < modes.length; i++) {
            RadioButton button = new RadioButton(this); button.setId(View.generateViewId());
            profileButton(button);
            button.setText(modeLabels[i]); button.setTextSize(17); button.setMinHeight(dp(48));
            modeButtons[i] = button; RadioGroup.LayoutParams optionParams=new RadioGroup.LayoutParams(-1,dp(56));
            optionParams.bottomMargin=dp(6); profiles.addView(button, optionParams);
            final int mode = modes[i];
            button.setOnCheckedChangeListener((unused, checked) -> { if (checked && !updating) controller.setProfile(mode); });
        }
        modeDescription = text(R.string.dynamic_description, 14, false); modeDescription.setPadding(0, dp(8), 0, 0);
        modeCard.addView(modeDescription);
        LinearLayout tuning = card(left); heading(tuning, R.string.sound_tuning);
        toneRow = new LinearLayout(this); toneRow.setGravity(Gravity.CENTER_VERTICAL); toneRow.setMinimumHeight(dp(56));
        toneRow.addView(text(R.string.dolby_tone, 17, true), new LinearLayout.LayoutParams(0, -2, 1));
        toneValue = text(R.string.detailed, 16, false); toneValue.setTextColor(accent); toneRow.addView(toneValue);
        toneRow.setContentDescription(getString(R.string.dolby_tone)); toneRow.setClickable(true); toneRow.setFocusable(true);
        TypedValue selectable = new TypedValue(); getTheme().resolveAttribute(android.R.attr.selectableItemBackground, selectable, true);
        toneRow.setForeground(getDrawable(selectable.resourceId)); tuning.addView(toneRow);
        toneRow.setOnClickListener(view -> showToneDialog());
        dialog = new MonetSwitch(this,false,accent,onAccent,surface,outline,colors(primary)); dialog.setText(R.string.dialog_enhancement);
        dialog.setMinHeight(dp(56)); tuning.addView(dialog, new LinearLayout.LayoutParams(-1, -2));
        dialog.setOnCheckedChangeListener((button, enabled) -> { if (!updating) controller.setParameter(StockDms.DIALOG, enabled ? 1 : 0); });
        amountValue = text(R.string.strength, 14, false); tuning.addView(amountValue);
        amount = new SeekBar(this); slider(amount); amount.setMax(16); amount.setContentDescription(getString(R.string.dialog_strength));
        tuning.addView(amount, new LinearLayout.LayoutParams(-1, dp(48)));
        amount.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onProgressChanged(SeekBar bar, int progress, boolean user) {
                amountValue.setText(getString(R.string.strength_percent, Math.round(progress * 100f / 16)));
                if (user && !updating) controller.setParameter(StockDms.DIALOG_AMOUNT, progress);
            }
            public void onStartTrackingTouch(SeekBar bar) { dragging = true; }
            public void onStopTrackingTouch(SeekBar bar) { dragging = false; controller.setParameter(StockDms.DIALOG_AMOUNT, bar.getProgress()); }
        });
        LinearLayout eq = card(right); heading(eq, R.string.equalizer);
        eqHint = text(R.string.eq_hint, 14, false); eq.addView(eqHint);
        int[] names = {R.string.bass, R.string.low_mid, R.string.mid, R.string.high_mid, R.string.treble};
        for (int i = 0; i < 5; i++) {
            LinearLayout row = new LinearLayout(this); row.setGravity(Gravity.CENTER_VERTICAL); row.setPadding(0, dp(12), 0, 0);
            row.addView(text(names[i], 16, true), new LinearLayout.LayoutParams(0, -2, 1));
            bandValues[i] = text(R.string.zero_db, 14, false); row.addView(bandValues[i]); eq.addView(row);
            bands[i] = new SeekBar(this); slider(bands[i]); bands[i].setMax(12); bands[i].setProgress(6);
            bands[i].setContentDescription(getString(names[i])); eq.addView(bands[i], new LinearLayout.LayoutParams(-1, dp(48)));
            final int band = i;
            bands[i].setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
                public void onProgressChanged(SeekBar bar, int progress, boolean user) {
                    bandValues[band].setText(String.format(Locale.getDefault(), "%+d dB", progress - 6));
                    if (user && !updating) {
                        int[] values = controller.getState().gains.clone();
                        for (int n = band * 4; n < band * 4 + 4; n++) values[n] = (progress - 6) * 64;
                        controller.setParameter(StockDms.GAINS, values);
                    }
                }
                public void onStartTrackingTouch(SeekBar bar) { dragging = true; }
                public void onStopTrackingTouch(SeekBar bar) {
                    int[] values = controller.getState().gains.clone();
                    for (int n = band * 4; n < band * 4 + 4; n++) values[n] = (bar.getProgress() - 6) * 64;
                    dragging = false; controller.setParameter(StockDms.GAINS, values);
                }
            });
        }
        reset = new Button(this); reset.setText(R.string.reset_profile); reset.setAllCaps(false);
        roundedButton(reset);
        eq.addView(reset, new LinearLayout.LayoutParams(-1, dp(52)));
        reset.setOnClickListener(view -> new AlertDialog.Builder(this).setTitle(R.string.reset_profile)
                .setMessage(R.string.reset_description).setNegativeButton(android.R.string.cancel, null)
                .setPositiveButton(R.string.reset, (popup, which) -> controller.resetProfile()).show());
        setContentView(root); update();
    }
    private void createToneControls(LinearLayout content) {
        LinearLayout eqCard = card(content);
        systemTone = new ShengToneControls(this, eqCard, controller, this::currentTone);
    }

    private ShengTone.State currentTone() {
        AtmosApplication.State state = controller.getState();
        if (!state.ready || state.selectedEffect != checkedEffect || checkedEffect <= MiSoundAudition.OFF
                || checkedEffect >= EFFECT_TITLES.length) return null;
        return state.tone;
    }

    private void updateSpatial() {
        boolean shown = checkedEffect == MiSoundAudition.OREALITY && controller.getState().ready;
        spatialCard.setVisibility(shown ? View.VISIBLE : View.GONE);
        if (!shown) return;
        String key = controller.spatialKey();
        effectValue.setText(controller.spatialWanted(key) && controller.spatialHint() == 0
                ? R.string.spatial_picker_name : R.string.effect_oreality);
        spatialSwitch.setTag(key);
        boolean wanted = controller.spatialWanted(key);
        int hint = controller.spatialHint();
        spatialSwitch.setChecked(wanted);
        spatialSwitch.setEnabled(hint == 0 || wanted); // A saved request can always be cancelled.
        String message = hint != 0 ? getString(hint, getString(R.string.spatial_title)) : controller.spatialStatus();
        if (message.isEmpty()) message = getString(wanted ? R.string.spatial_attach : R.string.disabled);
        if (!message.contentEquals(spatialStatus.getText())) spatialStatus.setText(message);
    }

    private void update() {
        updateSpatial();
        AtmosApplication.State state = controller.getState(); seen = state.version; updating = true;
        int scene = sceneIndex(state.miScene);
        boolean showScene = scene >= 0 && checkedEffect == MiSoundAudition.XIAOMI && state.selectedEffect == checkedEffect && state.ready;
        int boseProgram = currentBoseProgram();
        if (bosePrograms != null && (boseProgram < 0 || boseProgram != shownBoseProgram)) bosePrograms.dismiss();
        shownBoseProgram = boseProgram;
        ViperCure.Selection cure = checkedEffect == MiSoundAudition.VIPER && state.ready && !state.failed ? state.cure : null;
        if (curePresets != null && cure != shownCure) curePresets.dismiss();
        shownCure = cure;
        sceneCard.setVisibility(showScene || boseProgram >= 0 || cure != null ? View.VISIBLE : View.GONE);
        if (cure != null) {
            sceneLabel.setText(R.string.cure_preset);
            sceneValue.setText(CURE_PRESETS[cure.strength]);
        } else if (showScene || boseProgram >= 0) {
            sceneLabel.setText(showScene ? R.string.sound_mode : R.string.bose_program);
            sceneValue.setText(showScene ? SCENE_LABELS[scene] : BOSE_PROGRAMS[boseProgram]);
        }
        boolean dolbySelected = checkedEffect == MiSoundAudition.DOLBY;
        dolbyColumns.setVisibility(dolbySelected ? View.VISIBLE : View.GONE);
        systemTone.bind(currentTone());
        boolean controls = checkedEffect == MiSoundAudition.DOLBY && state.ready && state.active;
        for (int i = 0; i < modes.length; i++) {
            modeButtons[i].setEnabled(controls); modeButtons[i].setChecked(state.profile == modes[i]);
            if (state.profile == modes[i]) modeDescription.setText(modeDescriptions[i]);
        }
        String[] labels = getResources().getStringArray(R.array.tone_labels);
        toneValue.setText(labels[Math.max(0, Math.min(3, state.ieq))]); toneRow.setEnabled(controls);
        dialog.setChecked(state.dialog); dialog.setEnabled(controls);
        amount.setProgress(state.dialogAmount); amount.setEnabled(controls && state.dialog);
        boolean custom = state.profile == 3;
        eqHint.setText(custom ? R.string.eq_description : R.string.eq_hint);
        for (int i = 0; i < bands.length; i++) {
            int total = 0; for (int n = i * 4; n < i * 4 + 4; n++) total += state.gains[n];
            bands[i].setProgress(Math.max(0, Math.min(12, Math.round(total / 256f) + 6)));
            bands[i].setEnabled(controls && custom);
        }
        reset.setEnabled(controls); updating = false;
    }
    private void drawSelection(int selected) {
        checkedEffect = selected;
        effectValue.setText(selected >= 0 && selected < EFFECT_TITLES.length
                ? EFFECT_TITLES[selected] : R.string.waiting);
    }

    private void showEffects() {
        int[] order = {MiSoundAudition.DOLBY, MiSoundAudition.XIAOMI, MiSoundAudition.HARMAN,
                MiSoundAudition.VIPER, SPATIAL_SHORTCUT, MiSoundAudition.HISTEN, MiSoundAudition.OREALITY, MiSoundAudition.BOSE, MiSoundAudition.OFF};
        String[] names = new String[order.length];
        pickerHint = controller.oRealityRouteHint();
        pickerHistenHint = controller.histenRouteHint();
        pickerViperHint = controller.viperRouteHint();
        pickerBoseHint = controller.boseAvailabilityHint();
        pickerHistenStatus = controller.getState().histen;
        pickerSelection = checkedEffect;
        pickerSpatialKey = controller.spatialKey();
        pickerSpatialHint = controller.spatialHint();
        pickerSpatialOn = controller.spatialWanted(pickerSpatialKey);
        final String displayedEndpoint = pickerSpatialKey;
        boolean spatialSelected = checkedEffect == MiSoundAudition.OREALITY && pickerSpatialOn && pickerSpatialHint == 0;
        int checked = -1;
        boolean[] unavailable = new boolean[order.length];
        for (int i = 0; i < order.length; i++) {
            if (order[i] == SPATIAL_SHORTCUT) {
                names[i] = getString(R.string.spatial_picker_name);
                int reason = pickerSpatialHint != 0 ? pickerSpatialHint : pickerHint;
                if (reason != 0 || displayedEndpoint == null) {
                    unavailable[i] = true;
                    names[i] = getString(reason != 0 ? reason : R.string.spatial_route, names[i]);
                } else if (spatialSelected) checked = i;
                continue;
            }
            names[i] = getString(EFFECT_TITLES[order[i]]);
            int hint = 0;
            if (order[i] == MiSoundAudition.HARMAN)
                hint = R.string.effect_picker_unavailable;
            else if (order[i] == MiSoundAudition.OREALITY) hint = pickerHint;
            else if (order[i] == MiSoundAudition.HISTEN) hint = pickerHistenHint;
            else if (order[i] == MiSoundAudition.VIPER) hint = pickerViperHint;
            else if (order[i] == MiSoundAudition.BOSE) hint = pickerBoseHint;
            if (hint != 0) { unavailable[i] = true; names[i] = getString(hint, names[i]); }
            if (order[i] == MiSoundAudition.BOSE && hint != 0) continue;
            if (order[i] == checkedEffect && !spatialSelected) {
                if (order[i] == MiSoundAudition.HISTEN && pickerHistenStatus != HistenStatus.ACTIVE) {
                    if (hint == 0) names[i] = getString(R.string.histen_picker_status, names[i],
                            getString(MiSoundAudition.histenMessage(pickerHistenStatus)));
                } else { checked = i; }
            }
        }
        openChoices(R.string.select_effect, names, checked, unavailable, i -> {
            // Off can also cancel a routed effect while its saved route is temporarily unavailable.
            if (audition == null) return;
            if (order[i] == SPATIAL_SHORTCUT || (order[i] == MiSoundAudition.OREALITY && displayedEndpoint != null)) {
                controller.chooseORealityForEndpoint(displayedEndpoint, order[i] == SPATIAL_SHORTCUT);
                return;
            }
            if (order[i] != checkedEffect || order[i] == MiSoundAudition.OFF)
                audition.choose(order[i]);
        });
        effectPicker = selectionPage;
    }

    private void openChoices(int title, String[] labels, int selected, boolean[] unavailable,
            java.util.function.IntConsumer onChoice) {
        android.app.Dialog sheet = new android.app.Dialog(this, R.style.ShengDolbyTheme);
        selectionPage = sheet;
        LinearLayout page = column();
        page.setBackgroundColor(background);
        page.setOnApplyWindowInsetsListener((v, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom); return insets;
        });
        Toolbar header = new Toolbar(this);
        header.setTitle(title);
        header.setNavigationIcon(R.drawable.ic_arrow_back);
        header.setNavigationContentDescription(R.string.back);
        header.setNavigationOnClickListener(v -> sheet.dismiss());
        page.addView(header, new LinearLayout.LayoutParams(-1, dp(64)));
        ScrollView scroll = new ScrollView(this);
        page.addView(scroll);
        LinearLayout center = column();
        center.setGravity(Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        center.setPadding(dp(20), dp(12), dp(20), dp(12));
        scroll.addView(center);
        LinearLayout list = column();
        list.setBackground(shape(surface));
        center.addView(list, new LinearLayout.LayoutParams(Math.min(dp(720), getResources().getDisplayMetrics().widthPixels - dp(48)), -2));
        for (int i = 0; i < labels.length; i++) {
            LinearLayout row = new LinearLayout(this);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setMinimumHeight(dp(64));
            row.setPaddingRelative(dp(24), dp(8), dp(24), dp(8));
            TextView label = text(title, 18, i == selected);
            label.setText(labels[i]);
            row.addView(label, new LinearLayout.LayoutParams(0, -2, 1));
            if (i == selected) {
                TextView tick = text(title, 21, true);
                tick.setText("✓"); tick.setTextColor(accent);
                tick.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
                row.addView(tick);
            }
            row.setSelected(i == selected);
            final int choice = i;
            if (unavailable != null && unavailable[i]) { row.setEnabled(false); row.setAlpha(.55f); }
            else {
                row.setFocusable(true);
                row.setOnClickListener(v -> { sheet.dismiss(); onChoice.accept(choice); });
            }
            list.addView(row);
        }
        sheet.setContentView(page);
        sheet.setOnDismissListener(d -> {
            if (selectionPage == sheet) selectionPage = null;
            if (curePresets == sheet) curePresets = null;
            if (bosePrograms == sheet) bosePrograms = null;
            if (effectPicker == sheet) effectPicker = null;
        });
        sheet.getWindow().setWindowAnimations(R.style.ShengPickerMotion);
        sheet.show();
        sheet.getWindow().setDecorFitsSystemWindows(false);
        sheet.getWindow().setLayout(-1, -1);
    }

    @Override public void onResume() {
        super.onResume();
        audition = new MiSoundAudition(this, controller, (selected, message) -> {
            if (selected != checkedEffect) { drawSelection(selected); update(); }
            else {
                systemTone.bind(currentTone());
            }
            listenStatus.setVisibility(selected == MiSoundAudition.UNKNOWN || selected == MiSoundAudition.HISTEN
                    || controller.getState().cure != null || controller.getState().failed ? View.VISIBLE : View.GONE);
            if (!message.contentEquals(listenStatus.getText())) listenStatus.setText(message);
        });
        audition.start();
        handler.post(refresh);
    }

    @Override public void onPause() {
        if (selectionPage != null) selectionPage.dismiss();
        audition.dismiss();
        audition = null;
        drawSelection(MiSoundAudition.UNKNOWN);
        systemTone.bind(null);
        handler.removeCallbacks(refresh);
        super.onPause();
    }
}
