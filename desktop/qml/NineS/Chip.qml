import QtQuick
import QtQuick.Controls.Basic
import NineS

AbstractButton {
    id: chip
    property bool on: false
    property string glyph
    property int number: 0                                // the same number as its pin on the map
    property bool removable: false
    signal removed()
    implicitHeight: 33
    implicitWidth: row.implicitWidth + 26
    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        radius: height / 2
        color: chip.on ? Theme.wash(Theme.accent, 0.22) : chip.hovered ? Theme.cardHi : Theme.inset
        border.width: chip.visualFocus ? 2 : 1
        border.color: chip.on || chip.visualFocus ? Theme.wash(Theme.accent, 0.7) : chip.hovered ? Theme.wash(Theme.accent, 0.35) : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 7
            Rectangle { visible: chip.number > 0; width: 19; height: 19; radius: 10; color: Theme.accent2; anchors.verticalCenter: parent.verticalCenter; Txt { anchors.centerIn: parent; text: chip.number; font.pixelSize: 11; font.weight: Font.Bold; color: Theme.ink(Theme.accent2) } }
            Icon { visible: chip.glyph !== ""; glyph: chip.glyph; size: 13; color: chip.on ? Theme.accent : Theme.muted; anchors.verticalCenter: parent.verticalCenter }
            Text { text: chip.text; font.family: Theme.body; font.pixelSize: 13; font.weight: chip.on ? Font.DemiBold : Font.Medium; color: chip.on ? Theme.accent : Theme.text2; textFormat: Text.PlainText; anchors.verticalCenter: parent.verticalCenter }
            IconBtn { visible: chip.removable; glyph: "\uE711"; tip: "Remove"; size: 20; anchors.verticalCenter: parent.verticalCenter; onClicked: chip.removed() }
        }
    }
}
