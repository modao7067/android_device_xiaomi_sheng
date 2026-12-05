// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.keyboard;

import android.content.Context;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Handler;
import android.os.SystemClock;
import android.util.Log;

/** Matches the two gravity vectors in the plane perpendicular to the sheng cover hinge. */
final class KeyboardHinge implements SensorEventListener {
    private final SensorManager sensors;
    private final Sensor accelerometer;
    private final Handler handler;
    private boolean listening;
    private long keyboardAt;
    private double keyboardTilt;
    private volatile boolean blocked;
    private Boolean previousDecision;

    KeyboardHinge(Context context, Handler handler) {
        sensors = context.getSystemService(SensorManager.class);
        accelerometer = sensors.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        this.handler = handler;
    }

    void listen(boolean enable) {
        if (enable == listening) return;
        if (enable && accelerometer != null) {
            listening = sensors.registerListener(this, accelerometer, SensorManager.SENSOR_DELAY_NORMAL, handler);
        } else {
            sensors.unregisterListener(this);
            listening = false;
            keyboardAt = 0;
            blocked = false;
            previousDecision = null;
        }
    }

    boolean blocked() { return blocked; }

    private static int axis(byte[] report, int offset) {
        return (short)((report[offset + 1] << 8) | (report[offset] & 255)) >> 4;
    }

    // Packed signed 12-bit axes. The accessory's Y and Z axes are inverted.
    void onGravity(byte[] report) {
        if (!listening || report.length < 13 || (report[5] & 255) < 6) return;
        double scale = 9.8 / 256;
        keyboardTilt = tilt(axis(report, 6) * scale, -axis(report, 8) * scale, -axis(report, 10) * scale);
        keyboardAt = SystemClock.elapsedRealtime();
    }

    private static double tilt(double x, double y, double z) {
        double magnitude = Math.sqrt(x*x + y*y + z*z);
        if (Math.abs(magnitude - 9.8) > 0.6 || Math.abs(y) > 0.98 * magnitude) return Double.NaN;
        return Math.toDegrees(Math.atan2(z, x));
    }

    @Override public void onSensorChanged(SensorEvent event) {
        if (!listening || keyboardAt == 0 || SystemClock.elapsedRealtime() - keyboardAt > 2000) return;
        float[] p = event.values;
        double angle = (tilt(p[0], p[1], p[2]) - keyboardTilt + 540) % 360;
        if (!Double.isFinite(angle)) return;
        boolean next = angle < 45 || angle >= 185;
        if (previousDecision == null || previousDecision != next) {
            Log.i("ShengKeyboard", "Hinge angle=" + Math.round(angle) + " inputBlocked=" + next);
            previousDecision = next;
        }
        blocked = next;
    }

    @Override public void onAccuracyChanged(Sensor sensor, int accuracy) {}
}
