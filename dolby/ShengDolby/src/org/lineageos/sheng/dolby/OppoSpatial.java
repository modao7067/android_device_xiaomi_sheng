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

/** AudioService owns the native handle. This worker manages its personal tuning and device membership. */
final class OppoSpatial {
    private static final UUID TYPE = UUID.fromString("ccd4cf09-a79d-46c2-9aae-06a1698d6c8f");
    private static final UUID IMPL = UUID.fromString("d82572da-6b88-48c9-a2f2-3a4861713f86");
    private static final int STATUS = 0x53485002, TUNING = 0x53485001;
    private static final AudioDeviceAttributes SPEAKER = new AudioDeviceAttributes(
            AudioDeviceAttributes.ROLE_OUTPUT, AudioDeviceInfo.TYPE_BUILTIN_SPEAKER, "");
    static final String SPEAKER_KEY = "oreality.spatial";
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
    private AudioDeviceAttributes endpoint;
    volatile String requestKey;
    private String selectedKey;
    private final SpatialHeadphoneControl headphones;
    private final Runnable cleanup = this::retryCleanup;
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
        headphones = new SpatialHeadphoneControl(context, prefs, audio, spatializer);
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

    private AudioDeviceAttributes mediaEndpoint() {
        var devices = audio.getDevicesForAttributes(media);
        if (devices.size() != 1) return null;
        var d = devices.get(0);
        if (SPEAKER.equalTypeAddress(d) && d.getInternalType() == SPEAKER.getInternalType()) return SPEAKER;
        if (!headphones.confirmed(d)) return null;
        for (var connected : audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
            if (connected.isSink() && SpatialHeadphones.sameEndpoint(d.getInternalType(), d.getAddress(),
                    connected.getInternalType(), connected.getAddress())) return d;
        }
        return null;
    }

    private boolean stillRouted() {
        var d = mediaEndpoint();
        return d != null && endpoint != null && endpoint.getInternalType() == d.getInternalType()
                && endpoint.equalTypeAddress(d);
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
        endpoint = null;
        requestKey = null;
        if (!registered) return;
        try {
            endpoint = mediaEndpoint();
            if (endpoint == null) { hint = R.string.spatial_route; return; }
            requestKey = endpoint == SPEAKER ? SPEAKER_KEY : SpatialHeadphones.key(endpoint.getInternalType(), endpoint.getAddress());
            if (!spatializer.isAvailableForDevice(endpoint) || !spatializer.canBeSpatialized(media, FIVE_ONE)) return;
            if (endpoint == SPEAKER && !enrollment.owned() && enrollment.enabled()) {
                hint = R.string.spatial_external;
                return;
            }
            int io = spatializer.getOutput();
            // canBeSpatialized checks binaural support on the current route, including while idle.
            if (endpoint != SPEAKER && io > 0 && !headphones.binaural()) return;
            hint = 0;
        } catch (RuntimeException error) { Log.w("ShengDolby", "Spatial route capability", error); }
    }

    void select() {
        if (selected && selectedKey != null && selectedKey.equals(requestKey)) return;
        if (selected) stop();
        selected = true;
        selectedKey = requestKey;
        observe();
    }

    void stop() {
        selected = false;
        selectedKey = null;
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
        cleanupHeadphones();
        try { enrollment.release(); }
        catch (RuntimeException error) { Log.w("ShengDolby", "Spatial speaker cleanup", error); }
    }

    private void cleanupHeadphones() {
        worker.removeCallbacks(cleanup);
        try { headphones.clearWet(); }
        catch (RuntimeException e) { Log.w("ShengDolby", "Pending spatial DRY", e); }
        try { headphones.releaseMember(); }
        catch (RuntimeException e) { Log.w("ShengDolby", "Pending spatial membership cleanup", e); }
        if (headphones.hasWork()) worker.postDelayed(cleanup, 3000);
    }

    private void retryCleanup() {
        if (appliedOutput == null) {
            // One delayed retry covers asynchronous inventory persistence. Route/playback events
            // and the next selection also reconcile the receipt when there is no output now.
            cleanupHeadphones();
            worker.removeCallbacks(cleanup);
        }
    }

    static OppoSpatialStatus readStatus(Spatializer spatializer, int io) {
        byte[] data = new byte[OppoSpatialStatus.SIZE];
        spatializer.getEffectParameter(STATUS, data);
        return new OppoSpatialStatus(data, io);
    }

    void refresh() {
        if (selected) observe();
        else if (headphones.hasWork()) cleanupHeadphones();
    }

    private int playbackState() {
        boolean active = false, possible = false;
        for (var player : audio.getActivePlaybackConfigurations()) {
            if (!player.isActive() || player.getAudioAttributes().getUsage() != AudioAttributes.USAGE_MEDIA) continue;
            if (endpoint != SPEAKER) {
                var sinks = player.getAudioDeviceInfos();
                if (!sinks.isEmpty() && (sinks.size() != 1 || !SpatialHeadphones.sameEndpoint(
                        endpoint.getInternalType(), endpoint.getAddress(), sinks.get(0).getInternalType(),
                        sinks.get(0).getAddress()))) continue;
            }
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
        if (hint != 0 || selectedKey == null || !selectedKey.equals(requestKey)) {
            release();
            return context.getString(hint == 0 ? R.string.spatial_attach : hint, context.getString(R.string.spatial_title));
        }
        int status = playbackState();
        if (status == R.string.spatial_format || status == R.string.spatial_wait_play) {
            release();
            return context.getString(status);
        }
        if (endpoint != SPEAKER) return sampleHeadphones();
        if (headphones.hasWork()) {
            cleanupHeadphones();
            // The old handle can be detached. Reconcile its receipt again before the first write.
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
        var s = readStatus(spatializer, io);
        if (spatializer.getOutput() != io || !stillRouted() || (s.device != 0 && s.device != SPEAKER.getInternalType())) {
            release();
            return context.getString(R.string.spatial_attach);
        }
        if (headphones.hasWork() && !headphones.clearWet()) return context.getString(R.string.spatial_busy);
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

    private String sampleHeadphones() {
        enrollment.release(); // Reconcile a previous speaker enrollment, including after process restart.
        worker.removeCallbacks(cleanup);
        if (!headphones.acquire(endpoint)) return context.getString(R.string.spatial_busy);
        int io = spatializer.isEnabled() ? spatializer.getOutput() : 0;
        if (io <= 0) {
            long now = SystemClock.elapsedRealtime();
            if (attachBy == 0) attachBy = now + 5000;
            if (now >= attachBy) release();
            previous = null;
            return context.getString(R.string.spatial_attach);
        }
        attachBy = 0;
        int device = endpoint.getInternalType();
        var s = readStatus(spatializer, io);
        if (s.device != device || !stillRouted() || spatializer.getOutput() != io) {
            previous = null;
            return context.getString(R.string.spatial_attach);
        }
        int mode = headphones.mode(s.instance);
        if (mode == SpatialHeadphones.UNKNOWN || !headphones.binaural() || s.unsupportedCap()) {
            release();
            return context.getString(R.string.effect_picker_unavailable, context.getString(R.string.spatial_title));
        }
        if (!headphones.ownsWet(selectedKey, s.instance)) {
            if (!headphones.clearWet() || headphones.mode(s.instance) != SpatialHeadphones.DRY) {
                previous = null;
                return context.getString(R.string.spatial_busy);
            }
        }
        boolean applied = s.sameOutput(appliedOutput) && SpatialHeadphones.applied(s, device, mode);
        long now = SystemClock.elapsedRealtime();
        if (!applied && (!s.sameOutput(appliedOutput) || now >= nextTuningAttempt)) {
            if (!stillRouted() || spatializer.getOutput() != io || !headphones.reserveWet(selectedKey, s.instance)) {
                previous = null;
                return context.getString(R.string.spatial_busy);
            }
            spatializer.setEffectParameter(TUNING, SpatialHeadphones.tuning());
            appliedOutput = s;
            nextTuningAttempt = now + 3000;
            previous = null;
        }
        boolean wet = applied && s.advancing(previous, device) && stillRouted() && spatializer.getOutput() == io;
        // The baseline must itself be a confirmed sample after this endpoint's own tuning.
        previous = applied ? s : null;
        if (audio.isStreamMute(AudioManager.STREAM_MUSIC)) return context.getString(R.string.spatial_muted);
        return context.getString(wet ? R.string.spatial_wet : R.string.spatial_no_frames);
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
