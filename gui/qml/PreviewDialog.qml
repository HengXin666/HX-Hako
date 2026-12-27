// PreviewDialog: what `立即备份` would take (capture --dry-run). While it runs: phase, a determinate bar,
// counts and the modules filling in as items finish, with 停止. Then totals, size per module and secret hits;
// a failure shows the error with 重试 instead of a spinner that never ends.
//   PreviewDialog { store: store; onShowAll: ... }  preview.open()
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Dialog {
    id: dlg
    required property Store store
    signal showAll()
    readonly property bool running: store.isBusy("preview")
    readonly property var prog: store.previewProgress
    readonly property string error: running ? "" : store.previewError
    readonly property var cap: running || error !== "" ? null : store.capture
    readonly property var items: cap ? cap.items : []
    readonly property var hits: Fmt.secretHits(items)

    title: "预览备份"
    text: "不会提交, 只列出这次会抓取的内容"
    iconName: "eye"
    dialogWidth: 640

    // ---- running ----
    ColumnLayout {
        Layout.fillWidth: true
        visible: dlg.running
        spacing: Theme.space2
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.space2
            Spinner { running: dlg.running && dlg.visible }
            Text {
                Layout.fillWidth: true
                text: Fmt.phaseText(dlg.prog)
                color: Theme.foreground
                font.pixelSize: Theme.fontBody
                elide: Text.ElideRight
            }
            Text {
                text: Math.round(Fmt.progressValue(dlg.prog) * 100) + "%"
                color: Theme.mutedForeground
                font.pixelSize: Theme.fontSmall
                font.family: Theme.fontMono
            }
        }
        ProgressBar {
            Layout.fillWidth: true
            thickness: 6
            value: Fmt.progressValue(dlg.prog)
        }
        Text {
            Layout.fillWidth: true
            text: Fmt.progressLine(dlg.prog, b => HxUtil.formatBytes(b))
            visible: text !== ""
            color: Theme.mutedForeground
            font.pixelSize: Theme.fontSmall
        }
    }
    ModuleBars {
        visible: dlg.running && !!dlg.prog && dlg.prog.items.length > 0
        items: dlg.prog ? dlg.prog.items : []
    }

    // ---- failed ----
    Banner {
        Layout.fillWidth: true
        visible: dlg.error !== ""
        tone: "error"
        title: "预览没有完成"
        text: dlg.error
        actionText: "重试"
        onAction: dlg.store.preview()
    }

    // ---- done ----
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
    Text {
        Layout.fillWidth: true
        visible: !!dlg.cap && text !== ""
        text: dlg.cap ? Fmt.baseText(dlg.cap.base) + (dlg.prog && dlg.prog.elapsed ? " · 用时 " + dlg.prog.elapsed.toFixed(1) + " 秒" : "") : ""
        color: Theme.mutedForeground
        font.pixelSize: Theme.fontSmall
        wrapMode: Text.Wrap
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
        Button {
            visible: dlg.running
            text: "停止"
            iconName: "square"
            onClicked: dlg.store.cancelPreview()
        },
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
