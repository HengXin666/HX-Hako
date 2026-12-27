// PreviewDialog: what `立即备份` would take (capture --dry-run): totals, size per module, secret hits,
// and the item list.
//   PreviewDialog { store: store; onShowAll: ... }  preview.open()
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Dialog {
    id: dlg
    required property Store store
    signal showAll()
    readonly property var cap: store.capture
    readonly property var items: cap ? cap.items : []
    readonly property var hits: Fmt.secretHits(items)

    title: "预览备份"
    text: "不会提交, 只列出这次会抓取的内容"
    iconName: "eye"
    dialogWidth: 640

    RowLayout {
        Layout.fillWidth: true
        visible: !dlg.cap
        spacing: Theme.space2
        Spinner { running: !dlg.cap && dlg.visible }
        Text { text: "正在扫描…"; color: Theme.mutedForeground; font.pixelSize: Theme.fontBody }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: !!dlg.cap
        spacing: Theme.space6
        StatTile { value: String(dlg.items.length); caption: "条目" }
        StatTile { value: String(dlg.store.changedCount(dlg.items)); caption: "有变化"; tint: Theme.brand }
        StatTile { value: HxUtil.formatBytes(Fmt.sum(dlg.items, "bytes")); caption: "总大小" }
        StatTile {
            value: String(dlg.hits.length)
            caption: "密钥命中"
            tint: dlg.hits.length ? Theme.warning : Theme.foreground
        }
    }
    Banner {
        Layout.fillWidth: true
        visible: dlg.hits.length > 0
        tone: "warning"
        title: "这些文件含密钥, 没有备份"
        text: dlg.hits.join("\n")
    }
    ModuleBars { visible: !!dlg.cap; items: dlg.items }

    buttons: [
        Button { text: "关闭"; onClicked: dlg.close() },
        Button {
            text: "查看每一项"
            iconName: "list"
            enabled: !!dlg.cap
            onClicked: { dlg.close(); dlg.showAll(); }
        },
        Button {
            kind: "primary"
            text: "立即备份"
            iconName: "save"
            enabled: !!dlg.cap && !dlg.store.isBusy("backup")
            onClicked: { dlg.close(); dlg.store.backupNow(); }
        }
    ]
}
