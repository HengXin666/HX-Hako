#!/usr/bin/env bash
# 首次登录恢复. 由 ~/.config/autostart/hako-firstboot.desktop -> /usr/local/bin/hako-firstboot 启动,
# 在 Konsole 窗口里交互运行, 这样 gh auth login 和 sudo 都能直接问用户; 不用免密 sudoers.
# 手动重跑: hako-firstboot   (已完成的阶段会跳过)
set -Euo pipefail

TOOL_DIR=${HAKO_TOOL_DIR:-/opt/hx-hako}
CFG=${XDG_CONFIG_HOME:-$HOME/.config}
ENV_FILE=$CFG/hako/bootstrap.env
AUTOSTART=$CFG/autostart/hako-firstboot.desktop
STATE_DIR=${XDG_STATE_HOME:-$HOME/.local/state}/hako
LOG=$STATE_DIR/firstboot.log
# 数据在私有聚合仓库的一个分支上, 每个 hako 命令临时克隆, 本机不留副本
DATA_BRANCH=${HAKO_BRANCH:-hako}
LEGACY_DATA=${XDG_DATA_HOME:-$HOME/.local/share}/hako/data
# 旧版引导留下的免密文件; 新版不再创建, 这里只负责清理
SUDOERS_TMP=/etc/sudoers.d/90-hako-firstboot
LEGACY_UNIT=hako-firstboot.service

# 不在终端里 (从自启动来) 就开一个 Konsole 重新运行自己
if [[ ! -t 0 || ! -t 1 ]] && [[ -z ${HAKO_FB_INNER:-} ]]; then
	export HAKO_FB_INNER=1
	if command -v konsole >/dev/null 2>&1; then
		exec konsole -e "$0" "$@"
	fi
	command -v kdialog >/dev/null 2>&1 &&
		kdialog --title HX-Hako --error "没有找到 Konsole. 打开任意终端运行: hako-firstboot"
	exit 1
fi

mkdir -p "$STATE_DIR"
exec 9>"$STATE_DIR/firstboot.lock"
if ! flock -n 9; then
	echo "另一个 hako-firstboot 正在运行"
	exit 0
fi

log() { printf '%s\n' "$*" | tee -a "$LOG"; }
has() { command -v "$1" >/dev/null 2>&1; }
gui() { has kdialog && [[ -n ${WAYLAND_DISPLAY:-}${DISPLAY:-} ]]; }

ask_yesno() { # ask_yesno 文本 -> 0 是, 1 否
	if gui; then
		kdialog --title HX-Hako --yesno "$1"
		return
	fi
	local a
	read -r -p "$1 [y/N] " a
	[[ $a == [yY]* ]]
}

ask_text() { # ask_text 文本 默认值 -> stdout
	if gui; then
		kdialog --title HX-Hako --inputbox "$1" "$2"
		return
	fi
	local a
	read -r -e -i "$2" -p "$1: " a
	printf '%s' "$a"
}

notify() { has notify-send && notify-send -a HX-Hako "$1" "$2" || true; }

# hako setup-venv 写的包装脚本: hako 自己的 venv (装着 hx-git-db) 跑 $TOOL_DIR 里的源码
HAKO_BIN=$HOME/.local/bin/hako
hako() {
	if [[ -x $HAKO_BIN ]]; then
		"$HAKO_BIN" "$@"
	elif has hako; then
		command hako "$@"
	else
		PYTHONPATH=$TOOL_DIR${PYTHONPATH:+:$PYTHONPATH} python3 -m hako "$@"
	fi
}

# 每个阶段成功后写标记, 重跑跳过
done_mark() { touch "$STATE_DIR/firstboot.$1.done"; }
is_done() { [[ -e $STATE_DIR/firstboot.$1.done ]]; }

OK=0
finish() {
	# 无论成功失败都清掉旧版的免密 sudoers (sudo 会在这个窗口里问密码)
	if [[ -e $SUDOERS_TMP ]]; then
		log "删除 $SUDOERS_TMP"
		sudo rm -f "$SUDOERS_TMP" || log "提示: 请手动 sudo rm -f $SUDOERS_TMP"
	fi
	if [[ $OK == 1 ]]; then
		rm -f "$AUTOSTART"
		if systemctl --user cat "$LEGACY_UNIT" >/dev/null 2>&1; then
			systemctl --user disable "$LEGACY_UNIT" >/dev/null 2>&1 || true
			rm -f "$CFG/systemd/user/$LEGACY_UNIT" "$CFG/systemd/user/default.target.wants/$LEGACY_UNIT"
		fi
		log "完成; 注销并重新登录后桌面设置全部生效"
		notify "Hako 恢复完成" "注销并重新登录后桌面设置全部生效"
	else
		log "没有完成. 日志: $LOG"
		log "修好后重跑: hako-firstboot (下次登录也会自动再开这个窗口)"
		notify "Hako 首启恢复没有完成" "运行 hako-firstboot 继续"
	fi
	if [[ -n ${HAKO_FB_INNER:-} ]]; then
		read -r -p "按回车关闭窗口 " _ || true
	fi
}
trap finish EXIT

fail() {
	log "失败: $1"
	exit 1
}

wait_network() {
	local i
	while :; do
		for i in $(seq 1 24); do
			curl -fsI --max-time 5 https://github.com >/dev/null 2>&1 && return 0
			[[ $i == 1 ]] && log "等待网络 (连不上 github.com)..."
			sleep 5
		done
		ask_yesno "2 分钟内连不上 github.com. 连好网络 (右下角网络图标或 nmtui) 后点 是 重试" || fail "没有网络"
	done
}

save_env() { # save_env KEY VALUE
	mkdir -p "$(dirname "$ENV_FILE")"
	touch "$ENV_FILE"
	chmod 600 "$ENV_FILE"
	sed -i "/^$1=/d" "$ENV_FILE"
	printf '%s=%q\n' "$1" "$2" >>"$ENV_FILE"
}

log ""
log "==== hako firstboot $(date '+%F %T') ===="

# shellcheck source=/dev/null
[[ -r $ENV_FILE ]] && source "$ENV_FILE"
[[ -d $TOOL_DIR/hako ]] || fail "$TOOL_DIR 里没有 HX-Hako; 运行 hako-firstboot 会重新克隆"

wait_network

gh_auth() {
	if ! { gh auth login && gh auth setup-git; }; then
		log "gh 登录没有完成"
	fi
}

GH_LOGIN=
gh_login() { # 私有仓库要先登录; 登录名写进 GH_LOGIN (没登录时为空)
	has gh || return 0
	if ! gh auth status >/dev/null 2>&1 &&
		ask_yesno "数据仓库是私有的. 现在在这个窗口里运行 gh auth login 登录 GitHub 吗?"; then
		gh_auth
	fi
	GH_LOGIN=$(gh api user -q .login 2>/dev/null) || GH_LOGIN=
}

# 0. 系统 Python 不让 pip --user, hx-git-db 装进 ~/.local/share/hako/venv, 再写 $HAKO_BIN
if ! is_done venv || [[ ! -x $HAKO_BIN ]]; then
	log "hako setup-venv (pip 安装 hx-git-db)"
	PYTHONPATH=$TOOL_DIR${PYTHONPATH:+:$PYTHONPATH} python3 -m hako setup-venv || fail "hako setup-venv 失败"
	done_mark venv
fi

# 1. 数据仓库: 只记下地址和分支 (hako init 在远端没有这个分支时新建孤儿分支)
if ! is_done init; then
	[[ -d $LEGACY_DATA/.git ]] &&
		log "提示: 旧版的本地数据仓库 $LEGACY_DATA 不再使用; 确认内容已推送后可以手动删除"
	url=${HAKO_DATA_URL:-}
	if [[ -z $url ]]; then
		gh_login
		owner=${GH_LOGIN:-${HAKO_OWNER:-$(git -C "$TOOL_DIR" remote get-url origin 2>/dev/null | sed -E 's#.*github\.com[:/]([^/]+)/.*#\1#')}}
		url=$(ask_text "Hako 数据仓库地址 (私有聚合仓库, 数据放在 $DATA_BRANCH 分支)" "https://github.com/${owner:-OWNER}/__HX-Data__.git") ||
			fail "没有数据仓库地址"
		[[ -n $url ]] || fail "没有数据仓库地址"
		save_env HAKO_DATA_URL "$url"
	fi
	log "数据仓库: $url, 分支 $DATA_BRANCH"
	until hako init "$url" --branch "$DATA_BRANCH"; do
		log "连不上数据仓库, 多半是私有仓库需要 GitHub 登录"
		if has gh && ask_yesno "读取 $url 失败. 现在在这个窗口里运行 gh auth login 登录 GitHub 吗?"; then
			gh_auth
		elif ! ask_yesno "再试一次吗?"; then
			fail "读取数据仓库失败"
		fi
	done
	done_mark init
fi

# 2. 恢复: 默认取最近的 hako/good/* 快照; 没有时只有用户明确同意才用最新提交
if ! is_done restore; then
	log "hako restore (装软件时 sudo 会在这里问密码)"
	rc=0
	hako restore || rc=$?
	if [[ $rc == 2 ]]; then
		if ask_yesno "数据仓库里还没有验证过的快照 (hako/good/*).
用最新提交恢复吗? 只有确认最新的备份是好的才选 是."; then
			log "用户选择 hako restore --latest"
			rc=0
			hako restore --latest || rc=$?
		else
			fail "没有 good 快照, 用户没有选择用最新提交; 以后可以手动 hako restore --latest"
		fi
	fi
	[[ $rc == 0 ]] || fail "hako restore 退出码 $rc; 它会从断点继续, 直接重跑即可"
	done_mark restore
fi

# 3. 定时备份与健康检查
if ! is_done timer; then
	hako install-timer || fail "hako install-timer 失败"
	done_mark timer
fi

OK=1
