// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.media.AudioDeviceAttributes;
import android.media.AudioSystem;
import android.media.audiofx.AudioEffect;
import java.util.function.Supplier;
import java.util.UUID;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import java.util.function.IntFunction;
import java.util.function.IntSupplier;

/** Single worker-owned output-mix handle shared by the routed insert effects. */
final class RoutedEffect {
  static final UUID HISTEN_SPEAKER = UUID.fromString("20cc2639-f52a-44e0-916b-7beead839d54");
  static final UUID VIPER_SPEAKER = UUID.fromString("90380da3-8536-4744-a6a3-5731970e640f");
  private static final int VIPER_SPEAKER_OPTIMIZATION = 65603;
  private final IntFunction<UUID> targetForMode;
  private final Supplier<AudioDeviceAttributes> currentEndpoint;
  private AudioDeviceAttributes openedEndpoint;
  private boolean classified;
  private final HvsHeadphones wet = new HvsHeadphones();
  private final IntSupplier speakerLevel;
  private final Consumer<AudioEffect> watch;
  private AudioEffect engine;
  private UUID implementation;

  RoutedEffect(IntFunction<UUID> targetForMode, Supplier<AudioDeviceAttributes> currentEndpoint,
      IntSupplier speakerLevel, Consumer<AudioEffect> watch) {
    this.currentEndpoint = currentEndpoint;
    this.targetForMode = targetForMode;
    this.speakerLevel = speakerLevel;
    this.watch = watch;
  }

  boolean owns(AudioEffect instance) { return instance != null && engine == instance; }
  boolean isHvs() { return HvsHeadphones.UUID_HP.equals(implementation); }
  void resetWetEvidence() { wet.reset(); }
  HistenStatus readHvs(HvsHeadphones.Reader reader, BooleanSupplier playing) { return wet.read(reader, playing); }
  int getHvsParameter(int key, int[] words) {
    if (!isHvs() || engine == null || !engine.hasControl())
      throw new IllegalStateException("HVS handle/control unavailable");
    return engine.getParameter(key, words);
  }

  private boolean matchesEndpoint(AudioDeviceAttributes next) {
    return openedEndpoint != null && next != null && openedEndpoint.getInternalType() == next.getInternalType()
        && openedEndpoint.getAddress().equals(next.getAddress());
  }

  boolean present() { return engine != null; }
  boolean isORealityHeadphones() { return OReality.HEADPHONES.equals(implementation); }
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

  private boolean viperOptimizationMatches(int expected) {
    // The system wrapper returns the last successful SET as one int32.
    int[] value = {-1};
    return engine.getParameter(VIPER_SPEAKER_OPTIMIZATION, value) == 1 && value[0] == expected;
  }

  private void setViperOptimization(int value) {
    if (!engine.hasControl() || engine.setParameter(VIPER_SPEAKER_OPTIMIZATION, value) != AudioEffect.SUCCESS
        || !viperOptimizationMatches(value))
      throw new IllegalStateException("Unable to verify ViPER speaker optimization " + value);
  }

  void enable(int mode) {
    UUID target = targetForMode.apply(mode);
    if (target == null)
      throw new IllegalStateException("No registered effect for media route");
    AudioDeviceAttributes endpoint = currentEndpoint.get();
    if (!target.equals(implementation) || (isHvs() && !matchesEndpoint(endpoint))) {
      stop();
      engine = new AudioEffect(AudioEffect.EFFECT_TYPE_NULL, target, 0, 0);
      implementation = target;
      if (isHvs()) openedEndpoint = endpoint;
      watch.accept(engine);
    }
    if (!target.equals(engine.getDescriptor().uuid))
      throw new IllegalStateException("Unexpected effect implementation for " + target);
    if (isHvs()) {
      if (!target.equals(targetForMode.apply(mode)) || !matchesEndpoint(currentEndpoint.get()) || !engine.hasControl())
        throw new IllegalStateException("HVS headphone route or control changed");
      if (openedEndpoint.getInternalType() == AudioSystem.DEVICE_OUT_BLUETOOTH_A2DP) {
        // SET_DEVICE can revoke a previous generic classification, even for the same mask.
        if (engine.setParameter(HvsHeadphones.CLASSIFY, 1) != AudioEffect.SUCCESS)
          throw new IllegalStateException("HVS headset classification rejected");
        classified = true;
      }
    }
    if (isORealitySpeaker()) syncSpeakerLevel();
    if (VIPER_SPEAKER.equals(target)) setViperOptimization(1);
    if (!target.equals(targetForMode.apply(mode)) || (isHvs() && !matchesEndpoint(currentEndpoint.get())) || !engine.hasControl()
        || (!engine.getEnabled() && engine.setEnabled(true) != AudioEffect.SUCCESS))
      throw new IllegalStateException("Unable to enable " + target + " on media route");
  }

  boolean verified(int mode) {
    return engine != null && implementation.equals(targetForMode.apply(mode))
        && (!isHvs() || matchesEndpoint(currentEndpoint.get()))
        && implementation.equals(engine.getDescriptor().uuid) && engine.hasControl() && engine.getEnabled()
        && (!VIPER_SPEAKER.equals(implementation) || viperOptimizationMatches(1));
  }

  HistenStatus readHistenStatus(BooleanSupplier mediaPlaying) {
    if (isHvs()) return wet.read(engine::getParameter, mediaPlaying);
    if (!HISTEN_SPEAKER.equals(implementation) || engine == null)
      return HistenStatus.UNAVAILABLE;
    return HistenStatus.read(value -> engine.getParameter(0, value), mediaPlaying);
  }

  void stop() {
    if (engine == null) return;
    if (isHvs()) {
      try {
        if (engine.hasControl()) {
          try {
            if (engine.getEnabled() && engine.setEnabled(false) != AudioEffect.SUCCESS)
              throw new IllegalStateException("HVS disable rejected");
          } finally {
            // A new non-generic SET_DEVICE has already revoked the old classification.
            if (classified && engine.setParameter(HvsHeadphones.CLASSIFY, 0) != AudioEffect.SUCCESS)
              android.util.Log.w("ShengDolby", "HVS revoke rejected during route teardown");
          }
        }
      } finally {
        serverDied(); // Release even if the HAL rejected a command after a route change.
      }
      return;
    }
    try {
      if (VIPER_SPEAKER.equals(implementation) && VIPER_SPEAKER.equals(engine.getDescriptor().uuid))
        setViperOptimization(0);
    } finally {
      // Even a rejected parameter command must not leave the insert processing audio.
      disableAndRelease();
    }
  }

  private void disableAndRelease() {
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
      openedEndpoint = null;
      classified = false;
      wet.reset();
    }
  }
}
