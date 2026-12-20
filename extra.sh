#!/usr/bin/env bash
set -eo pipefail
stock="$(realpath "$1")"
w="$(realpath "$2")"
d="$w/src/S10_sdk_deploy"
arch=x86
[[ $(uname -m) == aarch64 ]] && arch=arm
ort="$d/third_party/onnxruntime/$arch"
obj="$w/build/s10_sdk_deploy/CMakeFiles"
archive="$w/install/s10_control_core/lib/libs10_control.a"
test -s "$stock/replay/actions.txt"
mkdir -p "$w/replay"
python3 -B extra11.py "$stock" "$w"
