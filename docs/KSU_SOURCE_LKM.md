# Source-Matched KernelSU LKM for Native 6.18.39 (`sheng`)

## Why Prebuilt `android17-6.18_kernelsu.ko` Hangs on Boot

KernelSU's official prebuilt `android17-6.18_kernelsu.ko` (from v3.3.1 / `32680`) is compiled against an older GKI `6.18.32` layout (`SP_EL0`-based `current`, 48-byte `thread_info`, without the `ANDROID_GKI_VFS` namespace import).

The `sheng` native `6.18.39` kernel (`6.18.39-android17-0-peiyuesheng-sheng-kernel`) uses upstream Linux 6.18.39's `TPIDRRO_EL0` `current` layout (64-byte `thread_info`) and restricts VFS symbols under the `ANDROID_GKI_VFS_internal_I_am_really_a_filesystem_and_am_NOT_a_driver` namespace. Loading the prebuilt `.ko` into `init_boot` causes an early-boot hang at the splash screen.

## Reproducible Build & Patch Procedure

1. **Checkout pinned KernelSU source** (per `interfaces/kernel/6.18/ksu-source.json`):
   ```sh
   git clone https://github.com/tiann/KernelSU.git
   git -C KernelSU checkout 0c0fdb960178fa12d80d6cbcfdcb6ad8be6a865d
   ```

2. **Apply the device-tree namespace patch**:
   ```sh
   git -C KernelSU apply /path/to/device_xiaomi_sheng/interfaces/kernel/6.18/ksu-android-gki-namespace-import.patch
   ```

3. **Compile `kernelsu.ko` out-of-tree against the exact native `6.18.39` kernel build output** (`O=$KERNEL_OUT`, matching `vmlinux` + `Module.symvers`):
   ```sh
   make -C "$KERNEL_SRC" O="$KERNEL_OUT" \
     ARCH=arm64 LLVM=1 LLVM_IAS=1 \
     M="$PWD/KernelSU/kernel" \
     KSU_GIT_VERSION=2680 \
     CONFIG_KSU=m CONFIG_KSU_LKM=y \
     modules
   ```

4. **Verify native `TPIDRRO_EL0` ABI and run the repo module audit**:
   ```sh
   # Confirm TPIDRRO_EL0 references > 0 and SP_EL0 == 0
   llvm-objdump -d KernelSU/kernel/kernelsu.ko | grep -c 'tpidrro_el0'
   llvm-objdump -d KernelSU/kernel/kernelsu.ko | grep -c 'sp_el0'

   # Validate all exported symbol CRCs, private prelink references, vermagic, and namespace imports
   python3 tools/audit_sheng_ksu_source_module.py \
     --module KernelSU/kernel/kernelsu.ko \
     --vmlinux "$KERNEL_OUT/vmlinux" \
     --symvers "$KERNEL_OUT/Module.symvers"
   ```

5. **Patch `init_boot.img` with stock `ksud` (no force-load flags) and flash**:
   ```sh
   ksud boot-patch -b init_boot.img -m KernelSU/kernel/kernelsu.ko --kmi android17-6.18
   fastboot flash init_boot_a kernelsu_patched_*.img
   ```

## On-Device Verification (`sheng`, PixelOS 17 `20261123`)

- **Kernel**: `6.18.39-android17-0-peiyuesheng-sheng-kernel` (unchanged native kernel; no kernel source modifications required).
- **ABI & Audit**: `TPIDRRO_EL0=99, SP_EL0=0`; `audit_sheng_ksu_source_module.py` passed (`167` exported CRCs + `227` private/exported symbols + `ANDROID_GKI_VFS_internal_I_am_really_a_filesystem_and_am_NOT_a_driver` namespace).
- **Runtime**:
  - Clean boot (`sys.boot_completed=1`) under `SELinux = Enforcing`.
  - `lsmod`: `kernelsu 192512 0`.
  - KernelSU Manager `v3.3.1 (32680)` (`me.weishu.kernelsu`) active with working superuser grants (`uid=0 context=u:r:ksu:s0` verified for both apps and `adb shell su`).
