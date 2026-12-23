import QtQuick
import QtQuick.Layouts
import NineS

ColumnLayout {
    property string glyph: "\uE946"
    property string title
    property string text
    default property alias extra: slot.data
    spacing: 8
    Rectangle {
        Layout.alignment: Qt.AlignHCenter
        width: 62; height: 62; radius: 31
        color: Theme.wash(Theme.accent, 0.13)
        Icon { anchors.centerIn: parent; glyph: parent.parent.glyph; size: 25; color: Theme.accent }
    }
    Txt { text: parent.title; font.family: Theme.display; font.pixelSize: 17; font.weight: Font.DemiBold; horizontalAlignment: Text.AlignHCenter; Layout.fillWidth: true; Layout.topMargin: 6 }
    Txt { visible: text !== ""; text: parent.text; soft: true; horizontalAlignment: Text.AlignHCenter; Layout.fillWidth: true; Layout.maximumWidth: 420; Layout.alignment: Qt.AlignHCenter }
    RowLayout { id: slot; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 8; spacing: 10 }
}
