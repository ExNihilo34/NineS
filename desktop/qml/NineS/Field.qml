import QtQuick
import QtQuick.Controls.Basic
import NineS

TextField {
    id: field
    property string glyph
    property bool clearable: true
    implicitHeight: 42
    implicitWidth: 220
    leftPadding: glyph ? 40 : 15
    rightPadding: clearable && text ? 36 : 15
    font.family: Theme.body
    font.pixelSize: 14
    color: Theme.text
    placeholderTextColor: Theme.muted
    selectionColor: Theme.accent
    selectedTextColor: Theme.accentInk
    selectByMouse: true
    Accessible.name: placeholderText
    background: Rectangle {
        radius: Theme.radiusS
        color: Theme.inset
        border.width: field.activeFocus ? 2 : 1
        border.color: field.activeFocus ? Theme.accent : field.hovered ? Theme.wash(Theme.accent, 0.5) : Theme.line
        Behavior on border.color { ColorAnimation { duration: Theme.fast } }
    }
    Icon { visible: field.glyph !== ""; glyph: field.glyph; x: 14; anchors.verticalCenter: parent.verticalCenter; size: 15; color: field.activeFocus ? Theme.accent : Theme.muted }
    IconBtn { visible: field.clearable && field.text !== "" && field.enabled; glyph: "\uE711"; tip: "Clear"; size: 26; focusPolicy: Qt.NoFocus; anchors { right: parent.right; rightMargin: 7; verticalCenter: parent.verticalCenter } onClicked: { field.clear(); field.forceActiveFocus() } }
}
