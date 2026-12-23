import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// A dialog in the middle of the window. Escape or a click outside closes it.
Popup {
    id: sheet
    property string title
    property string sub
    property real wide: 520
    default property alias content: body.data
    property alias footer: foot.data
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(wide, parent ? parent.width - 60 : wide)
    height: Math.min(implicitHeight, parent ? parent.height - 60 : implicitHeight)
    modal: true
    focus: true
    padding: 26
    onAboutToShow: Theme.sheets++
    onAboutToHide: Theme.sheets--
    enter: Transition { ParallelAnimation { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.medium } NumberAnimation { property: "scale"; from: 0.95; to: 1; duration: Theme.medium; easing.type: Easing.OutCubic } } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.fast } }
    Overlay.modal: Rectangle { color: Theme.dark ? "#80050912" : "#4d203050" }
    background: Rectangle { radius: 24; color: Theme.card; border.color: Theme.line }
    contentItem: ColumnLayout {
        spacing: 18
        Heading { title: sheet.title; sub: sheet.sub; IconBtn { glyph: "\uE711"; tip: "Close"; onClicked: sheet.close() } }
        Scroll {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: body.implicitHeight
            contentHeight: body.implicitHeight
            ColumnLayout { id: body; width: parent.width; spacing: 12 }
        }
        RowLayout { id: foot; visible: children.length > 0; spacing: 10; Layout.fillWidth: true }
    }
}
