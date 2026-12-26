# hx-hako (GUI)

Qt Quick 桌面界面, 组件全部来自 HX-UI-Qt. 只通过 `hako <命令> --json` (见 `../docs/cli-json.md`) 读写, 不碰数据仓库

页面: 概览 (立即备份 / 预览备份 / 暂停时恢复自动备份), 快照 (时间线, 表格, 先看计划再恢复, 查看内容), 快照内容 (`hako show`: 条目, 文件, 只读查看文本), 自检, 下次备份预览 (`capture --dry-run`), 设置

```sh
cmake -S gui -B build/gui -G Ninja   # HX-UI-Qt 地址由 origin 推出; 推不出时加 -DHXUI_GIT=<url>
cmake --build build/gui && ctest --test-dir build/gui
HAKO_FIXTURES=gui/fixtures build/gui/hx-hako                     # 用样例数据跑
QT_QPA_PLATFORM=offscreen HAKO_FIXTURES=gui/fixtures build/gui/hx-hako --screenshot-dir shots --screenshot-all
gui/packaging/build-appimage.sh      # gui/dist/HX-Hako-<版本>-x86_64.AppImage
```

找 hako 的顺序: `$HAKO_BIN`, PATH 上的 `hako`, 最后 `python3 -m hako` (AppImage 自带的包在 `usr/share/hx-hako`).
发版: 改 `CMakeLists.txt` 的 `project(VERSION)`, 推 `gui-v<版本>` 标签
