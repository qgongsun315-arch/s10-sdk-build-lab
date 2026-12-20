#!/usr/bin/env bash
# Isolated disposable Linux Docker workspaces with no devices and --network none only.
set -eo pipefail
kit=$(cd "$(dirname "$0")" && pwd)
test -f /.dockerenv && test "$(ls /sys/class/net)" = lo || exit 2
ref=$(realpath "$1")
opt=$(realpath "$2")
out=$(realpath -m "$3")
test "$ref" != "$opt" && test ! -e "$out" || exit 3
mkdir -p "$out"
ulimit -c 0
unset ROS_LOCALHOST_ONLY ROS_STATIC_PEERS FASTDDS_DEFAULT_PROFILES_FILE FASTRTPS_DEFAULT_PROFILES_FILE S10_SENSOR_QOS
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST S10_SYNTHETIC_ONLY=1 PYTHONDONTWRITEBYTECODE=1
for spec in 'stock full 181' 'tuned full 182' 'stock inc 183' 'tuned inc 184'; do
    set -- $spec
    ws=$ref
    if [[ "$1" = tuned ]]; then ws=$opt; fi
    (cd "$ws"; source install/setup.bash; export ROS_DOMAIN_ID="$3"; timeout -k 8s 65s python3 -Bu "$kit/fsm15.py" "$out" "$1" "$2")
done
python3 -Bu "$kit/fsm15.py" "$out" compare

