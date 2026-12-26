# 裸机一条命令恢复

在官方 Arch ISO 里联网后, 以 root 运行:

```
curl -fsSL https://raw.githubusercontent.com/BileCig518/HX-Hako/main/bootstrap/install.sh | bash -s -- --root /dev/nvme1n1p4 --keep-home /dev/nvme1n1p3 --efi /dev/nvme1n1p6 --host <原主机名> --data git@github.com:BileCig518/hx-hako-data.git
```

先加 `--dry-run` 看一遍要执行的命令, 不会改动任何东西

## 参数

| 参数 | 说明 |
|---|---|
| `--root DEV` | 必填, 新系统的根分区, 会被格式化 |
| `--efi DEV` | 必填, 已有的 EFI 分区, 挂到 `/boot`, 不格式化 |
| `--keep-home DEV` | 已有的 `/home` 分区, 原样挂载, 不格式化 |
| `--user NAME` | 用户名, 默认 `hx`; 保留的 home 里已有这个目录时沿用它的 uid/gid |
| `--host NAME` | 主机名, 默认 `archlinux`; 清单里按主机名分组的条目要和原来一致 |
| `--data URL` | Hako 数据仓库, 首次登录后从这里恢复 |
| `--tool-url URL` | HX-Hako 仓库, 默认 `https://github.com/BileCig518/HX-Hako.git` |
| `--dry-run` | 只打印命令 |
| `--yes` | 跳过输入分区名确认; 密码始终交互输入 |

## 格式化什么

- 格式化: 只有 `--root` (ext4)
- 不格式化: EFI 分区 (里面有 Windows 引导), `--keep-home`
- `--root` 和 `--efi` 或 `--keep-home` 相同时直接拒绝; EFI 不是 vfat 时拒绝

## 做了什么

1. 预检: root, UEFI, 网络, 分区存在, 列出分区并要求输入分区名确认
2. 格式化根分区, 挂载根, EFI, home
3. pacstrap 最小系统, genfstab
4. 时区 Asia/Shanghai, locale zh_CN.UTF-8, 主机名, 用户 (wheel, zsh), 密码, GRUB (os-prober 找 Windows), NetworkManager; 再装 plasma-meta, sddm, konsole, dolphin
5. 把 HX-Hako 克隆到 `/opt/hx-hako`, 写 `~/.config/hako/bootstrap.env`, 装一次性用户单元 `hako-firstboot.service`
6. 首次登录后单元依次跑 `hako init`, `hako restore` (取最近的 good 快照, 不取最新提交), `hako install-timer`, 成功后自删

系统层 (`/etc`, 驱动, 内核, fstab, 引导) 一律用发行版默认值生成, 不从备份拷贝, 避免把导致崩溃的配置带回来. NVIDIA 驱动不自动装, 需要时 `sudo pacman -S nvidia-open-dkms linux-headers`

首启单元没有终端输入 sudo 密码, 所以脚本临时放了 `/etc/sudoers.d/90-hako-firstboot` (只允许免密 pacman), 首启成功后自动删除

## 出错怎么办

- 安装阶段失败: 脚本会说停在第几步; 分区保持挂载, 可以 `arch-chroot /mnt` 排查. 重来前 `umount -R /mnt`, 重跑整条命令即可 (只会再格式化 `--root`)
- 首启失败: 看 `~/.local/state/hako/firstboot.log` 或 `journalctl --user -u hako-firstboot`; 修好后 `systemctl --user start hako-firstboot`, 已完成的阶段会跳过
- 私有数据仓库克隆失败: `sudo pacman -S github-cli && gh auth login`, 再 `systemctl --user start hako-firstboot`
- 没给 `--data`: 把 `HAKO_DATA_URL=...` 写进 `~/.config/hako/bootstrap.env` 再启动单元
- 看不到 Windows: 进系统后 `sudo grub-mkconfig -o /boot/grub/grub.cfg`
- Windows 时间差 8 小时: 本脚本按 UTC 写硬件时钟, 在 Windows 里设 RealTimeIsUniversal 或在 Linux 用 `timedatectl set-local-rtc 1`
