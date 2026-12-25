import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// One line in a list that can be opened: an icon, a name, and something short on the right.
AbstractButton {
    id: row
    property string glyph
    property string name
    property string more
    property string under
    property bool on: false
    property color tint: Theme.accent2
    Layout.fillWidth: true
    Layout.leftMargin: -10; Layout.rightMargin: -10
    implicitHeight: under ? 52 : 38
    text: name + (more ? ", " + more : "")
    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle { radius: 11; color: row.on ? Theme.wash(Theme.accent, 0.18) : row.hovered ? Theme.wash(Theme.accent, 0.12) : "transparent"; border.width: row.visualFocus ? 2 : 0; border.color: Theme.accent }
    contentItem: Item {
        Icon { x: 10; anchors.verticalCenter: parent.verticalCenter; glyph: row.glyph; size: 14; color: row.tint }
        Column {
            x: 36; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 52 - side.width
            Txt { width: parent.width; text: row.name; elide: Text.ElideRight; wrapMode: Text.NoWrap }
            Txt { visible: row.under !== ""; width: parent.width; text: row.under; soft: true; font.pixelSize: 12; elide: Text.ElideRight; wrapMode: Text.NoWrap }
        }
        Txt { id: side; anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter } text: row.more; soft: true; font.pixelSize: 13; wrapMode: Text.NoWrap }
    }
}
