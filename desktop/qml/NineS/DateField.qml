import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// A date picked from a small calendar. value is "" or "2026-12-31".
AbstractButton {
    id: field
    property string value
    property string placeholder: "Pick a day"
    property bool pastOnly: false
    property string from                                   // the first day that can be picked; the calendar opens there
    signal picked(string iso)
    property var shown: new Date()
    readonly property var date: value ? day(value) : null
    function day(iso) { return new Date(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) }
    function iso(d) { return Qt.formatDate(d, "yyyy-MM-dd") }
    implicitHeight: 42
    implicitWidth: 180
    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    opacity: enabled ? 1 : 0.45
    Accessible.name: placeholder + (value ? ", " + value : "")
    onClicked: { shown = date || (from ? day(from) : new Date()); pop.open() }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
    background: Rectangle { radius: Theme.radiusS; color: Theme.inset; border.width: field.visualFocus || pop.opened ? 2 : 1; border.color: field.visualFocus || pop.opened ? Theme.accent : field.hovered ? Theme.wash(Theme.accent, 0.5) : Theme.line }
    contentItem: Item {
        Icon { x: 14; anchors.verticalCenter: parent.verticalCenter; glyph: "\uE787"; size: 15; color: Theme.muted }
        Txt { x: 40; width: parent.width - 74; anchors.verticalCenter: parent.verticalCenter; text: field.date ? Qt.formatDate(field.date, "ddd, MMM d, yyyy") : field.placeholder; soft: !field.date; elide: Text.ElideRight; wrapMode: Text.NoWrap }
        IconBtn { visible: field.value !== ""; glyph: "\uE711"; tip: "No date"; size: 26; anchors { right: parent.right; rightMargin: 7; verticalCenter: parent.verticalCenter } onClicked: field.picked("") }
    }
    Popup {
        id: pop
        y: field.height + 6
        padding: 14
        width: 300
        background: Rectangle { radius: 16; color: Theme.cardHi; border.color: Theme.line }
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.fast } }
        contentItem: ColumnLayout {
            spacing: 8
            RowLayout {
                IconBtn { glyph: "\uE76B"; tip: "Month before"; size: 30; onClicked: field.shown = new Date(field.shown.getFullYear(), field.shown.getMonth() - 1, 1) }
                Txt { text: Qt.formatDate(field.shown, "MMMM yyyy"); font.weight: Font.DemiBold; horizontalAlignment: Text.AlignHCenter; Layout.fillWidth: true }
                IconBtn { glyph: "\uE76C"; tip: "Month after"; size: 30; onClicked: field.shown = new Date(field.shown.getFullYear(), field.shown.getMonth() + 1, 1) }
            }
            Grid {
                columns: 7
                Layout.alignment: Qt.AlignHCenter
                Repeater { model: ["S", "M", "T", "W", "T", "F", "S"]; Txt { required property string modelData; width: 38; text: modelData; soft: true; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter } }
                Repeater {
                    model: 42
                    AbstractButton {
                        required property int index
                        readonly property var day: new Date(field.shown.getFullYear(), field.shown.getMonth(), 1 + index - new Date(field.shown.getFullYear(), field.shown.getMonth(), 1).getDay())
                        readonly property bool inMonth: day.getMonth() === field.shown.getMonth()
                        readonly property bool chosen: field.iso(day) === field.value
                        readonly property bool today: field.iso(day) === field.iso(new Date())
                        enabled: (!field.pastOnly || day <= new Date()) && (!field.from || field.iso(day) >= field.from)
                        width: 38; height: 34
                        focusPolicy: Qt.TabFocus
                        hoverEnabled: true
                        Accessible.name: Qt.formatDate(day, "MMMM d")
                        onClicked: { field.picked(field.iso(day)); pop.close() }
                        background: Rectangle { anchors.centerIn: parent; width: 32; height: 32; radius: 16; color: parent.chosen ? Theme.accent : parent.hovered ? Theme.wash(Theme.accent, 0.2) : "transparent"; border.width: parent.today || parent.visualFocus ? 1 : 0; border.color: Theme.accent }
                        contentItem: Text { text: parent.day.getDate(); horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.family: Theme.body; font.pixelSize: 13; opacity: parent.enabled ? (parent.inMonth ? 1 : 0.4) : 0.2; color: parent.chosen ? Theme.accentInk : Theme.text }
                    }
                }
            }
        }
    }
}
