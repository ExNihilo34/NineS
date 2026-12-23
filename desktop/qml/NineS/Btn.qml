import QtQuick
import QtQuick.Controls.Basic
import NineS

// kind: "primary", "quiet" (default), "ghost" or "danger". busy shows a spinner and blocks clicks.
AbstractButton {
    id: btn
    property string kind: "quiet"
    property string glyph
    property bool busy: false
    property bool small: false
    readonly property color ink: kind === "primary" ? Theme.accentInk : kind === "danger" ? Theme.bad : kind === "ghost" ? Theme.accent : Theme.text
    enabled: !busy
    opacity: enabled || busy ? 1 : 0.45
    implicitHeight: small ? 32 : 40
    implicitWidth: row.implicitWidth + (small ? 24 : 34)
    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    font.family: Theme.body
    font.pixelSize: small ? 13 : 14
    font.weight: Font.DemiBold
    scale: down ? 0.97 : 1
    Behavior on scale { NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle {
        radius: height / 2
        color: btn.kind === "primary" ? "transparent" : btn.kind === "ghost" ? Theme.wash(Theme.accent, btn.hovered ? 0.14 : 0)
             : btn.kind === "danger" ? Theme.wash(Theme.bad, btn.hovered ? 0.2 : 0.1) : btn.hovered ? Theme.cardHi : Theme.inset
        border.width: btn.kind === "quiet" ? 1 : 0
        border.color: btn.hovered ? Theme.wash(Theme.accent, 0.6) : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.fast } }
        Rectangle {
            visible: btn.kind === "primary"
            anchors.fill: parent
            radius: parent.radius
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: btn.hovered ? Qt.lighter(Theme.accent, 1.1) : Theme.accent }
                GradientStop { position: 1; color: btn.hovered ? Qt.lighter(Theme.accent2, 1.1) : Theme.accent2 }
            }
        }
        Rectangle { anchors.fill: parent; anchors.margins: -3; radius: height / 2; color: "transparent"; border.width: 2; border.color: Theme.accent; visible: btn.visualFocus }
    }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 8
            Spinner { visible: btn.busy; size: 15; color: btn.ink; anchors.verticalCenter: parent.verticalCenter }
            Icon { visible: btn.glyph !== "" && !btn.busy; glyph: btn.glyph; size: btn.small ? 13 : 15; color: btn.ink; anchors.verticalCenter: parent.verticalCenter }
            Text { visible: btn.text !== ""; text: btn.text; font: btn.font; color: btn.ink; textFormat: Text.PlainText; anchors.verticalCenter: parent.verticalCenter }
        }
    }
}
