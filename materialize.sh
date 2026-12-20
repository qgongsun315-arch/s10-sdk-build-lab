#!/usr/bin/env bash
# Export the exact upstream tree and apply the cumulative patch without editing the clone.
set -euo pipefail
kit=$(cd "$(dirname "$0")" && pwd -P)
repo=$(realpath "$1")
dst=$(realpath -m "$2")
ref=aebe93a7db39ecfec01af40ba269b8456b733d94
git -C "$repo" cat-file -e "$ref^{commit}"
if [[ -e "$dst" || -L "$dst" ]]; then echo "Use a fresh output directory" >&2; exit 2; fi
mkdir -p "$(dirname "$dst")"
mkdir "$dst"
cd "$dst"
if git rev-parse --show-toplevel >/dev/null 2>&1; then
  echo "Use a new directory outside all checkouts" >&2; exit 2
fi
git -C "$repo" archive "$ref" src/S10_sdk_deploy src/drdds | tar -xf -
git apply --check "$kit/S10-build.patch"
git apply "$kit/S10-build.patch"
cp "$kit/board-v14.sh" "$kit/BUILD-V14.md" .
cp "$kit/LICENSE-upstream.txt" LICENSE
chmod +x board-v14.sh
test -s src/s10_control_core/CMakeLists.txt
test -s src/S10_sdk_deploy/run_policy/policy_gains.inc
echo "Ready to build in $dst"
