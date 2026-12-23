import QtQuick
import QtQuick.Layouts
import NineS

ColumnLayout {
    property string value
    property string label
    property real size: 26
    property color ink: Theme.text
    spacing: 0
    Txt { text: value; color: ink; font.family: Theme.display; font.pixelSize: size; font.weight: Font.DemiBold; font.letterSpacing: -0.4; wrapMode: Text.NoWrap; elide: Text.ElideRight; Layout.fillWidth: true }
    Txt { text: label; soft: true; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.NoWrap; elide: Text.ElideRight }
}
