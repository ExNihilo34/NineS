import QtQuick
import NineS

Text {
    property string glyph
    property real size: 16
    text: glyph
    font.family: Theme.icons
    font.pixelSize: size
    color: Theme.text2
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    textFormat: Text.PlainText
    renderType: Text.CurveRendering             // outlines stay clean at every size and scale
    Accessible.ignored: true
}
