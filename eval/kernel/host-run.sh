#!/bin/bash
# On a Linux runner with KVM: install a Windows Server evaluation guest, boot it once per
# scenario (each boot crashes it, or hangs it and gets an NMI), then copy the dumps out.
# Usage: host-run.sh <iso> <stage dir with drivers and guest scripts> <out dir>
set -uo pipefail
iso=$1 stage=$2 out=$3
work=${WORK:-/mnt/kd}
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$work" "$out"
disk=$work/guest.qcow2 vars=$work/vars.fd qmp=$work/qmp.sock
password="Eval-$(head -c 9 /dev/urandom | base64 | tr -dc 'A-Za-z0-9')1!"
echo "::add-mask::$password"

qemu-img create -q -f qcow2 "$disk" 48G
cp /usr/share/OVMF/OVMF_VARS_4M.fd "$vars"
mkdir -p "$work/cd"
cp -r "$stage"/. "$work/cd/"
sed -e "s|@IMAGE_INDEX@|${IMAGE_INDEX:-2}|" -e "s|@ADMIN_PASSWORD@|$password|g" \
    "$here/autounattend.xml.in" > "$work/cd/autounattend.xml"
genisoimage -quiet -J -r -V STAGE -o "$work/stage.iso" "$work/cd"

qmp() { printf '{"execute":"qmp_capabilities"}\n%s\n' "$1" | socat - UNIX-CONNECT:"$qmp" >/dev/null 2>&1 || true; }
common=(-machine q35,accel=kvm -smp 4 -m 6G -cpu host
        -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd
        -drive if=pflash,format=raw,file="$vars"
        -drive file="$disk",if=none,id=d0,format=qcow2 -device ide-hd,drive=d0,bus=ide.0,bootindex=1
        -nic none -display none -vnc 127.0.0.1:1 -qmp unix:"$qmp",server=on,wait=off)
shot() { qmp "{\"execute\":\"screendump\",\"arguments\":{\"filename\":\"$out/$1.ppm\"}}"; }

echo "== install $(date -u +%T)"
qemu-system-x86_64 "${common[@]}" \
  -drive file="$iso",if=none,id=cd0,media=cdrom,readonly=on -device ide-cd,drive=cd0,bus=ide.1,bootindex=2 \
  -drive file="$work/stage.iso",if=none,id=cd1,media=cdrom,readonly=on -device ide-cd,drive=cd1,bus=ide.2 &
q=$!
for _ in $(seq 1 15); do sleep 1; qmp '{"execute":"send-key","arguments":{"keys":[{"type":"qcode","data":"ret"}]}}'; done
# Setup reboots by itself; setup.ps1 powers the guest off when it is done.
for i in $(seq 1 120); do
  kill -0 $q 2>/dev/null || break
  sleep 30
  [ $((i % 10)) -eq 0 ] && shot "install-$i"
done
kill -0 $q 2>/dev/null && { echo "install did not finish"; shot install-stuck; kill $q; }
wait $q
echo "== installed $(date -u +%T)"

# One boot per scenario, plus a last one that keeps the final dump and powers off. A boot
# that is still up after its time gets an NMI (a hang scenario, or a crash that did not come).
mapfile -t names < <(awk 'NF {print $1}' "$stage/scenarios.txt")
for n in $(seq 0 ${#names[@]}); do
  name=${names[$n]:-final}
  echo "== boot $n ($name) $(date -u +%T)"
  qemu-system-x86_64 "${common[@]}" -no-reboot &
  q=$!
  for i in $(seq 1 60); do
    kill -0 $q 2>/dev/null || break
    sleep 10
    if [ "$i" -eq 42 ] && [ "$name" != final ]; then
      echo "   still up after 7 min: NMI"; shot "$name-before-nmi"
      qmp '{"execute":"inject-nmi"}'
    fi
  done
  kill -0 $q 2>/dev/null && { echo "   still up, stopping it"; shot "$name-stuck"; kill $q; }
  wait $q
done
echo "== boots done $(date -u +%T)"

# Copy the dumps and the guest's logs out of the Windows partition.
sudo modprobe nbd max_part=8
sudo qemu-nbd -r -c /dev/nbd0 "$disk"
sleep 3
sudo mkdir -p /mnt/win
part=$(lsblk -lnpo NAME,SIZE /dev/nbd0 | sort -k2 -h | tail -1 | awk '{print $1}')
sudo mount -t ntfs3 -o ro "$part" /mnt/win || sudo mount -t ntfs-3g -o ro "$part" /mnt/win
ls -la /mnt/win/dumps || true
sudo cp -r /mnt/win/dumps/. "$out/"
sudo cp /mnt/win/Windows/Minidump/*.dmp "$out/" 2>/dev/null || true
sudo chown -R "$USER" "$out"
sudo umount /mnt/win
sudo qemu-nbd -d /dev/nbd0
ls -la "$out"
