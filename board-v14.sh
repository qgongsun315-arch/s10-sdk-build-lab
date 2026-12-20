#!/usr/bin/env bash
# Execute only in a fresh offline copy, with ROS sourced. Build and install only.
set -eo pipefail
cd "$(dirname "$0")"
test -d src/drdds && test -d src/S10_sdk_deploy && test -d src/s10_control_core || exit 1
: "${ROS_DISTRO:?Source ROS first}"
if [ "$ROS_DISTRO" != jazzy ]; then
  echo 'This verification profile is for ROS 2 Jazzy.' >&2
  exit 2
fi
export CCACHE_DISABLE=1 PYTHONHASHSEED=123 MAKEFLAGS=-j4 CMAKE_BUILD_PARALLEL_LEVEL=4
unset CMAKE_GENERATOR CFLAGS CXXFLAGS
case "$(uname -m)" in
  aarch64|arm64) colcon build --packages-up-to s10_sdk_deploy --cmake-args -DBUILD_PLATFORM=arm ;;
  x86_64) colcon build --packages-up-to s10_sdk_deploy --cmake-args -DBUILD_PLATFORM=x86 ;;
  *) exit 2 ;;
esac
for pkg in s10_sdk_deploy s10_control_core drdds;do
  grep -qx 'CMAKE_GENERATOR:INTERNAL=Unix Makefiles' "build/$pkg/CMakeCache.txt"
done
cmp build/s10_sdk_deploy/rl_deploy install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy
readelf -h install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy | grep 'Machine:'
echo 'Verified build and installation. No robot process started.'
