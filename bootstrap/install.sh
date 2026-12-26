#!/usr/bin/env bash
# Bare-metal bootstrap for HX-Hako: runs in the official Arch ISO as root
set -Eeuo pipefail

TZ_NAME=Asia/Shanghai
TOOL_DIR=/opt/hx-hako
MNT=/mnt
BASE_PKGS=(base linux linux-firmware intel-ucode grub efibootmgr os-prober networkmanager sudo zsh git python vim)
DESKTOP_PKGS=(plasma-meta sddm konsole dolphin)

ROOT_DEV=""
HOME_DEV=""
EFI_DEV=""
USER_NAME=hx
HOST_NAME=archlinux
HOST_SET=0
DATA_URL=""
TOOL_URL=https://github.com/BileCig518/HX-Hako.git
DRY=0
YES=0
STEP=0
STEP_NAME=""

usage() {
	cat <<'EOF'
用法: install.sh --root DEV --efi DEV [--keep-home DEV] [--user NAME] [--host NAME]
                 [--data GIT_URL] [--tool-url URL] [--dry-run] [--yes]
  --root       要格式化并装系统的分区 (只有它会被格式化)
  --efi        已有的 EFI 分区, 挂到 /boot, 不格式化
  --keep-home  已有的 /home 分区, 原样挂载, 不格式化
  --user       用户名, 默认 hx
  --host       主机名, 默认 archlinux; Hako 清单按主机名分组时要和原来一致
  --data       Hako 数据仓库地址, 首次登录后从这里恢复
  --tool-url   HX-Hako 仓库地址
  --dry-run    只打印将执行的命令, 不改动任何东西
  --yes        跳过分区名确认 (密码仍会交互输入)
EOF
}

say() { printf '%s\n' "$*"; }
warn() { printf '警告: %s\n' "$*" >&2; }
die() {
	printf '错误: %s\n' "$*" >&2
	exit 1
}

# Echo the command; execute it unless --dry-run.
run() {
	printf '+'
	printf ' %q' "$@"
	printf '\n'
	[[ $DRY == 1 ]] || "$@"
}

# Run a shell snippet inside the target system.
in_chroot() {
	printf '+ arch-chroot %s: %s\n' "$MNT" "$1"
	[[ $DRY == 1 ]] || arch-chroot "$MNT" bash -c "$1"
}

# Write stdin to a file (overwrite), or show it in --dry-run.
put() {
	local file=$1 mode=${2:-644} body
	body=$(cat)
	say "+ 写入 $file (mode $mode):"
	printf '%s\n' "$body" | sed 's/^/    | /'
	[[ $DRY == 1 ]] && return 0
	mkdir -p "$(dirname "$file")"
	printf '%s\n' "$body" >"$file"
	chmod "$mode" "$file"
}

# Preflight failures are warnings in --dry-run so the full plan still prints.
check() {
	if [[ $DRY == 1 ]]; then warn "$* (dry-run, 继续)"; else die "$*"; fi
}

banner() {
	STEP=$((STEP + 1))
	STEP_NAME=$1
	say ""
	say "==== [$STEP/6] $1 ===="
}

on_error() {
	local code=$?
	say "" >&2
	say "失败: 第 $STEP 步 ($STEP_NAME), 退出码 $code, 位置第 ${BASH_LINENO[0]} 行" >&2
	say "已挂载的分区没有卸载, 可以 arch-chroot $MNT 检查; 重来前先 umount -R $MNT" >&2
	say "--keep-home 和 EFI 分区不会被本脚本格式化, 重跑是安全的" >&2
	exit "$code"
}
trap on_error ERR

parse_args() {
	while [[ $# -gt 0 ]]; do
		case $1 in
		--root) ROOT_DEV=${2:?}; shift ;;
		--keep-home) HOME_DEV=${2:?}; shift ;;
		--efi) EFI_DEV=${2:?}; shift ;;
		--user) USER_NAME=${2:?}; shift ;;
		--host) HOST_NAME=${2:?}; HOST_SET=1; shift ;;
		--data) DATA_URL=${2:?}; shift ;;
		--tool-url) TOOL_URL=${2:?}; shift ;;
		--dry-run) DRY=1 ;;
		--yes) YES=1 ;;
		-h | --help) usage; exit 0 ;;
		*) usage >&2; die "未知参数: $1" ;;
		esac
		shift
	done
	[[ -n $ROOT_DEV ]] || { usage >&2; die "缺少 --root"; }
	[[ -n $EFI_DEV ]] || { usage >&2; die "缺少 --efi"; }
	[[ $USER_NAME =~ ^[a-z_][a-z0-9_-]*$ ]] || die "用户名不合法: $USER_NAME"
	[[ $HOST_NAME =~ ^[A-Za-z0-9-]+$ ]] || die "主机名不合法: $HOST_NAME"
}

# Resolve symlinks like /dev/disk/by-uuid/... so equality checks are real.
real_dev() { readlink -f -- "$1" 2>/dev/null || printf '%s' "$1"; }

step_preflight() {
	banner "预检"
	local r e h
	r=$(real_dev "$ROOT_DEV")
	e=$(real_dev "$EFI_DEV")
	h=""
	[[ -n $HOME_DEV ]] && h=$(real_dev "$HOME_DEV")
	[[ $r != "$e" ]] || die "--root 和 --efi 是同一个分区, 拒绝执行"
	[[ -z $h || $r != "$h" ]] || die "--root 和 --keep-home 是同一个分区, 拒绝执行"
	[[ -z $h || $e != "$h" ]] || die "--efi 和 --keep-home 是同一个分区, 拒绝执行"

	[[ $EUID -eq 0 ]] || check "需要 root 运行"
	[[ -d /sys/firmware/efi ]] || check "不是 UEFI 启动 (/sys/firmware/efi 不存在)"
	curl -fsI --max-time 10 https://archlinux.org >/dev/null 2>&1 || check "连不上 archlinux.org, 先联网 (iwctl 或有线)"
	local d
	for d in "$ROOT_DEV" "$EFI_DEV" ${HOME_DEV:+"$HOME_DEV"}; do
		[[ -b $d ]] || check "块设备不存在: $d"
	done
	if [[ -b $EFI_DEV ]]; then
		[[ $(lsblk -no FSTYPE "$EFI_DEV") == vfat ]] || check "$EFI_DEV 不是 vfat, 看起来不是 EFI 分区"
	fi
	if [[ -n $HOME_DEV && -b $HOME_DEV ]]; then
		[[ -n $(lsblk -no FSTYPE "$HOME_DEV") ]] || check "$HOME_DEV 没有文件系统, 不能当作保留的 /home"
	fi
	if [[ -b $ROOT_DEV ]] && findmnt -rno TARGET -S "$ROOT_DEV" >/dev/null 2>&1; then
		check "$ROOT_DEV 正在被挂载使用"
	fi
	if mountpoint -q "$MNT" 2>/dev/null; then
		check "$MNT 已经有东西挂着, 先 umount -R $MNT"
	fi
	[[ $HOST_SET == 1 ]] || warn "没给 --host, 用默认主机名 $HOST_NAME; 按主机名分组的 Hako 条目可能不匹配"

	lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS 2>/dev/null || true
	say ""
	say "将要格式化 (数据全部丢失): $ROOT_DEV"
	say "不格式化, 只挂载: $EFI_DEV -> /boot${HOME_DEV:+, $HOME_DEV -> /home}"
	if [[ $YES == 1 ]]; then
		say "--yes: 跳过确认"
		return 0
	fi
	# Read from the terminal: under `curl | bash` stdin is the script itself.
	local answer want
	want=$(basename "$ROOT_DEV")
	[[ -r /dev/tty ]] || die "没有终端可读, 无法确认; 确认无误后加 --yes"
	read -r -p "输入要格式化的分区名 ($want) 确认: " answer </dev/tty
	[[ $answer == "$want" || $answer == "$ROOT_DEV" ]] || die "输入不匹配, 已取消"
}

step_disks() {
	banner "格式化根分区并挂载"
	run mkfs.ext4 -F -L arch-root "$ROOT_DEV"
	run mount "$ROOT_DEV" "$MNT"
	run mount --mkdir "$EFI_DEV" "$MNT/boot"
	if [[ -n $HOME_DEV ]]; then
		run mount --mkdir "$HOME_DEV" "$MNT/home"
	fi
}

step_pacstrap() {
	banner "安装最小系统"
	run pacstrap -K "$MNT" "${BASE_PKGS[@]}"
	say "+ genfstab -U $MNT >> $MNT/etc/fstab"
	[[ $DRY == 1 ]] || genfstab -U "$MNT" >>"$MNT/etc/fstab"
}

# Ask for a password on the terminal, retrying on mismatch.
set_password() {
	local who=$1 i
	say "设置 $who 的密码:"
	if [[ $DRY == 1 ]]; then
		say "+ arch-chroot $MNT passwd $who </dev/tty"
		return 0
	fi
	for i in 1 2 3; do
		arch-chroot "$MNT" passwd "$who" </dev/tty && return 0
		warn "密码没设成功, 再试一次 ($i/3)"
	done
	die "$who 的密码设置失败; 可以之后 arch-chroot $MNT passwd $who"
}

create_user() {
	local home=$MNT/home/$USER_NAME uid="" gid=""
	if [[ -d $home ]]; then
		uid=$(stat -c %u "$home")
		gid=$(stat -c %g "$home")
		say "保留的 $home 属主 uid=$uid gid=$gid, 新用户沿用"
	elif [[ $DRY == 1 && -n $HOME_DEV ]]; then
		say "(dry-run) 真实运行时若 $home 已存在, 按 stat -c %u/%g 沿用其 uid/gid"
	fi
	if [[ -n $uid ]]; then
		in_chroot "getent group $gid >/dev/null || groupadd -g $gid $USER_NAME"
		in_chroot "useradd -M -u $uid -g $gid -G wheel -s /usr/bin/zsh $USER_NAME"
	else
		in_chroot "useradd -m -U -G wheel -s /usr/bin/zsh $USER_NAME"
	fi
}

step_chroot() {
	banner "配置系统与桌面"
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

	create_user
	set_password root
	set_password "$USER_NAME"
	put "$MNT/etc/sudoers.d/10-wheel" 440 <<<"%wheel ALL=(ALL:ALL) ALL"
	in_chroot "visudo -c"
	in_chroot "systemctl enable NetworkManager"

	in_chroot "if grep -q '^#\\?GRUB_DISABLE_OS_PROBER=' /etc/default/grub; then sed -i -E 's/^#?GRUB_DISABLE_OS_PROBER=.*/GRUB_DISABLE_OS_PROBER=false/' /etc/default/grub; else echo GRUB_DISABLE_OS_PROBER=false >>/etc/default/grub; fi"
	in_chroot "grub-install --target=x86_64-efi --efi-directory=/boot --bootloader-id=GRUB"
	in_chroot "grub-mkconfig -o /boot/grub/grub.cfg"

	# Minimal desktop so the first graphical login works; the rest comes from hako restore.
	in_chroot "pacman -S --needed --noconfirm ${DESKTOP_PKGS[*]}"
	in_chroot "systemctl enable sddm"
}

firstboot_unit() {
	cat <<EOF
[Unit]
Description=HX-Hako 首次登录恢复 (一次性)
ConditionPathExists=$TOOL_DIR/bootstrap/firstboot.sh

[Service]
Type=oneshot
ExecStart=$TOOL_DIR/bootstrap/firstboot.sh
TimeoutStartSec=infinity

[Install]
WantedBy=default.target
EOF
}

step_tool() {
	banner "安装 HX-Hako 与首启单元"
	in_chroot "git clone --depth 1 '$TOOL_URL' $TOOL_DIR && chmod +x $TOOL_DIR/bootstrap/firstboot.sh"

	local rel_cfg=.config rel_unit=.config/systemd/user
	local cfg=$MNT/home/$USER_NAME/$rel_cfg
	local units=$MNT/home/$USER_NAME/$rel_unit
	if [[ -n $DATA_URL ]]; then
		put "$cfg/hako/bootstrap.env" 600 <<<"HAKO_DATA_URL=$(printf '%q' "$DATA_URL")"
	else
		warn "没给 --data; 首次登录前把 HAKO_DATA_URL=... 写进 ~/.config/hako/bootstrap.env"
	fi
	firstboot_unit | put "$units/hako-firstboot.service"
	# The unit has no terminal for sudo; allow pacman without password until firstboot removes this.
	put "$MNT/etc/sudoers.d/90-hako-firstboot" 440 <<<"$USER_NAME ALL=(root) NOPASSWD: /usr/bin/pacman, /usr/bin/rm -f /etc/sudoers.d/90-hako-firstboot"
	in_chroot "visudo -c"
	run mkdir -p "$units/default.target.wants"
	run ln -sfn ../hako-firstboot.service "$units/default.target.wants/hako-firstboot.service"

	# Only fix ownership of what this step created; never chown the kept home recursively.
	local h=/home/$USER_NAME p
	local own=("$h" "$h/.config" "$h/$rel_unit" "$h/$rel_unit/hako-firstboot.service" "$h/$rel_unit/default.target.wants")
	[[ -n $DATA_URL ]] && own+=("$h/.config/hako" "$h/.config/hako/bootstrap.env")
	in_chroot "chown $USER_NAME: $h/.config/systemd ${own[*]}"
	# Symlink ownership needs -h.
	p=$h/$rel_unit/default.target.wants/hako-firstboot.service
	in_chroot "chown -h $USER_NAME: $p"
}

step_finish() {
	banner "完成, 下一步"
	cat <<EOF
1. umount -R $MNT && reboot, 拔掉安装盘
2. GRUB 里应能看到 Windows; 没有的话进系统后 sudo grub-mkconfig -o /boot/grub/grub.cfg
3. 在 SDDM 用 $USER_NAME 登录, 首启单元会自动跑 hako restore (日志 ~/.local/state/hako/firstboot.log)
   看进度: journalctl --user -u hako-firstboot -f
4. 数据仓库是私有的话, 首启可能克隆失败: sudo pacman -S github-cli && gh auth login,
   然后 systemctl --user start hako-firstboot
5. 显卡驱动没有装 (系统层不从备份恢复); 需要时手动: sudo pacman -S nvidia-open-dkms linux-headers
EOF
	[[ $DRY == 0 ]] || say "(dry-run: 以上命令都没有执行)"
}

main() {
	parse_args "$@"
	[[ $DRY == 0 ]] || say "dry-run: 只打印命令, 不改动任何东西"
	step_preflight
	step_disks
	step_pacstrap
	step_chroot
	step_tool
	step_finish
}

main "$@"
