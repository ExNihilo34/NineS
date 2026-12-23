import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic
import NineS

Item {
    id: page
    property var app
    property var d: null
    property string show: "words"
    property string find: ""
    property bool writing: false
    property string job
    property string made: ""
    property string madeTitle: ""
    property var toSave: null
    readonly property var rows: {
        if (!d) return []
        const q = find.trim().toLowerCase()
        const items = show === "stops" ? d.stops.map(s => ({ kind: "stop", at: s.arrived, s: s })) : d.entries.map(e => ({ kind: "entry", at: e.at, e: e }))
        const hit = items.filter(i => !q || JSON.stringify(i.s || [i.e.title, i.e.body, i.e.place, i.e.country]).toLowerCase().includes(q))
        let last = ""
        return hit.map(i => { const m = Fmt.month(i.at); const head = m !== last ? m : ""; last = m; return Object.assign({ head: head }, i) })
    }
    function receive(q) { if (q.write) compose.open(); if (q.show) show = q.show }
    function shown() { load() }
    Component.onCompleted: load()
    function load() { Api.call("journal", { days: 3650 }, got => d = got) }
    function make(action, params, title) {
        writing = true; job = action; made = ""; madeTitle = title; result.open()
        Api.call(action, params, got => { writing = false; made = got.text; load() }, m => { writing = false; result.close(); app.toast(m, "bad") })
    }

    ColumnLayout {
        anchors { fill: parent; margins: 28; topMargin: 24; bottomMargin: 0 }
        spacing: 16
        Heading {
            big: true; title: "Journal"; sub: page.d ? Fmt.many(page.d.entries.length, "entry").replace("entrys", "entries") + " and " + Fmt.many(page.d.stops.length, "stop") + " so far" : ""
            Btn { text: "Let NineS write"; glyph: "\uE8D2"; enabled: Api.on; onClicked: menu.open()
                Popup {
                    id: menu
                    y: parent.height + 8; x: parent.width - width; width: 330; padding: 8
                    background: Rectangle { radius: 16; color: Theme.cardHi; border.color: Theme.line }
                    contentItem: Column {
                        Repeater {
                            model: [["Digest of today", "Saved to the journal", "digest", { days: 1 }], ["Digest of the last week", "Saved to the journal", "digest", { days: 7 }], ["Tonight's recap", "The places you stopped at today", "recap", { hours: 18 }], ["Story of the last week", "A travelogue, told like a story", "story", { days: 7 }], ["Story of the last month", "A longer one", "story", { days: 30 }]]
                            AbstractButton {
                                required property var modelData
                                width: 314; height: 54; hoverEnabled: true; focusPolicy: Qt.TabFocus; text: modelData[0]
                                onClicked: { menu.close(); page.make(modelData[2], modelData[3], modelData[0]) }
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                background: Rectangle { radius: 11; color: parent.hovered || parent.visualFocus ? Theme.wash(Theme.accent, 0.14) : "transparent" }
                                contentItem: Column { leftPadding: 10; topPadding: 6; Txt { text: modelData[0]; font.weight: Font.DemiBold } Txt { text: modelData[1]; soft: true; font.pixelSize: 12 } }
                            }
                        }
                    }
                }
            }
            Btn { text: "Export"; glyph: "\uE74E"; enabled: Api.on && !!page.d && page.d.entries.length > 0; onClicked: { busy = true; Api.call("export", { days: 3650 }, got => { busy = false; page.toSave = got.files; saver.currentFile = Shell.suggestFile(got.files[0].name); saver.open() }, m => { busy = false; page.app.toast(m, "bad") }) } }
            Btn { kind: "primary"; text: "Write"; glyph: "\uE70F"; enabled: Api.on; onClicked: compose.open() }
        }
        RowLayout {
            spacing: 12
            Segmented { options: [{ key: "words", label: "Entries" }, { key: "stops", label: "Places you stayed" }, { key: "photos", label: "Photos" }, { key: "look", label: "Looking back" }]; value: page.show; onPicked: k => page.show = k }
            Item { Layout.fillWidth: true }
            Segmented { visible: page.show === "look"; options: [{ key: 30, label: "Month" }, { key: 90, label: "3 months" }, { key: 365, label: "Year" }, { key: 3650, label: "All" }]; value: back.days; onPicked: k => back.days = k }
            Field { visible: page.show === "words" || page.show === "stops"; glyph: "\uE721"; placeholderText: "Find a place or a word"; Layout.preferredWidth: 280; onTextChanged: page.find = text }
        }
        Photos { id: photos; app: page.app; visible: page.show === "photos"; Layout.fillWidth: true; Layout.fillHeight: true }
        LookBack { id: back; app: page.app; visible: page.show === "look"; Layout.fillWidth: true; Layout.fillHeight: true }
        ListView {
            id: list
            visible: page.show === "words" || page.show === "stops"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: page.rows
            bottomMargin: 30
            readonly property Item keyed: Window.activeFocusItem          // Tab: the list follows
            onKeyedChanged: {
                let up = keyed
                while (up && up.parent !== contentItem) up = up.parent
                if (!up) return
                const y = keyed.mapToItem(list, 0, 0).y
                if (y < 10 || y + keyed.height > height - 10) positionViewAtIndex(indexAt(5, up.y + up.height / 2), up.height > height ? ListView.End : ListView.Contain)
            }
            cacheBuffer: 1500
            ScrollBar.vertical: ScrollBar { width: 10; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Theme.wash(Theme.muted, 0.4) } background: null }
            delegate: Item {
                id: row
                required property var modelData
                readonly property var e: modelData.e || null
                readonly property var s: modelData.s || null
                property bool wide: false
                width: list.width - 14
                height: (modelData.head ? 50 : 0) + (e ? card.height + 16 : 62)
                Txt { visible: row.modelData.head !== ""; text: row.modelData.head; font.family: Theme.display; font.pixelSize: 18; font.weight: Font.DemiBold; y: 10 }
                // the line of time
                Rectangle { x: 88; y: row.modelData.head ? 50 : 0; width: 2; height: parent.height - y; color: Theme.lineSoft }
                Item {
                    y: row.modelData.head ? 50 : 0
                    width: parent.width
                    Txt { y: 14; width: 74; horizontalAlignment: Text.AlignRight; text: Qt.formatDate(Fmt.when(row.modelData.at), "ddd d"); font.weight: Font.DemiBold; font.pixelSize: 13 }
                    Txt { y: 33; width: 74; horizontalAlignment: Text.AlignRight; text: Fmt.time(row.modelData.at); soft: true; font.pixelSize: 12 }
                    Rectangle { x: 83; y: 18; width: 12; height: 12; radius: 6; color: Theme.bg; border.width: 3; border.color: row.s ? Theme.accent2 : Theme.accent }
                    Card {
                        id: card
                        visible: !!row.e
                        x: 112; width: Math.min(parent.width - 112, 940)
                        height: implicitHeight
                        Heading { title: row.e ? (row.e.title || row.e.place) : ""; sub: row.e ? [row.e.type === "digest" ? "Digest by NineS" : row.e.type === "photo" ? "Photo" : "Your note", row.e.country, row.e.weather].filter(x => x).join("  ·  ") : ""
                            Stars { visible: !!row.e && row.e.rating > 0; value: row.e ? row.e.rating : 0 }
                            IconBtn { glyph: "\uE8C8"; tip: "Copy"; onClicked: Shell.copy(Shell.plain(row.e.body), "Entry copied") } }
                        Rich { id: words; visible: row.wide || !long; source: row.e ? row.e.body : ""; readonly property bool long: !!row.e && row.e.body.length > 420; Layout.fillWidth: true }
                        Txt { visible: words.long && !row.wide; text: row.e ? Shell.preview(row.e.body) : ""; color: Theme.text2; maximumLineCount: 3; elide: Text.ElideRight; Layout.fillWidth: true }
                        Btn { visible: words.long; small: true; kind: "ghost"; text: row.wide ? "Show less" : "Read on"; Layout.leftMargin: -10; onClicked: row.wide = !row.wide }
                    }
                    Rectangle {
                        visible: !!row.s
                        x: 106; y: 4; width: Math.min(parent.width - 112, 940); height: 48; radius: 12
                        color: over.hovered ? Theme.wash(Theme.accent, 0.1) : "transparent"
                        HoverHandler { id: over; cursorShape: Qt.PointingHandCursor }
                        TapHandler { onTapped: page.app.open("map", { days: 365, stop: row.s.id }) }
                        RowLayout { anchors { fill: parent; leftMargin: 10; rightMargin: 14 } spacing: 14
                            ColumnLayout { spacing: 0; Txt { text: row.s ? (row.s.address ? row.s.address.split(",")[0] : row.s.place) : ""; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap; Layout.fillWidth: true } Txt { text: row.s ? (row.s.address ? row.s.place : row.s.country) : ""; soft: true; font.pixelSize: 12; elide: Text.ElideRight; wrapMode: Text.NoWrap; Layout.fillWidth: true } }
                            Txt { text: row.s ? Fmt.lasted(row.s.minutes) : ""; color: Theme.accent; font.weight: Font.DemiBold }
                            Icon { glyph: "\uE707"; size: 14; color: Theme.muted } }
                    }
                }
            }
            Empty { visible: !!page.d && page.rows.length === 0; anchors.centerIn: parent; width: 420; glyph: "\uE82D"; title: page.find ? "Nothing matches" : "A blank page"; text: page.find ? "Try fewer letters or another word." : "Write a line about today, or let NineS write the digest from where you've been." }
        }
    }

    Sheet {
        id: compose
        title: "Write in the journal"
        sub: "It is filed where you are now, unless you say otherwise."
        wide: 600
        property bool busy: false
        property string day: ""
        onOpened: words2.edit.forceActiveFocus()
        function save() {
            if (busy || !words2.text.trim()) return
            busy = true
            Api.call("journal_add", { note: words2.text, rating: stars.value, place: where.text, when: day }, () => { busy = false; close(); words2.text = ""; stars.value = 0; where.clear(); day = ""; page.app.toast("In your journal", "ok"); page.load(); page.app.refresh() }, m => { busy = false; page.app.toast(m, "bad") })
        }
        Area { id: words2; Layout.fillWidth: true; minHeight: 150; placeholder: "The tiny ramen place, the view, what it cost…"; onSubmitted: compose.save() }
        RowLayout { spacing: 12; Txt { text: "Rating"; soft: true } Stars { id: stars; editable: true; size: 21; onPicked: n => value = n } }
        RowLayout { spacing: 12; Field { id: where; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "Somewhere else? Name it" } DateField { Layout.preferredWidth: 220; placeholder: "Today"; pastOnly: true; value: compose.day; onPicked: iso => compose.day = iso } }
        footer: [ Txt { text: "Ctrl+Enter saves"; soft: true; font.pixelSize: 12; Layout.fillWidth: true }, Btn { text: "Cancel"; onClicked: compose.close() }, Btn { kind: "primary"; text: "Save"; busy: compose.busy; enabled: !busy && words2.text.trim() !== ""; onClicked: compose.save() } ]
    }
    Sheet {
        id: result
        title: page.madeTitle
        wide: 720
        Thinking { visible: page.writing; job: page.job; what: "Reading your days and writing"; lines: 6; Layout.fillWidth: true }
        Rich { visible: !page.writing; source: page.made; Layout.fillWidth: true }
        footer: [ Item { Layout.fillWidth: true }, Btn { text: "Copy"; glyph: "\uE8C8"; enabled: !page.writing; onClicked: Shell.copy(Shell.plain(page.made), "Copied") }, Btn { kind: "primary"; text: "Done"; onClicked: result.close() } ]
    }
    FileDialog { id: saver; title: "Save your journal"; fileMode: FileDialog.SaveFile; nameFilters: ["A page to read or print (*.html)", "Plain text with marks (*.md)"]; onAccepted: { const md = String(selectedFile).toLowerCase().endsWith(".md"); Shell.saveText(page.toSave[md ? 1 : 0].text, selectedFile) } }
}
