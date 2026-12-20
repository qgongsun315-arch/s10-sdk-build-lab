#!/bin/bash
# Isolated lab only. No host networking, no shared IPC and no device access.
set -eo pipefail
kit=$(cd "$(dirname "$0")" && pwd)
test -e /.dockerenv && test "$(ls /sys/class/net)" = lo || exit 3
test -d src/drdds
test -d src/S10_sdk_deploy
mkdir idle
cp -a src idle/
cd idle
git apply "$kit/S10-build.patch"
grep -Fq '{{80, 80, 80, 0.}, {2, 2, 2, 0.8}}' src/S10_sdk_deploy/run_policy/policy_gains.inc
if [[ $(uname -m) == aarch64 ]];then target=arm;else target=x86;fi
colcon build --packages-up-to s10_sdk_deploy --cmake-args -DBUILD_PLATFORM=$target >clean.log 2>&1 || { tail -15 clean.log;exit 1; }
cmp install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy build/s10_sdk_deploy/rl_deploy
source install/setup.bash
ulimit -c 0
for p in best_effort reliable; do
    if [[ $p == reliable ]];then export ROS_DOMAIN_ID=165;else export ROS_DOMAIN_ID=164;fi
    export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
    S10_SYNTHETIC_ONLY=1 timeout 30s python3 -Bu "$kit/synthetic-idle.py" "$p" >"$p.log" 2>&1 || { tail -12 "$p.log"; exit 2; }
    grep -E 'Synthetic feedback|SIGINT exit|PASS installed binary' "$p.log"
    if grep -Eq 'error code|warning =====|\[ERROR\]' "$p.log"; then echo 'unexpected driver diagnostics'; exit 2; fi
done
