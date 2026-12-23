import QtQuick
import QtQuick.Layouts
import NineS

// A surface: soft vertical light, a hairline border and a bright top edge.
Item {
    id: card
    property real pad: Theme.pad
    property real radius: Theme.radius
    property bool hoverable: false
    property bool glass: false
    property color tint: "transparent"
    property alias hovered: hover.hovered
    default property alias content: inner.data
    signal clicked()
    implicitWidth: inner.implicitWidth + pad * 2
    implicitHeight: inner.implicitHeight + pad * 2

    Rectangle {
        anchors.fill: parent
        anchors.topMargin: 6; anchors.bottomMargin: -5; anchors.leftMargin: 5; anchors.rightMargin: 5
        radius: card.radius
        color: Theme.dark ? "#40000000" : "#0f1b3a6b"
        visible: !card.glass
    }
    Rectangle {
        id: face
        anchors.fill: parent
        radius: card.radius
        border.width: 1
        border.color: card.hoverable && hover.hovered ? Theme.wash(Theme.accent, 0.55) : Theme.line
        gradient: Gradient {
            GradientStop { position: 0; color: card.glass ? Theme.wash(Theme.cardHi, 0.95) : (card.hoverable && hover.hovered ? Theme.cardHi : Theme.dark ? "#162035" : "#ffffff") }
            GradientStop { position: 1; color: card.glass ? Theme.wash(Theme.card, 0.92) : Theme.dark ? "#111a2b" : "#fbfcff" }
        }
        Behavior on border.color { ColorAnimation { duration: Theme.fast } }
        Rectangle { anchors.fill: parent; radius: parent.radius; color: card.tint }
    }
    Rectangle {
        height: 1; y: 1
        anchors { left: parent.left; right: parent.right; leftMargin: card.radius; rightMargin: card.radius }
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 0.5; color: Theme.shine }
            GradientStop { position: 1; color: "transparent" }
        }
    }
    HoverHandler { id: hover; cursorShape: card.hoverable ? Qt.PointingHandCursor : Qt.ArrowCursor }
    TapHandler { enabled: card.hoverable; onTapped: card.clicked() }
    ColumnLayout {
        id: inner
        anchors.fill: parent
        anchors.margins: card.pad
        spacing: 12
    }
}
