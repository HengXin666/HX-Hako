// SnapItemList: a snapshot's items (show --json) in HxUi's DetailList, grouped by module: a faint module row
// (icon, name, item count) and under it one row per item: id, 必装 / secret marks, file count and size.
// Keyboard and selection are DetailList's (Up / Down, type-ahead on the id, focus ring); picking a module row
// picks its first item.
//   SnapItemList { items: snap.items; selectedId: id; onPicked: it => ... }
import QtQuick
import HxUi
import "fmt.js" as Fmt

DetailList {
    id: root
    property var items: []
    property string selectedId: ""
    signal picked(var item)

    readonly property var flat: Fmt.snapshotRows(items)
    multiSelect: false
    resizableColumns: false
    headerColor: Theme.card
    titleTitle: "条目"
    keyRole: "key"
    typeAheadRole: "title"
    columns: [
        { role: "marks", title: "", width: 64 },
        { role: "sizeText", title: "大小", width: 78, align: "right" }
    ]
    model: ListModel { id: rows }

    onFlatChanged: fill()
    Component.onCompleted: fill()
    function fill() {
        rows.clear();
        for (let i = 0; i < flat.length; ++i) {
            const r = flat[i];
            if (r.kind === "group") {
                rows.append({ key: "group:" + r.module, idx: i, dim: true, iconName: Fmt.moduleIcon(r.module),
                              title: Fmt.moduleText(r.module), marks: r.count + " 项", sizeText: Fmt.size(r.bytes) });
            } else {
                const it = r.item, secrets = (it.secret_skipped || []).length;
                rows.append({ key: it.id, idx: i, dim: false, iconName: secrets ? "key" : "file-text", title: it.id,
                              marks: (it.required ? "必装 " : "") + (secrets ? "密钥 " + secrets : ""),
                              sizeText: (it.files || []).length + " · " + Fmt.size(it.bytes) });
            }
        }
        syncSelection();
    }
    onSelectedIdChanged: syncSelection()
    function rowOf(id) {
        for (let i = 0; i < rows.count; ++i) if (rows.get(i).key === id) return i;
        return -1;
    }
    function syncSelection() {
        const i = rowOf(selectedId);
        if (i < 0 || (selection.length === 1 && selection[0] === i)) return;
        setSelection([i]);
        currentIndex = i;
    }
    onSelectionChanged: {
        if (selection.length !== 1) return;
        let i = selection[0];
        while (i < rows.count && rows.get(i).dim) ++i; // a module row: its first item
        if (i >= rows.count) return;
        const r = flat[rows.get(i).idx];
        if (r && r.item && r.item.id !== selectedId) picked(r.item);
    }
}
