// SnapItemList: a snapshot's items grouped by module (show --json), one selectable row each:
// id, 必装 and secret badges, file count and size.
//   SnapItemList { items: snap.items; selectedId: id; onPicked: it => ... }
import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

ListView {
    id: root
    property var items: []
    property string selectedId: ""
    signal picked(var item)

    clip: true
    boundsBehavior: Flickable.StopAtBounds
    model: Fmt.snapshotRows(items)
    B.ScrollBar.vertical: ScrollBar {}

    delegate: Item {
        id: row
        required property var modelData
        readonly property bool isGroup: modelData.kind === "group"
        readonly property var it: modelData.item || ({})
        readonly property int secretCount: (it.secret_skipped || []).length
        readonly property bool selected: !isGroup && it.id === root.selectedId
        width: ListView.view.width
        height: isGroup ? 34 : 40

        // module header
        RowLayout {
            visible: row.isGroup
            anchors.fill: parent
            anchors.leftMargin: Theme.space1
            anchors.rightMargin: Theme.space3
            anchors.topMargin: Theme.space2
            spacing: Theme.space2
            Icon { name: row.isGroup ? Fmt.moduleIcon(row.modelData.module) : ""; size: 14; color: Theme.mutedForeground }
            Text {
                text: row.isGroup ? Fmt.moduleText(row.modelData.module) : ""
                color: Theme.foreground
                font.pixelSize: Theme.fontSmall
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
            Text {
                text: !row.isGroup ? "" : row.modelData.count + " 项 · " + Fmt.size(row.modelData.bytes)
                color: Theme.textFaint
                font.pixelSize: Theme.fontCaption
            }
        }

        // one item
        Rectangle {
            visible: !row.isGroup
            anchors.fill: parent
            anchors.topMargin: 2
            anchors.bottomMargin: 2
            radius: Theme.radiusMd
            color: row.selected ? Theme.brandSoft : hover.hovered ? Theme.hover : "transparent"
            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: root.picked(row.it) }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.space3
                anchors.rightMargin: Theme.space3
                spacing: Theme.space2
                Text {
                    text: row.it.id || ""
                    color: row.selected ? Theme.brand : Theme.foreground
                    font.pixelSize: Theme.fontSmall
                    font.family: Theme.fontMono
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                Badge { visible: !!row.it.required; text: "必装"; tone: "info" }
                Badge {
                    visible: row.secretCount > 0
                    text: String(row.secretCount)
                    tone: "warning"
                    iconName: "key"
                }
                Text {
                    text: (row.it.files || []).length + " · " + Fmt.size(row.it.bytes)
                    color: Theme.mutedForeground
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontMono
                    horizontalAlignment: Text.AlignRight
                    Layout.preferredWidth: 74
                }
            }
        }
    }
}
