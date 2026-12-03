#!/bin/sh
# Configures a kernel tree for the test guest: defconfig for a KVM guest, with DWARF debug
# info, modules, panic on oops / soft lockup / hung task, pvpanic and fw_cfg (so QEMU's dump
# carries VMCOREINFO), and a slab allocator that hands out objects in address order.
set -e
cd "$1"
make -s defconfig kvm_guest.config >/dev/null
./scripts/config -e DEBUG_INFO -e DEBUG_INFO_DWARF5 -d DEBUG_INFO_NONE -d DEBUG_INFO_REDUCED \
  -d DEBUG_INFO_BTF -e MODULES -e MODULE_UNLOAD -e PANIC_ON_OOPS -e SOFTLOCKUP_DETECTOR \
  -e BOOTPARAM_SOFTLOCKUP_PANIC -e DETECT_HUNG_TASK -e BOOTPARAM_HUNG_TASK_PANIC -e PVPANIC \
  -e PVPANIC_MMIO -e PVPANIC_PCI -d SLAB_FREELIST_RANDOM -d SHUFFLE_PAGE_ALLOCATOR \
  -e DEVTMPFS -e DEVTMPFS_MOUNT -e BLK_DEV_INITRD -d WERROR -d MODULE_SIG \
  -d SYSTEM_TRUSTED_KEYRING -e IKCONFIG -e FW_CFG_SYSFS -e KEXEC -e CRASH_DUMP
make -s olddefconfig
