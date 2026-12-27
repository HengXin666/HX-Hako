# 裸机重装

电脑坏了, 换新电脑, 或系统坏了要重装时用. 在官方 Arch ISO 里联网后, 输入:

```
curl -L <owner>.github.io/HX-Hako | bash
```

`<owner>` 是 GitHub 用户名的小写, `HX-Hako` 大小写照写. 不用任何参数; 屏幕上全是英文 (ISO 的控制台显示不了中文)

没网时脚本会提示: Wi-Fi 用 `iwctl` -> `station wlan0 connect <SSID>`, 有线一般自动连上

## 菜单

1. 列出所有磁盘和分区, 只读挂载每个 Linux 分区看一眼, 自动认出:
   - 旧系统根分区: 里面有 `etc/os-release` (优先 Arch)
   - home 分区: 旧 fstab 里挂到 `/home` 的, 或卷标是 `home` 的, 或里面有 `<用户>/.config` 的 (btrfs 的 `@home` 子卷也认)
   - EFI 分区: vfat 且分区类型是 ESP, 优先和根分区同一块盘; U 盘上的不算
   - 用户名取 home 里的用户目录, 主机名取旧系统的 `/etc/hostname` (Hako 按主机名分组, 保持一致)
2. 给出默认方案 `Reinstall: format ROOT, keep HOME, keep ESP`, 直接回车接受
3. 其他选项: `1` 换根分区, `2` 换 home 或选 0 不要, `3` 换 EFI, `4` 整盘清空 (要输入 `ERASE`), `5` `6` 改用户名主机名, `q` 退出
4. 最后输入 `yes` 才开始动盘; 之前什么都没改
5. 中途只会问 root 和用户的密码 (`passwd`), 之后无人值守直到结束, 回车重启

## 参数 (都可选, 用来跳过菜单)

| 参数 | 说明 |
|---|---|
| `--root DEV` | 格式化成 ext4 装新系统的分区 |
| `--home DEV` | 保留的 /home 分区 (ext4, btrfs, xfs), 不格式化; `none` 表示不要 |
| `--efi DEV` | 保留的 EFI 分区, 挂到 `/efi`, 不格式化 (只 UEFI) |
| `--user NAME` | 用户名, 默认取 home 里的, 否则 `hx` |
| `--host NAME` | 主机名, 默认取旧系统的, 否则 `archlinux` |
| `--owner NAME` | HX-Hako 的 GitHub 用户; 只有直接跑仓库里未部署的 install.sh 才需要 |
| `--data URL` | 数据仓库地址 (默认 `__HX-Data__`, 分支 hako); 不给就在首次登录时弹窗问, 默认值按 gh 登录名填好 |
| `--yes` | 跳过菜单和 `yes` 确认 (密码照样问) |
| `--dry-run` | 只打印命令, 什么都不改 |

用法: `curl -L <owner>.github.io/HX-Hako | bash -s -- --dry-run`

## 格式化什么

- 普通重装: 只格式化根分区 (ext4). home 和 EFI 原样挂载, 绝不格式化; 根分区和 home 或 EFI 相同时拒绝
- 整盘清空: 这块盘上的所有分区都没了 (包括 Windows); 新建 GPT: UEFI 是 1G ESP + 根, BIOS 是 1M BIOS boot + 根
- EFI 分区挂在 `/efi`, 内核放在根分区的 `/boot`, 所以 Windows 建的 100M 小 ESP 也够用

## 装了什么

- UEFI 和 BIOS 都行 (BIOS 时 grub 装到根分区所在的盘; GPT 盘要有 BIOS boot 分区, 没有会在动盘前报错); Intel / AMD 微码自动选; os-prober 打开, GRUB 里能看到 Windows
- 基础: base linux linux-headers linux-firmware grub efibootmgr os-prober networkmanager sudo zsh git python vim
- 必装 (恢复失败也能用): KDE Plasma, sddm, konsole, dolphin, Firefox, fcitx5 中文输入法全套, noto-fonts-cjk, github-cli, pyside6, cmake, ninja, base-devel; 装不上就中止
- archlinuxcn 源 (中科大镜像优先): VS Code (`visual-studio-code-bin`), paru; ASUS 机器再装 asusctl supergfxctl rog-control-center. 这些装不上只警告, 不中止; archlinuxcn 整个不可用时 VS Code 改装官方的 `code`
- 时区 Asia/Shanghai, locale en_US + zh_CN, `LANG=zh_CN.UTF-8`
- 不装显卡驱动, 系统层 (`/etc`, 驱动, 内核, 引导) 一律用发行版默认值, 不从备份拷, 防止把导致崩溃的配置带回来. NVIDIA 需要时: `sudo pacman -S nvidia-open-dkms`

## 首次登录

登录 KDE 后自动开一个 Konsole 窗口跑 `firstboot.sh`:

1. 等网络, `hako setup-venv` 把 hx-git-db 装进 hako 自己的 venv, 拉取或克隆数据仓库 (`hako init`); 地址没给就弹窗问; 克隆失败就在窗口里跑 `gh auth login`
2. `hako restore`, 取最近的 good 快照; 一个 good 快照都没有时弹窗问是否用最新提交, 选否就停下
3. `hako install-timer`
4. 装软件时 sudo 在窗口里问密码, 不留免密 sudoers; 成功后删掉自启动项

## 出错怎么办

- 安装阶段失败: 脚本说停在哪一步; 分区还挂着, 可以 `arch-chroot /mnt` 看. 重来: `umount -R /mnt` 后再跑一次 (只会再格式化根分区)
- 首启没完成: 窗口里写了原因, 日志 `~/.local/state/hako/firstboot.log`; 修好后运行 `hako-firstboot`, 已完成的阶段跳过; 下次登录也会自动再开
- GRUB 里没有 Windows: 进系统后 `sudo grub-mkconfig -o /boot/grub/grub.cfg`
- Windows 时间差 8 小时: Linux 按 UTC 写硬件时钟, 在 Windows 设 RealTimeIsUniversal, 或 `timedatectl set-local-rtc 1`
- 不支持: LUKS 加密, LVM, 根分区用 btrfs 子卷 (新根固定 ext4)

## 发布

`.github/workflows/pages.yml` 在 `bootstrap/` 改动推到 main 时跑 `bootstrap/build.sh`: 把 `install.sh` 和 `lib/*.sh` 拼成一个文件, 换上仓库所有者, 检查语法和 ASCII, 发布为 Pages 首页 (`index.html`) 和 `install.sh`. 仓库要公开, Settings -> Pages -> Source 选 GitHub Actions

本地检查: `bash bootstrap/tests/check.sh` (语法, shellcheck, ASCII, 四个夹具 dry-run)
