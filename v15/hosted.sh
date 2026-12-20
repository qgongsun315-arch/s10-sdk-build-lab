#!/bin/bash
set -eo pipefail
test "$(uname -m)" = aarch64
test "$(nproc)" -ge 4
lscpu | grep -E '^Architecture:|^CPU\(s\):|Model name:|^Hypervisor vendor:'
root="$RUNNER_TEMP/s10-v15-$GITHUB_RUN_ATTEMPT"
mkdir "$root"
mkdir "$root/stock" "$root/trials"
upstream=aebe93a7db39ecfec01af40ba269b8456b733d94
git -C "$root/stock" init -q
git -C "$root/stock" fetch --quiet --depth 1 --no-tags https://github.com/DeepRoboticsLab/sdk_deploy.git "$upstream"
test "$(git -C "$root/stock" rev-parse FETCH_HEAD)" = "$upstream"
git -C "$root/stock" archive "$upstream" src/S10_sdk_deploy src/drdds | tar -xf - -C "$root/trials"
# The previous public patch is independently pinned and verified before use.
prior=86790f5f532c657c0143426171f9c24a5bcd93e2
git -C "$root/stock" fetch --quiet --depth 1 --no-tags https://github.com/qgongsun315-arch/s10-sdk-build-lab.git "$prior"
git -C "$root/stock" show "$prior:v14/S10-build.patch" > "$root/trials/v14.patch"
echo "3eda45c11e40b66dac85b29df2dd80e1733c7c2c97f067d88dedefdc7de81b92  $root/trials/v14.patch" | sha256sum -c -
echo "Upstream $upstream prior $prior candidate $GITHUB_SHA"
image=ros@sha256:dcc07d620c52391c88fbfe13f21bf0b6965955a58a8cd504d4e5d56db87ea836
docker pull --platform=linux/arm64 "$image" | tail -3
docker image inspect --format '{{.Architecture}}' "$image" | grep -x arm64
docker run --network none --cpuset-cpus 0-3 --memory 8g --memory-swap 8g --shm-size 256m \
  --platform linux/arm64 --security-opt no-new-privileges \
  -v "$PWD:/kit:ro" -v "$root/trials:/trials" -w /trials "$image" bash /kit/run-arm.sh | tee "$root/trial.log"
{
  echo '### Native ARM64 · Ubuntu 24.04 · Jazzy · four vCPUs'
  echo 'Measurements from an isolated hosted runner. No S10 hardware.'
  echo '~~~'
  grep -E '^(full:|inc:|PASS V15|VERDICT |PASS (stock|v15) QoS cases|[a-f0-9]{64}  S10-build.patch)' "$root/trial.log"
  echo '~~~'
} >> "$GITHUB_STEP_SUMMARY"
