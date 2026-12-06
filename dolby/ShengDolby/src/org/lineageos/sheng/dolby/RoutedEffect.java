// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.media.audiofx.AudioEffect;
import java.util.UUID;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import java.util.function.IntFunction;
import java.util.function.IntSupplier;

/** Single worker-owned output-mix handle shared by the routed insert effects. */
final class RoutedEffect {
  static final UUID HISTEN_SPEAKER = UUID.fromString("20cc2639-f52a-44e0-916b-7beead839d54");
  private final IntFunction<UUID> targetForMode;
  private final IntSupplier speakerLevel;
  private final Consumer<AudioEffect> watch;
  private AudioEffect engine;
  private UUID implementation;

  RoutedEffect(IntFunction<UUID> targetForMode, IntSupplier speakerLevel, Consumer<AudioEffect> watch) {
    this.targetForMode = targetForMode;
    this.speakerLevel = speakerLevel;
    this.watch = watch;
  }

  boolean owns(AudioEffect instance) { return instance != null && engine == instance; }
  boolean present() { return engine != null; }
  boolean isORealitySpeaker() { return OReality.SPEAKER.equals(implementation); }

  void syncSpeakerLevel() {
    if (!isORealitySpeaker() || !OReality.SPEAKER.equals(targetForMode.apply(AtmosApplication.EFFECT_OREALITY)) || !engine.hasControl())
      throw new IllegalStateException("OReality speaker route or control changed");
    int level = speakerLevel.getAsInt();
    int[] current = {0};
    if (engine.getParameter(0, current) == 1 && current[0] == level) return;
    if (engine.setParameter(0, level) != AudioEffect.SUCCESS
        || engine.getParameter(0, current) != 1 || current[0] != level)
      throw new IllegalStateException("OReality speaker level readback mismatch");
  }

  void enable(int mode) {
    UUID target = targetForMode.apply(mode);
    if (target == null)
      throw new IllegalStateException("No registered effect for media route");
    if (!target.equals(implementation)) {
      stop();
      engine = new AudioEffect(AudioEffect.EFFECT_TYPE_NULL, target, 0, 0);
      implementation = target;
      watch.accept(engine);
    }
    if (!target.equals(engine.getDescriptor().uuid))
      throw new IllegalStateException("Unexpected effect implementation for " + target);
    if (isORealitySpeaker()) syncSpeakerLevel();
    if (!target.equals(targetForMode.apply(mode)) || !engine.hasControl()
        || (!engine.getEnabled() && engine.setEnabled(true) != AudioEffect.SUCCESS))
      throw new IllegalStateException("Unable to enable " + target + " on media route");
  }

  boolean verified(int mode) {
    return engine != null && implementation.equals(targetForMode.apply(mode))
        && implementation.equals(engine.getDescriptor().uuid) && engine.hasControl() && engine.getEnabled();
  }

  HistenStatus readHistenStatus(BooleanSupplier mediaPlaying) {
    if (!HISTEN_SPEAKER.equals(implementation) || engine == null)
      return HistenStatus.UNAVAILABLE;
    return HistenStatus.read(value -> engine.getParameter(0, value), mediaPlaying);
  }

  void stop() {
    if (engine == null) return;
    if (engine.getEnabled() && (!engine.hasControl()
        || engine.setEnabled(false) != AudioEffect.SUCCESS || engine.getEnabled()))
      throw new IllegalStateException("Unable to disable previous effect " + implementation);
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
