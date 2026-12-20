#!/usr/bin/env bash
# From a fresh, isolated folder under Linux with the supplied tools and a clean official checkout.
set -eo pipefail
sdk=$(realpath "${1:?usage: bash replay.sh /path/to/official/sdk_deploy}")
ref=aebe93a7db39ecfec01af40ba269b8456b733d94
git -C "$sdk" cat-file -e "$ref^{commit}"
if [ -e src ] || [ -e runA ] || [ -e runB ]; then echo 'Please use a fresh directory.';exit 2;fi
git -C "$sdk" archive "$ref" src/S10_sdk_deploy src/drdds | tar -x
export PYTHONHASHSEED=123
export CCACHE_DISABLE=1
export CMAKE_BUILD_PARALLEL_LEVEL="${JOBS:-8}"
export MAKEFLAGS="-j$CMAKE_BUILD_PARALLEL_LEVEL"
: "${ROS_DISTRO:?source the ROS environment before running}"
python3 bench.py runA stock
python3 bench.py runB tuned
python3 summary.py
python3 audit.py runA runB --json audit.json
python3 inputs.py runA runB inputs.json
python3 generated.py runA runB generated.json
python3 ast_parity.py runB syntax.json
bash verify.sh runA runB
python3 gain_cases.py runA runB
bash extra.sh runA runB
