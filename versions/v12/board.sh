#!/usr/bin/env bash
# Build only. This helper never starts a robot process and never changes gains.
set -eo pipefail
case $(uname -m) in
  aarch64|arm64) platform=arm ;;
  x86_64) platform=x86 ;;
  *) echo 'Unsupported architecture' >&2; exit 2 ;;
esac
: "${ROS_DISTRO:?source ROS 2 before building}"
cd "$(dirname "$0")"
test -d src/drdds && test -d src/S10_sdk_deploy && test -d src/s10_control_core
for cmd in cmake ninja g++ gcc colcon; do command -v "$cmd" >/dev/null; done
export CMAKE_BUILD_PARALLEL_LEVEL="${JOBS:-4}"
export MAKEFLAGS="-j$CMAKE_BUILD_PARALLEL_LEVEL"
export PYTHONHASHSEED=123 CCACHE_DISABLE=1 CMAKE_GENERATOR=Ninja
if [ "${LINK_PROFILE:-gold}" = gold ]; then
  command -v ld.gold >/dev/null || { echo 'Missing GNU gold. Use the default profile on both sides in new directories.' >&2; exit 2; }
  export CXXFLAGS='-pipe -fuse-ld=gold -ftrack-macro-expansion=0'
  export CFLAGS="$CXXFLAGS"
elif [ "$LINK_PROFILE" = default ];then
  unset CFLAGS CXXFLAGS
else
  exit 2
fi
colcon build --packages-up-to s10_sdk_deploy --cmake-args -DBUILD_PLATFORM="$platform"
test -x install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy
cmp build/s10_sdk_deploy/rl_deploy install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy
echo "Build complete. No robot node started."
