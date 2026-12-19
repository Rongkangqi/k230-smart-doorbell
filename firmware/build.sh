#!/usr/bin/env bash
# A clean SDK is required on the first invocation; follow README for toolchains.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
sdk=$(realpath "${1:?path to clean K230 SDK}")
bsp=$(realpath "${2:?path to k230_linux_rust checkout}")
test "$(git -C "$bsp" rev-parse HEAD)" = 31c8713304a4fc22405388d7044a8ca4ad21d154
test "$(git -C "$sdk" rev-parse HEAD)" = 7db6f7aa91dc922550f43fc3063317b25f10714e
# The board overlay applies in numeric order before the kernel is compiled.
install -m644 "$repo/firmware/usb.patch" "$sdk/buildroot-overlay/linux/0088-doorbell-usb.patch"
bash "$bsp/scripts/build-image.sh" "$sdk" "${3:-12}"
bash "$repo/firmware/package.sh" "$sdk" "$repo/dist"
