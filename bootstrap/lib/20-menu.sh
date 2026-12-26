show_table() {
	local i n=0 mark p
	say ""
	printf '%3s  %-16s %8s  %-7s %-12s %s\n' "#" DEVICE SIZE FS LABEL NOTE
	for i in "${!D_PATH[@]}"; do
		p=${D_PATH[i]}
		if [[ ${D_TYPE[i]} == disk ]]; then
			printf '     %-16s %8s  %s\n' "$p" "$(hsize "${D_SIZE[i]}")" "disk ${D_PTT[i]:--} ${D_MODEL[i]}"
			continue
		fi
		[[ ${D_TYPE[i]} == part ]] || continue
		n=$((n + 1))
		mark=""
		if [[ -n $WIPE_DISK ]]; then
			[[ ${D_PK[i]} == "$WIPE_DISK" ]] && mark+="[WIPE] "
		else
			[[ $p == "$ROOT_DEV" ]] && mark+="[ROOT: FORMAT] "
			[[ $p == "$EFI_DEV" && $BOOT == uefi ]] && mark+="[ESP: keep] "
		fi
		[[ $p == "$HOME_DEV" ]] && mark+="[HOME: keep] "
		[[ -n ${P_OS[$p]:-} ]] && mark+="os=${P_OS[$p]} "
		[[ -n ${P_USERS[$p]:-} ]] && mark+="users=${P_USERS[$p]} "
		is_esp "$i" && [[ $p != "$EFI_DEV" ]] && mark+="esp "
		busy "$i" && mark+="in-use "
		printf '%3s  %-16s %8s  %-7s %-12s %s\n' "$n" "$p" "$(hsize "${D_SIZE[i]}")" "${D_FS[i]:--}" "${D_LABEL[i]:--}" "$mark"
	done
}

part_by_number() { # part_by_number N -> path
	local i n=0
	for i in "${!D_PATH[@]}"; do
		[[ ${D_TYPE[i]} == part ]] || continue
		n=$((n + 1))
		[[ $n == "$1" ]] && { printf '%s' "${D_PATH[i]}"; return 0; }
	done
	return 1
}

show_plan() {
	say ""
	say "Boot: $BOOT   CPU microcode: ${UCODE:-none}   user: $USER_NAME   host: $HOST_NAME"
	if [[ -n $WIPE_DISK ]]; then
		say "PLAN: Wipe disk $WIPE_DISK (ALL data on it is lost), new GPT:"
		if [[ $BOOT == uefi ]]; then say "      ESP 1G (new, vfat) + root (rest, ext4)"; else say "      BIOS boot 1M + root (rest, ext4)"; fi
		say "      keep HOME (${HOME_DEV:-none}${HOME_SUBVOL:+ subvol=$HOME_SUBVOL})"
		return 0
	fi
	local esp_txt=""
	[[ $BOOT == uefi ]] && esp_txt=", keep ESP (${EFI_DEV:-?})"
	say "PLAN: Reinstall: format ROOT (${ROOT_DEV:-?}), keep HOME (${HOME_DEV:-none}${HOME_SUBVOL:+ subvol=$HOME_SUBVOL})$esp_txt"
	if [[ -n $ROOT_DEV && -n ${P_USERS[$ROOT_DEV]:-} ]]; then
		say "WARNING: $ROOT_DEV also holds user homes (${P_USERS[$ROOT_DEV]}); formatting it destroys them"
	fi
}

menu() {
	local ans n p errs i disks
	while :; do
		show_table
		show_plan
		errs=$(plan_errors)
		[[ -z $errs ]] || printf '  ! %s\n' "${errs//$'\n'/$'\n  ! '}"
		say ""
		say "  Enter  accept this plan"
		say "  1  pick ROOT partition (will be formatted)"
		say "  2  pick HOME partition to keep, or none"
		[[ $BOOT == uefi ]] && say "  3  pick EFI partition"
		say "  4  wipe a whole disk instead"
		say "  5  change user name      6  change host name      q  quit"
		ask ans "> "
		case $ans in
		"")
			[[ -z $errs ]] && return 0
			say "Plan has problems (see !), fix them first."
			;;
		1)
			ask n "ROOT partition number: "
			if p=$(part_by_number "$n"); then
				ROOT_DEV=$p WIPE_DISK=""
				[[ $HOME_DEV == "$p" ]] && HOME_DEV=""
			else say "no partition #$n"; fi
			;;
		2)
			ask n "HOME partition number (0 = none): "
			if [[ $n == 0 ]]; then HOME_DEV="" HOME_SUBVOL=""
			elif p=$(part_by_number "$n"); then HOME_DEV=$p HOME_SUBVOL=${P_SUBVOL[$p]:-}
			else say "no partition #$n"; fi
			;;
		3)
			ask n "EFI partition number: "
			if p=$(part_by_number "$n"); then EFI_DEV=$p; else say "no partition #$n"; fi
			;;
		4)
			disks=()
			for i in "${!D_PATH[@]}"; do
				[[ ${D_TYPE[i]} == disk && $ISO_DISKS != *" ${D_PATH[i]} "* ]] || continue
				disks+=("${D_PATH[i]}")
				printf '  %d  %s %s %s\n' "${#disks[@]}" "${D_PATH[i]}" "$(hsize "${D_SIZE[i]}")" "${D_MODEL[i]}"
			done
			ask n "Disk number to WIPE: "
			if [[ $n =~ ^[0-9]+$ ]] && ((n >= 1 && n <= ${#disks[@]})); then
				say "Every partition on ${disks[n - 1]} will be destroyed, including Windows and any home there."
				ask p "Type ERASE to continue: "
				if [[ $p == ERASE ]]; then
					WIPE_DISK=${disks[n - 1]}
					[[ -n $HOME_DEV && $(diskof "$HOME_DEV") == "$WIPE_DISK" ]] && { say "home on that disk dropped from the plan"; HOME_DEV=""; }
				else say "not wiping"; fi
			else say "no disk #$n"; fi
			;;
		5) ask p "User name [$USER_NAME]: "; USER_NAME=${p:-$USER_NAME} ;;
		6) ask p "Host name [$HOST_NAME]: "; HOST_NAME=${p:-$HOST_NAME} ;;
		q | Q) die "cancelled, nothing was changed" ;;
		*) say "?" ;;
		esac
	done
}

