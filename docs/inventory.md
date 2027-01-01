# 要备份和迁移的东西

2026-12 本机只读盘点的结论. 原则: 只备份「能直接感受到的个性化」和「自己挑的软件清单」, 系统层每次用发行版默认值重建

## 本机现状

- Arch Linux, KDE Plasma 6 (Wayland 与 X11 会话都在), SDDM, GRUB 2.14, 和 Windows 双系统
- `/` 是 nvme1n1p4 (ext4, 100G), `/home` 是单独分区 nvme1n1p3 (ext4, 416G); 重装时只格式化 `/`, `/home` 原样保留是最省事的路径
- 没有 btrfs 和快照工具, 所以不能靠回滚子卷
- 1747 个包, 显式装的 377 个, AUR 23 个; 大部分来自 plasma-meta 和 kde-applications 组, 用户无感

## 一, VS Code (要版本化)

| 内容 | 路径 | 处理 |
|---|---|---|
| 设置, 快捷键 | `~/.config/Code/User/settings.json`, `keybindings.json` | 备份, 不带 `.bak` 文件 |
| 代码片段 | `~/.config/Code/User/snippets/` | 备份 |
| MCP 与模型配置 | `~/.config/Code/User/mcp.json`, `chatLanguageModels.json` | 备份, 先过密钥扫描 |
| 插件清单 | `code --list-extensions --show-versions` | 只存清单, 不存 2.4G 的插件目录 |
| 自制插件 | vscode-plugin-suite 的 Release, hx-vsc-data 的 vsix-library | 恢复时从 Release 装, 不进备份 |
| 不要 | `globalStorage`, `workspaceStorage`, `History`, `sync` | 缓存与会话状态, 体积大且带机器状态 |

### 旧仓库 hx-vsc-data 评估

结论: 能用, 但不该再当主力, 只读保留, 两样好东西搬进 HX-Hako

- 用法: `uv run vscode-sync` 交互菜单, 导出时按「系统-主机名-时间」新建一整份目录 (configs, snippets, extensions.txt, vsix), 导入前先把当前配置再导出一份
- 实际使用: 三份快照 (2026-01 Windows, 2026-01 Mac, 2026-04 Arch), 之后 8 个月没再备份; 原因是全靠手动, 没人会天天点
- 问题: 每次整份复制, git 里看不出这次改了什么; 数据和工具代码在同一个仓库; 不扫密钥 (本机 `settings.json` 现在就有一处命中); 不备份 `mcp.json`; 导入是全量覆盖, 不能只退一个文件
- 搬过来的: VS Code 变体检测 (Code, Code - OSS, VSCodium 三个目录都认); vsix 库 (自制插件 open-new-window, string-replacer 的离线包), 恢复时先装 vsix 再按清单装商店插件
- 不搬的: Windows 和 Mac 路径. HX-Hako 先只管 Arch; 那两台机器以后要用时再加主机分组

## 二, 本机 Agent 上下文 (全局提示词)

| 内容 | 路径 | 处理 |
|---|---|---|
| Codex 全局规则 | `~/.codex/AGENTS.md`, `RTK.md`, `rules/`, `config.toml`, `hooks.json` | 备份; `config.toml` 过密钥扫描 |
| Claude Code | `~/.claude/CLAUDE.md`, `RTK.md`, `settings.json` | 备份; `settings.json` 过密钥扫描 |
| Copilot | `~/.copilot/copilot-instructions.md`, `mcp-config.json`, `config.json` | 备份 |
| 全局 skill | `~/.agents/skills/` | 全是指向 HX-Home 的软链接, 只存链接表, 恢复时 `python3 scripts/link.py global` 重建 |
| 不要 | `auth.json`, `~/.claude.json`, `history.jsonl`, `*.sqlite*`, `sessions/`, `projects/`, `logs` | 登录凭据和会话历史 (`.codex` 4.7G, `.claude` 952M) |

## 三, 桌面个性化 (重装后最直观的部分)

| 内容 | 来源 |
|---|---|
| 全局主题 | `kdeglobals` 的 `LookAndFeelPackage=org.kde.breezedark.desktop` |
| 字体 | `kdeglobals` 用 Consolas 14 (来自 `/usr/share/fonts/WindowsFonts/`, 不在任何包里), 用户字体 `~/.local/share/fonts/Lolita-萝莉体.ttf` |
| 快捷键 | `kglobalshortcutsrc`, `kwinrc`, `kwinrulesrc`, `kxkbrc` |
| 面板与小部件 | `plasma-org.kde.plasma.desktop-appletsrc`, `plasmashellrc`, `plasmarc` |
| 平铺 | Konveyor (`~/.local/share/kwin/scripts/konveyor-toggle`, `~/.config/konveyor`) |
| 终端 | `konsolerc`, `~/.local/share/konsole/loli.profile`, `GreenOnBlack.colorscheme`, yakuake |
| 输入法 | `~/.config/fcitx5/` (不带 `.bak-*` 目录), `environment.d/im.conf`, fcitx5-skin-fluentdark-git, vocotype |
| shell | `~/.zshrc`, `~/.gitconfig`, zsh-autosuggestions 等插件包 |
| 自启动 | `~/.config/autostart/` |
| 不要 | `kwinoutputconfig.json` (显示器布局, 换硬件就错), `environment.d` 里 hx-pxyd 写的代理变量, akonadi 与 baloo 的状态 |

## 四, 软件 (只装自己挑的)

`packages/wanted.txt` 是手工维护的清单, 其他显式包只存进 `packages/explicit.txt` 当参考, 不自动装

- 开发: base-devel git github-cli uv npm nvm rust go cmake ninja docker docker-compose jq tmux vim visual-studio-code-bin
- 桌面: yakuake konsole dolphin kate spectacle gwenview ark filelight partitionmanager
- 字体: adobe-source-han-sans-cn-fonts adobe-source-han-serif-cn-fonts noto-fonts-cjk noto-fonts-extra wqy-zenhei ttf-jetbrains-mono-nerd
- 输入法: fcitx5 fcitx5-qt fcitx5-gtk fcitx5-chinese-addons fcitx5-anthy fcitx5-configtool fcitx5-material-color fcitx5-skin-fluentdark-git vocotype-linux-fcitx5
- 应用: google-chrome firefox chromium telegram-desktop wechat-bin wemeet-bin obs-studio mpv qbittorrent tabby-bin btop libreoffice-still libreoffice-still-zh-cn
- 系统小件: zsh zsh-autosuggestions zsh-completions zsh-syntax-highlighting earlyoom zram-generator reflector paru
- 只在这台 ROG 上: asusctl rog-control-center supergfxctl, 按主机名分组
- 自己的 AppImage: `~/Apps/` 下的 HX-Pxy, HXLoLi Studio, HX-Top, HX-MiteMite, mimonitor-toolbox, WocUwu; 存「名字 + GitHub Release 地址」, 恢复时下载最新版, 不存二进制

## 五, Wine 跑的 Microsoft Office

方案在公开仓库 [HX-Office-on-Linux](https://github.com/HengXin666/HX-Office-on-Linux): TuxOffice 运行时 + 自己的 Office 2021 (登录激活), 外加启动器, 菜单项, 去阴影小工具和注册表设置

| 内容 | 路径 | 处理 |
|---|---|---|
| 启动器 | `~/.local/bin/ms-office` | 备份 (`office-launcher`) |
| 启动器设置 (前缀, 运行时路径, 缩放) | `~/.config/ms-office/env` | 备份 (`office-env`) |
| 菜单项 | `~/.local/share/applications/ms-office-*.desktop` | 备份 (`office-desktop`) |
| 去阴影小工具, 注册表设置 | 前缀里的 `C:\ms-office\office-noshadow.exe`, `reg/office-tweaks.reg` 改的两个键 | 不备份, 由 `scripts/install.sh` 重装 |
| 图标 | `~/.local/share/icons/hicolor/256x256/apps/ms-office-*.png` | 不备份, `install.sh` 从装好的 Office 里重新提取 |
| 不要 | Wine 前缀 (`~/.local/share/wine-office`), 运行时 (`~/.local/share/wine-office-runtime`), `~/.local/state/ms-office` | 几个 GB; 前缀里有 Office 登录令牌, 永远不进备份 |

重装后: `hako restore` 放回上面三项; 再按 HX-Office-on-Linux 的 README 装 TuxOffice, 用自己的安装包或 `tuxoffice install` 装 Office 并登录激活 (运行时和前缀放回 env 里写的路径, 或改 env); 最后在该仓库里跑 `scripts/install.sh`

## 六, HX-MiteMite 播放器

AppImage 走 `apps.txt` (`HX-MiteMite HX-MiteMite`), 恢复时下载最新 Release

| 内容 | 路径 | 处理 |
|---|---|---|
| 设置, 额外 mpv 配置, 更新偏好 | `~/.config/hx-mitemite/{hx-mitemite.ini,mpv.conf,update.ini}` | 备份 (`mitemite-config`) |
| 每个文件的观看进度, 最近播放 | `~/.local/state/hx-mitemite/progress.json` | 备份 (`mitemite-progress`); 观看记录, 只进私有数据仓库 |
| 不要 | `~/.config/hx-mitemite/default-apps.before` | 记的是旧机器被接管前的默认程序, 换机后没有意义 |

重装后: `hako restore` 放回 AppImage 和上面两项; 再跑该 Release 的 `update.sh` (或仓库里 `packaging/install-appimage.sh`) 建 `~/Apps/HX-MiteMite.AppImage` 链接, 菜单项并设为默认程序

## 不进备份的系统层 (防循环暴毙)

显卡驱动 (nvidia-open-dkms), 内核与 initramfs, `/etc/fstab`, GRUB 与 `/boot`, `/etc/mkinitcpio.conf`, 内核模块参数, systemd 系统单元. 这些由引导脚本按发行版默认值生成; 驱动只在恢复报告里提示「上次用的是 nvidia-open-dkms」, 由人确认再装
