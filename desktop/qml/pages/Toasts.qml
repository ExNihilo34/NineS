import QtQuick
import NineS

Column {
    id: toasts
    spacing: 8
    z: 1000
    function show(text, kind) {
        for (let i = 0; i < list.count; i++) if (list.get(i).message === text) list.remove(i--)
        list.append({ message: text, kind: kind || "ok" })
        if (list.count > 3) list.remove(0)
    }
    ListModel { id: list }
    Repeater {
        model: list
        Rectangle {
            id: one
            required property int index
            required property string message
            required property string kind
            anchors.horizontalCenter: parent.horizontalCenter
            width: line.width + 32; height: words.height + 24; radius: 16
            color: Theme.cardHi
            border.color: Theme.wash(kind === "bad" ? Theme.bad : Theme.good, 0.55)
            Accessible.role: Accessible.AlertMessage
            Accessible.name: message
            Row {
                id: line
                anchors.centerIn: parent
                spacing: 11
                Icon { glyph: one.kind === "bad" ? "\uE7BA" : "\uE73E"; color: one.kind === "bad" ? Theme.bad : Theme.good; size: 15; anchors.verticalCenter: parent.verticalCenter }
                Txt { id: words; text: one.message; width: Math.min(implicitWidth, 460); font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
            }
            TapHandler { onTapped: list.remove(one.index) }
            Timer { interval: one.kind === "bad" ? 7000 : 3200; running: true; onTriggered: list.remove(one.index) }
            NumberAnimation on opacity { from: 0; to: 1; duration: Theme.medium }
        }
    }
}
