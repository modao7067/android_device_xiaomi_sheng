// SPDX-License-Identifier: Apache-2.0
package org.lineageos.sheng.dolby;

/** Host checks for the effect label and the selected row in the sound effects picker. */
public final class SpatialPickerTest {
    private static void check(int effect, String endpoint, boolean wanted, int spatialHint,
            int baseHint, int expectedHint, int expectedChoice) {
        int hint = AtmosActivity.spatialPickerHint(endpoint, spatialHint, baseHint);
        if (hint != expectedHint) throw new AssertionError("Unexpected availability hint: " + hint);
        int choice = AtmosActivity.selectedPickerChoice(effect, wanted, hint);
        if (choice != expectedChoice) throw new AssertionError("Unexpected picker choice: " + choice);
    }

    public static void main(String[] args) {
        int base = MiSoundAudition.OREALITY;
        int unavailable = R.string.effect_picker_unavailable;
        int headphonesOnly = R.string.spatial_route;
        check(base, null, false, 0, 0, headphonesOnly, base);
        check(base, null, true, unavailable, unavailable, headphonesOnly, base);
        check(base, "headphone", true, 0, 0, 0, AtmosActivity.SPATIAL_CHOICE);
        check(base, "headphone", false, 0, 0, 0, base);
        check(base, "headphone", true, unavailable, 0, unavailable, base);
        check(base, "headphone", true, 0, unavailable, unavailable, base);
        check(MiSoundAudition.VIPER, "headphone", true, 0, 0, 0, MiSoundAudition.VIPER);
    }
}
