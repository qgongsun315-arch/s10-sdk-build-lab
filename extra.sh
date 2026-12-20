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
flags=(-std=gnu++17 -O3 -DNDEBUG -w -fPIC -DS10_SEPARATE_POLICY_GAINS -DS10_SPLIT_DRIVERS -I"$d/include/types" -I"$d/include/utils" -I"$d/run_policy" -I"$d/third_party/eigen" -I"$ort/include")
g++ "${flags[@]}" factory_probe.cpp "$archive" "$obj/rl_deploy.dir/run_policy/policy_gains.cpp.o" -L"$ort/lib" -lonnxruntime -pthread -o "$w/replay/factory-test"
LD_LIBRARY_PATH="$ort/lib:${LD_LIBRARY_PATH:-}" "$w/replay/factory-test" "$d/policy/policy.onnx" edited > "$w/replay/factory.txt"
cmp "$stock/replay/actions.txt" "$w/replay/factory.txt"
sha256sum "$w/replay/factory.txt"
echo 'PASS compiled factory and gains objects: outputs match original'
g++ "${flags[@]}" json_probe.cpp "$archive" -o "$w/replay/parse-test"
"$w/replay/parse-test"
