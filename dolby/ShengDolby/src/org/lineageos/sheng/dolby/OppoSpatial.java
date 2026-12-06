// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioDeviceAttributes;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioDeviceInfo;
import android.media.AudioDeviceVolumeManager;
import android.media.Spatializer;
import android.media.VolumeInfo;
import android.media.audiofx.AudioEffect;
import android.os.Handler;
import android.os.SystemClock;
import android.util.Log;
import java.util.UUID;

/** AudioService owns the native handle. This worker manages only its speaker enrollment. */
final class OppoSpatial {
    private static final UUID TYPE = UUID.fromString("ccd4cf09-a79d-46c2-9aae-06a1698d6c8f");
    private static final UUID IMPL = UUID.fromString("d82572da-6b88-48c9-a2f2-3a4861713f86");
    private static final int STATUS = 0x53485002, TUNING = 0x53485001;
    private static final AudioDeviceAttributes SPEAKER = new AudioDeviceAttributes(
            AudioDeviceAttributes.ROLE_OUTPUT, AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, "");
    private static final String ENROLLED = "oreality.spatial.enrolledSpeaker";
    private static final VolumeInfo MUSIC = new VolumeInfo.Builder(AudioManager.STREAM_MUSIC).build();
    private static final AudioFormat FIVE_ONE = new AudioFormat.Builder().setSampleRate(48000)
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_5POINT1).build();
    private final AudioManager audio;
    private final Context context;
    private final Handler worker;
    private final AudioAttributes media;

    private final Runnable poll = this::observe;
    private boolean registered, selected;
    private OppoSpatialStatus previous;
    private OppoSpatialVolume appliedVolume;
    private int appliedBank = -1;
    private OppoSpatialStatus appliedOutput;
    private final Spatializer spatializer;
    private final AudioDeviceVolumeManager volumes;
    private final SpatialSpeakerEnrollment enrollment;
    private long nextTuningAttempt;
    private long attachBy;
    volatile int hint = R.string.effect_picker_unavailable;

    volatile String summary = "";

    OppoSpatial(Context context, Handler worker, AudioAttributes media, SharedPreferences prefs) {
        this.context = context;
        this.worker = worker;
        this.media = media;
        audio = context.getSystemService(AudioManager.class);
        spatializer = audio.getSpatializer();
        volumes = context.getSystemService(AudioDeviceVolumeManager.class);
        enrollment = new SpatialSpeakerEnrollment() {
            boolean savedOff() {
                String saved = android.provider.Settings.Secure.getString(context.getContentResolver(),
                        android.provider.Settings.Secure.AUDIO_DEVICE_INVENTORY);
                return speakerSavedOff(saved, SPEAKER.getType(), SPEAKER.getInternalType());
            }
            boolean owned() { return prefs.getBoolean(ENROLLED, false); }
            boolean saveOwnership(boolean owned) {
                return prefs.edit().putBoolean(ENROLLED, owned).commit();
            }
            boolean available() { return spatializer.isAvailableForDevice(SPEAKER); }
            boolean enabled() {
                return spatializer.getCompatibleAudioDevices().stream().anyMatch(SPEAKER::equalTypeAddress);
            }
            void setEnabledForSpeaker(boolean enabled) {
                if (enabled) spatializer.addCompatibleAudioDevice(SPEAKER);
                else spatializer.removeCompatibleAudioDevice(SPEAKER);
            }
        };
    }

    void registry(AudioEffect.Descriptor[] all) {
        registered = false;
        if (all == null) hint = R.string.effect_picker_unavailable;
        if (all != null) for (var d : all) if (TYPE.equals(d.type)) {
            registered = IMPL.equals(d.uuid); // Native Spatializer creates the first descriptor of this type.
            break;
        }
    }

    private boolean speakerRoute() {
        var devices = audio.getDevicesForAttributes(media);
        return devices.size() == 1 && SPEAKER.equalTypeAddress(devices.get(0));
    }

    private OppoSpatialVolume speakerVolume() {
        VolumeInfo volume = volumes.getDeviceVolume(MUSIC, SPEAKER);
        int step = volume.getVolumeIndex();
        if (!volume.hasStreamType() || volume.getStreamType() != AudioManager.STREAM_MUSIC
                || step < 0 || step > volume.getMaxVolumeIndex()) return null;
        float db = audio.getStreamVolumeDb(AudioManager.STREAM_MUSIC, step, SPEAKER.getType());
        return OppoSpatialVolume.fromSpeaker(step, volume.getMaxVolumeIndex(),
                volume.isMuted() || audio.isStreamMute(AudioManager.STREAM_MUSIC), db);
    }

    void route() {
        hint = R.string.effect_picker_unavailable;
        if (!registered) return;
        try {
            if (!speakerRoute()) hint = R.string.effect_picker_speaker_only;
            else if (enrollment.available() && spatializer.canBeSpatialized(media, FIVE_ONE)) {
                if (!enrollment.owned() && enrollment.enabled()) hint = R.string.spatial_external;
                else {
                    // A supported helper with its global feature disabled may have no native handle.
                    // An attached AudioService owner returns zero here while the route is idle.
                    spatializer.getOutput();
                    hint = 0;
                }
            }
        } catch (RuntimeException error) { Log.w("ShengDolby", "Spatial speaker capability", error); }
    }

    void select() {
        if (selected) return;
        selected = true;
        observe();
    }

    void stop() {
        selected = false;
        worker.removeCallbacks(poll);
        release();
        summary = "";
    }

    private void release() {
        previous = appliedOutput = null;
        appliedVolume = null;
        appliedBank = -1;
        attachBy = 0;
        nextTuningAttempt = 0;
        try { enrollment.release(); }
        catch (RuntimeException error) { Log.w("ShengDolby", "Spatial speaker cleanup", error); }
    }

    void refresh() {
        if (selected) observe();
    }

    private int playbackState() {
        boolean active = false, possible = false;
        for (var player : audio.getActivePlaybackConfigurations()) {
            if (!player.isActive() || player.getAudioAttributes().getUsage() != AudioAttributes.USAGE_MEDIA) continue;
            active = true;
            int mask = player.getChannelMask();
            if (mask == 0 || player.getSampleRate() <= 0) { possible = true; continue; }
            // Unknown player encoding. A rejection even for linear PCM excludes this layout/usage.
            var format = new AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(player.getSampleRate()).setChannelMask(mask).build();
            possible |= spatializer.canBeSpatialized(player.getAudioAttributes(), format);
        }
        return !active ? R.string.spatial_wait_play : possible ? R.string.spatial_no_frames : R.string.spatial_format;
    }

    private String sample() {
        route();
        if (hint != 0) {
            release();
            return context.getString(hint, context.getString(R.string.spatial_title));
        }
        int status = playbackState();
        if (status == R.string.spatial_format || status == R.string.spatial_wait_play) {
            release();
            return context.getString(status);
        }
        OppoSpatialVolume volume = speakerVolume();
        if (volume == null || volume.silent) {
            release();
            return context.getString(volume == null ? R.string.spatial_unverified : R.string.spatial_muted);
        }
        if (!enrollment.acquire()) return context.getString(R.string.spatial_busy);
        // Membership is persisted before AudioService finishes switching the output.
        // Give the system time to attach without toggling any other saved route.
        int io = spatializer.isEnabled() ? spatializer.getOutput() : 0;
        if (io <= 0) {
            long now = SystemClock.elapsedRealtime();
            if (attachBy == 0) attachBy = now + 5000;
            if (now >= attachBy) release();
            previous = null;
            return context.getString(R.string.spatial_attach);
        }
        attachBy = 0;
        byte[] data = new byte[OppoSpatialStatus.SIZE];
        spatializer.getEffectParameter(STATUS, data);
        var s = new OppoSpatialStatus(data, io);
        if (spatializer.getOutput() != io || !speakerRoute() || (s.device != 0 && s.device != SPEAKER.getInternalType())) {
            release();
            return context.getString(R.string.spatial_attach);
        }
        if (s.unsupportedCap()) { release(); return context.getString(R.string.spatial_format); }
        var display = context.getSystemService(android.hardware.display.DisplayManager.class)
                .getDisplay(android.view.Display.DEFAULT_DISPLAY);
        if (display == null) { release(); return context.getString(R.string.spatial_unverified); }
        // c17 stationary speaker bank table, in Display rotation order: 1, 0, 1, 0.
        int bank = 1 - (display.getRotation() & 1);
        boolean tuned = volume.isApplied(s, appliedOutput, bank);
        // Some framework failures only produce a log. Retry an unconfirmed tuning with backoff.
        long now = SystemClock.elapsedRealtime();
        if (s.device == SPEAKER.getInternalType() && (!s.sameOutput(appliedOutput) || bank != appliedBank
                || appliedVolume == null || !volume.matches(appliedVolume.index, appliedVolume.db)
                || (!tuned && now >= nextTuningAttempt))) {
            spatializer.setEffectParameter(TUNING, volume.tuning(bank));
            appliedVolume = volume;
            appliedOutput = s;
            appliedBank = bank;
            nextTuningAttempt = now + 3000;
            previous = null;
        }
        if (s.device != SPEAKER.getInternalType()) appliedOutput = null;
        if (s.sameOutput(appliedOutput) && s.advancing(previous)
                && tuned) status = R.string.spatial_wet;
        previous = s;
        return context.getString(status);
    }

    private void observe() {
        worker.removeCallbacks(poll);
        if (!selected) return;
        String message;
        try { message = sample(); }
        catch (RuntimeException error) {
            Log.w("ShengDolby", "Spatial output verification", error);
            release();
            message = context.getString(R.string.spatial_unverified);
        }
        summary = message;
        worker.postDelayed(poll, appliedOutput == null ? 2000 : 750);
    }
}
