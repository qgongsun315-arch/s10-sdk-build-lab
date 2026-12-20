#!/usr/bin/env bash
# Source ROS 2 Jazzy first. Use one clean output directory and unmodified upstream.
set -eo pipefail
kit=$(cd "$(dirname "$0")" && pwd)
repo=$(realpath "${1:?usage: bash rerun12.sh /path/to/sdk_deploy /path/to/new_directory}")
dst=$(realpath -m "${2:?pass a fresh output directory}")
ref=aebe93a7db39ecfec01af40ba269b8456b733d94
if [ "$ROS_DISTRO" != jazzy ] || [ -e "$dst" ];then echo 'Use ROS 2 Jazzy and a new directory' >&2; exit 2; fi
for binary in cmake ninja git gcc g++ ar readelf colcon python3; do command -v "$binary" >/dev/null; done
git -C "$repo" cat-file -e "$ref^{commit}"
mkdir -p "$dst"
cd "$dst"
git -C "$repo" archive "$ref" src/S10_sdk_deploy src/drdds | tar -xf -
cp "$kit/bench.py" "$kit/S10-build.patch" .
export CCACHE_DISABLE=1 PYTHONHASHSEED=123 CMAKE_GENERATOR=Ninja
export CMAKE_BUILD_PARALLEL_LEVEL="${JOBS:-4}"
export MAKEFLAGS="-j$CMAKE_BUILD_PARALLEL_LEVEL"
export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=169
unset V9_PROFILE
case "${LINK_PROFILE:-gold}" in
  gold) command -v ld.gold >/dev/null
        export CFLAGS='-pipe -fuse-ld=gold -ftrack-macro-expansion=0' CXXFLAGS='-pipe -fuse-ld=gold -ftrack-macro-expansion=0' ;;
  default) unset CFLAGS CXXFLAGS ;;
  *) exit 2 ;;
esac
{ date -Ins; uname -m; nproc; g++ --version; cmake --version; ninja --version; echo "$CXXFLAGS"; } > versions.log
(
  for name in opt1 ref1 ref2 opt2 opt3 ref3; do
    mode=tuned
    [[ $name != ref* ]] || mode=stock
    python3 bench.py "$name" "$mode"
  done
) | tee benchmark-run.log
python3 "$kit/verdict9.py" "$dst" "$dst/verdict.json"
cd "$kit"
bash runAudit9.sh "$dst" "$dst/checks"
# The communication and policy tests are separate and require an isolated offline container.

