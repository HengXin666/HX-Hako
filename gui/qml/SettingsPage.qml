// 设置: where the data lives (remote + branch), theme, auto backup, and the GUI's own updates.
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Page {
    id: page
    required property Store store
    property var updater: null          // HxUpdater, null when the build has no release owner
    signal themeChosen(string mode)
    readonly property var st: store.status
    readonly property var modes: ["system", "dark", "light"]

    title: "设置"
    subtitle: "数据仓库, 外观与更新"

    Card {
        Layout.fillWidth: true
        title: "数据"
        KeyValueRow { key: "数据仓库"; value: page.st && page.st.remote ? page.st.remote : "未设置, 运行 hako init"; mono: true; copyable: true }
        KeyValueRow { key: "分支"; value: page.st && page.st.branch ? page.st.branch : "—"; mono: true }
        KeyValueRow {
            key: "当前提交"
            value: page.st && page.st.head ? Fmt.short(page.st.head.sha) + "  " + page.st.head.subject : "—"
            mono: true
        }
        KeyValueRow { key: "调用的命令"; value: page.store.hako.program; mono: true }
    }

    Card {
        Layout.fillWidth: true
        title: "外观"
        SettingRow {
            Layout.fillWidth: true
            iconName: "palette"
            title: "主题"
            text: "跟随系统时随 KDE 的深浅色切换"
            SegmentedControl {
                model: ["跟随系统", "深色", "浅色"]
                currentIndex: Math.max(0, page.modes.indexOf(Theme.mode))
                onActivated: i => page.themeChosen(page.modes[i])
            }
        }
    }

    Card {
        Layout.fillWidth: true
        title: "自动备份"
        AutoTimerRow { store: page.store }
    }

    Card {
        Layout.fillWidth: true
        title: "更新"
        UpdateStatus {
            Layout.fillWidth: true
            visible: page.updater !== null
            updater: page.updater
            showPrefs: true
        }
        KeyValueRow {
            visible: page.updater === null
            key: "版本"
            value: "v" + Qt.application.version + " (此构建未配置更新源)"
        }
    }
}
