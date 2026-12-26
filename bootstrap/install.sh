#!/usr/bin/env bash
# HX-Hako bare-metal bootstrap. Runs as root in the official Arch ISO.
#   curl -L <owner>.github.io/HX-Hako | bash
# Everything this script prints is ASCII: the ISO console cannot draw CJK.
# Run from a checkout it sources lib/*.sh; build.sh joins them into one file for curl | bash.
set -Eeuo pipefail
HAKO_BOOT_LIB=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/lib
for f in "$HAKO_BOOT_LIB"/*.sh; do
	# shellcheck source=/dev/null
	. "$f"
done
main "$@"
