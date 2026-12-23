import QtQuick
import NineS

Text {
    property bool soft: false
    color: soft ? Theme.muted : Theme.text
    font.family: Theme.body
    font.pixelSize: 14
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
    lineHeight: 1.18
}
