import QtQuick
import QtQuick.Layouts
import NineS

// A section title with an optional small line under it and room for buttons on the right.
RowLayout {
    property string title
    property string sub
    property string icon
    property bool big: false
    default property alias extra: right.data
    spacing: 10
    Layout.fillWidth: true
    Icon { visible: icon !== ""; glyph: icon; size: 17; color: Theme.accent; Layout.alignment: Qt.AlignVCenter }
    ColumnLayout {
        spacing: 1
        Layout.fillWidth: true
        Txt { text: title; font.family: Theme.display; font.pixelSize: big ? 30 : 16; font.weight: Font.DemiBold; font.letterSpacing: big ? -0.5 : 0; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap; Accessible.role: Accessible.Heading; Accessible.name: title }
        Txt { visible: sub !== ""; text: sub; soft: true; font.pixelSize: big ? 14 : 12; Layout.fillWidth: true }
    }
    RowLayout { id: right; spacing: 8; Layout.alignment: Qt.AlignVCenter }
}
