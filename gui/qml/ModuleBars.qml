// ModuleBars: one row per module with its share of the backup as a bar, file count and size.
//   ModuleBars { items: store.capture.items }
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

ColumnLayout {
    id: root
    property var items: []
    readonly property var groups: Fmt.groupItems(items)
    readonly property real total: Math.max(1, Fmt.sum(items, "bytes"))
    spacing: Theme.space3
    Layout.fillWidth: true

    Repeater {
        model: root.groups
        delegate: RowLayout {
            id: row
            required property var modelData
            Layout.fillWidth: true
            spacing: Theme.space3
            Icon { name: Fmt.moduleIcon(row.modelData.module); size: 16; color: Theme.mutedForeground }
            Text {
                text: Fmt.moduleText(row.modelData.module)
                color: Theme.foreground
                font.pixelSize: Theme.fontBody
                Layout.preferredWidth: 96
                elide: Text.ElideRight
            }
            ProgressBar {
                Layout.fillWidth: true
                thickness: 8
                value: Math.max(0.01, row.modelData.bytes / root.total)
                tone: row.modelData.secrets > 0 ? "warning" : "brand"
            }
            Text {
                text: row.modelData.items.length + " 项 · " + row.modelData.files + " 个文件"
                color: Theme.mutedForeground
                font.pixelSize: Theme.fontSmall
                Layout.preferredWidth: 110
                horizontalAlignment: Text.AlignRight
            }
            Text {
                text: HxUtil.formatBytes(row.modelData.bytes)
                color: Theme.foreground
                font.pixelSize: Theme.fontSmall
                font.family: Theme.fontMono
                Layout.preferredWidth: 76
                horizontalAlignment: Text.AlignRight
            }
        }
    }
}
