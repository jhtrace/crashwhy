#!/bin/sh
# Packs the base initramfs: busybox, every module of the built tree (debug info stripped, to
# keep it small), and init.sh. The reproducer is appended per bug as a second cpio archive.
#   build_initramfs.sh <kernel tree> <out.gz>
set -e
here=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d)
mkdir -p "$root/bin" "$root/sbin" "$root/proc" "$root/sys" "$root/dev" "$root/tmp"
cp "$(command -v busybox)" "$root/bin/busybox"
for a in $("$root/bin/busybox" --list); do [ "$a" = busybox ] || ln -sf busybox "$root/bin/$a"; done
for a in modprobe insmod rmmod depmod; do ln -sf ../bin/busybox "$root/sbin/$a"; done
make -s -C "$1" modules_install INSTALL_MOD_PATH="$root" INSTALL_MOD_STRIP=1 DEPMOD=/bin/true
ver=$(make -s -C "$1" kernelrelease)
if command -v depmod >/dev/null; then depmod -b "$root" "$ver"; else "$root/bin/busybox" depmod -b "$root" "$ver"; fi
cp "$here/init.sh" "$root/init"
chmod +x "$root/init"
(cd "$root" && find . | cpio -o -H newc 2>/dev/null | gzip -1) > "$2"
rm -rf "$root"
ls -la "$2"
