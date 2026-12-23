import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

Item {
    id: page
    property var app
    property var trips: []
    property bool loaded: false
    property string chosen: ""
    property var t: null
    property int day: 0
    property bool planning: false
    property string planningId: ""
    property bool stale: false
    property bool keeping: false

    function receive(q) { if (q.id) pick(q.id); if (q.add) add.start(null) }
    function shown() { load() }
    Component.onCompleted: load()
    property var usual: null
    function load(select) {
        Api.call("trips", {}, d => {
            trips = d.trips; loaded = true
            const want = select || chosen
            const hit = trips.find(x => x.id === want) || trips.find(x => x.focus) || trips[0]
            if (hit) pick(hit.id); else { chosen = ""; t = null }
        })
    }
    function pick(id) {
        const fresh = id !== chosen
        chosen = id
        if (fresh) usual = null
        Api.call("trip", { id: id }, d => {
            if (chosen !== id) return
            t = d
            if (!d.forecast && d.start) Api.call("trip_usual", { id: id }, u => { if (chosen === id) usual = u }, () => {})     // looked up apart: it can take a moment
            else usual = null
            if (fresh) { const today = Qt.formatDate(new Date(), "yyyy-MM-dd"); day = d.days.findIndex(x => x.date === today) + 1; stale = false }
            if (day > d.days.length) day = 0
            pins(); Qt.callLater(frame)
        })
    }
    // With one day open, the map carries that day's numbers; with all of them, every place of the trip.
    readonly property var oneDay: t && day > 0 && t.days[day - 1] ? t.days[day - 1] : null
    onOneDayChanged: { pins(); frame() }
    function pins() {
        if (!t) return
        tm.map.selected = -1
        tm.map.markers = JSON.stringify(oneDay && oneDay.places ? oneDay.places.map(p => ({ lat: p.lat, lon: p.lon, size: 11, label: "" + p.n })) : t.places.map(p => ({ lat: p.lat, lon: p.lon, size: 6 })))
    }
    function showPlace(p) { if (p) { detail.contentY = 0; tm.map.selected = p.n - 1; tm.go(p.lat, p.lon, 16.2) } }
    function frame() { if (!t) return; const spots = (oneDay && oneDay.places && oneDay.places.length ? oneDay.places : t.places).filter(p => p.lat || p.lon).map(p => [p.lat, p.lon]); if (spots.length > 1) { tm.show(spots, 56, false); tm.map.pan(0, -34) } else if (t.lat || t.lon) tm.jump(t.lat, t.lon, 11) }
    function plan(request) {
        if (planning) return
        planning = true; planningId = chosen
        Api.call("trip_plan", { id: chosen, request: request || "" }, d => {
            planning = false; stale = false
            if (!d.changed) app.toast(Shell.plain(d.message) || "The plan stayed as it was.", "bad"); else app.toast("The plan is ready", "ok")
            change.clear(); load(d.id)
        }, m => { planning = false; app.toast(m, "bad") })
    }

    RowLayout {
        anchors { fill: parent; margins: 28; topMargin: 24 }
        spacing: 22
        // --- the list ---
        ColumnLayout {
            Layout.preferredWidth: 292
            Layout.maximumWidth: 292
            Layout.fillHeight: true
            spacing: 14
            Heading { big: true; title: "Trips"; IconBtn { glyph: "\uE7A7"; tip: "Bring back the trip removed last"; enabled: Api.on; onClicked: Api.call("trip_restore", {}, d => { page.app.toast(d.title + " is back", "ok"); page.load(d.id) }) } }
            Btn { kind: "primary"; text: "New trip"; glyph: "\uE710"; enabled: Api.on; Layout.fillWidth: true; onClicked: add.start(null) }
            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 10
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: page.trips
                delegate: Card {
                    id: row
                    required property var modelData
                    width: list.width
                    pad: 16
                    hoverable: true
                    opacity: modelData.status === "past" ? 0.65 : 1
                    tint: page.chosen === modelData.id ? Theme.wash(Theme.accent, 0.15) : "transparent"
                    onClicked: page.pick(modelData.id)
                    ColumnLayout {
                        spacing: 4
                        RowLayout {
                            Txt { text: row.modelData.title; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight; maximumLineCount: 2 }
                            Icon { visible: row.modelData.focus && page.trips.length > 1; glyph: "\uE735"; size: 13; color: Theme.gold }
                            Ring { visible: !!row.modelData.ready && row.modelData.ready[1] > 0 && row.modelData.status !== "past"; done: visible ? row.modelData.ready[0] : 0; all: visible ? row.modelData.ready[1] : 0; size: 32; words: false }
                        }
                        Txt { text: row.modelData.dates; soft: true; font.pixelSize: 12; Layout.fillWidth: true }
                        RowLayout {
                            Layout.topMargin: 4
                            spacing: 8
                            Txt { visible: row.modelData.countdown !== "" && row.modelData.status !== "undated"; text: row.modelData.countdown; color: Theme.accent; font.pixelSize: 12; font.weight: Font.DemiBold }
                            Txt { text: row.modelData.planned ? "Planned" : "No plan yet"; color: row.modelData.planned ? Theme.good : Theme.muted; font.pixelSize: 12 }
                        }
                    }
                }
            }
        }
        // --- nothing yet ---
        Item {
            visible: !page.t
            Layout.fillWidth: true
            Layout.fillHeight: true
            Empty { visible: page.loaded && page.trips.length === 0; anchors.centerIn: parent; width: Math.min(460, parent.width); glyph: "\uE709"; title: "Where to next?"; text: "Save a trip with or without dates. NineS counts down to it, watches the forecast and writes a day-by-day plan with real places."; Btn { kind: "primary"; text: "Plan a trip"; glyph: "\uE710"; enabled: Api.on; onClicked: add.start(null) } }
        }
        // --- one trip ---
        Scroll {
            id: detail
            visible: !!page.t
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: body.implicitHeight + 28
            ColumnLayout {
                id: body
                width: parent.width - 8
                spacing: 18
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 252
                    Rectangle { anchors.fill: parent; radius: 22; color: Theme.inset; border.color: Theme.line }
                    TileMap { id: tm; anchors { fill: parent; margins: 1 } radius: 21; controls: false; creditRight: 12; creditTop: true; onWidthChanged: page.frame() }
                    Rectangle { anchors { fill: parent; margins: 1 } radius: 21; gradient: Gradient { GradientStop { position: 0.15; color: "transparent" } GradientStop { position: 1; color: Theme.wash(Theme.card, 0.97) } } }
                    ColumnLayout {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 24; bottomMargin: 20 }
                        spacing: 4
                        Txt { text: page.t ? page.t.title : ""; font.family: Theme.display; font.pixelSize: 36; font.weight: Font.Bold; font.letterSpacing: -0.9; Layout.fillWidth: true; elide: Text.ElideRight; maximumLineCount: 1 }
                        RowLayout {
                            spacing: 10
                            Txt { text: page.t ? page.t.dates : ""; color: Theme.text2 }
                            Txt { visible: !!page.t && page.t.status !== "undated"; text: page.t ? page.t.countdown : ""; color: Theme.accent; font.weight: Font.DemiBold }
                            Item { Layout.fillWidth: true }
                            Btn { small: true; visible: !!page.t && !page.t.focus; text: "Make it my main trip"; glyph: "\uE734"; onClicked: Api.call("trip_use", { id: page.chosen }, () => page.load()) }
                            Btn { small: true; text: "Edit"; glyph: "\uE70F"; enabled: Api.on; onClicked: add.start(page.t) }
                            Btn { small: true; kind: "danger"; text: "Remove"; glyph: "\uE74D"; enabled: Api.on; onClicked: Api.call("trip_remove", { id: page.chosen }, d => { page.app.toast(d.title + " removed. The arrow above brings it back.", "ok"); page.chosen = ""; page.load() }) }
                        }
                    }
                }
                Card {
                    visible: !!page.t && !!page.t.forecast
                    Layout.fillWidth: true
                    Heading { icon: "\uE753"; title: "Forecast" }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 22
                        Repeater { model: page.t && page.t.forecast ? page.t.forecast : []; Row { required property var modelData; spacing: 8; Weather { size: 32; condition: modelData.condition } Column { Txt { text: Fmt.weekday(modelData.date, 1); font.pixelSize: 12; soft: true } Txt { text: modelData.high_f + "° / " + modelData.low_f + "°"; font.pixelSize: 13; font.weight: Font.DemiBold } } } }
                    }
                }
                Expect { usual: page.usual; Layout.fillWidth: true }
                GetReady {
                    visible: !!page.t && page.t.status !== "past"
                    Layout.fillWidth: true
                    trip: page.t
                    onChanged: ready => { page.trips = page.trips.map(x => x.id === page.chosen ? Object.assign({}, x, { ready: ready }) : x); page.app.refresh() }
                    onWrong: message => page.app.toast(message, "bad")
                }
                Card {
                    Layout.fillWidth: true
                    Heading {
                        icon: "\uE787"; title: "Day by day"
                        sub: page.stale ? "Written before your last change. Write it again to match." : ""
                        Btn { small: true; visible: !!page.t && page.t.can_undo && !page.planning; text: "Earlier plan"; glyph: "\uE7A7"; onClicked: Api.call("trip_undo", { id: page.chosen }, () => { page.pick(page.chosen); page.app.toast("Switched to the plan before this one", "ok") }) }
                        IconBtn { visible: !!page.t && page.t.planned; glyph: "\uE8F2"; tip: "Keep a copy in its own Discord thread"; enabled: Api.on && !page.keeping; onClicked: { page.keeping = true; Api.call("trip_thread", { id: page.chosen }, d => { page.keeping = false; page.app.toast("Saved in Discord as " + d.title, "ok") }, m => { page.keeping = false; page.app.toast(m, "bad") }) } }
                        IconBtn { visible: !!page.t && page.t.planned; glyph: "\uE8C8"; tip: "Copy the plan"; onClicked: Shell.copy(Shell.plain(page.t.itinerary), "Plan copied") }
                        Btn { small: true; kind: page.t && page.t.planned ? "quiet" : "primary"; text: page.t && page.t.planned ? "Write it again" : "Write the plan"; busy: page.planning; enabled: Api.on && !busy; onClicked: page.plan("") }
                    }
                    Thinking { visible: page.planning && page.planningId === page.chosen; job: "trip_plan"; what: "Searching places and events there, then writing the days. About a minute"; lines: 5; Layout.fillWidth: true }
                    Txt { visible: !!page.t && !page.t.planned && !page.planning; text: "No plan yet. NineS looks up real places and events there and fits them to your dates and interests."; soft: true; Layout.fillWidth: true }
                    ColumnLayout {
                        visible: !!page.t && page.t.planned && !(page.planning && page.planningId === page.chosen)
                        Layout.fillWidth: true
                        spacing: 14
                        Flow {
                            visible: !!page.t && page.t.days.length > 1
                            Layout.fillWidth: true
                            spacing: 8
                            Chip { text: "Whole plan"; on: page.day === 0; onClicked: page.day = 0 }
                            Repeater { model: page.t ? page.t.days : []; Chip { required property var modelData; required property int index; text: modelData.label; on: page.day === index + 1; onClicked: page.day = index + 1 } }
                        }
                        PlanDay { visible: !!page.oneDay; Layout.fillWidth: true; Layout.maximumWidth: 860; Layout.topMargin: 6; d: page.oneDay && page.oneDay.parts ? page.oneDay : ({ parts: [], places: [], title: "" }); onPlacePicked: p => page.showPlace(p) }
                        Rich { visible: !page.oneDay; Layout.fillWidth: true; Layout.maximumWidth: 860; source: page.t && !page.oneDay ? page.t.itinerary : "" }
                        RowLayout {
                            visible: !!page.oneDay
                            spacing: 10
                            Btn { small: true; text: "Day before"; glyph: "\uE76B"; enabled: page.day > 1; onClicked: page.day-- }
                            Btn { small: true; text: "Next day"; glyph: "\uE76C"; enabled: !!page.t && page.day < page.t.days.length; onClicked: page.day++ }
                        }
                        RowLayout {
                            spacing: 10
                            Field { id: change; Layout.fillWidth: true; glyph: "\uE70F"; placeholderText: "Change something: swap Thursday for something indoors"; onAccepted: if (text.trim()) page.plan(text) }
                            Btn { text: "Change it"; busy: page.planning; enabled: Api.on && !busy && change.text.trim() !== ""; onClicked: page.plan(change.text) }
                        }
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: detail.width > 700 ? 2 : 1
                    columnSpacing: 16; rowSpacing: 18
                    Card {
                        Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.fillHeight: true
                        Heading { icon: "\uE70B"; title: "Notes for the plan"; sub: "NineS works these into the days it writes." }
                        Repeater {
                            model: page.t ? page.t.notes : []
                            RowLayout {
                                required property string modelData
                                spacing: 10
                                Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 7; width: 6; height: 6; radius: 3; color: Theme.accent }
                                Txt { text: modelData; Layout.fillWidth: true }
                                IconBtn { size: 26; glyph: "\uE73E"; tip: "Done, take it off"; enabled: Api.on; onClicked: Api.call("trip_note_remove", { id: page.chosen, text: modelData }, () => page.load()) }
                            }
                        }
                        RowLayout {
                            spacing: 8
                            Field { id: note; Layout.fillWidth: true; placeholderText: "One slow morning, a day by the sea…"; onAccepted: if (text.trim()) Api.call("trip_note", { id: page.chosen, text: text }, () => { clear(); page.load() }) }
                            IconBtn { size: 40; glyph: "\uE710"; tip: "Add the note"; enabled: Api.on && note.text.trim() !== ""; onClicked: note.accepted() }
                        }
                        Item { Layout.fillHeight: true }
                    }
                    Card {
                        id: facts
                        readonly property var m: page.t ? page.t.money : null
                        visible: !!m && !!m.currency_code
                        Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.fillHeight: true
                        Heading { icon: "\uE8C7"; title: "Before you go" }
                        Repeater {
                            model: facts.m ? [["Money", facts.m.currency_code + (facts.m.usd_to_local_rate && facts.m.currency_code !== "USD" ? ", $1 = " + Fmt.money(facts.m.usd_to_local_rate) : "")], ["Paying", facts.m.payment_norm], ["Tipping", facts.m.tipping_norm], ["Plugs", facts.m.plug_types], ["Emergency", facts.m.emergency_number]] : []
                            RowLayout { required property var modelData; spacing: 12; Txt { text: modelData[0]; color: Theme.accent; font.pixelSize: 13; font.weight: Font.DemiBold; Layout.preferredWidth: 78; Layout.alignment: Qt.AlignTop } Txt { text: modelData[1] || "–"; font.pixelSize: 13; color: Theme.text2; Layout.fillWidth: true } }
                        }
                        Item { Layout.fillHeight: true }
                        Btn { small: true; text: "Visas, packing and customs"; glyph: "\uE8FD"; onClicked: page.app.open("toolkit", { tool: "prep", place: page.t.title, date: page.t.start }) }
                    }
                }
            }
        }
    }

    Sheet {
        id: add
        property var old: null
        property bool busy: false
        property string first
        property string last
        title: old ? "Edit the trip" : "New trip"
        sub: old ? "" : "Dates can wait. Everything can be changed later."
        function start(trip) { old = trip; first = trip ? trip.start : ""; last = trip ? trip.end : ""; dest.text = trip ? trip.title : ""; likes.text = trip ? trip.interests : ""; extra.text = ""; open(); dest.forceActiveFocus() }
        function save() {
            if (busy || !dest.text.trim()) return
            busy = true
            const p = { destination: dest.text, start: first, end: last, interests: likes.text }
            if (old) p.id = old.id; else p.note = extra.text
            Api.call(old ? "trip_edit" : "trip_add", p, d => { busy = false; close(); page.load(d.id); if (d.stale_plan) page.stale = true; page.app.toast("Saved", "ok"); page.app.refresh() }, m => { busy = false; page.app.toast(m, "bad") })
        }
        Txt { text: "Where"; soft: true; font.pixelSize: 13 }
        Field { id: dest; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "City and country"; onAccepted: add.save() }
        RowLayout {
            spacing: 12
            ColumnLayout { Txt { text: "First day"; soft: true; font.pixelSize: 13 } DateField { Layout.fillWidth: true; placeholder: "Not set"; value: add.first; onPicked: d => { add.first = d; if (!d || (add.last && add.last < d)) add.last = "" } } }
            ColumnLayout { Txt { text: "Last day"; soft: true; font.pixelSize: 13 } DateField { Layout.fillWidth: true; placeholder: "Not set"; value: add.last; from: add.first; enabled: add.first !== ""; onPicked: d => add.last = d } }
        }
        Txt { text: "What you're into"; soft: true; font.pixelSize: 13 }
        Field { id: likes; Layout.fillWidth: true; glyph: "\uEB52"; placeholderText: "Food, temples, techno, hiking"; onAccepted: add.save() }
        Txt { visible: !add.old; text: "First note"; soft: true; font.pixelSize: 13 }
        Field { id: extra; visible: !add.old; Layout.fillWidth: true; glyph: "\uE70B"; placeholderText: "Something to book or remember (optional)"; onAccepted: add.save() }
        footer: [ Item { Layout.fillWidth: true }, Btn { text: "Cancel"; onClicked: add.close() }, Btn { kind: "primary"; text: "Save"; busy: add.busy; enabled: !busy && dest.text.trim() !== ""; onClicked: add.save() } ]
    }
}
