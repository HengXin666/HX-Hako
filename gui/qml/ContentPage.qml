// 下次备份预览: capture --dry-run items (what the next backup would take, not a stored snapshot) grouped by module, totals, size bars, and secret hits that were not
// backed up.
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Page {
    id: page
    required property Store store
    readonly property var cap: store.capture
    readonly property var items: cap ? cap.items : []
    readonly property var groups: Fmt.groupItems(items)
    readonly property var hits: Fmt.secretHits(items)

    title: "下次备份预览"
    subtitle: "现在备份会抓到什么 (还没存). 已存的快照里有什么, 看「快照内容」. 只备份体验层 (编辑器, AI 代理, 桌面, Shell, 软件清单); 驱动, 内核, /etc 这些系统层永远不进备份"
    actions: [
        Button {
            size: "sm"
            text: "重新扫描"
            iconName: "refresh-cw"
            loading: page.store.isBusy("preview")
            onClicked: page.store.preview()
        }
    ]
    Component.onCompleted: if (!store.capture && !store.isBusy("preview")) store.preview()

    readonly property bool running: store.isBusy("preview")
    readonly property var prog: store.previewProgress

    Card {
        Layout.fillWidth: true
        visible: page.running
        title: Fmt.phaseText(page.prog)
        subtitle: Fmt.progressLine(page.prog, b => HxUtil.formatBytes(b))
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.space3
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.space3
                ProgressBar { Layout.fillWidth: true; thickness: 6; value: Fmt.progressValue(page.prog) }
                Button { size: "sm"; text: "停止"; iconName: "square"; onClicked: page.store.cancelPreview() }
            }
            ModuleBars { items: page.prog ? page.prog.items : [] }
        }
    }
    Banner {
        Layout.fillWidth: true
        visible: !page.running && page.store.previewError !== ""
        tone: "error"
        title: "扫描没有完成"
        text: page.store.previewError
        actionText: "重试"
        onAction: page.store.preview()
    }

    Banner {
        Layout.fillWidth: true
        visible: page.hits.length > 0
        tone: "warning"
        title: page.hits.length + " 个文件含密钥, 没有备份"
        text: page.hits.join("\n") + "\n删掉其中的令牌后重新备份, 或在 hako.toml 里给该条目写 secret_scan = false."
    }

    Card {
        Layout.fillWidth: true
        visible: !!page.cap
        title: "总览"
        subtitle: page.cap ? Fmt.baseText(page.cap.base) : ""
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space6
            StatTile { Layout.fillWidth: true; value: String(page.items.length); caption: "条目" }
            StatTile { Layout.fillWidth: true; value: String(Fmt.sum(page.items, "files")); caption: "文件" }
            StatTile {
                Layout.fillWidth: true
                value: HxUtil.formatBytes(Fmt.sum(page.items, "bytes"))
                caption: "总大小"
                tint: Theme.brand
            }
            StatTile {
                Layout.fillWidth: true
                value: String(page.store.changedCount(page.items))
                caption: "比上次有变化"
            }
        }
        ModuleBars { Layout.topMargin: Theme.space2; items: page.items }
    }

    // one card per module: built after the page switch has settled, so the totals above show at once
    Staged {
        stage: 1
        ColumnLayout {
            spacing: Theme.space6
            Repeater {
                model: page.groups
                delegate: Card {
                    id: grp
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 0
                    Collapsible {
                        Layout.fillWidth: true
                        title: Fmt.moduleText(grp.modelData.module)
                        subtitle: grp.modelData.items.length + " 项 · " + grp.modelData.files + " 个文件 · "
                                  + HxUtil.formatBytes(grp.modelData.bytes)
                        iconName: Fmt.moduleIcon(grp.modelData.module)
                        expanded: true
                        trailing: [
                            Badge {
                                visible: grp.modelData.secrets > 0
                                text: grp.modelData.secrets + " 处密钥"
                                tone: "warning"
                            }
                        ]
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            Repeater {
                                model: grp.modelData.items
                                delegate: ItemRow {
                                    required property var modelData
                                    item: modelData
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
