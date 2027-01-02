// 自检: doctor --json checks, one row each: level, title, detail and the suggested fix.
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Page {
    id: page
    required property Store store
    readonly property var doc: store.doctor
    readonly property var checks: doc ? doc.checks : []
    readonly property var rank: ({ fail: 0, warn: 1, ok: 2, skip: 3 })
    function count(level) { return checks.filter(c => c.level === level).length; }

    title: "自检"
    subtitle: page.doc ? "检查于 " + Fmt.when(page.doc.checked_at) + " · 自动备份前也会跑一遍, 有异常就不备份"
                       : "检查驱动, 启动日志, 桌面, 空间和数据仓库"
    actions: [
        Button {
            kind: "primary"
            text: "重新检查"
            iconName: "refresh-cw"
            loading: page.store.isBusy("doctor")
            onClicked: page.store.refreshDoctor()
        }
    ]

    Card {
        Layout.fillWidth: true
        StatusLine {
            Layout.fillWidth: true
            iconName: "shield-check"
            tone: page.doc ? Fmt.levelTone(page.doc.level) : "neutral"
            text: !page.doc ? "正在检查…" : page.doc.level === "ok" ? "一切正常, 可以放心备份"
                : page.doc.level === "warn" ? "有 " + page.count("warn") + " 项需要留意, 不影响备份"
                : "有 " + page.count("fail") + " 项异常, 自动备份会跳过"
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space6
            StatTile { Layout.fillWidth: true; value: String(page.count("ok")); caption: "正常"; tint: Theme.success }
            StatTile { Layout.fillWidth: true; value: String(page.count("warn")); caption: "注意"; tint: Theme.warning }
            StatTile { Layout.fillWidth: true; value: String(page.count("fail")); caption: "异常"; tint: Theme.destructive }
            StatTile { Layout.fillWidth: true; value: String(page.count("skip")); caption: "跳过"; tint: Theme.textSecondary }
        }
    }

    // the list of checks fills in after the page switch has settled
    Staged {
        stage: 1
        Card {
            Layout.fillWidth: true
            title: "检查项"
            spacing: 0
            Repeater {
                // problems first, then ok, then skipped
                model: page.checks.map((c, i) => ({ c: c, i: i }))
                    .sort((a, b) => (page.rank[a.c.level] - page.rank[b.c.level]) || (a.i - b.i)).map(x => x.c)
                delegate: ColumnLayout {
                    id: chk
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    spacing: 0
                    Divider { visible: chk.index > 0 }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: Theme.space3
                        Layout.bottomMargin: Theme.space3
                        spacing: Theme.space3
                        Badge {
                            Layout.alignment: Qt.AlignTop
                            Layout.preferredWidth: 52
                            text: Fmt.levelText(chk.modelData.level)
                            tone: Fmt.levelTone(chk.modelData.level)
                            dot: true
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            Text {
                                Layout.fillWidth: true
                                text: chk.modelData.title
                                color: Theme.textPrimary
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.DemiBold
                                wrapMode: Text.Wrap
                            }
                            Text {
                                Layout.fillWidth: true
                                text: chk.modelData.detail
                                color: Theme.textSecondary
                                font.pixelSize: Theme.fontSmall
                                wrapMode: Text.Wrap
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: chk.modelData.fix !== ""
                                text: "怎么办: " + chk.modelData.fix
                                color: chk.modelData.level === "fail" ? Theme.destructive : Theme.warning
                                font.pixelSize: Theme.fontSmall
                                wrapMode: Text.Wrap
                            }
                        }
                        IconButton {
                            Layout.alignment: Qt.AlignTop
                            visible: chk.modelData.fix !== ""
                            iconName: "copy"
                            tip: "复制建议"
                            onClicked: { HxUtil.copyText(chk.modelData.fix); page.store.notify("已复制", "success"); }
                        }
                    }
                }
            }
        }
    }
}
