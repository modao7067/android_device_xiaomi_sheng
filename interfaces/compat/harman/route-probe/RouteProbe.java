// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.harmanprobe;

import android.app.Activity;
import android.media.AudioAttributes;
import android.media.AudioDeviceInfo;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.SystemClock;
import android.util.Log;
import android.widget.TextView;
import java.util.List;

/** Finite media track for observing one sheng output. Does not request focus or change system settings. */
public final class RouteProbe extends Activity {
    private static final String TAG = "ShengHarmanRoute";
    private static final int RATE = 48000, SECONDS = 14;
    private final Handler handler = new Handler(android.os.Looper.getMainLooper());
    private AudioManager audio;
    private AudioTrack track;
    private String route;
    private int port = -1, firstFrame, lastFrame;
    private long start;

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        route = getIntent().getStringExtra("route");
        audio = getSystemService(AudioManager.class);
        if (saved != null || !"sheng".equals(Build.DEVICE) || !("speaker".equals(route)
                || "usb".equals(route) || "wired".equals(route) || "a2dp".equals(route))) {
            end("ABORT invalid device, route or restored activity");
            return;
        }
        TextView status = new TextView(this);
        status.setText("sheng · " + route + "\n14 s · Back to stop");
        setContentView(status);
        try {
            if (!atProbeVolume() || audio.isMusicActive() || audio.getMode() != AudioManager.MODE_NORMAL) {
                end("ABORT require idle media, normal audio mode and unmuted media volume 1/25");
                return;
            }
            // One bounded buffer. Even a stalled UI cannot loop the stimulus.
            short[] pcm = new short[RATE * SECONDS * 2];
            for (int i = 0; i < pcm.length / 2; i++) {
                short sample = (short) Math.round(32 * Math.sin(2 * Math.PI * 500 * i / RATE));
                pcm[i * 2] = pcm[i * 2 + 1] = sample;
            }
            track = new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
                    .setAudioFormat(new AudioFormat.Builder().setSampleRate(RATE)
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                            .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
                    .setBufferSizeInBytes(pcm.length * 2).setTransferMode(AudioTrack.MODE_STATIC).build();
            if (track.write(pcm, 0, pcm.length) != pcm.length || track.setVolume(0) != AudioTrack.SUCCESS) {
                end("ABORT could not prime muted track");
                return;
            }
            start = SystemClock.elapsedRealtime();
            track.play();
            handler.postDelayed(this::sample, 250);
        } catch (RuntimeException failure) { end("ABORT " + failure); }
    }

    private boolean atProbeVolume() {
        int stream = AudioManager.STREAM_MUSIC;
        return audio.getStreamVolume(stream) == 1 && audio.getStreamMaxVolume(stream) == 25
                && !audio.isStreamMute(stream);
    }

    private boolean matches(int type) {
        switch (route) {
            case "speaker": return type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER;
            case "usb": return type == AudioDeviceInfo.TYPE_USB_HEADSET;
            case "wired": return type == AudioDeviceInfo.TYPE_WIRED_HEADSET || type == AudioDeviceInfo.TYPE_WIRED_HEADPHONES;
            case "a2dp": return type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP;
            default: return false;
        }
    }

    private void sample() {
        try {
            long elapsed = SystemClock.elapsedRealtime() - start;
            List<AudioDeviceInfo> outputs = track.getRoutedDevices();
            if (!atProbeVolume() || audio.getMode() != AudioManager.MODE_NORMAL) {
                end("ABORT media index or mode changed");
                return;
            }
            if (port < 0 && outputs.isEmpty() && elapsed < 2000) {
                handler.postDelayed(this::sample, 250);
                return;
            }
            if (outputs.size() != 1 || !matches(outputs.get(0).getType())
                    || (port >= 0 && port != outputs.get(0).getId())) {
                end("ABORT no unique stable requested endpoint");
                return;
            }
            int frame = track.getPlaybackHeadPosition();
            if (port < 0) {
                port = outputs.get(0).getId();
                firstFrame = frame;
                if (track.setVolume(1) != AudioTrack.SUCCESS) { end("ABORT track gain failed"); return; }
            }
            Log.i(TAG, "route=" + route + " type=" + outputs.get(0).getType() + " port=" + port
                    + " session=" + track.getAudioSessionId() + " frame=" + frame
                    + " mediaVolume=1/25");
            if (frame < lastFrame) { end("ABORT playback position reset"); return; }
            lastFrame = frame;
            if (elapsed >= 12000) {
                end(frame - firstFrame >= 9 * RATE ? "DONE stable route and advancing PCM" : "ABORT insufficient PCM progress");
            } else handler.postDelayed(this::sample, 250);
        } catch (RuntimeException failure) { end("ABORT " + failure); }
    }

    private void release() {
        handler.removeCallbacksAndMessages(null);
        if (track != null) { track.release(); track = null; }
    }

    private void end(String message) {
        release();
        Log.i(TAG, message);
        finish();
    }

    @Override public void onPause() {
        if (track != null) end("ABORT activity left foreground");
        super.onPause();
    }
}
