import QtQuick
import NineS

// NineS's own writing, nicely set. Text can be selected and links open in the default program.
TextEdit {
    id: rich
    property string source
    property real size: 15
    textFormat: TextEdit.RichText
    text: Shell.html(source, String(Theme.accent), String(Theme.muted), String(Theme.code))
    readOnly: true
    selectByMouse: true
    activeFocusOnTab: false
    wrapMode: TextEdit.Wrap
    font.family: Theme.body
    font.pixelSize: size
    color: Theme.text
    selectionColor: Theme.wash(Theme.accent, 0.45)
    selectedTextColor: Theme.text
    Accessible.role: Accessible.StaticText
    Accessible.name: Shell.plain(source)
    onLinkActivated: url => Shell.openLink(url)
    HoverHandler { cursorShape: rich.hoveredLink ? Qt.PointingHandCursor : Qt.IBeamCursor }
}
