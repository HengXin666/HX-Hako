// SnapshotStrip: snapshots as dots on a time line, oldest left. Colour = state (good green, suspect red,
// candidate hollow ring, plain faint). Click a dot to pick it; one selection ring springs from dot to dot.
//   SnapshotStrip { snapshots: store.history; selectedSha: sha; onPicked: sha => ... }
// Keyboard: Tab focus (focus ring), Left / Right pick the neighbour, Home / End the oldest / newest.
// Motion: Theme springs (SpringBehavior), off under reduced motion; nothing moves while idle.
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
    readonly property int selIndex: shown.findIndex(s => s.sha === selectedSha)
    readonly property real cellWidth: shown.length ? width / shown.length : 0
    implicitHeight: 74
    Layout.fillWidth: true
    activeFocusOnTab: shown.length > 0

    function dotColor(s) {
        return s === "good" ? Theme.success : s === "suspect" ? Theme.destructive
             : s === "candidate" ? Theme.card : Theme.textFaint;
    }
    function step(d) {
        if (!shown.length) return;
        const i = selIndex < 0 ? (d > 0 ? 0 : shown.length - 1) : Math.max(0, Math.min(shown.length - 1, selIndex + d));
        picked(shown[i].sha);
    }
    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)
    Keys.onPressed: e => {
        if (e.key === Qt.Key_Home && shown.length) { picked(shown[0].sha); e.accepted = true; }
        else if (e.key === Qt.Key_End && shown.length) { picked(shown[shown.length - 1].sha); e.accepted = true; }
    }

    FocusRing { shown: root.activeFocus; radius: Theme.radiusLg }

    // the time line behind the dots
    Rectangle {
        x: 0; width: parent.width
        y: 30; height: 2
        radius: 1
        color: Theme.border
    }

    // the selection ring: one item that springs to the picked dot
    Rectangle {
        visible: root.selIndex >= 0
        x: root.selIndex * root.cellWidth + (root.cellWidth - width) / 2
        y: 31 - height / 2
        width: 26; height: 26
        radius: Theme.radiusFull
        color: "transparent"
        border.width: 2
        border.color: Theme.focusRing
        SpringBehavior on x { preset: Theme.springSnappy }
    }

    Row {
        anchors.fill: parent
        Repeater {
            model: root.shown
            delegate: Item {
                id: cell
                required property var modelData
                readonly property bool sel: modelData.sha === root.selectedSha
                width: root.cellWidth
                height: root.height

                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 0
                    text: Fmt.when(cell.modelData.date).split(" ")[0]
                    color: cell.sel ? Theme.textPrimary : Theme.textSecondary
                    font.pixelSize: Theme.fontCaption
                    font.weight: cell.sel ? Font.DemiBold : Font.Normal
                }
                Rectangle {
                    id: dot
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 31 - height / 2
                    width: 16
                    height: width
                    radius: Theme.radiusFull
                    scale: hover.hovered ? 1.15 : 1
                    color: root.dotColor(cell.modelData.state)
                    border.width: cell.modelData.state === "candidate" ? 3 : 0
                    border.color: Theme.textSecondary
                    SpringBehavior on scale { preset: Theme.springBouncy }
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 46
                    text: Fmt.stateText(cell.modelData.state)
                    color: cell.modelData.state === "suspect" ? Theme.destructive
                         : cell.modelData.state === "good" ? Theme.success : Theme.textSecondary
                    font.pixelSize: Theme.fontCaption
                }
                HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: root.picked(cell.modelData.sha) }
            }
        }
    }
}
