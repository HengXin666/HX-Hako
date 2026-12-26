#!/usr/bin/env bash
# One-shot restore after the first login, run by the hako-firstboot user unit
set -Eeuo pipefail

TOOL_DIR=/opt/hx-hako
UNIT=hako-firstboot.service
UNIT_DIR=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
ENV_FILE=${XDG_CONFIG_HOME:-$HOME/.config}/hako/bootstrap.env
STATE_DIR=${XDG_STATE_HOME:-$HOME/.local/state}/hako
LOG=$STATE_DIR/firstboot.log
SUDOERS_TMP=/etc/sudoers.d/90-hako-firstboot

mkdir -p "$STATE_DIR"
exec > >(tee -a "$LOG") 2>&1
printf '\n==== hako firstboot %s ====\n' "$(date '+%F %T')"

notify() {
	command -v notify-send >/dev/null 2>&1 && notify-send -a HX-Hako "$1" "$2" || true
}

fail() {
	printf '失败: %s\n' "$1"
	printf '日志: %s; 修好后重跑: systemctl --user start hako-firstboot\n' "$LOG"
	notify "Hako 首启恢复失败" "$1"
	exit 1
}
trap 'fail "第 $LINENO 行出错"' ERR

# Each stage writes a marker so a rerun skips what already succeeded.
done_mark() { touch "$STATE_DIR/firstboot.$1.done"; }
is_done() { [[ -e $STATE_DIR/firstboot.$1.done ]]; }

wait_network() {
	local i
	for i in $(seq 1 60); do
		curl -fsI --max-time 5 https://github.com >/dev/null 2>&1 && return 0
		[[ $i == 1 ]] && printf '等待网络...\n'
		sleep 5
	done
	fail "5 分钟内连不上 github.com, 检查网络 (nmtui) 后重跑"
}

# shellcheck source=/dev/null
[[ -r $ENV_FILE ]] && source "$ENV_FILE"
if [[ -z ${HAKO_DATA_URL:-} ]]; then
	fail "没有数据仓库地址; 写入 $ENV_FILE: HAKO_DATA_URL=git@github.com:<you>/<repo>.git"
fi

export PYTHONPATH=$TOOL_DIR${PYTHONPATH:+:$PYTHONPATH}
wait_network

if ! is_done init; then
	printf '初始化数据仓库: %s\n' "$HAKO_DATA_URL"
	if ! python3 -m hako init "$HAKO_DATA_URL"; then
		trap - ERR
		cat <<EOF
克隆数据仓库失败, 多半是私有仓库还没有 GitHub 凭据
请在终端执行:
  sudo pacman -S github-cli
  gh auth login      (选 SSH 并上传公钥; 或选 HTTPS 后执行 gh auth setup-git)
然后执行:
  systemctl --user start hako-firstboot
EOF
		notify "Hako 克隆数据仓库失败" "运行 gh auth login 后 systemctl --user start hako-firstboot"
		exit 1
	fi
	done_mark init
fi

if ! is_done restore; then
	# Restore picks the newest good snapshot, never the latest raw commit.
	rc=0
	python3 -m hako restore || rc=$?
	if [ "$rc" -eq 2 ]; then
		# No good snapshot yet; never fall back to an unverified commit on our own
		notify "Hako: 还没有验证过的快照" "确认最新提交可信后手动运行 hako restore --latest"
		fail "数据仓库里没有 good/* 快照; 确认最新提交可信后运行: PYTHONPATH=/opt/hx-hako python3 -m hako restore --latest, 再 systemctl --user start hako-firstboot"
	elif [ "$rc" -ne 0 ]; then
		fail "hako restore 失败; 它会从断点继续, 直接重跑即可"
	fi
	done_mark restore
fi

if ! is_done timer; then
	python3 -m hako install-timer || fail "hako install-timer 失败"
	done_mark timer
fi

printf '恢复完成, 移除一次性单元\n'
sudo -n rm -f "$SUDOERS_TMP" || printf '提示: 请手动删除 %s\n' "$SUDOERS_TMP"
systemctl --user disable "$UNIT" || true
rm -f "$UNIT_DIR/$UNIT" "$UNIT_DIR/default.target.wants/$UNIT"
systemctl --user daemon-reload || true
notify "Hako 恢复完成" "注销并重新登录后桌面设置全部生效"
printf '完成; 注销并重新登录后桌面设置全部生效\n'
