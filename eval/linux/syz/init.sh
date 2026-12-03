#!/bin/sh
# initramfs /init for the real-bug benchmark: load every module, then run the syzbot C
# reproducer from a tmpfs and wait for the kernel to panic.
export PATH=/bin:/sbin
mount -t proc proc /proc
mount -t sysfs sys /sys
mount -t devtmpfs dev /dev 2>/dev/null
mkdir -p /dev/shm /dev/pts /tmp /run && mount -t tmpfs tmpfs /dev/shm && mount -t tmpfs tmpfs /tmp
mount -t devpts devpts /dev/pts
mount -t tmpfs tmpfs /run
mount -t cgroup2 cgroup2 /sys/fs/cgroup 2>/dev/null
mount -t debugfs debugfs /sys/kernel/debug 2>/dev/null
mount -t configfs configfs /sys/kernel/config 2>/dev/null
echo /sbin/modprobe > /proc/sys/kernel/modprobe
for m in $(sed 's#.*/##; s#\.ko.*##' /lib/modules/*/modules.order); do modprobe -q "$m" 2>/dev/null; done
ip link set lo up 2>/dev/null
echo "syz guest ready"
cp /repro /tmp/repro && cd /tmp && ./repro
echo "reproducer exited"
while true; do sleep 1; done
