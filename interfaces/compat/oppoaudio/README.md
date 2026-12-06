# OPPO AudioX ordinary stereo adapter

`libsheng_oppo_oreality_core` is a private static adapter for the ordinary OPPO AudioX stereo entry. It takes one interleaved S32LE block (480 frames, two channels) and returns one interleaved S32LE block. The adapter converts to the planar `L[480], R[480]` contract used by `oplus_algo_spat_process_stereo`; calls on each context must be serialized. The optional full HP MUSIC tuning and room model are copied into the context. Tuning applies the verified 53,208-byte payload before reinitialization, followed by the 429,420-byte room model.

Run `bash verify-oreality.sh INPUT NEW_OUT_DIR` from WSL. This stages inputs through `inputs.tsv` and `extract.py --profile oreality`, builds the AArch64 archive and a file-based replay client with the sheng Clang/Bionic/R2 CRT, and compares 40 fixed stereo blocks against `INPUT/stereo/music-mix.pcm` byte-for-byte. Build output is outside the source tree. The current fixed test uses profile 0 and controls `{0, 1.0}`.

The original Spatializer adapter remains a separate module and retains the default extraction profile. The manifest tags shared objects, Spatializer-only inputs, and ordinary AudioX inputs independently; extraction verifies each staged file's exact size and SHA-256.
