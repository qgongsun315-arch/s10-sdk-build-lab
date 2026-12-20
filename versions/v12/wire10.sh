#!/usr/bin/env bash
set -eo pipefail
kit=$(cd "$(dirname "$0")" && pwd)
before=$(realpath "$1")
after=$(realpath "$2")
dest=$(realpath -m "$3")
mkdir "$dest"
sample() {
  (cd "$1";source install/setup.bash;python3 "$kit/wire10.py" "$2" "$dest/$3.json")
}
sample "$before" write ref
sample "$after" check ref
sample "$after" write opt
sample "$before" check opt

