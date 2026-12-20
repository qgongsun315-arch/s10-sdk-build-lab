#!/usr/bin/env bash
# Dedicated network-isolated native Docker container. Only synthetic input, no robot.
set -eo pipefail
test -e /.dockerenv && test "$(ls /sys/class/net)" = lo
source /opt/ros/jazzy/setup.bash
export CCACHE_DISABLE=1 PYTHONHASHSEED=123 CMAKE_BUILD_PARALLEL_LEVEL=4 MAKEFLAGS=-j4
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_DOMAIN_ID=171 PYTHONDONTWRITEBYTECODE=1
unset CFLAGS CXXFLAGS CMAKE_GENERATOR V9_PROFILE S10_SENSOR_QOS ROS_LOCALHOST_ONLY
test "$(uname -m)" = aarch64 && test "$(dpkg --print-architecture)" = arm64 || exit 10
test "$(g++ -dumpmachine)" = aarch64-linux-gnu
test "$(command -v aarch64-linux-gnu-g++)" -ef /usr/bin/c++
test "$(command -v aarch64-linux-gnu-gcc)" -ef /usr/bin/cc
test "$(nproc)" = 4
test -d src/drdds && test -d src/S10_sdk_deploy || exit 11
echo "Native Linux ARM64, ROS 2 $ROS_DISTRO, Unix Makefiles, four jobs"
cat /sys/fs/cgroup/cpu.max
cat /sys/fs/cgroup/memory.max
taskset -pc $$
g++ --version | head -1
cmake --version | head -1
make --version | head -1
cp /kit/S10-build.patch .
sha256sum S10-build.patch v14.patch
python3 - <<'PY'
import os
from pathlib import Path
assert len(os.sched_getaffinity(0))==4
q,p=Path('/sys/fs/cgroup/cpu.max').read_text().split()
assert q=='max' or int(q)>=4*int(p)
PY
# Report all pairs before running runtime checks. Both use the upstream command.
# Use all six permutations exactly once, with each version in each position twice.
for name in opt1 ref1 old1 old2 ref2 opt2 ref3 old3 opt3 opt4 old4 ref4 old5 opt5 ref5 ref6 opt6 old6; do
    mode=stock
    if [[ "$name" != ref* ]]; then mode=tuned; fi
    echo "Starting $name"
    python3 -u /kit/bench.py "$name" "$mode"
    test "$(grep -c '^CMAKE_GENERATOR:INTERNAL=Unix Makefiles$' "$name/build/s10_sdk_deploy/CMakeCache.txt")" = 1
    readelf -h "$name/install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy" | grep 'Machine:.*AArch64'
    grep -E '^Finished <<<|^Summary:' "$name/full.log" "$name/inc.log"
    cat "$name/inc-events.txt"
    echo "METRICS $(python3 -c 'import json,sys;print(json.dumps(json.load(open(sys.argv[1]))))' "$name/metrics.json")"
done
python3 /kit/verdict9.py . verdict.json
echo "VERDICT $(python3 -c 'import json;print(json.dumps(json.load(open("verdict.json"))))')"
mkdir audit
for i in 1 2 3 4 5 6; do
    python3 /kit/audit.py "ref$i" "opt$i" --json "audit/report$i.json"
    python3 /kit/attest9.py "ref$i" "opt$i" "audit/report$i.json" "audit/payload$i.json"
    python3 /kit/make_audit.py "ref$i" "opt$i" "audit/inputs$i.json"
    python3 /kit/generated.py "ref$i" "opt$i" "audit/generated$i.json"
    python3 /kit/ast_parity.py "opt$i" "audit/trees$i.json"
done
bash /kit/test-fsm.sh ref1 opt1 fsm-tests
python3 -u /kit/check_transport.py ref1 stock
python3 -u /kit/check_transport.py opt1 v15
python3 -u /kit/make_probes.py ref1 opt1 --logs audit/probes
bash /kit/wire10.sh ref1 opt1 wire
python3 /kit/cpp_wire10.py ref1 opt1 wire cpp
python3 /kit/repair9.py regen audit/repair
bash /kit/test-idle.sh
echo 'PASS V15 native ARM64 four-job functional checks. No S10 hardware or actuation.'
