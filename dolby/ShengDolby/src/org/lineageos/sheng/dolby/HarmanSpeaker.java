// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.content.SharedPreferences;
import android.media.audiofx.AudioEffect;
import android.os.SystemClock;
import android.util.Log;
import java.io.FileInputStream;
import java.io.IOException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.function.BooleanSupplier;

/** Owns MiSound's speaker selector while the Mi 10S music program is selected. Worker only. */
final class HarmanSpeaker {
  private static final int MUSIC = 7;
  private static final int PARAMETER = 15;
  private static final String PREVIOUS = "harman.previousSpeakerScene";
  private final SharedPreferences prefs;
  private final BooleanSupplier speaker;
  private Boolean installed;

  HarmanSpeaker(SharedPreferences prefs, BooleanSupplier speaker) {
    this.prefs = prefs;
    this.speaker = speaker;
  }

  // Both resources live on the same read-only ODM partition for the life of this process.
  boolean installed() {
    if (installed == null) {
      try {
        installed = matches("/odm/etc/audio/misound_res_spk.bin",
            "9fecd52389b78fb5db75fc522bc4ee11c28b9431a963629059410bb1bbcd588b")
            && matches("/odm/etc/acdbdata/Forte/Forte_acdb_cal.acdb",
            "c6387f49833bc40a432ede34e82a09d35d98667d9cd5ae9d51c0736cf60666ea");
      } catch (IOException | NoSuchAlgorithmException | SecurityException e) {
        Log.w("ShengDolby", "Cannot verify Harman speaker resources", e);
        return false;
      }
    }
    return installed;
  }

  private static boolean matches(String path, String expected) throws IOException, NoSuchAlgorithmException {
    MessageDigest hash = MessageDigest.getInstance("SHA-256");
    try (FileInputStream in = new FileInputStream(path)) {
      byte[] buffer = new byte[32768];
      int count;
      while ((count = in.read(buffer)) != -1) hash.update(buffer, 0, count);
    }
    return java.util.HexFormat.of().formatHex(hash.digest()).equals(expected);
  }

  boolean pending() { return prefs.contains(PREVIOUS); }

  private void requireSpeaker(AudioEffect engine) {
    if (!speaker.getAsBoolean() || engine == null || !engine.hasControl())
      throw new IllegalStateException("MiSound speaker control unavailable");
  }

  private int scene(AudioEffect engine) {
    requireSpeaker(engine);
    int[] value = {-1};
    if (engine.getParameter(PARAMETER, value) != 1) throw new IllegalStateException("Missing MiSound scene");
    return value[0];
  }

  private void write(AudioEffect engine, int target) {
    requireSpeaker(engine);
    if (engine.setParameter(PARAMETER, target) != AudioEffect.SUCCESS)
      throw new IllegalStateException("MiSound rejected speaker scene " + target);
    for (int i = 0; i < 12; i++) {
      if (scene(engine) == target) return;
      SystemClock.sleep(60);
    }
    throw new IllegalStateException("MiSound speaker scene did not settle: " + target);
  }

  void select(AudioEffect engine, boolean newGraph) {
    int current = scene(engine);
    if (!pending()) {
      if (!AtmosApplication.validScene(current) || !prefs.edit().putInt(PREVIOUS, current).commit())
        throw new IllegalStateException("Cannot preserve previous speaker scene: " + current);
    }
    // On a newly opened playback graph the HAL can still cache 7 and suppress an identical write.
    if (newGraph && current == MUSIC) {
      current = prefs.getInt(PREVIOUS, -1);
      if (!AtmosApplication.validScene(current)) throw new IllegalStateException("Invalid saved speaker scene");
      write(engine, current);
    }
    if (current != MUSIC) write(engine, MUSIC);
  }

  boolean selected(AudioEffect engine) { return pending() && scene(engine) == MUSIC; }

  void restore(AudioEffect engine) {
    if (!pending() || !speaker.getAsBoolean()) return;
    int previous = prefs.getInt(PREVIOUS, -1);
    if (!AtmosApplication.validScene(previous)) throw new IllegalStateException("Invalid saved speaker scene");
    if (scene(engine) != previous) write(engine, previous);
    if (!prefs.edit().remove(PREVIOUS).commit()) throw new IllegalStateException("Cannot clear saved speaker scene");
  }
}
