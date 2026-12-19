#!/usr/bin/env bash
# Package a completed, pinned AIMaix SDK build. Work on copies, never a block device.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
sdk=$(realpath "${1:?SDK directory required}")
out=$sdk/output/k230_canmv_dongshanpi_lpddr4_defconfig
[[ $(git -C "$sdk" rev-parse HEAD) == 7db6f7aa91dc922550f43fc3063317b25f10714e ]]
dest=$(realpath -m "${2:-$repo/dist}")
mkdir -p "$dest"
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
cd "$temp"
"$out/host/bin/riscv64-unknown-linux-gnu-gcc" -O2 -Wall -Wextra -Werror -Wl,-z,relro,-z,now \
    "$repo/edge/keys.c" -lgpiod -o bell-key
model=$out/build/common/kmodel/ai_poc/kmodel/face_recognition.kmodel
echo "4ba4fc4af6536b8b426a3ecb62d1bf2774c1d3a358167a33d06ab1a206eff469  $model" | sha256sum -c
cp "$out/images/rootfs.ext4" root.ext4
cp "$out/images/sysimage-sdcard.img" bell.img
[[ $(stat -c %s root.ext4) == 419430400 && $(stat -c %s bell.img) == 553648128 ]]
sfdisk --json bell.img | python3 -c 'import sys,json;assert json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"]==262144'
install -m755 "$repo/firmware/S95doorbell" S95doorbell
install -m755 "$repo/firmware/S41doorbell-usb" S41doorbell-usb
install -m755 "$repo/firmware/bell-usb" bell-usb
cp "$repo/firmware/board_test.py" board_test.py
debugfs -R 'dump /etc/init.d/S41adb_mtp bell-setup' root.ext4
test -s bell-setup
chmod 644 bell-setup
cp "$sdk/LICENSE" KENDRYTE-LICENSE
cp "$model" face.kmodel
(cd "$repo/firmware/models" && sha256sum -c parcel.sha256)
cp "$repo/firmware/models/parcel.kmodel" parcel.kmodel
{
  echo "mkdir /opt/doorbell"
  echo "mkdir /opt/doorbell/edge"
  for f in "$repo"/edge/*.py; do
      cp "$f" ./
      echo "write ${f##*/} /opt/doorbell/edge/${f##*/}"
  done
  echo "write S95doorbell /etc/init.d/S95doorbell"
  echo "write parcel.kmodel /opt/doorbell/parcel.kmodel"
  echo "write board_test.py /opt/doorbell/board_test.py"
  echo "write KENDRYTE-LICENSE /opt/doorbell/KENDRYTE-LICENSE"
  echo "rm /etc/init.d/S41adb_mtp"
  echo "write bell-setup /usr/lib/bell-setup"
  echo "write S41doorbell-usb /etc/init.d/S41doorbell-usb"
  echo "write bell-usb /usr/bin/bell-usb"
  echo "write bell-key /usr/bin/bell-key"
  echo "write face.kmodel /root/app/face_detect/face_recognition.kmodel"
  echo "rm /etc/init.d/S50telnet"
  echo "rm /etc/init.d/S50sshd"
} > overlay
debugfs -w -f overlay root.ext4 >apply.log 2>&1
if grep -vE '^(debugfs |debugfs: |Allocated inode:)' apply.log | grep .; then exit 1; fi
debugfs -R 'dump /root/app/face_detect/face_recognition.kmodel verify.kmodel' root.ext4
cmp verify.kmodel face.kmodel
debugfs -R 'dump /opt/doorbell/parcel.kmodel verify-parcel.kmodel' root.ext4
cmp verify-parcel.kmodel parcel.kmodel
debugfs -R 'stat /etc/init.d/S95doorbell' root.ext4 | grep '0755'
debugfs -R 'stat /usr/bin/bell-usb' root.ext4 | grep '0755'
debugfs -R 'stat /usr/bin/bell-key' root.ext4 | grep '0755'
e2fsck -fn root.ext4
dd if=root.ext4 of=bell.img bs=1M seek=128 conv=notrunc status=none
name=k230-doorbell-aimaix-emmc.img
gzip -n -c -6 bell.img >"$dest/$name.gz"
cp bell.img "$dest/$name"
cd "$dest"
cp "$repo/firmware/models/parcel.kmodel" .
sha256sum "$name" "$name.gz" parcel.kmodel | tee SHA256SUMS
