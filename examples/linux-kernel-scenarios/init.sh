#!/bin/sh
# initramfs /init: loads the test modules for the role named by fab.role= on the
# kernel command line, then waits for the kernel to panic.
export PATH=/bin
mount -t proc proc /proc
mount -t sysfs sys /sys
mount -t devtmpfs dev /dev 2>/dev/null
role=$(sed -n 's/.*fab\.role=\([^ ]*\).*/\1/p' /proc/cmdline)
echo "fabnet test guest: role=$role"
insmod /lib/contosoflt.ko
insmod /lib/fabnet.ko role="$role"
if [ "$role" = 7 ]; then
	insmod /lib/fabplug.ko
	sleep 1
	rmmod fabplug
fi
while true; do sleep 1; done
