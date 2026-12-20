#!/usr/bin/env bash
# Run three interleaved pairs in fresh workspaces. No ROS control node is started.
set -eo pipefail
source_dir="$(realpath "${1:?usage: bash series.sh /path/to/sdk_deploy}")"
ref=aebe93a7db39ecfec01af40ba269b8456b733d94
: "${ROS_DISTRO:?source the ROS environment before running}"
for d in src ref1 ref2 ref3 opt1 opt2 opt3 timing-series; do
    if [[ -e $d ]]; then echo "Use a fresh copy of the kit. Found $d." >&2; exit 2; fi
done
git -C "$source_dir" archive "$ref" src/S10_sdk_deploy src/drdds | tar -x
export PYTHONHASHSEED=123 CCACHE_DISABLE=1
export CMAKE_BUILD_PARALLEL_LEVEL="${JOBS:-8}"
export MAKEFLAGS="-j$CMAKE_BUILD_PARALLEL_LEVEL"
mkdir timing-series
for name in ref1 opt1 opt2 ref2 ref3 opt3; do
    case $name in
        ref*) python3 bench.py "$name" stock ;;
        opt*) python3 bench.py "$name" tuned ;;
    esac
    mkdir "timing-series/$name"
    cp "$name"/{metrics.json,full.log,inc.log,full-events.txt,inc-events.txt} "timing-series/$name/"
done
python3 summary.py timing-series | tee timing-series/verdict.txt
for n in 1 2 3;do
    python3 audit.py "ref$n" "opt$n" --json "timing-series/audit$n.json"
    python3 generated.py "ref$n" "opt$n" "timing-series/generated$n.json"
    python3 inputs.py "ref$n" "opt$n" "timing-series/inputs$n.json"
    python3 ast_parity.py "opt$n" "timing-series/syntax$n.json"
done
bash verify.sh ref1 opt1
bash extra.sh ref1 opt1
python3 gain_cases.py ref1 opt1
