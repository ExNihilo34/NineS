import QtQuick
import QtQuick.Controls.Basic
import NineS

// options: [{key, label}]; the highlight slides to the chosen one.
Rectangle {
    id: seg
    property var options: []
    property var value
    signal picked(var key)
    implicitHeight: 36
    implicitWidth: row.implicitWidth + 6
    radius: height / 2
    color: Theme.inset
    border.color: Theme.line
    readonly property int index: Math.max(0, options.findIndex(o => o.key === value))
    Rectangle {
        readonly property Item target: rep.count > seg.index ? rep.itemAt(seg.index) : null
        x: 3 + (target ? target.x : 0); y: 3
        width: target ? target.width : 0
        height: parent.height - 6
        radius: height / 2
        gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.wash(Theme.accent, 0.95) } GradientStop { position: 1; color: Theme.wash(Theme.accent2, 0.95) } }
        Behavior on x { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
        Behavior on width { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
    }
    Row {
        id: row
        x: 3; y: 3
        Repeater {
            id: rep
            model: seg.options
            AbstractButton {
                required property var modelData
                required property int index
                height: seg.height - 6
                width: label.implicitWidth + 26
                focusPolicy: Qt.TabFocus
                text: modelData.label
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                onClicked: seg.picked(modelData.key)
                background: Rectangle { color: "transparent"; radius: height / 2; border.width: parent.visualFocus ? 2 : 0; border.color: Theme.accent }
                contentItem: Text { id: label; text: parent.modelData.label; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.family: Theme.body; font.pixelSize: 13; font.weight: Font.DemiBold; color: parent.index === seg.index ? Theme.accentInk : Theme.text2 }
            }
        }
    }
}
