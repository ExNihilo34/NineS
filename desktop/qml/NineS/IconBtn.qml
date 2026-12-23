import QtQuick
import QtQuick.Controls.Basic
import NineS

// A round button with only an icon; `tip` is its name (shown on hover, read by screen readers).
AbstractButton {
    id: btn
    property string glyph
    property string tip
    property real size: 34
    property color ink: Theme.text2
    property bool solid: false
    implicitWidth: size
    implicitHeight: size
    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    opacity: enabled ? 1 : 0.4
    Accessible.name: tip
    scale: down ? 0.92 : 1
    Behavior on scale { NumberAnimation { duration: Theme.fast } }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        radius: width / 2
        color: btn.hovered ? Theme.wash(Theme.accent, 0.18) : btn.solid ? Theme.wash(Theme.card, 0.92) : "transparent"
        border.width: btn.solid || btn.visualFocus ? 1 : 0
        border.color: btn.visualFocus ? Theme.accent : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    contentItem: Icon { glyph: btn.glyph; size: btn.size * 0.45; color: btn.hovered ? Theme.accent : btn.ink }
    ToolTip {
        visible: btn.hovered && btn.tip !== ""
        delay: 500
        padding: 8
        contentItem: Txt { text: btn.tip; font.pixelSize: 12; wrapMode: Text.NoWrap }
        background: Rectangle { color: Theme.cardHi; radius: 8; border.color: Theme.line }
    }
}
