#!/usr/bin/env bash
# Join install.sh and lib/*.sh into one self-contained script: build.sh OUT [OWNER]
set -euo pipefail
here=$(dirname "$(readlink -f "$0")")
out=$1
owner=${2:-}
{
	sed -n 1,6p "$here/install.sh"
	for f in "$here"/lib/*.sh; do
		printf '\n# ---- %s\n' "$(basename "$f")"
		cat "$f"
	done
	printf '\nmain "$@"\n'
} >"$out"
if [[ -n $owner ]]; then sed -i "s/@OWNER@/$owner/" "$out"; fi
chmod +x "$out"
bash -n "$out"
if LC_ALL=C grep -nP '[^\x00-\x7F]' "$out"; then
	echo "non-ASCII bytes in $out" >&2
	exit 1
fi
