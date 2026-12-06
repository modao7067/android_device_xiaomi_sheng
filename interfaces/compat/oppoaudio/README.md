# OPPO AudioX ordinary stereo adapter

`libsheng_oppo_oreality_core` is a private static adapter for the ordinary OPPO AudioX stereo entry. It takes one interleaved S32LE block (480 frames, two channels) and returns one interleaved S32LE block. The adapter converts to the planar `L[480], R[480]` contract used by `oplus_algo_spat_process_stereo`; calls on each context must be serialized. The optional full HP MUSIC tuning and room model are copied into the context. Tuning applies the verified 53,208-byte payload before reinitialization, followed by the 429,420-byte room model.

Run `bash verify-oreality.sh INPUT NEW_OUT_DIR` from WSL. This stages inputs through `inputs.tsv` and `extract.py --profile oreality`, builds the AArch64 archive and a file-based replay client with the sheng Clang/Bionic/R2 CRT, and compares 40 fixed stereo blocks against `INPUT/stereo/music-mix.pcm` byte-for-byte. Build output is outside the source tree. The current fixed test uses profile 0 and controls `{0, 1.0}`.

The original Spatializer adapter remains a separate module and retains the default extraction profile. The manifest tags shared objects, Spatializer-only inputs, and ordinary AudioX inputs independently; extraction verifies each staged file's exact size and SHA-256.

## Legacy insert effect

`libsheng_oreality_effect.so` exports AELI 3.0. Its implementation UUID is `fa3eb8d7-a19d-49d5-9ad4-b41d34e06072`. Select 48 kHz stereo with the same PCM format on both ports. The HIDL output path receives `-EINVAL` for float and can retry with PCM16. The adapter also accepts PCM32. PCM16 samples are promoted exactly to Q31 for AudioX, then converted using the signed high halfword. WRITE overwrites the destination and ACCUMULATE adds with saturation.

A callback returns one frame per input frame. The adapter adds 480 frames of delay (10 ms) to the stock response, independent of callback size. DISABLE zero-pads a partial block and drains the 480 queued frames over subsequent process calls. Excess frames in the final callback pass dry, and the next callback returns `-ENODATA`. RESET discards the pending audio and reinitializes an active core. Release the handle after its users have stopped. The instance owns the algorithm state and partial blocks. Configured buffers and provider cookies are borrowed through reconfiguration or release. A successful provider acquisition is paired with one release. Exact in-place and disjoint buffers are supported.

ENABLE loads the verified headphone music assets from their ODM paths in `inputs.tsv` and resolves the stock core in the loader namespace. The runtime library mapping persists for the process lifetime. Each effect releases its model and instance allocations independently.

Run `bash verify-legacy.sh INPUT NEW_OUT_DIR` as root in WSL. The script builds for Android arm64 and runs the R2 factory with a temporary effect XML inside a private chroot in the output directory. The harness compares fixed and fragmented streams against the directly linked core and writes `comparison.json` and `build.log` there.
