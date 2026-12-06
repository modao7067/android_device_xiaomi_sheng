// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import android.media.audiofx.AudioEffect;
import java.util.Arrays;
import java.util.UUID;

/** Queries the production bridge; --cycle temporarily selects and restores profiles. */
public final class ShengDolbyProfileProbe {
    private static void snapshot(AudioEffect effect, String label) {
        int profile = StockDms.getProfile(effect);
        System.out.println(label + " profile=" + profile + " enabled=" + StockDms.isEnabled(effect)
                + " control=" + effect.hasControl() + " effect_id=" + effect.getId());
        for (int parameter : new int[]{104, 105, 106, 108, 110}) {
            System.out.println("PARAM profile=" + profile + " id=" + parameter + " value="
                    + Arrays.toString(StockDms.getParameter(effect, profile, parameter)));
        }
    }

    // Stock DMS opcode 2: the third request byte packs profile (hi) and port (lo).
    private static void ports(AudioEffect effect) {
        final int profile = StockDms.getProfile(effect);
        if (profile < 0 || profile > 8) throw new IllegalStateException("unexpected DAP profile");
        for (int port = 0; port < 7; port++) {
            for (int parameter : new int[]{104, 105, 108}) {
                int v = StockDms.getPortScalar(effect, profile, port, parameter);
                System.out.println("PORT profile=" + profile + " port=" + port + " param=" + parameter + " value=" + v);
            }
        }
    }

    private static int[][] current(AudioEffect effect, int profile) {
        int[][] result = new int[7][3];
        final int[] params = {104, 105, 108};
        for (int port = 0; port < result.length; port++)
            for (int i = 0; i < params.length; i++)
                result[port][i] = StockDms.getPortScalar(effect, profile, port, params[i]);
        return result;
    }

    private static final int[] FIELDS = {104, 105, 108};

    private static void writeDifference(AudioEffect e, int profile, int[] from, int[] to) {
        for (int i = 0; i < FIELDS.length; i++)
            if (from[i] != to[i]) StockDms.setSpeakerScalar(e, profile, FIELDS[i], to[i]);
    }

    private static void program(AudioEffect e, int profile, String label, int[] target) throws Exception {
        if (StockDms.getProfile(e) != profile) throw new IllegalStateException("Profile switch failed");
        int[][] baseline = current(e, profile);
        System.out.println(label + " BASE=" + Arrays.deepToString(baseline));
        int[][] expected = baseline.clone();
        expected[0] = target;
        try {
            writeDifference(e, profile, baseline[0], target);
            Thread.sleep(250);
            int[][] applied = current(e, profile);
            System.out.println(label + " APPLIED=" + Arrays.deepToString(applied));
            if (!Arrays.deepEquals(applied, expected)) throw new IllegalStateException("Target or isolation mismatch");
        } finally {
            writeDifference(e, profile, current(e, profile)[0], baseline[0]);
            Thread.sleep(250);
            int[][] restored = current(e, profile);
            System.out.println(label + " RESTORED=" + Arrays.deepToString(restored));
            if (!Arrays.deepEquals(restored, baseline) || StockDms.getProfile(e) != profile)
                throw new IllegalStateException("Did not restore endpoint settings");
        }
    }

    private static void classicTrial(AudioEffect e, int expectedId) throws Exception {
        if (e.getId() != expectedId || !e.hasControl() || !e.getEnabled()
                || StockDms.getProfile(e) != 0 || !StockDms.isEnabled(e))
            throw new IllegalStateException("Not the active default DAP instance");
        int[][] original = current(e, 0), music = current(e, 2);
        if (!Arrays.equals(original[0], new int[]{0, 1, 4}) || original[3][1] != 0
                || original[4][1] != 0) throw new IllegalStateException("Unexpected baseline");
        try {
            program(e, 0, "Default-reference", new int[]{0, 1, 3});
            StockDms.setProfile(e, 2);
            Thread.sleep(200);
            if (!Arrays.deepEquals(music, current(e, 2))) throw new IllegalStateException("Music changed on selection");
            program(e, 2, "Bass_Boost", new int[]{2, 1, 3});
            program(e, 2, "Clear_Voice", new int[]{0, 1, 5});
        } finally {
            if (StockDms.getProfile(e) != 0) StockDms.setProfile(e, 0);
            if (StockDms.getProfile(e) != 0 || !Arrays.deepEquals(original, current(e, 0))
                    || !Arrays.deepEquals(music, current(e, 2))) throw new IllegalStateException("Final restore mismatch");
        }
    }

    public static void main(String[] args) throws Exception {
        boolean cycle = args.length == 1 && "--cycle".equals(args[0]);
        boolean readPorts = args.length == 1 && "--ports".equals(args[0]);
        boolean trial = args.length == 2 && "--speaker-classic-trial".equals(args[0]);
        if (args.length != 0 && !cycle && !readPorts && !trial) throw new IllegalArgumentException("Use --ports, --cycle, --speaker-classic-trial EFFECT_ID or no arguments");
        AudioEffect effect = new AudioEffect(
                UUID.fromString("ec7178ec-e5e1-4432-a3f4-4657e6795210"),
                UUID.fromString("9d4921da-8225-4f29-aefa-39537a04bcaa"), (cycle || trial) ? 20 : 0, 0);
        try {
            snapshot(effect, "BEFORE");
            if (readPorts) ports(effect);
            if (trial) classicTrial(effect, Integer.parseInt(args[1]));
            if (cycle) {
                int original = StockDms.getProfile(effect);
                try {
                    for (int profile : new int[]{0, 1, 2, 3, 8}) {
                        StockDms.setProfile(effect, profile);
                        Thread.sleep(200);
                        snapshot(effect, "REQUEST=" + profile);
                        if (StockDms.getProfile(effect) != profile)
                            throw new IllegalStateException("Profile readback mismatch: " + profile);
                    }
                } finally {
                    StockDms.setProfile(effect, original);
                    Thread.sleep(200);
                    snapshot(effect, "RESTORED");
                    if (StockDms.getProfile(effect) != original)
                        throw new IllegalStateException("Original profile was not restored");
                }
            }
        } finally { effect.release(); }
        System.exit(0);
    }
}
