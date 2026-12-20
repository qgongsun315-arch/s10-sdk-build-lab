#!/bin/bash
set -eo pipefail
r="$1"
out="$2"
mkdir -p "$out"
for i in 1 2 3;do
  [ -f "$r/ref$i/metrics.json" ] && [ -f "$r/opt$i/metrics.json" ] || exit 3
  python3 audit.py "$r/ref$i" "$r/opt$i" --json "$out/audit$i.json"
  python3 ninja_audit.py "$r/ref$i" "$r/opt$i" "$out/inputs$i.json"
  python3 generated.py "$r/ref$i" "$r/opt$i" "$out/generated$i.json"
  python3 ast_parity.py "$r/opt$i" "$out/ast$i.json"
  python3 attest9.py "$r/ref$i" "$r/opt$i" "$out/audit$i.json" "$out/payload$i.json"
done

