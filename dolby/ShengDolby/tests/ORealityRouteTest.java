// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.media.AudioDeviceInfo;
import android.media.AudioSystem;

/** Host test for media output routing; run against the platform framework and android.jar. */
public final class ORealityRouteTest {
  private static void expect(boolean condition, String message) {
    if (!condition) throw new AssertionError(message);
  }

  public static void main(String[] args) {
    int[] headphones = {
      AudioDeviceInfo.TYPE_WIRED_HEADPHONES,
      AudioDeviceInfo.TYPE_WIRED_HEADSET,
      AudioDeviceInfo.TYPE_USB_HEADSET,
      AudioDeviceInfo.TYPE_BLUETOOTH_A2DP,
      AudioDeviceInfo.TYPE_BLE_HEADSET,
    };
    for (int type : headphones)
      expect(OReality.HEADPHONES.equals(OReality.forOutput(type)),
          "headphone route not selected for device type " + type);
    expect(OReality.SPEAKER.equals(OReality.forOutput(AudioDeviceInfo.TYPE_BUILTIN_SPEAKER)),
        "built-in speaker must retain its dedicated calibration");
    expect(OReality.forOutput(AudioDeviceInfo.TYPE_HDMI) == null,
        "unsupported output must not select an unrelated calibration");
    for (int raw : new int[] {AudioSystem.DEVICE_OUT_BLUETOOTH_A2DP_SPEAKER,
        AudioSystem.DEVICE_OUT_BLUETOOTH_A2DP})
      expect(OReality.forOutput(OReality.mediaEndpointType(AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, raw)) == null,
          "unknown or speaker A2DP sink must not get headphone tuning");
    expect(OReality.HEADPHONES.equals(OReality.forOutput(OReality.mediaEndpointType(
        AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, AudioSystem.DEVICE_OUT_BLUETOOTH_A2DP_HEADPHONES))),
        "native Bluetooth headphone classification was lost");
    expect(OReality.forOutput(AudioDeviceInfo.TYPE_HEARING_AID) == null, "dedicated assistive route");
    System.out.println("PASS: wired, USB, Bluetooth identified A2DP/BLE headphone routes select HP_MUSIC; speaker and unsupported outputs remain isolated");
  }
}
