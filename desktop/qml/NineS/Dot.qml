import QtQuick
import NineS

// A status light: "ok", "watch", "problem" or "idle".
Item {
    id: dot
    property string level: "ok"
    property real size: 9
    readonly property color ink: level === "ok" ? Theme.good : level === "watch" ? Theme.warn : level === "problem" ? Theme.bad : Theme.muted
    implicitWidth: size; implicitHeight: size
    Rectangle { anchors.centerIn: parent; width: dot.size * 2; height: width; radius: width / 2; color: Theme.wash(dot.ink, 0.22) }
    Rectangle { anchors.fill: parent; radius: width / 2; color: dot.ink }
}
