launcher_script() {
	cat <<EOF
#!/bin/bash
# HX-Hako first-login launcher, written by the bootstrap.
dir=$TOOL_DIR
if [ ! -t 1 ] && [ -z "\${HAKO_FB_INNER:-}" ] && command -v konsole >/dev/null; then
	export HAKO_FB_INNER=1
	exec konsole -e "\$0" "\$@"
fi
if [ ! -x "\$dir/bootstrap/firstboot.sh" ]; then
	echo "cloning $TOOL_URL"
	git clone --depth 1 '$TOOL_URL' "\$dir" || { echo "clone failed; check the network and run: hako-firstboot"; read -r _; exit 1; }
fi
exec "\$dir/bootstrap/firstboot.sh" "\$@"
EOF
}

step_hako() {
	banner "HX-Hako first-login restore"
	local h=/home/$USER_NAME
	in_chroot "install -d -o $USER_NAME -g \$(id -gn $USER_NAME) $TOOL_DIR"
	if ! in_chroot "runuser -u $USER_NAME -- env HOME=$h git clone --depth 1 '$TOOL_URL' $TOOL_DIR"; then
		warn "could not clone $TOOL_URL now; the first login retries it"
	fi
	launcher_script | put "$MNT/usr/local/bin/hako-firstboot" 755

	in_chroot "runuser -u $USER_NAME -- env HOME=$h mkdir -p $h/.config/autostart $h/.config/hako"
	put "$MNT$h/.config/autostart/hako-firstboot.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=HX-Hako first login restore
Exec=/usr/local/bin/hako-firstboot
Terminal=false
NoDisplay=true
X-KDE-autostart-phase=2
EOF
	{
		printf 'HAKO_OWNER=%q\n' "$OWNER"
		[[ -z $DATA_URL ]] || printf 'HAKO_DATA_URL=%q\n' "$DATA_URL"
	} | put "$MNT$h/.config/hako/bootstrap.env" 600
	in_chroot "chown $USER_NAME: $h/.config/autostart/hako-firstboot.desktop $h/.config/hako/bootstrap.env"
}

step_finish() {
	banner "Done"
	local w
	if [[ ${#WARNINGS[@]} -gt 0 ]]; then
		say "Warnings:"
		for w in "${WARNINGS[@]}"; do say "  - $w"; done
	fi
	if [[ $DRY == 1 ]] || grep -qi nvidia < <(lspci 2>/dev/null); then
		say "NVIDIA GPU: no driver was installed on purpose (system layer stays distro default)."
		say "  After login, if needed: sudo pacman -S nvidia-open-dkms"
	fi
	say "Next:"
	say "  1. Reboot and remove the USB stick."
	say "  2. Log in as $USER_NAME on SDDM. A Konsole window opens and restores your setup"
	say "     (GitHub login, data repo, hako restore). Rerun it any time: hako-firstboot"
	say "  3. No Windows in GRUB? After login: sudo grub-mkconfig -o /boot/grub/grub.cfg"
	if [[ $DRY == 1 ]]; then
		say "(dry-run: nothing above was executed)"
		return 0
	fi
	run umount -R "$MNT" || warn "umount -R $MNT failed; reboot anyway"
	if [[ $YES == 0 ]] && tty_ok; then
		local ans
		ask ans "Press Enter to reboot now, or type s to stay in the shell: "
		[[ $ans == s ]] || reboot
	fi
}

main() {
	parse_args "$@"
	[[ $DRY == 0 ]] || say "dry-run: commands are printed, nothing is changed"
	[[ $EUID -eq 0 ]] || check "run as root (the Arch ISO shell is root)"
	detect_env
	check_network
	step_plan
	step_prepare
	step_disks
	step_base
	step_users
	step_system
	step_desktop
	step_hako
	step_finish
}

