import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// What is booked for a trip: in the order it happens, or only what matters on one day. A confirmation is pasted, read, and
// checked by the traveler before it is kept.
ColumnLayout {
    id: page
    property var trip: null
    property string day                                    // "" = all of them
    property bool plain: false                             // only the rows, for the first screen
    property var rows: []
    onTripChanged: rows = trip && trip.bookings ? trip.bookings : []
    readonly property var some: day ? rows.filter(b => b.date && b.date <= day && day <= (b.end_date || b.date) && (((b.kind === "stay" || b.kind === "car") && !plain) || b.date === day || b.end_date === day)) : rows
    property bool more: false
    signal changed()
    signal kept(string date)
    signal said(string text, string kind)
    readonly property var looks: ({ flight: ["\uE709", "#6ea8ff"], train: ["\uE7C0", "#41c98a"], bus: ["\uE806", "#41c98a"], ferry: ["\uE7E3", "#4cc9e0"], car: ["\uE804", "#8fa0bd"],
        stay: ["\uE80F", "#9b7bff"], table: ["\uED56", "#ff8f6b"], ticket: ["\uE8EC", "#e3b341"], other: ["\uE8A5", "#8fa0bd"] })
    spacing: 4

    function when(b) {
        const short = d => Qt.formatDate(new Date(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10)), "ddd, MMM d")
        if (b.kind === "stay" && b.end_date) {
            if (day === b.end_date) return "Check out" + (b.until ? " by " + b.until : "")
            if (day && day !== b.date) return "Until " + short(b.end_date)
            const nights = Math.round((new Date(b.end_date) - new Date(b.date)) / 86400000)
            return (day ? "Check in" + (b.at ? " from " + b.at : "") : short(b.date) + " to " + short(b.end_date)) + ", " + Fmt.many(nights, "night")
        }
        const later = b.end_date && b.end_date !== b.date
        return [day || !b.date ? "" : short(b.date), b.at ? b.at + (b.until ? " to " + (later ? short(b.end_date) + " " : "") + b.until : "") : b.until ? "until " + b.until : ""].filter(x => x).join(", ") || (b.date ? "All day" : "No date yet")
    }
    function write(b) { form.start(b ? [b] : [], !b) }

    RowLayout {
        visible: !page.plain
        Heading { title: "Booked"; sub: page.rows.length ? page.day && !page.some.length ? "Nothing booked for this day." : "" : "Paste a confirmation, and it stands on the right day."; Layout.fillWidth: true }
        Btn { small: true; text: "Add"; glyph: "\uE710"; enabled: Api.on && !!page.trip; Accessible.name: "Add a booking"; onClicked: page.write(null) }
    }
    Repeater {
        model: page.more || page.some.length < 5 ? page.some : page.some.slice(0, 3)
        AbstractButton {
            id: row
            required property var modelData
            readonly property var look: page.looks[modelData.kind] || page.looks.other
            Layout.fillWidth: true
            Layout.leftMargin: -10; Layout.rightMargin: -10
            implicitHeight: words.implicitHeight + 18
            text: modelData.what + ": " + modelData.title + ", " + page.when(modelData)
            focusPolicy: Qt.TabFocus
            hoverEnabled: true
            onClicked: if (Api.on) page.write(modelData)
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            background: Rectangle { radius: 14; color: row.hovered ? Theme.wash(Theme.accent, 0.12) : "transparent"; border.width: row.visualFocus ? 2 : 0; border.color: Theme.accent }
            contentItem: Item {
                Rectangle { x: 10; anchors.verticalCenter: parent.verticalCenter; width: 32; height: 32; radius: 10; color: Theme.wash(row.look[1], Theme.dark ? 0.18 : 0.24)
                    Icon { anchors.centerIn: parent; glyph: row.look[0]; size: 15; color: Theme.dark ? row.look[1] : Qt.darker(row.look[1], 1.7) } }
                ColumnLayout {
                    id: words
                    x: 54; width: parent.width - 64 - (code.visible ? code.width + 8 : 0); anchors.verticalCenter: parent.verticalCenter
                    spacing: 1
                    Txt { text: row.modelData.title; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    Txt { text: page.when(row.modelData); color: Theme.accent; font.pixelSize: 13; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    Txt { visible: text !== ""; text: [row.modelData.place, row.modelData.note].filter(x => x).join("  ·  "); soft: true; font.pixelSize: 12; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight }
                }
                Btn { id: code; visible: row.modelData.code !== ""; small: true; anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } text: row.modelData.code; Accessible.name: "Copy the booking code " + row.modelData.code; onClicked: Shell.copy(row.modelData.code, "Code copied") }
            }
        }
    }

    Btn { visible: page.some.length > 4; small: true; kind: "ghost"; text: page.more ? "Show fewer" : "All " + page.some.length + " bookings"; onClicked: page.more = !page.more }

    Sheet {
        id: form
        property var queue: []
        property int count: 1
        property bool pasting: false
        property bool typed: false
        property bool reading: false
        property bool busy: false
        property string kind: "flight"
        property string which
        property string first
        property string last
        title: pasting ? "Add a booking" : which ? "Your booking" : typed ? "Add a booking" : count > 1 ? "Check booking " + (count - queue.length) + " of " + count : "Check it, then keep it"
        sub: pasting ? "Paste the text of a confirmation email. NineS reads it and shows you what it found before anything is kept." : which || typed ? "" : "A language model read this. Compare it once with the confirmation."
        wide: 580
        function start(list, blank) { queue = list.slice(); count = list.length; pasting = blank; typed = false; reading = false; paste.text = ""; if (blank) put({}); else next(); open(); if (blank) paste.edit.forceActiveFocus() }
        function put(b) { which = b.id || ""; kind = b.kind || "flight"; name.text = b.title || ""; first = b.date || ""; last = b.end_date || ""; from.text = b.at || ""; to.text = b.until || ""; place.text = b.place || ""; code.text = b.code || ""; note.text = b.note || "" }
        function next() { const left = queue.slice(); put(left.shift()); queue = left }
        function read() {
            if (reading || paste.text.trim().length < 12) return
            reading = true
            Api.call("booking_read", { id: page.trip.id, text: paste.text }, d => { reading = false; if (!opened) return; queue = d.bookings; count = d.bookings.length; pasting = false; next() }, m => { reading = false; page.said(m, "bad") })
        }
        function save() {
            if (busy) return
            busy = true
            Api.call("booking_save", { id: page.trip.id, booking: { id: which, kind: kind, title: name.text, date: first, end_date: last, time: from.text, end_time: to.text, place: place.text, code: code.text, note: note.text } },
                d => { busy = false; page.rows = d.bookings; page.changed(); if (first) page.kept(first); if (queue.length) next(); else { close(); page.said("Kept", "ok") } }, m => { busy = false; page.said(m, "bad") })
        }
        component Label: Txt { soft: true; font.pixelSize: 13 }

        Area { id: paste; visible: form.pasting; Layout.fillWidth: true; minHeight: 190; maxHeight: 260; placeholder: "Paste it here"; edit.readOnly: form.reading; onSubmitted: form.read() }
        Label { visible: form.pasting; text: "Card numbers are blanked before the text is read."; Layout.fillWidth: true }

        Flow {
            visible: !form.pasting
            Layout.fillWidth: true
            spacing: 7
            Repeater { model: [["flight", "Flight"], ["train", "Train"], ["bus", "Bus"], ["ferry", "Ferry"], ["car", "Car"], ["stay", "Stay"], ["table", "Table"], ["ticket", "Ticket"], ["other", "Other"]]; Chip { required property var modelData; text: modelData[1]; glyph: page.looks[modelData[0]][0]; on: form.kind === modelData[0]; onClicked: form.kind = modelData[0] } }
        }
        Field { id: name; visible: !form.pasting; Layout.fillWidth: true; placeholderText: form.kind === "stay" ? "Name of the hotel" : form.kind === "table" ? "Name of the restaurant" : "Name, like TP 1234 Lisbon to Porto"; onAccepted: form.save() }
        GridLayout {
            visible: !form.pasting
            columns: 2; columnSpacing: 12; rowSpacing: 8
            Label { text: form.kind === "stay" ? "Check in" : "Begins" }
            Label { text: form.kind === "stay" ? "Check out" : "Ends" }
            DateField { Layout.fillWidth: true; Layout.preferredWidth: 1; placeholder: "Day"; value: form.first; from: page.trip ? page.trip.start : ""; onPicked: d => { form.first = d; if (!d || (form.last && form.last < d)) form.last = "" } }
            DateField { Layout.fillWidth: true; Layout.preferredWidth: 1; placeholder: "Same day"; value: form.last; from: form.first; enabled: form.first !== ""; onPicked: d => form.last = d }
            Field { id: from; Layout.fillWidth: true; Layout.preferredWidth: 1; glyph: "\uE823"; placeholderText: "Time, like 2:20 PM"; Accessible.name: "Time it begins" }
            Field { id: to; Layout.fillWidth: true; Layout.preferredWidth: 1; glyph: "\uE823"; placeholderText: "Time"; Accessible.name: "Time it ends" }
        }
        Field { id: place; visible: !form.pasting; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "Address, station or airport" }
        RowLayout {
            visible: !form.pasting
            spacing: 12
            Field { id: code; Layout.preferredWidth: 190; placeholderText: "Booking code" }
            Field { id: note; Layout.fillWidth: true; placeholderText: "Anything else: seat, terminal, breakfast" }
        }
        footer: [
            Btn { visible: form.pasting; text: "Type it in"; onClicked: { form.pasting = false; form.typed = true; form.count = 1; form.queue = []; name.forceActiveFocus() } },
            Btn { visible: form.which !== ""; text: "Take it out"; glyph: "\uE74D"; onClicked: Api.call("booking_remove", { id: page.trip.id, booking: form.which }, d => { page.rows = d.bookings; form.close(); page.changed(); page.gone = form.old() }, m => page.said(m, "bad")) },
            Btn { visible: !form.pasting && form.which === "" && form.queue.length > 0; text: "Skip this one"; onClicked: form.next() },
            Item { Layout.fillWidth: true },
            Btn { visible: form.pasting; kind: "primary"; text: "Read it"; busy: form.reading; enabled: !busy && paste.text.trim().length > 11; onClicked: form.read() },
            Btn { visible: !form.pasting; kind: "primary"; text: "Keep it"; busy: form.busy; enabled: !busy && name.text.trim() !== ""; onClicked: form.save() }
        ]
        function old() { return { kind: kind, title: name.text, date: first, end_date: last, time: from.text, end_time: to.text, place: place.text, code: code.text, note: note.text } }
    }
    property var gone: null
    onGoneChanged: if (gone) undo.restart()
    Timer { id: undo; interval: 12000; onTriggered: page.gone = null }
    RowLayout {
        visible: !!page.gone
        spacing: 8
        Txt { text: page.gone ? page.gone.title + " is out." : ""; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
        Btn { small: true; text: "Bring it back"; onClicked: { const b = page.gone; page.gone = null; Api.call("booking_save", { id: page.trip.id, booking: b }, d => { page.rows = d.bookings; page.changed() }, m => page.said(m, "bad")) } }
    }
}
