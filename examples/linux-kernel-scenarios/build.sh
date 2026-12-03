#!/bin/sh
# Builds the three modules against a configured kernel tree and packs an initramfs.
#   KDIR=/path/to/linux OUT=/path/to/out ./build.sh
set -e
here=$(cd "$(dirname "$0")" && pwd)
: "${KDIR:?set KDIR to the kernel build tree}"
: "${OUT:?set OUT}"
mkdir -p "$OUT"
make -C "$KDIR" M="$here" modules >/dev/null
cp "$here/fabnet.ko" "$here/fabplug.ko" "$OUT/"
# The vendor module ships without debug info, like a third-party driver would.
strip --strip-debug -o "$OUT/contosoflt.ko" "$here/contosoflt.ko"
root=$(mktemp -d)
mkdir -p "$root/bin" "$root/lib" "$root/proc" "$root/sys" "$root/dev"
cp "$(command -v busybox)" "$root/bin/busybox"
for a in sh mount sed echo sleep insmod rmmod cat; do ln -s busybox "$root/bin/$a"; done
cp "$OUT"/*.ko "$root/lib/"
cp "$here/init.sh" "$root/init"
chmod +x "$root/init"
(cd "$root" && find . | cpio -o -H newc 2>/dev/null | gzip) > "$OUT/initramfs.gz"
rm -rf "$root"
make -C "$KDIR" M="$here" clean >/dev/null
