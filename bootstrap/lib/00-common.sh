
# ---------------------------------------------------------------- settings
OWNER='@OWNER@'            # replaced by the Pages workflow at deploy time
PLACEHOLDER='@''OWNER@'    # split so the deploy substitution leaves it alone
TOOL_URL=""
TZ_NAME=Asia/Shanghai
TOOL_DIR=/opt/hx-hako
MNT=/mnt
ESP_MNT=/efi               # ESP stays small and shared with Windows; kernels live in /boot on root
ESP_GUID=c12a7328-f81f-11d2-ba4b-00a0c93ec93b
BIOSBOOT_GUID=21686148-6449-6e6f-744e-656564454649

BASE_PKGS=(base linux linux-firmware linux-headers grub efibootmgr os-prober networkmanager sudo zsh git python vim)
CORE_PKGS=(plasma-meta sddm konsole dolphin firefox fcitx5 fcitx5-qt fcitx5-gtk fcitx5-configtool
	fcitx5-chinese-addons noto-fonts-cjk github-cli pyside6 cmake ninja base-devel)
CN_PKGS=(paru)
VSCODE_PKG=visual-studio-code-bin
VSCODE_FALLBACK=code
ROG_PKGS=(asusctl supergfxctl rog-control-center)

ROOT_DEV="" HOME_DEV="" EFI_DEV="" WIPE_DISK="" HOME_SUBVOL=""
HOME_GIVEN=0 USER_NAME="" HOST_NAME="" DATA_URL=""
DRY=0 YES=0 STEP=0 STEP_NAME="" BOOT="" UCODE="" CN_OK=0
TTY=/dev/tty FAKE_LSBLK="" FAKE_PROBE=""
WARNINGS=()
STEPS=9

usage() {
	cat <<'EOF'
Usage: curl -L <owner>.github.io/HX-Hako | bash
       bash install.sh [options]          (no option is required; menus ask)

  --root DEV     partition to FORMAT (ext4) for the new system
  --home DEV     existing /home partition to KEEP (not formatted); "none" for no home
  --efi DEV      existing EFI partition to KEEP (UEFI only, not formatted)
  --user NAME    login name (default: the user found in the kept home, else hx)
  --host NAME    host name (default: the old system's /etc/hostname, else archlinux)
  --owner NAME   GitHub owner of HX-Hako (only needed for an undeployed copy)
  --data URL     Hako data repo; otherwise asked at first login
  --yes          skip menus and the final "yes" (passwords are still asked)
  --dry-run      print every command, change nothing
EOF
}

say() { printf '%s\n' "$*"; }
warn() {
	printf 'WARNING: %s\n' "$*" >&2
	WARNINGS+=("$*")
}
die() {
	printf 'ERROR: %s\n' "$*" >&2
	exit 1
}
# Preflight problems only warn in --dry-run so the whole plan still prints.
check() {
	if [[ $DRY == 1 ]]; then warn "$* (dry-run, continuing)"; else die "$*"; fi
}

# Print a command, run it unless --dry-run.
run() {
	printf '+'
	printf ' %q' "$@"
	printf '\n'
	[[ $DRY == 1 ]] || "$@"
}

# Run a shell snippet inside the new system.
in_chroot() {
	printf '+ arch-chroot %s: %s\n' "$MNT" "$1"
	[[ $DRY == 1 ]] || arch-chroot "$MNT" bash -c "$1"
}

# Write stdin to a file (or show it in --dry-run).
put() {
	local file=$1 mode=${2:-644} body
	body=$(cat)
	say "+ write $file (mode $mode):"
	printf '%s\n' "$body" | sed 's/^/    | /'
	[[ $DRY == 1 ]] && return 0
	mkdir -p "$(dirname "$file")"
	printf '%s\n' "$body" >"$file"
	chmod "$mode" "$file"
}

tty_ok() { [[ -n ${TTY_FD:-} ]] || ( : <"$TTY" ) 2>/dev/null; }
ask() { # ask VAR "prompt"; reads the terminal, not stdin (stdin is the piped script)
	local __v
	if [[ -z ${TTY_FD:-} ]]; then
		tty_ok || die "no terminal to ask on; pass the options and --yes"
		exec 3<"$TTY"
		TTY_FD=3
	fi
	printf '%s' "$2"
	if ! IFS= read -r __v <&3 && [[ -z $__v ]]; then die "terminal closed, nothing was changed"; fi
	[[ $TTY == /dev/tty ]] || printf '%s\n' "$__v" # echo scripted answers in tests
	printf -v "$1" '%s' "$__v"
}

banner() {
	STEP=$((STEP + 1))
	STEP_NAME=$1
	say ""
	say "==== [$STEP/$STEPS] $1 ===="
}

PROBE_DIRS=()
cleanup() {
	local d
	for d in "${PROBE_DIRS[@]}"; do
		umount "$d" 2>/dev/null || true
		rmdir "$d" 2>/dev/null || true
	done
}
on_error() {
	local code=$?
	{
		say ""
		say "FAILED at step $STEP ($STEP_NAME), exit code $code, line ${BASH_LINENO[0]}"
		say "Mounts under $MNT are left in place: arch-chroot $MNT to inspect."
		say "To start over: umount -R $MNT, then run the same command again."
		say "The kept home and the EFI partition are never formatted, so a rerun is safe."
	} >&2
	exit "$code"
}
trap on_error ERR
trap cleanup EXIT

