#!/usr/bin/env bash
# Execute only on an offline build host, not on the robot.
set -eo pipefail
if [ "$#" -ne 2 ]; then echo "usage: bash verify.sh STOCK_DIR TUNED_DIR"; exit 2; fi
toolroot="$(pwd)"
stock="$(realpath "$1")"
candidate="$(realpath "$2")"
[[ "$stock" != "$candidate" ]]
case $(uname -m) in
    x86_64) arch=x86 ;;
    aarch64) arch=arm ;;
    *) exit 2 ;;
esac
# Probe independent runner code using the same model. No hardware/node initialization.
for role in stock tuned; do
    workspace="$stock"
    [[ $role == tuned ]] && workspace="$candidate"
    d="$workspace/src/S10_sdk_deploy"
    result="$workspace/replay"
    mkdir -p "$result"
    ort="$d/third_party/onnxruntime/$arch"
    flags=(-std=gnu++17 -O3 -DNDEBUG -w -fPIC -I"$d/include/types" -I"$d/include/utils" -I"$d/run_policy" -I"$d/third_party/eigen" -I"$ort/include")
    obj=()
    if [[ $role == tuned ]]; then
        flags+=(-DS10_SEPARATE_POLICY_GAINS)
        obj+=("$workspace/build/s10_sdk_deploy/CMakeFiles/rl_deploy.dir/run_policy/policy_gains.cpp.o")
        test -s "${obj[0]}"
    fi
    g++ "${flags[@]}" "$toolroot/verify.cpp" "${obj[@]}" -L"$ort/lib" -lonnxruntime -pthread -o "$result/probe"
    LD_LIBRARY_PATH="$ort/lib:${LD_LIBRARY_PATH:-}" "$result/probe" "$d/policy/policy.onnx" edited > "$result/actions.txt"
    test "$(wc -l < "$result/actions.txt")" = 2880
    sha256sum "$result/actions.txt"
    (
       cd "$workspace"
       source install/setup.bash
       python3 - <<'PY'
from pathlib import Path
from importlib import import_module
from rclpy.serialization import serialize_message, deserialize_message
n=0
for category in ['msg','srv']:
    mod=import_module('drdds.'+category)
    for p in sorted(Path('src/drdds',category).glob('*.'+category)):
        cls=getattr(mod,p.stem)
        for typ in ([cls] if category=='msg' else [cls.Request,cls.Response]):
            src=typ()
            assert deserialize_message(serialize_message(src),typ)==src, typ
            n+=1
assert n==22,n
print(n,'ROS message/service payloads round-tripped')
PY
       ldd install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy >replay/deps.log
       if grep -q 'not found' replay/deps.log; then exit 1; fi
    )
done
cmp "$stock/replay/actions.txt" "$candidate/replay/actions.txt"
echo 'PASS: 180 x 16 x 5 values match exactly after edits. No real hardware test.'
