// 设置 (PrefsPage; HxUi's SettingsPage is the screen it is built on): 数据 (remote, branch, head, the hako it
// calls), 外观 (light / dark, the glass material, the full theme editor), 自动备份 and the GUI's own updates.
// Search on the left finds a row in any section (Ctrl+F).
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Item {
    id: page
    required property Store store
    property var updater: null          // HxUpdater, null when the build has no release owner
    signal themeChosen(string mode)
    readonly property var st: store.status
    readonly property var modes: ["system", "dark", "light"]
    readonly property var materials: ["solid", "frosted", "liquid"]

    // one look for both variants: the material is a primitive of each
    function setMaterial(m) {
        Theme.engine.setPrimitive("dark", "material", m);
        Theme.engine.setPrimitive("light", "material", m);
    }

    // a value row: title on the left, the value in mono (elided in the middle) and an optional copy button
    component ValueRow: SettingRow {
        id: vr
        property string value: ""
        property bool copyable: false
        property string keywords: value
        signal copied()
        Text {
            Layout.maximumWidth: 380
            text: vr.value
            color: Theme.textSecondary
            font.family: Theme.fontMono
            font.pixelSize: Theme.fontSmall
            elide: Text.ElideMiddle
        }
        IconButton {
            visible: vr.copyable && vr.value !== ""
            size: Theme.controlHeightSm
            iconName: "copy"
            tip: "复制"
            onClicked: { HxUtil.copyText(vr.value); vr.copied(); }
        }
    }

    // screenshot hooks
    function showSection(i) { settings.currentIndex = i; }
    function closeAll() { settings.query = ""; settings.currentIndex = 0; }

    SettingsPage {
        id: settings
        anchors.fill: parent

        SettingsSection {
            title: "数据"; iconName: "hard-drive"
            SettingsGroup {
                title: "数据仓库"
                ValueRow {
                    iconName: "link"
                    title: "地址"
                    value: page.st && page.st.remote ? page.st.remote : "未设置, 运行 hako init"
                    copyable: !!(page.st && page.st.remote)
                    onCopied: page.store.notify("已复制", "success")
                }
                ValueRow { iconName: "git-branch"; title: "分支"; value: page.st && page.st.branch ? page.st.branch : "—" }
                ValueRow {
                    iconName: "circle-dot"
                    title: "当前提交"
                    value: page.st && page.st.head ? Fmt.short(page.st.head.sha) + "  " + page.st.head.subject : "—"
                }
            }
            SettingsGroup {
                title: "命令行"
                ValueRow { iconName: "terminal"; title: "调用的命令"; value: page.store.hako.program; copyable: true; onCopied: page.store.notify("已复制", "success") }
            }
        }

        SettingsSection {
            title: "外观"; iconName: "palette"
            SettingsGroup {
                title: "显示"
                SettingRow {
                    title: "主题"
                    text: "跟随系统时随 KDE 的深浅色切换 (Ctrl+Shift+L 临时切换)"
                    property string keywords: "theme dark light 深色 浅色"
                    SegmentedControl {
                        size: "sm"
                        model: ["跟随系统", "深色", "浅色"]
                        currentIndex: Math.max(0, page.modes.indexOf(Theme.mode))
                        onActivated: i => page.themeChosen(page.modes[i])
                    }
                }
                SettingRow {
                    title: "侧栏材质"
                    text: "毛玻璃透出模糊的桌面; 液态玻璃再加折射与弹簧动效"
                    property string keywords: "material glass frosted liquid 毛玻璃 液态"
                    SegmentedControl {
                        size: "sm"
                        model: ["实色", "毛玻璃", "液态玻璃"]
                        currentIndex: Math.max(0, page.materials.indexOf(Theme.material))
                        onActivated: i => page.setMaterial(page.materials[i])
                    }
                }
            }
            // the editor is the heaviest block of the page: built after the switch has settled
            Staged {
                stage: 1
                ThemeEditor { showShare: false; showModeSwitch: false }
            }
        }

        SettingsSection {
            title: "自动备份"; iconName: "timer"
            SettingsGroup {
                title: "定时器"
                AutoTimerRow { store: page.store }
            }
        }

        SettingsSection {
            title: "更新"; iconName: "download"
            SettingsGroup {
                title: "HX-Hako"
                UpdateStatus {
                    property string title: "检查更新"
                    property string keywords: "update version 版本"
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.space3
                    Layout.bottomMargin: Theme.space3
                    visible: page.updater !== null
                    updater: page.updater
                    showPrefs: true
                }
                ValueRow {
                    visible: page.updater === null
                    iconName: "info"
                    title: "版本"
                    value: "v" + Qt.application.version + " (此构建未配置更新源)"
                }
            }
        }
    }
}
