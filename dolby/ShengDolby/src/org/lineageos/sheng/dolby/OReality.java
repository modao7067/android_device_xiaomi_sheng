// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.media.AudioDeviceInfo;
import android.media.audiofx.AudioEffect;
import java.util.UUID;
import java.util.function.Consumer;
import java.util.function.IntSupplier;
import java.util.function.Supplier;

/** Worker-owned legacy output-mix insert for the current media destination. */
final class OReality {
  static final UUID HEADPHONES = UUID.fromString("fa3eb8d7-a19d-49d5-9ad4-b41d34e06072");
  static final UUID SPEAKER = UUID.fromString("4a61ce36-301b-45e6-92a2-96053c60925f");
  private final Supplier<UUID> route;
  private final IntSupplier speakerLevel;
  private final Consumer<AudioEffect> watch;
  private AudioEffect engine;
  private UUID implementation;

  OReality(Supplier<UUID> route, IntSupplier speakerLevel, Consumer<AudioEffect> watch) {
    this.route = route;
    this.speakerLevel = speakerLevel;
    this.watch = watch;
  }

  static UUID forOutput(int type) {
    switch (type) {
      case AudioDeviceInfo.TYPE_BUILTIN_SPEAKER: return SPEAKER;
      case AudioDeviceInfo.TYPE_WIRED_HEADPHONES:
      case AudioDeviceInfo.TYPE_WIRED_HEADSET:
      case AudioDeviceInfo.TYPE_USB_HEADSET:
      case AudioDeviceInfo.TYPE_BLE_HEADSET: return HEADPHONES;
      default: return null;
    }
  }

  // OPPO doVolumeLevelSwitch, normal-media table at 0x9a4fc.
  static int volumeLevel(int index, int min, int max) {
    if (max <= min || index < min || index > max)
      throw new IllegalStateException("Invalid media volume range");
    int step = Math.round((index - min) * 16f / (max - min));
    if (step < 4) return 1;
    if (step < 8) return 2;
    if (step < 12) return 3;
    return step < 15 ? 4 : 5;
  }

  boolean owns(AudioEffect instance) { return instance != null && engine == instance; }
  boolean present() { return engine != null; }
  boolean isSpeaker() { return SPEAKER.equals(implementation); }

  void syncSpeakerLevel() {
    if (!isSpeaker() || !SPEAKER.equals(route.get()) || !engine.hasControl())
      throw new IllegalStateException("OReality speaker route or control changed");
    int level = speakerLevel.getAsInt();
    int[] current = {0};
    if (engine.getParameter(0, current) == 1 && current[0] == level) return;
    if (engine.setParameter(0, level) != AudioEffect.SUCCESS
        || engine.getParameter(0, current) != 1 || current[0] != level)
      throw new IllegalStateException("OReality speaker level readback mismatch");
  }

  void enable(UUID target) {
    if (target == null || !target.equals(route.get()))
      throw new IllegalStateException("OReality media route changed");
    if (!target.equals(implementation)) {
      stop();
      engine = new AudioEffect(AudioEffect.EFFECT_TYPE_NULL, target, 0, 0);
      implementation = target;
      watch.accept(engine);
    }
    if (isSpeaker()) syncSpeakerLevel();
    if (!target.equals(route.get()) || !engine.hasControl()
        || (!engine.getEnabled() && engine.setEnabled(true) != AudioEffect.SUCCESS))
      throw new IllegalStateException("Unable to enable OReality on media route");
  }

  boolean verified() {
    return engine != null && implementation.equals(route.get()) && engine.hasControl() && engine.getEnabled();
  }

  void stop() {
    if (engine == null) return;
    if (engine.getEnabled() && (!engine.hasControl()
        || engine.setEnabled(false) != AudioEffect.SUCCESS || engine.getEnabled()))
      throw new IllegalStateException("Unable to disable previous OReality engine");
    engine.release();
    engine = null;
    implementation = null;
  }

  void serverDied() {
    try {
      if (engine != null) engine.release();
    } finally {
      engine = null;
      implementation = null;
    }
  }
}
