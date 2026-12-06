# Bionic speaker SCENE_MUSIC backend

The product registration module is `libsheng_histen_direct`. Its required device-specific prebuilt module is `libsheng_histen_direct_core`. Their install paths are `/odm/lib64/soundfx/libsheng_histen_direct.so` and `/odm/lib64/soundfx/libhisten_z.so`. The latter filename matches the original core SONAME. The shim requests that SONAME, carries `$ORIGIN` in `DT_RUNPATH`, and supplies Android `libm` for the core's math imports. The mount or linker namespace must permit both files. For a temporary overlay, put both files in the same directory and load the shim by absolute path. The core's original ELF uses 4 KiB load-segment alignment.

Link a worker with `shared_libs: ["libsheng_histen_direct"]` and include `direct.h`, or use `dlopen` and resolve its three C symbols. Use one instance per stream, serialize calls per instance and open/close outside the mix callback. Each process call takes 240 frames of interleaved stereo float at 48 kHz; buffers may alias. Buffer incomplete chunks in the caller. At EOF, pad a partial block and trim the output. Discard output on error. This preset supports speaker SCENE_MUSIC with model ID zero. An unexpected model I/O request returns an error.

## Build

After `lunch custom_sheng-cp2a-userdebug` with a clean, isolated `OUT_DIR`, build `m libsheng_histen_direct`. For the local ABI build use `OUT_DIR=/path/to/empty-out ANDROID_LIB64=/path/to/bionic/lib64 bash build.sh`. Set `ANDROID_BUILD_TOP` and `CRT_ROOT` when using a different checkout or baseline CRT directory. The local harness `replay` consumes whole blocks on stdin. The build uses the tracked assets in `../service/runtime`, exposed as a directory symlink. No host report is a product build input.

`assets.py` serves both build paths. Its `tables` operation checks the fixed scalar identity and the full SHA-256 of eight PRMs, then emits standalone assembly with the original byte counts. Its `core` operation verifies and copies the original ELF. `stock.sha256` is the nine-entry subset of `../stock.sha256` for this backend. `../service/image-paths.txt` maps the originals to their partition paths, and `../service/prepare-runtime.py` reconstructs the stock bundle. Keep the checks enabled when rebuilding. For a different source image, capture and validate a new profile first.

## Reproduce the fixed parameter bytes

On Ubuntu with AArch64 GCC, QEMU user-mode, GDB multiarch and util-linux, run the following from this directory as root. Use a new absolute output path traversable by UID 65534. The script uses an isolated network namespace's loopback GDB connection and writes diagnostics under the supplied directory.

```sh
unshare -n bash recapture.sh /path/to/new-capture
cmp scene-music.scalar /path/to/new-capture/scene-music.scalar
```

The script checks the full runtime manifest, then builds the existing replay driver against the original musl runtime. The original integration receives the 96-byte stock caller payload for SCENE_MUSIC and reads the original XML/PRMs. The capture breakpoint is the integration call to `AudioHistenMobileSetPara` at image offset `0x1cf64`; the exported process address anchors the image at offset `0x1bd48`. Copy bytes `[0, 0x1ea8)` from AArch64 register `x2` into the scalar file. The following ten slots are reconstructed in `direct.c` with process-local addresses. Slots 1 and 2 alias TWS and slot 6 is null (zero-based). For HRTF, hash the whole source and embed its first 921,608 bytes. The other seven PRMs use their full contents. This capture takes one block to reach SetPara; use the full music input for PCM regression.
