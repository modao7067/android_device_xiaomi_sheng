// SPDX-License-Identifier: Apache-2.0
package sheng.histen.test;

import android.media.audiofx.AudioEffect;
import java.util.UUID;

/** Session-0 acceptance probe. Caller must confirm A2DP headphones and play audible media throughout. */
public final class HvsA2dpProbe {
    private static final UUID HVS = UUID.fromString("7aa3b182-1e54-5c1c-b614-c42db46e3aa8");
    private static final int CLASSIFY = 0x53485048;
    private static final int POLL_MS = 250;

    private static void require(boolean ok, String message) {
        if (!ok) throw new IllegalStateException(message);
    }

    private static void status(String op, int rc) {
        System.out.println(op + " status=" + rc);
        require(rc == AudioEffect.SUCCESS, op + " status=" + rc);
    }

    private static void observe(AudioEffect effect, int seconds) throws InterruptedException {
        int[] ready = new int[1];
        int[] words = new int[2];
        long start = System.nanoTime();
        long previous = 0;
        boolean wasReady = false, grewWhileReady = false, first = true;
        while (true) {
            require(effect.hasControl() && effect.getEnabled(), "lost control or disabled");
            // The int[] overload returns the number of int32 words, or a negative status.
            int count = effect.getParameter(0, ready);
            require(count == 1, "GET readiness words/status=" + count);
            require(ready[0] == 0 || ready[0] == 1, "invalid readiness=" + ready[0]);
            count = effect.getParameter(1, words);
            require(count == 2, "GET wet words/status=" + count);
            long wet = ((long) words[1] << 32) | Integer.toUnsignedLong(words[0]);
            long ms = (System.nanoTime() - start) / 1_000_000L;
            System.out.println("elapsed_ms=" + ms + " ready=" + ready[0]
                    + " wet_blocks=" + Long.toUnsignedString(wet));
            require(!wasReady || ready[0] == 1, "lost readiness");
            int change = Long.compareUnsigned(wet, previous);
            require(first || change >= 0, "wet counter reset");
            if (wasReady && change > 0) grewWhileReady = true;
            wasReady = ready[0] == 1;
            first = false;
            previous = wet;
            long remaining = seconds * 1000L - ms;
            if (remaining <= 0) break;
            Thread.sleep(Math.min(POLL_MS, remaining));
        }
        require(wasReady && grewWhileReady, "need readiness and new wet blocks while ready");
    }

    private static int run(int seconds) {
        AudioEffect effect = null;
        boolean classified = false, enableAttempted = false, passed = false;
        try {
            effect = new AudioEffect(AudioEffect.EFFECT_TYPE_NULL, HVS, 0, 0);
            require(HVS.equals(effect.getDescriptor().uuid), "unexpected implementation");
            require(effect.hasControl(), "session 0 control unavailable");
            require(!effect.getEnabled(), "session 0 HVS already enabled");
            System.out.println("caller_confirmed_a2dp_headphones=true; play audible media until completion");
            System.out.println("session=0 uuid=" + HVS + " id=" + effect.getId());
            status("classify=1", effect.setParameter(CLASSIFY, 1));
            classified = true;
            enableAttempted = true;
            status("enable", effect.setEnabled(true));
            observe(effect, seconds);
            passed = true;
        } catch (Exception | LinkageError e) {
            System.err.println("probe error=" + e);
        } finally {
            if (enableAttempted) {
                try {
                    require(effect.hasControl(), "lost control before disable");
                    status("disable", effect.setEnabled(false));
                    require(!effect.getEnabled(), "still enabled");
                } catch (RuntimeException | LinkageError e) {
                    System.err.println("disable error=" + e);
                    passed = false;
                }
            }
            if (classified) {
                try {
                    require(effect.hasControl(), "lost control before revoke");
                    status("classify=0", effect.setParameter(CLASSIFY, 0));
                } catch (RuntimeException | LinkageError e) {
                    System.err.println("revoke error=" + e);
                    passed = false;
                }
            }
            if (effect != null) {
                try {
                    effect.release();
                    System.out.println("released");
                } catch (RuntimeException | LinkageError e) {
                    System.err.println("release error=" + e);
                    passed = false;
                }
            }
        }
        System.out.println(passed ? "RESULT PASS" : "RESULT FAIL");
        return passed ? 0 : 1;
    }

    public static void main(String[] args) {
        int seconds = 10;
        try {
            if (args.length < 1 || args.length > 2 || !"--confirmed-a2dp-headphones".equals(args[0]))
                throw new IllegalArgumentException();
            if (args.length == 2) seconds = Integer.parseInt(args[1]);
            if (seconds < 1 || seconds > 300) throw new IllegalArgumentException();
        } catch (IllegalArgumentException e) {
            System.err.println("RESULT FAIL usage: HvsA2dpProbe --confirmed-a2dp-headphones [seconds:1..300]");
            System.exit(2);
            return;
        }
        System.exit(run(seconds));
    }
}
