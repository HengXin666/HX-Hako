step_plan() {
	banner "Choose disks"
	load_devices
	probe_all
	detect_defaults
	local errs ans
	if [[ $YES == 1 ]]; then
		show_table
		show_plan
		errs=$(plan_errors)
		[[ -z $errs ]] || check "plan: ${errs//$'\n'/; }"
		return 0
	fi
	tty_ok || die "no terminal to ask on; pass --root/--home/--efi and --yes"
	menu
	say ""
	show_plan
	say "Nothing has been changed yet."
	ask ans "Type yes to start: "
	[[ $ans == yes ]] || die "cancelled, nothing was changed"
}

# ---------------------------------------------------------------- install steps
step_prepare() {
	banner "Prepare the ISO (time, keyring, mirrors)"
	run timedatectl set-ntp true
	if [[ $DRY == 1 ]] || ! pacman-key --list-keys >/dev/null 2>&1; then
		run pacman-key --init
		run pacman-key --populate archlinux
	fi
	run sed -i -E 's/^#?ParallelDownloads.*/ParallelDownloads = 10/' /etc/pacman.conf
	if command -v reflector >/dev/null 2>&1 || [[ $DRY == 1 ]]; then
		run timeout 90 reflector --country China --protocol https --latest 10 --sort rate --save /etc/pacman.d/mirrorlist ||
			warn "reflector failed; keeping the ISO mirror list"
	fi
	# An old ISO has an old keyring; refresh it before pacstrap.
	run pacman -Sy --noconfirm archlinux-keyring
}

part_n() { # part_n DISK N -> path of the Nth partition (never string-append "p")
	if [[ $DRY == 1 ]]; then printf '%s' "<partition $2 of $1>"; return 0; fi
	lsblk -lnpo PATH,TYPE "$1" | awk '$2 == "part" {print $1}' | sed -n "${2}p"
}

step_disks() {
	banner "Partitions"
	if [[ -n $WIPE_DISK ]]; then
		run wipefs -af "$WIPE_DISK"
		if [[ $BOOT == uefi ]]; then
			run parted -s "$WIPE_DISK" mklabel gpt mkpart ESP fat32 1MiB 1025MiB set 1 esp on mkpart root ext4 1025MiB 100%
		else
			run parted -s "$WIPE_DISK" mklabel gpt mkpart bios 1MiB 2MiB set 1 bios_grub on mkpart root ext4 2MiB 100%
		fi
		run partprobe "$WIPE_DISK"
		run udevadm settle
		ROOT_DEV=$(part_n "$WIPE_DISK" 2)
		if [[ $BOOT == uefi ]]; then
			EFI_DEV=$(part_n "$WIPE_DISK" 1)
			run mkfs.fat -F 32 -n EFI "$EFI_DEV"
		fi
	fi
	[[ -n $ROOT_DEV ]] || die "no root partition"
	run mkfs.ext4 -F -L arch-root "$ROOT_DEV"
	run mount "$ROOT_DEV" "$MNT"
	if [[ $BOOT == uefi ]]; then
		run mount --mkdir "$EFI_DEV" "$MNT$ESP_MNT"
	fi
	if [[ -n $HOME_DEV ]]; then
		if [[ -n $HOME_SUBVOL ]]; then
			run mount --mkdir -o "subvol=$HOME_SUBVOL" "$HOME_DEV" "$MNT/home"
		else
			run mount --mkdir "$HOME_DEV" "$MNT/home"
		fi
	fi
}

step_base() {
	banner "Base system"
	if ! run pacstrap -K "$MNT" "${BASE_PKGS[@]}"; then
		warn "pacstrap failed once; refreshing databases and retrying"
		run pacman -Syy
		run pacstrap -K "$MNT" "${BASE_PKGS[@]}" || die "pacstrap failed; check the network and mirrors"
	fi
	say "+ genfstab -U $MNT >> $MNT/etc/fstab"
	[[ $DRY == 1 ]] || genfstab -U "$MNT" >>"$MNT/etc/fstab"
	in_chroot "sed -i -E 's/^#?ParallelDownloads.*/ParallelDownloads = 10/' /etc/pacman.conf"
}

set_password() {
	local who=$1 i
	say "Set the password for $who:"
	if [[ $DRY == 1 ]]; then
		say "+ arch-chroot $MNT passwd $who </dev/tty"
		return 0
	fi
	for i in 1 2 3; do
		arch-chroot "$MNT" passwd "$who" </dev/tty && return 0
		say "Password not set, try again ($i/3)"
	done
	die "could not set the password for $who; later: arch-chroot $MNT passwd $who"
}

step_users() {
	banner "User and passwords"
	local home=$MNT/home/$USER_NAME uid="" gid=""
	if [[ -d $home ]]; then
		uid=$(stat -c %u "$home")
		gid=$(stat -c %g "$home")
		say "kept $home is owned by uid=$uid gid=$gid; the new user reuses them"
	elif [[ $DRY == 1 && -n $HOME_DEV ]]; then
		say "(dry-run) if $home exists on the kept home, its uid/gid are reused"
	fi
	if [[ -n $uid ]]; then
		in_chroot "getent group $gid >/dev/null || groupadd -g $gid $USER_NAME"
		in_chroot "useradd -M -u $uid -g $gid -G wheel -s /usr/bin/zsh $USER_NAME"
	else
		in_chroot "useradd -m -U -G wheel -s /usr/bin/zsh $USER_NAME"
	fi
	put "$MNT/etc/sudoers.d/10-wheel" 440 <<<"%wheel ALL=(ALL:ALL) ALL"
	in_chroot "visudo -c"
	say "Passwords are typed here, never stored by this script."
	set_password root
	set_password "$USER_NAME"
	say "After this point no more questions until the end."
}

step_system() {
	banner "System config and boot loader"
	in_chroot "ln -sf /usr/share/zoneinfo/$TZ_NAME /etc/localtime && hwclock --systohc"
	in_chroot "sed -i -E 's/^#(en_US\\.UTF-8 UTF-8)/\\1/; s/^#(zh_CN\\.UTF-8 UTF-8)/\\1/' /etc/locale.gen && locale-gen"
	put "$MNT/etc/locale.conf" <<<"LANG=zh_CN.UTF-8"
	put "$MNT/etc/vconsole.conf" <<<"KEYMAP=us"
	put "$MNT/etc/hostname" <<<"$HOST_NAME"
	put "$MNT/etc/hosts" <<EOF
127.0.0.1 localhost
::1 localhost
127.0.1.1 $HOST_NAME
EOF
	in_chroot "systemctl enable NetworkManager"

	in_chroot "if grep -q '^#\\?GRUB_DISABLE_OS_PROBER=' /etc/default/grub; then sed -i -E 's/^#?GRUB_DISABLE_OS_PROBER=.*/GRUB_DISABLE_OS_PROBER=false/' /etc/default/grub; else echo GRUB_DISABLE_OS_PROBER=false >>/etc/default/grub; fi"
	if [[ $BOOT == uefi ]]; then
		# Fallback path for firmware that drops NVRAM entries.
		in_chroot "grub-install --target=x86_64-efi --efi-directory=$ESP_MNT --bootloader-id=GRUB || grub-install --target=x86_64-efi --efi-directory=$ESP_MNT --removable"
	else
		local disk=${WIPE_DISK:-$(diskof "$ROOT_DEV")}
		in_chroot "grub-install --target=i386-pc $disk"
	fi
	in_chroot "grub-mkconfig -o /boot/grub/grub.cfg"
}

# Install packages that must be there; abort when they cannot be.
pkg_required() {
	in_chroot "pacman -S --needed --noconfirm $*" && return 0
	warn "package install failed once; refreshing databases and retrying"
	in_chroot "pacman -Syy --noconfirm && pacman -S --needed --noconfirm $*" || die "required packages failed: $*"
}

# Install optional packages; one missing package never stops the rest.
pkg_optional() {
	local p
	in_chroot "pacman -S --needed --noconfirm $*" && return 0
	for p in "$@"; do
		in_chroot "pacman -S --needed --noconfirm $p" || warn "optional package not installed: $p"
	done
}

setup_archlinuxcn() {
	local section='printf "\n[archlinuxcn]\nServer = https://mirrors.ustc.edu.cn/archlinuxcn/\$arch\nServer = https://repo.archlinuxcn.org/\$arch\n" >>/etc/pacman.conf'
	in_chroot "grep -q '^\\[archlinuxcn\\]' /etc/pacman.conf || $section"
	if in_chroot "pacman -Sy --noconfirm && pacman-key --lsign-key farseerfp@archlinux.org && pacman -S --needed --noconfirm archlinuxcn-keyring"; then
		CN_OK=1
	else
		warn "archlinuxcn repo unavailable; removed it so pacman keeps working (VS Code falls back to '$VSCODE_FALLBACK')"
		in_chroot "sed -i '/^\\[archlinuxcn\\]/,/^\$/d' /etc/pacman.conf && pacman -Sy --noconfirm"
	fi
}

step_desktop() {
	banner "Desktop and required apps"
	pkg_required "${CORE_PKGS[@]}"
	in_chroot "systemctl enable sddm"
	in_chroot "systemctl enable bluetooth 2>/dev/null || true"
	# fcitx5 for X11/XWayland apps; on Wayland KDE picks it as the virtual keyboard after restore.
	in_chroot "grep -q '^XMODIFIERS=' /etc/environment || echo XMODIFIERS=@im=fcitx >>/etc/environment"

	setup_archlinuxcn
	if [[ $CN_OK == 1 ]]; then
		if ! in_chroot "pacman -S --needed --noconfirm $VSCODE_PKG"; then
			warn "$VSCODE_PKG failed; installing $VSCODE_FALLBACK (Code - OSS) instead"
			pkg_optional "$VSCODE_FALLBACK"
		fi
		pkg_optional "${CN_PKGS[@]}"
	else
		pkg_optional "$VSCODE_FALLBACK"
	fi

	if is_asus; then
		say "ASUS machine: installing ROG tools"
		if [[ $CN_OK == 1 ]]; then
			pkg_optional "${ROG_PKGS[@]}"
			in_chroot "systemctl enable supergfxd 2>/dev/null || true"
		else
			warn "ROG tools skipped (they come from archlinuxcn)"
		fi
	fi
}

