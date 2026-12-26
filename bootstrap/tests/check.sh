#!/usr/bin/env bash
# Offline checks for the bootstrap: syntax, shellcheck, ASCII, dry-runs on fixtures.
# Usage: bash bootstrap/tests/check.sh [OUT_DIR]   (dry-run logs land in OUT_DIR, default /tmp)
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
boot=$(dirname "$here")
out=${1:-/tmp}
fail=0
ok() { printf 'ok   %s\n' "$1"; }
bad() { printf 'FAIL %s\n' "$1"; fail=1; }

for f in install.sh firstboot.sh build.sh lib/00-common.sh lib/10-detect.sh lib/20-menu.sh lib/30-steps.sh lib/40-finish.sh; do
	bash -n "$boot/$f" && ok "bash -n $f" || bad "bash -n $f"
done
single=$out/hako-install-single.sh
bash "$boot/build.sh" "$single" && ok "build.sh single file" || bad "build.sh"
if command -v shellcheck >/dev/null; then
	shellcheck -S warning -x "$single" "$boot/firstboot.sh" "$boot/build.sh" && ok shellcheck || bad shellcheck
else
	printf 'skip shellcheck (not installed)\n'
fi
if LC_ALL=C grep -nP '[^\x00-\x7F]' "$boot/install.sh" "$boot"/lib/*.sh; then bad "bootstrap has non-ASCII bytes"; else ok "bootstrap is ASCII"; fi

# dry NAME FIXTURE INPUT [ARGS...]: run a dry-run, require exit 0 and ASCII-only output.
dry() {
	local name=$1 fx=$2 input=$3 log=$out/hako-boot-dryrun-$1.txt tty
	shift 3
	tty=$(mktemp)
	printf '%b' "$input" >"$tty"
	if HAKO_FAKE_LSBLK=$here/$fx.json HAKO_FAKE_TTY=$tty HAKO_FAKE_CPU=${CPU:-intel} HAKO_FAKE_VENDOR=${VENDOR:-ASUSTeK COMPUTER INC.} \
		bash "${ENTRY:-$single}" --dry-run --owner example "$@" >"$log" 2>&1; then
		ok "dry-run $name ($log)"
	else
		bad "dry-run $name exit $? ($log)"
	fi
	if LC_ALL=C grep -qP '[^\x00-\x7F]' "$log"; then bad "dry-run $name printed non-ASCII"; fi
	rm -f "$tty"
}

HAKO_FAKE_UEFI=1 dry uefi rog-dualboot "" --yes --root /dev/nvme1n1p4 --home /dev/nvme1n1p3 --efi /dev/nvme1n1p6 \
	--user hx --host hx-rog --data https://github.com/example/hx-hako-data.git
HAKO_FAKE_BIOS=1 CPU=amd VENDOR=QEMU dry bios vm-bios "" --yes --root /dev/vda1 --home /dev/vda2 --user hx --host vm-test
ENTRY=$boot/install.sh HAKO_FAKE_UEFI=1 dry menu rog-dualboot '\nyes\n'
HAKO_FAKE_UEFI=1 dry wipe rog-dualboot '4\n1\nERASE\n\nyes\n'

grep -q 'PLAN: Reinstall: format ROOT (/dev/nvme1n1p4), keep HOME (/dev/nvme1n1p3), keep ESP (/dev/nvme1n1p6)' "$out/hako-boot-dryrun-menu.txt" &&
	ok "menu default plan auto-detected" || bad "menu default plan not as expected"
grep -q 'grub-install --target=i386-pc /dev/vda' "$out/hako-boot-dryrun-bios.txt" && ok "bios grub on /dev/vda" || bad "bios grub target"
grep -q 'mkfs.fat -F 32' "$out/hako-boot-dryrun-wipe.txt" && ok "wipe makes a new ESP" || bad "wipe ESP"
grep -qE 'mkfs[^ ]* .*(nvme1n1p3|nvme1n1p6|vda2)' "$out"/hako-boot-dryrun-{uefi,bios,menu}.txt && bad "a kept partition got formatted" || ok "kept home/ESP never formatted"
exit $fail
