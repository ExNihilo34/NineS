import QtQuick
import NineS

Row {
    id: stars
    property int value: 0
    property bool editable: false
    property real size: 15
    signal picked(int n)
    spacing: 3
    Repeater {
        model: 5
        Icon {
            required property int index
            glyph: index < stars.value ? "\uE735" : "\uE734"
            size: stars.size
            color: index < stars.value ? Theme.warn : Theme.muted
            TapHandler { enabled: stars.editable; onTapped: stars.picked(stars.value === parent.index + 1 ? 0 : parent.index + 1) }
            HoverHandler { enabled: stars.editable; cursorShape: Qt.PointingHandCursor }
        }
    }
}
