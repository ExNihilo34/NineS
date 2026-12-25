import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import NineS

// How a trip went, or how it goes: one sentence with the numbers, then the days on a rail. A day that is picked shows its
// own way on the map. Everything here was counted or written down, nothing was made up.
ColumnLayout {
    id: page
    property var app
    property var d: null
    property string day: ""                               // the picked day, empty for the whole trip
    property bool saving: false
    signal picked(string day)
    spacing: 14
    readonly property real most: d ? Math.max(1, ...d.days.map(x => x.miles)) : 1
    readonly property bool some: !!d && (d.miles > 0 || d.notes > 0 || d.seen > 0 || d.usd !== null)
    function strong(text) { return "<font color=\"" + Theme.accent + "\"><b>" + text + "</b></font>" }
    readonly property string sum: {
        if (!d) return ""
        const parts = [strong(Fmt.many(d.days.length, "day"))]
        if (d.miles >= 0.1) parts.push(strong(Fmt.miles(d.miles)) + " miles")
        if (d.seen) parts.push(strong(d.seen) + (d.seen === 1 ? " place" : " places") + " of the plan")
        if (d.notes) parts.push(strong(d.notes) + (d.notes === 1 ? " note" : " notes"))
        if (d.usd !== null) parts.push(strong("$" + Fmt.money(d.usd, 0)) + (d.budget ? " of $" + Fmt.money(d.budget, 0) : ""))
        return parts.length > 1 ? parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1] + (d.over ? "." : ", so far.") : parts[0] + "."
    }

    Spinner { visible: !page.d; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 30 }
    Empty { visible: !!page.d && !page.some; Layout.fillWidth: true; glyph: "\uE81D"; title: "Nothing saved from these days"; text: "The way fills up from your phone, the rest from your notes, costs and ticks in the plan." }
    Text {
        visible: page.some
        text: page.sum
        textFormat: Text.StyledText
        font.family: Theme.display; font.pixelSize: 22; font.weight: Font.Medium; font.letterSpacing: -0.3
        color: Theme.text; wrapMode: Text.WordWrap; lineHeight: 1.12
        Layout.fillWidth: true
        Accessible.role: Accessible.StaticText
        Accessible.name: Shell.plain(page.sum.replace(/<[^>]+>/g, ""))
    }

    ColumnLayout {
        visible: page.some
        Layout.fillWidth: true
        spacing: 0
        Repeater {
            model: page.d ? page.d.days : []
            Rectangle {
                id: row
                required property var modelData
                required property int index
                readonly property bool on: page.day === modelData.date
                readonly property bool bare: modelData.miles < 0.1 && !modelData.seen.length && !modelData.notes.length && !modelData.usd
                Layout.fillWidth: true
                Layout.leftMargin: -12; Layout.rightMargin: -12
                implicitHeight: words.implicitHeight + 22
                radius: 14
                color: on ? Theme.wash(Theme.accent, 0.15) : hot.hovered ? Theme.wash(Theme.accent, 0.07) : "transparent"
                border.width: activeFocus ? 2 : 0; border.color: Theme.accent
                activeFocusOnTab: true
                Keys.onReturnPressed: page.picked(on ? "" : modelData.date)
                Keys.onSpacePressed: page.picked(on ? "" : modelData.date)
                Accessible.role: Accessible.Button
                Accessible.name: modelData.label + (modelData.title ? ", " + modelData.title : "") + (modelData.miles >= 0.1 ? ", " + Fmt.miles(modelData.miles) + " miles" : "")
                HoverHandler { id: hot; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: page.picked(row.on ? "" : row.modelData.date) }
                Rectangle { visible: row.index < page.d.days.length - 1; x: 24; y: 38; width: 2; height: parent.height - 28; color: Theme.line }
                Rectangle {
                    x: 12; y: 12; width: 26; height: 26; radius: 13; color: row.bare ? Theme.inset : Theme.accent2; border.color: row.bare ? Theme.line : "transparent"
                    Txt { anchors.centerIn: parent; text: row.index + 1; font.pixelSize: 12; font.weight: Font.Bold; color: row.bare ? Theme.muted : Theme.ink(Theme.accent2) }
                }
                ColumnLayout {
                    id: words
                    x: 52; y: 11; width: parent.width - 66
                    spacing: 5
                    RowLayout {
                        spacing: 8
                        Txt { text: row.modelData.title || row.modelData.label; font.pixelSize: 16; font.weight: Font.DemiBold; color: row.bare ? Theme.text2 : Theme.text; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                        Txt { visible: row.modelData.usd > 0; text: "$" + Fmt.money(row.modelData.usd); font.pixelSize: 13; color: Theme.text2 }
                    }
                    RowLayout {
                        spacing: 8
                        Txt { visible: row.modelData.title !== ""; text: row.modelData.label; font.pixelSize: 12; font.weight: Font.DemiBold; color: Theme.accent }
                        Rectangle { visible: row.modelData.miles >= 0.1; implicitWidth: Math.max(8, 90 * row.modelData.miles / page.most); implicitHeight: 6; radius: 3; color: Theme.accent2 }
                        Txt { text: row.modelData.miles >= 0.1 ? Fmt.miles(row.modelData.miles) + " miles" : row.bare ? "Nothing saved" : ""; font.pixelSize: 12; soft: true; Layout.fillWidth: true }
                    }
                    Txt {
                        visible: text !== ""
                        text: (row.modelData.seen.length ? row.modelData.seen.map(p => p.name) : row.modelData.stops.slice(0, 4)).join("  ·  ")
                        font.pixelSize: 13; color: Theme.text2; Layout.fillWidth: true; maximumLineCount: row.on ? 6 : 2; elide: Text.ElideRight
                    }
                    Repeater {
                        model: row.on ? row.modelData.notes : row.modelData.notes.slice(0, 1)
                        ColumnLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.topMargin: 3
                            spacing: 2
                            RowLayout {
                                spacing: 8
                                Txt { visible: parent.parent.modelData.title !== ""; text: parent.parent.modelData.title; font.pixelSize: 14; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                                Txt { visible: parent.parent.modelData.rating > 0; text: "★★★★★".slice(0, parent.parent.modelData.rating); color: Theme.warn; font.pixelSize: 12; Accessible.name: parent.parent.modelData.rating + " stars" }
                            }
                            Txt { text: parent.modelData.body; font.pixelSize: 14; Layout.fillWidth: true; maximumLineCount: row.on ? 40 : 2; elide: Text.ElideRight }
                        }
                    }
                    Txt { visible: !row.on && row.modelData.notes.length > 1; text: "and " + Fmt.many(row.modelData.notes.length - 1, "more note"); soft: true; font.pixelSize: 12 }
                }
            }
        }
    }

    RowLayout {
        visible: page.some
        Layout.topMargin: 4
        spacing: 12
        Btn { kind: "primary"; text: "Save as a booklet"; glyph: "\uE74E"; busy: page.saving; enabled: !busy; onClicked: { where.currentFile = Shell.suggestFile(page.d.title + ".pdf"); where.open() } }
        Txt { text: "A PDF with the map, your days and your notes. Booking codes stay out."; soft: true; font.pixelSize: 12; Layout.fillWidth: true }
    }
    Timer { id: soon; property url file; interval: 60; onTriggered: { Shell.saveBook(JSON.stringify(page.d), file); page.saving = false } }     // the button shows first that it works
    FileDialog { id: where; title: "Save the booklet"; fileMode: FileDialog.SaveFile; nameFilters: ["PDF (*.pdf)"]; defaultSuffix: "pdf"; onAccepted: { page.saving = true; soon.file = selectedFile; soon.start() } }
}
