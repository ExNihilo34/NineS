import QtQuick
import QtQuick.Controls.Basic
import NineS

// The one scroll bar: a thin line, wider and brighter under the mouse, not there when everything fits.
ScrollBar {
    id: bar
    readonly property bool lively: hovered || pressed
    width: 10
    visible: size < 0.995
    minimumSize: 0.08
    padding: 2
    background: null
    contentItem: Item {
        implicitWidth: 6
        Rectangle {
            anchors.right: parent.right
            height: parent.height
            width: bar.lively ? 6 : 3
            radius: width / 2
            color: Theme.wash(Theme.muted, bar.pressed ? 0.85 : bar.hovered ? 0.65 : bar.active ? 0.5 : 0.28)
            Behavior on width { NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
            Behavior on color { ColorAnimation { duration: Theme.fast } }
        }
    }
}
