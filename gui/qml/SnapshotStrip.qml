// SnapshotStrip: snapshots as dots on a time line, oldest left. Colour = state (good green, suspect red,
// candidate hollow ring, plain faint). Click a dot to pick it.
//   SnapshotStrip { snapshots: store.history; selectedSha: sha; onPicked: sha => ... }
import QtQuick
import QtQuick.Layouts
import HxUi
import "fmt.js" as Fmt

Item {
    id: root
    property var snapshots: []          // newest first, as history --json
    property string selectedSha: ""
    property int maxCount: 14
    signal picked(string sha)

    readonly property var shown: snapshots.slice(0, maxCount).reverse()
    implicitHeight: 74
    Layout.fillWidth: true

    function dotColor(s) {
        return s === "good" ? Theme.success : s === "suspect" ? Theme.destructive
             : s === "candidate" ? Theme.card : Theme.textFaint;
    }

    // the time line behind the dots
    Rectangle {
        x: 0; width: parent.width
        y: 30; height: 2
        radius: 1
        color: Theme.border
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        Repeater {
            model: root.shown
            delegate: Item {
                id: cell
                required property var modelData
                readonly property bool sel: modelData.sha === root.selectedSha
                Layout.fillWidth: true
                Layout.fillHeight: true

                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 0
                    text: Fmt.when(cell.modelData.date).split(" ")[0]
                    color: cell.sel ? Theme.foreground : Theme.mutedForeground
                    font.pixelSize: Theme.fontCaption
                    font.weight: cell.sel ? Font.DemiBold : Font.Normal
                }
                // selection ring
                Rectangle {
                    anchors.horizontalCenter: dot.horizontalCenter
                    anchors.verticalCenter: dot.verticalCenter
                    width: 26; height: 26
                    radius: Theme.radiusFull
                    color: "transparent"
                    border.width: 2
                    border.color: Theme.ring
                    visible: cell.sel
                }
                Rectangle {
                    id: dot
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 31 - height / 2
                    width: ma.containsMouse ? 18 : 16
                    height: width
                    radius: Theme.radiusFull
                    color: root.dotColor(cell.modelData.state)
                    border.width: cell.modelData.state === "candidate" ? 3 : 0
                    border.color: Theme.mutedForeground
                    Behavior on width { NumberAnimation { duration: Theme.reducedMotion ? 0 : Theme.durFast } }
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 46
                    text: Fmt.stateText(cell.modelData.state)
                    color: cell.modelData.state === "suspect" ? Theme.destructive
                         : cell.modelData.state === "good" ? Theme.success : Theme.mutedForeground
                    font.pixelSize: Theme.fontCaption
                }
                MouseArea {
                    id: ma
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.picked(cell.modelData.sha)
                }
            }
        }
    }
}
