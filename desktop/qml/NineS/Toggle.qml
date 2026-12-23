import QtQuick
import QtQuick.Controls.Basic
import NineS

// Shows `on`; a click only asks (flipped), so it never shows a state NineS did not accept.
AbstractButton {
    id: t
    property bool on: false
    property string name
    signal flipped(bool to)
    implicitWidth: 46
    implicitHeight: 26
    focusPolicy: Qt.TabFocus
    Accessible.role: Accessible.CheckBox
    Accessible.name: name
    Accessible.checked: on
    onClicked: flipped(!on)
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        radius: height / 2
        color: t.on ? Theme.accent : Theme.inset
        border.width: t.visualFocus ? 2 : 1
        border.color: t.visualFocus ? Theme.accent2 : t.on ? Theme.accent : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.medium } }
        Rectangle {
            width: 18; height: 18; radius: 9; y: 4
            x: t.on ? parent.width - 22 : 4
            color: t.on ? Theme.accentInk : Theme.muted
            Behavior on x { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutBack } }
        }
    }
}
