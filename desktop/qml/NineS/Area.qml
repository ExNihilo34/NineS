import QtQuick
import QtQuick.Controls.Basic
import NineS

// A text box that grows with its text up to maxHeight.
ScrollView {
    id: area
    property alias text: edit.text
    property alias placeholder: edit.placeholderText
    property alias edit: edit
    property real minHeight: 84
    property real maxHeight: 260
    property bool bare: false
    signal submitted()
    implicitHeight: Math.min(maxHeight, Math.max(minHeight, edit.implicitHeight))
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    TextArea {
        id: edit
        wrapMode: TextEdit.Wrap
        font.family: Theme.body
        font.pixelSize: 15
        color: Theme.text
        placeholderTextColor: Theme.muted
        selectionColor: Theme.accent
        selectedTextColor: Theme.accentInk
        selectByMouse: true
        leftPadding: 14; rightPadding: 14; topPadding: 11; bottomPadding: 11
        Accessible.name: placeholderText
        // Tab leaves the box, as everywhere else in Windows.
        Keys.onTabPressed: nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
        Keys.onBacktabPressed: nextItemInFocusChain(false).forceActiveFocus(Qt.BacktabFocusReason)
        background: Rectangle {
            visible: !area.bare
            radius: Theme.radiusS
            color: Theme.inset
            border.width: edit.activeFocus ? 2 : 1
            border.color: edit.activeFocus ? Theme.accent : Theme.line
        }
        Keys.onPressed: e => {
            if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && (area.bare ? !(e.modifiers & Qt.ShiftModifier) : (e.modifiers & Qt.ControlModifier))) {
                e.accepted = true
                area.submitted()
            }
        }
    }
}
