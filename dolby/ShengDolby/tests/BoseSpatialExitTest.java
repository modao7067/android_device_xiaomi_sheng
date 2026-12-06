// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

import static org.lineageos.sheng.dolby.BoseSpatialExit.Step.*;

/** Exercise the picker handoff while membership persistence and route callbacks arrive separately. */
public final class BoseSpatialExitTest {
    public static void main(String[] args) {
        String a = SpatialHeadphones.key(128, "AA:BB:CC:DD:EE:FF");
        String b = SpatialHeadphones.key(128, "AA:BB:CC:DD:EE:01");
        assert BoseSpatialExit.canReleaseRender(SpatialHeadphones.DRY, false, true);
        assert BoseSpatialExit.canReleaseRender(SpatialHeadphones.TUNED, true, false);
        assert !BoseSpatialExit.canReleaseRender(SpatialHeadphones.TUNED, false, false);
        assert !BoseSpatialExit.canReleaseRender(SpatialHeadphones.TUNED, true, true);
        assert !BoseSpatialExit.canReleaseRender(SpatialHeadphones.UNKNOWN, true, false);
        BoseSpatialExit exit = new BoseSpatialExit(a, 8, 100);
        assert exit.next(8, a, false, false, 100) == WAIT;
        assert exit.next(8, a, false, true, 250) == WAIT; // inventory save is late
        assert exit.next(8, a, true, false, 400) == WAIT; // spatial or DMS still busy
        assert exit.next(8, null, true, true, 600) == WAIT; // track replacement
        assert exit.next(8, a, true, true, 800) == APPLY;
        assert exit.next(8, b, true, true, 800) == CANCEL;
        assert exit.next(9, a, true, true, 800) == CANCEL;
        assert exit.next(8, a, true, false, 5100) == CANCEL;
    }
}
