import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import NineS

// A surface: soft vertical light, a hairline border and a bright top edge.
// glass with a `backdrop` (an item next to this one, such as a map) shows it through, blurred, like frosted glass.
Item {
    id: card
    property real pad: Theme.pad
    property real radius: Theme.radius
    property bool hoverable: false
    property bool glass: false
    property bool deep: false                            // glass to read long text on: less of what is behind comes through
    property real gap: 12
    property bool flat: false                            // no surface of its own: for use inside another panel
    property Item backdrop: null
    readonly property bool frosted: glass && !!backdrop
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
        visible: !card.glass && !card.flat
    }
    Loader {
        active: card.frosted && card.visible
        anchors.fill: parent
        sourceComponent: Item {
            ShaderEffectSource {
                id: behind
                anchors.fill: parent
                visible: false
                sourceItem: card.backdrop
                sourceRect: Qt.rect(card.x - card.backdrop.x, card.y - card.backdrop.y, card.width, card.height)
                textureSize: Qt.size(Math.ceil(card.width / 2), Math.ceil(card.height / 2))
            }
            Rectangle { id: cut; anchors.fill: parent; radius: card.radius; visible: false; layer.enabled: true }
            MultiEffect { anchors.fill: parent; source: behind; autoPaddingEnabled: false; blurEnabled: true; blur: 1; blurMax: 36; saturation: Theme.dark ? 0.5 : 0.25; maskEnabled: true; maskSource: cut; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
        }
    }
    Rectangle {
        id: face
        visible: !card.flat
        anchors.fill: parent
        radius: card.radius
        border.width: 1
        border.color: card.hoverable && hover.hovered ? Theme.wash(Theme.accent, 0.55) : Theme.line
        gradient: Gradient {
            GradientStop { position: 0; color: card.glass ? Theme.wash(Theme.cardHi, card.frosted ? (card.deep ? 0.86 : 0.62) : 0.95) : (card.hoverable && hover.hovered ? Theme.cardHi : Theme.dark ? "#162035" : "#ffffff") }
            GradientStop { position: 1; color: card.glass ? Theme.wash(Theme.card, card.frosted ? (card.deep ? 0.9 : 0.7) : 0.92) : Theme.dark ? "#111a2b" : "#fbfcff" }
        }
        Behavior on border.color { ColorAnimation { duration: Theme.fast } }
        Rectangle { anchors.fill: parent; radius: parent.radius; color: card.tint }
    }
    Rectangle {
        height: 1; y: 1; visible: !card.flat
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
        spacing: card.gap
    }
}
