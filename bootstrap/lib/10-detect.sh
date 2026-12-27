parse_args() {
	while [[ $# -gt 0 ]]; do
		case $1 in
		--root) ROOT_DEV=${2:?--root needs a device}; shift ;;
		--home | --keep-home) HOME_DEV=${2:?--home needs a device or none}; HOME_GIVEN=1; shift ;;
		--efi) EFI_DEV=${2:?--efi needs a device}; shift ;;
		--user) USER_NAME=${2:?}; shift ;;
		--host) HOST_NAME=${2:?}; shift ;;
		--owner) OWNER=${2:?}; shift ;;
		--data) DATA_URL=${2:?}; shift ;;
		--tool-url) TOOL_URL=${2:?}; shift ;;
		--yes) YES=1 ;;
		--dry-run) DRY=1 ;;
		-h | --help) usage; exit 0 ;;
		*) usage >&2; die "unknown option: $1" ;;
		esac
		shift
	done
	[[ $HOME_DEV == none ]] && HOME_DEV=""

	# Test hooks; refused outside --dry-run so they can never steer a real install.
	local v
	for v in HAKO_FAKE_BIOS HAKO_FAKE_UEFI HAKO_FAKE_LSBLK HAKO_FAKE_TTY HAKO_FAKE_CPU HAKO_FAKE_VENDOR; do
		if [[ -n ${!v:-} && $DRY != 1 ]]; then die "$v is a test hook and only works with --dry-run"; fi
	done
	FAKE_LSBLK=${HAKO_FAKE_LSBLK:-}
	if [[ -n $FAKE_LSBLK ]]; then
		[[ -r $FAKE_LSBLK ]] || die "HAKO_FAKE_LSBLK: cannot read $FAKE_LSBLK"
		FAKE_PROBE=${FAKE_LSBLK%.json}.probe
	fi
	[[ -z ${HAKO_FAKE_TTY:-} ]] || TTY=$HAKO_FAKE_TTY
	return 0
}

# ---------------------------------------------------------------- environment
detect_env() {
	BOOT=bios
	[[ -d /sys/firmware/efi ]] && BOOT=uefi
	[[ ${HAKO_FAKE_BIOS:-} == 1 ]] && BOOT=bios
	[[ ${HAKO_FAKE_UEFI:-} == 1 ]] && BOOT=uefi

	local cpu=${HAKO_FAKE_CPU:-}
	if [[ -z $cpu ]]; then
		case $(grep -m1 '^vendor_id' /proc/cpuinfo 2>/dev/null || true) in
		*GenuineIntel*) cpu=intel ;;
		*AuthenticAMD*) cpu=amd ;;
		esac
	fi
	case $cpu in
	intel) UCODE=intel-ucode ;;
	amd) UCODE=amd-ucode ;;
	*) UCODE="" ;;
	esac
	[[ -n $UCODE ]] && BASE_PKGS+=("$UCODE")

	if [[ $OWNER == "$PLACEHOLDER" ]]; then
		if [[ -z $TOOL_URL && $YES == 0 ]] && tty_ok; then
			ask OWNER "GitHub owner of HX-Hako (this copy was not deployed by Pages): "
		fi
		[[ -n $TOOL_URL || ( -n $OWNER && $OWNER != "$PLACEHOLDER" ) ]] || die "unknown repo owner; pass --owner NAME"
	fi
	[[ $OWNER =~ ^[A-Za-z0-9-]+$ || -n $TOOL_URL ]] || die "bad --owner: $OWNER"
	[[ -n $TOOL_URL ]] || TOOL_URL=https://github.com/$OWNER/HX-Hako.git
}

is_asus() {
	local v=${HAKO_FAKE_VENDOR:-}
	[[ -n $v ]] || v=$(cat /sys/class/dmi/id/sys_vendor 2>/dev/null || true)
	[[ ${v^^} == *ASUS* ]]
}

check_network() {
	[[ -n $FAKE_LSBLK ]] && return 0
	if ! curl -fsI --max-time 10 https://archlinux.org >/dev/null 2>&1; then
		say "No network. Connect first, then run the command again:"
		say "  Wi-Fi:  iwctl   ->  station wlan0 connect <SSID>   ->  exit"
		say "  Cable:  usually works by itself; check with: ip link"
		check "cannot reach archlinux.org"
	fi
}

# ---------------------------------------------------------------- disks
# Parallel arrays, one entry per block device from lsblk.
D_PATH=() D_TYPE=() D_SIZE=() D_FS=() D_PTYPE=() D_LABEL=() D_UUID=() D_PUUID=() D_PK=() D_MNT=() D_PTT=() D_MODEL=()

jfield() { # jfield OBJ KEY -> value ("" for null)
	local re="\"$2\"[[:space:]]*:[[:space:]]*(\"([^\"]*)\"|([0-9]+)|null|true|false)"
	if [[ $1 =~ $re ]]; then printf '%s' "${BASH_REMATCH[2]}${BASH_REMATCH[3]}"; fi
}
ascii() { LC_ALL=C sed 's/[^ -~]/?/g' <<<"$1"; }

load_devices() {
	local json obj
	if [[ -n $FAKE_LSBLK ]]; then
		json=$(cat "$FAKE_LSBLK")
	else
		json=$(lsblk -J -l -p -b -o PATH,TYPE,SIZE,FSTYPE,PARTTYPE,LABEL,UUID,PARTUUID,PKNAME,MOUNTPOINT,PTTYPE,MODEL)
	fi
	D_PATH=()
	while IFS= read -r obj || [[ -n $obj ]]; do
		[[ $obj == *'"path"'* ]] || continue
		D_PATH+=("$(jfield "$obj" path)")
		D_TYPE+=("$(jfield "$obj" type)")
		D_SIZE+=("$(jfield "$obj" size)")
		D_FS+=("$(jfield "$obj" fstype)")
		D_PTYPE+=("$(jfield "$obj" parttype | tr 'A-F' 'a-f')")
		D_LABEL+=("$(ascii "$(jfield "$obj" label)")")
		D_UUID+=("$(jfield "$obj" uuid)")
		D_PUUID+=("$(jfield "$obj" partuuid)")
		D_PK+=("$(jfield "$obj" pkname)")
		D_MNT+=("$(ascii "$(jfield "$obj" mountpoint)")")
		D_PTT+=("$(jfield "$obj" pttype)")
		D_MODEL+=("$(ascii "$(jfield "$obj" model)")")
	done < <(printf '%s' "$json" | tr -d '\n' | sed 's/}[[:space:]]*,[[:space:]]*{/}\n{/g')
	[[ ${#D_PATH[@]} -gt 0 ]] || die "lsblk found no block devices"
	local i
	for i in "${!D_PATH[@]}"; do
		if [[ ${D_FS[i]} == iso9660 || ${D_MNT[i]} == /run/archiso* ]]; then
			ISO_DISKS+="${D_PK[i]:-${D_PATH[i]}} "
		fi
	done
}

idx() { # idx PATH -> index or 1
	local i
	for i in "${!D_PATH[@]}"; do
		[[ ${D_PATH[i]} == "$1" ]] && { printf '%s' "$i"; return 0; }
	done
	return 1
}
diskof() { local i; if i=$(idx "$1"); then printf '%s' "${D_PK[i]}"; fi; }
hsize() { awk -v b="${1:-0}" 'BEGIN{s="BKMGTP";i=1;while(b>=1024&&i<6){b/=1024;i++};f=(i==1?"%d%s":"%.1f%s");printf f,b,substr(s,i,1)}'; }
is_esp() { local i=$1; [[ ${D_FS[i]} == vfat && ( ${D_PTYPE[i]} == "$ESP_GUID" || ${D_PTYPE[i]} == 0xef ) ]]; }
is_linuxfs() { [[ $1 == ext4 || $1 == btrfs || $1 == xfs ]]; }
# The ISO stick (every partition on it) and anything mounted are off limits.
ISO_DISKS=" "
busy() { local i=$1; [[ -n ${D_MNT[i]} || ${D_FS[i]} == iso9660 || $ISO_DISKS == *" ${D_PK[i]:-${D_PATH[i]}} "* ]]; }

declare -A P_OS=() P_HOST=() P_FSTAB_HOME=() P_USERS=() P_SUBVOL=()

probe_fake() {
	local path=$1 p k v
	[[ -r $FAKE_PROBE ]] || return 0
	while read -r p k v; do
		[[ $p == "$path" ]] || continue
		case $k in
		os) P_OS[$path]=$v ;;
		hostname) P_HOST[$path]=$v ;;
		fstab-home) P_FSTAB_HOME[$path]=$v ;;
		home-users) P_USERS[$path]=$v ;;
		home-subvol) P_SUBVOL[$path]=$v ;;
		esac
	done <"$FAKE_PROBE"
}

# Mount read-only without journal replay, look around, unmount.
probe_real() {
	local path=$1 fs=$2 dir opts base d users=""
	case $fs in
	ext4) opts=ro,noload ;;
	xfs) opts=ro,norecovery ;;
	btrfs) opts=ro,rescue=nologreplay ;;
	esac
	dir=$(mktemp -d /tmp/hako-probe.XXXXXX)
	PROBE_DIRS+=("$dir")
	mount -o "$opts" "$path" "$dir" 2>/dev/null || mount -o ro "$path" "$dir" 2>/dev/null || return 0
	for base in "$dir" "$dir/@"; do
		[[ -r $base/etc/os-release ]] || continue
		P_OS[$path]=$(sed -n 's/^ID=//p' "$base/etc/os-release" | tr -d '"' | head -n1)
		P_OS[$path]=${P_OS[$path]:-linux}
		P_HOST[$path]=$(ascii "$(head -n1 "$base/etc/hostname" 2>/dev/null || true)")
		P_FSTAB_HOME[$path]=$(awk '$1 !~ /^#/ && $2 == "/home" {print $1 "|" $4; exit}' "$base/etc/fstab" 2>/dev/null || true)
		break
	done
	for base in "$dir" "$dir/@home"; do
		[[ $base == "$dir" && -n ${P_OS[$path]:-} ]] && continue # a root's own /root/.config is not a home
		users=""
		for d in "$base"/*/; do
			d=${d%/}
			d=${d##*/}
			[[ $d == lost+found || $d == root || $d == '*' ]] && continue
			[[ -d $base/$d/.config ]] && users+=" $d"
		done
		if [[ -n $users ]]; then
			P_USERS[$path]=$(ascii "${users# }")
			[[ $base == "$dir/@home" ]] && P_SUBVOL[$path]=@home
			break
		fi
	done
	umount "$dir" 2>/dev/null || true
}

probe_all() {
	local i
	for i in "${!D_PATH[@]}"; do
		[[ ${D_TYPE[i]} == part ]] && is_linuxfs "${D_FS[i]}" && ! busy "$i" || continue
		if [[ -n $FAKE_LSBLK ]]; then probe_fake "${D_PATH[i]}"; else probe_real "${D_PATH[i]}" "${D_FS[i]}"; fi
	done
}

# Turn an fstab source (UUID=, LABEL=, PARTUUID=, /dev/...) into a device path.
resolve_spec() {
	local spec=$1 i
	for i in "${!D_PATH[@]}"; do
		case $spec in
		UUID=* | /dev/disk/by-uuid/*) [[ ${spec##*[=/]} == "${D_UUID[i]}" ]] ;;
		PARTUUID=* | /dev/disk/by-partuuid/*) [[ ${spec##*[=/]} == "${D_PUUID[i]}" ]] ;;
		LABEL=* | /dev/disk/by-label/*) [[ ${spec##*[=/]} == "${D_LABEL[i]}" ]] ;;
		*) [[ $spec == "${D_PATH[i]}" ]] ;;
		esac && { printf '%s' "${D_PATH[i]}"; return 0; }
	done
	return 1
}

detect_defaults() {
	local i p best="" first="" spec opts dev
	if [[ -z $ROOT_DEV ]]; then
		for i in "${!D_PATH[@]}"; do
			p=${D_PATH[i]}
			[[ -n ${P_OS[$p]:-} ]] || continue
			[[ -n $first ]] || first=$p
			[[ ${P_OS[$p]} == arch && -z $best ]] && best=$p
		done
		ROOT_DEV=${best:-$first}
	fi

	if [[ $HOME_GIVEN == 0 && -z $HOME_DEV ]]; then
		# 1) what the old fstab mounted on /home
		if [[ -n $ROOT_DEV && -n ${P_FSTAB_HOME[$ROOT_DEV]:-} ]]; then
			spec=${P_FSTAB_HOME[$ROOT_DEV]%%|*}
			opts=${P_FSTAB_HOME[$ROOT_DEV]#*|}
			if dev=$(resolve_spec "$spec") && [[ $dev != "$ROOT_DEV" ]]; then
				HOME_DEV=$dev
				[[ $opts =~ subvol=/?([^,]+) ]] && P_SUBVOL[$dev]=${BASH_REMATCH[1]}
			fi
		fi
		# 2) a partition labelled home
		if [[ -z $HOME_DEV ]]; then
			for i in "${!D_PATH[@]}"; do
				[[ ${D_TYPE[i]} == part && ${D_LABEL[i],,} == home && ${D_PATH[i]} != "$ROOT_DEV" ]] && is_linuxfs "${D_FS[i]}" && ! busy "$i" || continue
				HOME_DEV=${D_PATH[i]}
				break
			done
		fi
		# 3) a partition holding <user>/.config
		if [[ -z $HOME_DEV ]]; then
			for i in "${!D_PATH[@]}"; do
				p=${D_PATH[i]}
				[[ -n ${P_USERS[$p]:-} && $p != "$ROOT_DEV" ]] || continue
				HOME_DEV=$p
				[[ ${D_PK[i]} == "$(diskof "$ROOT_DEV")" ]] && break # prefer the root's disk
			done
		fi
	fi
	[[ -n $HOME_DEV ]] && HOME_SUBVOL=${P_SUBVOL[$HOME_DEV]:-}

	if [[ $BOOT == uefi && -z $EFI_DEV ]]; then
		first=""
		for i in "${!D_PATH[@]}"; do
			is_esp "$i" && ! busy "$i" || continue
			[[ -n $first ]] || first=${D_PATH[i]}
			if [[ -n $ROOT_DEV && ${D_PK[i]} == "$(diskof "$ROOT_DEV")" ]]; then first=${D_PATH[i]}; break; fi
		done
		EFI_DEV=$first
	fi
	if [[ -z $USER_NAME ]]; then
		USER_NAME=hx
		if [[ -n $HOME_DEV && -n ${P_USERS[$HOME_DEV]:-} && " ${P_USERS[$HOME_DEV]} " != *" hx "* ]]; then
			USER_NAME=${P_USERS[$HOME_DEV]%% *}
		fi
	fi
	if [[ -z $HOST_NAME ]]; then
		HOST_NAME=archlinux
		[[ -z $ROOT_DEV || -z ${P_HOST[$ROOT_DEV]:-} ]] || HOST_NAME=${P_HOST[$ROOT_DEV]}
	fi
	return 0
}

# Print the problems with the current plan, one per line; nothing means OK.
plan_errors() {
	local i r="" h="" e="" disk j has_bb
	[[ $USER_NAME =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || say "bad user name: $USER_NAME"
	[[ $HOST_NAME =~ ^[A-Za-z0-9][A-Za-z0-9-]{0,62}$ ]] || say "bad host name: $HOST_NAME"
	if [[ -n $WIPE_DISK ]]; then
		i=$(idx "$WIPE_DISK") || { say "no such disk: $WIPE_DISK"; return 0; }
		[[ ${D_TYPE[i]} == disk ]] || say "$WIPE_DISK is not a whole disk"
		for j in "${!D_PATH[@]}"; do
			[[ ${D_PK[j]} == "$WIPE_DISK" || $j == "$i" ]] && busy "$j" && say "${D_PATH[j]} on $WIPE_DISK is in use (mounted or the ISO)"
		done
		[[ -n $HOME_DEV && $(diskof "$HOME_DEV") == "$WIPE_DISK" ]] && say "kept home $HOME_DEV is on the disk being wiped"
		return 0
	fi
	[[ -n $ROOT_DEV ]] || { say "no root partition chosen"; return 0; }
	r=$(idx "$ROOT_DEV") || { say "no such partition: $ROOT_DEV"; return 0; }
	[[ ${D_TYPE[r]} == part ]] || say "root $ROOT_DEV is not a partition"
	busy "$r" && say "root $ROOT_DEV is in use (mounted or the ISO)"
	is_esp "$r" && say "root $ROOT_DEV is an EFI partition"
	if [[ -n $HOME_DEV ]]; then
		h=$(idx "$HOME_DEV") || { say "no such partition: $HOME_DEV"; return 0; }
		[[ $HOME_DEV != "$ROOT_DEV" ]] || say "root and home are the same partition"
		is_linuxfs "${D_FS[h]}" || say "home $HOME_DEV has '${D_FS[h]:-no filesystem}', need ext4, btrfs or xfs"
		busy "$h" && say "home $HOME_DEV is in use"
	fi
	if [[ $BOOT == uefi ]]; then
		[[ -n $EFI_DEV ]] || { say "no EFI partition found; pick one (3) or wipe a whole disk (4)"; return 0; }
		e=$(idx "$EFI_DEV") || { say "no such partition: $EFI_DEV"; return 0; }
		[[ ${D_FS[e]} == vfat ]] || say "EFI $EFI_DEV is not vfat"
		busy "$e" && say "EFI $EFI_DEV is in use (mounted or the ISO)"
		[[ $EFI_DEV != "$ROOT_DEV" && $EFI_DEV != "$HOME_DEV" ]] || say "EFI partition overlaps root or home"
	else
		disk=${D_PK[r]}
		if [[ $(i=$(idx "$disk") && printf '%s' "${D_PTT[i]}") == gpt ]]; then
			has_bb=0
			for j in "${!D_PATH[@]}"; do
				[[ ${D_PK[j]} == "$disk" && ${D_PTYPE[j]} == "$BIOSBOOT_GUID" ]] && has_bb=1
			done
			[[ $has_bb == 1 ]] || say "BIOS boot on GPT disk $disk needs a 1M 'BIOS boot' partition; none found (or wipe the disk with 4)"
		fi
	fi
	return 0
}

