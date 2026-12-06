// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioDeviceAttributes;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioSystem;
import android.media.INativeSpatializerCallback;
import android.media.ISpatializer;
import android.media.audiofx.AudioEffect;
import android.os.Handler;
import android.os.RemoteException;
import android.os.SystemClock;
import android.util.Log;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.UUID;

/** Binder ownership, tuning and observations are serialized on the audio worker. */
final class OppoSpatial {
    private static final UUID TYPE = UUID.fromString("ccd4cf09-a79d-46c2-9aae-06a1698d6c8f");
    private static final UUID IMPL = UUID.fromString("d82572da-6b88-48c9-a2f2-3a4861713f86");
    private static final int STATUS = 0x53485002, TUNING = 0x53485001;
    private static final int SPEAKER = AudioSystem.DEVICE_OUT_SPEAKER;
    private static final AudioFormat FIVE_ONE = new AudioFormat.Builder().setSampleRate(48000)
            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_5POINT1).build();
    private final AudioManager audio;
    private final Context context;
    private final Handler worker;
    private final AudioAttributes media;

    private final Runnable poll = this::observe;
    private boolean registered, selected;
    private OppoSpatialStatus previous;
    private int appliedBank = -1;
    private OppoSpatialStatus appliedOutput;
    private ISpatializer owner;
    private long attachBy;
    volatile int hint = R.string.effect_picker_unavailable;

    volatile String summary = "";

    OppoSpatial(Context context, Handler worker, AudioAttributes media) {
        this.context = context;
        this.worker = worker;
        this.media = media;
        audio = context.getSystemService(AudioManager.class);
    }

    void registry(AudioEffect.Descriptor[] all) {
        registered = false;
        if (all == null) hint = R.string.effect_picker_unavailable;
        if (all != null) for (var d : all) if (TYPE.equals(d.type)) {
            registered = IMPL.equals(d.uuid); // Native Spatializer creates the first descriptor of this type.
            break;
        }
    }

    void route() {
        hint = R.string.effect_picker_unavailable;
        if (!registered) return;
        try {
            var devices = audio.getDevicesForAttributes(media);
            if (devices.size() != 1 || devices.get(0).getInternalType() != SPEAKER) {
                hint = R.string.effect_picker_speaker_only;
            } else if (AudioSystem.canBeSpatialized(media, FIVE_ONE, devices.toArray(new AudioDeviceAttributes[0]))) {
                if (android.os.UserHandle.getAppId(android.os.Process.myUid()) >= android.os.Process.FIRST_APPLICATION_UID)
                    hint = R.string.spatial_uid;
                else {
                    int step = speakerStep();
                    float db = AudioSystem.getStreamVolumeDB(AudioManager.STREAM_MUSIC, step, SPEAKER);
                    hint = OppoSpatialStatus.verifiedCurve(step, db, audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC))
                            ? 0 : R.string.spatial_volume;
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
        ISpatializer old = owner;
        owner = null;
        previous = appliedOutput = null;
        appliedBank = -1;

        if (old == null) return;
        try { old.setLevel((byte)0); }
        catch (RemoteException | RuntimeException error) { Log.w("ShengDolby", "Spatial level release", error); }
        try { old.release(); }
        catch (RemoteException | RuntimeException error) { Log.w("ShengDolby", "Spatial owner release", error); }
    }

    private void claim() throws RemoteException {
        owner = AudioSystem.getSpatializer(new INativeSpatializerCallback.Stub() {
            public void onLevelChanged(byte level) { }
            public void onOutputChanged(int output) { } // Poll the current owner's output and status together.
        });
        if (owner != null) {
            if (owner.isHeadTrackingSupported() || !Arrays.equals(owner.getSupportedModes(), new byte[]{1}))
                throw new IllegalStateException("Unexpected spatializer capabilities");
            owner.setLevel((byte)1);
            attachBy = SystemClock.elapsedRealtime() + 5000;
        }
    }

    void refresh() {
        if (selected) observe();
    }

    private int speakerStep() {
        return AudioSystem.getStreamVolumeIndex(AudioManager.STREAM_MUSIC, SPEAKER);
    }

    private int playbackState(AudioDeviceAttributes speaker) {
        boolean active = false, possible = false;
        for (var player : audio.getActivePlaybackConfigurations()) {
            if (!player.isActive() || player.getAudioAttributes().getUsage() != AudioAttributes.USAGE_MEDIA) continue;
            active = true;
            int mask = player.getChannelMask();
            if (mask == 0 || player.getSampleRate() <= 0) { possible = true; continue; }
            // Unknown player encoding. A rejection even for linear PCM excludes this layout/usage.
            var format = new AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(player.getSampleRate()).setChannelMask(mask).build();
            possible |= AudioSystem.canBeSpatialized(player.getAudioAttributes(), format,
                    new AudioDeviceAttributes[]{speaker});
        }
        return !active ? R.string.spatial_wait_play : possible ? R.string.spatial_no_frames : R.string.spatial_format;
    }

    private String sample() throws RemoteException {
        route();
        if (hint != 0) {
            release();
            return context.getString(hint, context.getString(R.string.spatial_title));
        }
        var endpoints = audio.getDevicesForAttributes(media);
        if (endpoints.size() != 1 || endpoints.get(0).getInternalType() != SPEAKER) {
            release();
            return context.getString(R.string.effect_picker_speaker_only, context.getString(R.string.spatial_title));
        }
        int status = playbackState(endpoints.get(0));
        if (status == R.string.spatial_format) {
            release();
            return context.getString(status);
        }
        if (owner == null) claim();
        if (owner == null) return context.getString(R.string.spatial_busy);
        int io = owner.getOutput();
        if (io == 0) {
            if (appliedOutput != null || SystemClock.elapsedRealtime() > attachBy) release();
            previous = null;
            return context.getString(R.string.spatial_attach);
        }
        byte[] data = new byte[OppoSpatialStatus.SIZE];
        owner.getParameter(STATUS, data);
        var s = new OppoSpatialStatus(data, io);
        if (owner.getOutput() != io) { release(); return context.getString(R.string.spatial_attach); }
        int step = AudioSystem.getStreamVolumeIndex(AudioManager.STREAM_MUSIC, SPEAKER);
        int max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
        float curve = AudioSystem.getStreamVolumeDB(AudioManager.STREAM_MUSIC, step, SPEAKER);
        endpoints = audio.getDevicesForAttributes(media);
        if (endpoints.size() != 1 || endpoints.get(0).getInternalType() != SPEAKER || (s.device != 0 && s.device != SPEAKER)) {
            release();
            return context.getString(R.string.effect_picker_speaker_only, context.getString(R.string.spatial_title));
        }
        if (!OppoSpatialStatus.verifiedCurve(step, curve, max)) {
            release();
            return context.getString(R.string.spatial_volume);
        }
        if (s.unsupportedCap() && status != R.string.spatial_wait_play) status = R.string.spatial_format;
        if (status == R.string.spatial_format) {
            release();
            return context.getString(status);
        }
        var display = context.getSystemService(android.hardware.display.DisplayManager.class)
                .getDisplay(android.view.Display.DEFAULT_DISPLAY);
        if (display == null) { release(); return context.getString(R.string.spatial_unverified); }
        // c17 stationary speaker bank table, in Display rotation order: 1, 0, 1, 0.
        int bank = 1 - (display.getRotation() & 1);
        if (s.device == SPEAKER && status != R.string.spatial_wait_play &&
                (!s.sameOutput(appliedOutput) || bank != appliedBank)) {
            // At verified step 1 use the donor integer index directly (level 1).
            // cap=0 follows this output's track metadata. Curve dB was checked against PortVol at 1/25.
            byte[] value = ByteBuffer.allocate(16).order(ByteOrder.LITTLE_ENDIAN)
                    .putInt(0).putInt(step).putFloat(curve).putInt(bank).array();
            owner.setParameter(TUNING, value);
            appliedOutput = s;
            appliedBank = bank;
            previous = null;
        }
        if (s.device != SPEAKER || status == R.string.spatial_wait_play) appliedOutput = null;
        if (status != R.string.spatial_wait_play && s.sameOutput(appliedOutput) && s.advancing(previous)
                && s.index == step && s.db == curve && s.bank == bank) status = R.string.spatial_wet;
        previous = s;
        return context.getString(R.string.spatial_observation, context.getString(status), io, s.frames, curve);
    }

    private void observe() {
        worker.removeCallbacks(poll);
        if (!selected) return;
        String message;
        try { message = sample(); }
        catch (RemoteException | RuntimeException error) {
            Log.w("ShengDolby", "Spatial output verification", error);
            release();
            message = context.getString(R.string.spatial_unverified);
        }
        summary = message;
        worker.postDelayed(poll, owner == null ? 4000 : 750);
    }
}
