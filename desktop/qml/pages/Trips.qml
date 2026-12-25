import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import NineS

// Trips the way they are looked at: the map stays, the panel beside it shows all trips or one of them. On a wide window
// what to prepare has a panel of its own on the right, so the days and the preparations are seen together.
Item {
    id: page
    property var app
    readonly property bool twin: width >= 1400
    property bool listing: false                          // all trips instead of one
    property string part: "days"                          // days, story, money, ready or about
    readonly property bool all: listing || !t
    property var trips: []
    property bool loaded: false
    property string chosen: ""
    property var t: null
    property int day: 0
    // How it went: counted from the saved trail, the notes, the ticks and the costs, once the trip has started.
    readonly property bool begun: !!t && t.start !== "" && (t.status === "now" || t.status === "past")
    property var story: null
    property string storyDay: ""
    readonly property bool telling: part === "story" && begun
    onTellingChanged: if (telling) tell(); else { pins(); frame(true) }
    function tell() { const id = chosen; if (story && story.id !== id) story = null; Api.call("trip_story", { id: id }, d => { if (chosen !== id) return; story = d }, m => app.toast(m, "bad")) }
    readonly property var told: story && story.id === chosen ? story.days.filter(x => !storyDay || x.date === storyDay) : []
    onToldChanged: if (telling) { pins(); frame(true) }
    property bool planning: false
    property string planningId: ""
    property bool stale: false
    property bool keeping: false

    function receive(q) { if (q.id) { listing = false; pick(q.id) } if (q.part) part = q.part; if (q.day) { wanted = q.day; const i = t ? t.days.findIndex(x => x.date === q.day) : -1; if (i >= 0) day = i + 1 } if (q.add) add.start(null) }
    property string wanted: ""
    function enter(id) { listing = false; if (id !== chosen) { day = 0; pick(id) } }
    onAllChanged: { pins(); frame(true) }
    function shown() { load() }
    Component.onCompleted: load()
    property var usual: null
    function load(select) {
        Api.call("trips", {}, d => {
            trips = d.trips; loaded = true
            const want = select || chosen
            const hit = trips.find(x => x.id === want) || trips.find(x => x.focus) || trips[0]
            if (hit) pick(hit.id); else { chosen = ""; t = null; pins(); frame() }
        })
    }
    function pick(id) {
        const fresh = id !== chosen
        chosen = id
        if (fresh) { usual = null; storyDay = "" }
        Api.call("trip", { id: id }, d => {
            if (chosen !== id) return
            t = d
            if (!d.forecast && d.start) Api.call("trip_usual", { id: id }, u => { if (chosen === id) usual = u }, () => {})     // looked up apart: it can take a moment
            else usual = null
            if (fresh) { const o = app.overview && app.overview.today, today = wanted || (o && o.id === id ? o.date : Qt.formatDate(new Date(), "yyyy-MM-dd")); wanted = ""; day = d.days.findIndex(x => x.date === today) + 1; stale = false
                if (d.status === "past") part = "story"; else if (part === "story") part = "days"; if (telling) tell() }
            if (day > d.days.length) day = 0
            pins(); Qt.callLater(frame)
        })
    }
    // With one day open, the map carries that day's numbers; with all of them, every place of the trip.
    readonly property var oneDay: t && day > 0 && t.days[day - 1] ? t.days[day - 1] : null
    onOneDayChanged: { pins(); frame(true) }
    // The whole plan at once: every place wears the number of its day.
    readonly property var whole: t ? t.days.reduce((all, d, i) => all.concat((d.places || []).map(p => ({ lat: p.lat, lon: p.lon, day: i + 1 }))), []) : []
    readonly property var placed: trips.filter(x => x.lat || x.lon)
    function pins() {
        tm.map.selected = -1
        if (telling && !all) {
            tm.map.markers = JSON.stringify(told.reduce((all, d) => all.concat(d.seen.map(p => ({ lat: p.lat, lon: p.lon, size: 11, label: "" + (story.days.indexOf(d) + 1) })),
                d.notes.filter(n => n.lat || n.lon).map(n => ({ lat: n.lat, lon: n.lon, size: 6, color: "#f2c14e" }))), []))
            tm.map.trail = JSON.stringify(told.reduce((all, d) => all.concat(d.lines), []))
            return
        }
        tm.map.markers = JSON.stringify(all ? placed.map(x => ({ lat: x.lat, lon: x.lon, size: x.focus ? 10 : 8 }))
            : oneDay && oneDay.places ? oneDay.places.map(p => ({ lat: p.lat, lon: p.lon, size: 11, label: "" + p.n })) : whole.length ? whole.map(p => ({ lat: p.lat, lon: p.lon, size: 11, label: "" + p.day })) : t.places.map(p => ({ lat: p.lat, lon: p.lon, size: 6 })))
        tm.map.trail = !all && oneDay && oneDay.places && oneDay.places.length > 1 ? JSON.stringify([oneDay.places.map(p => [p.lat, p.lon])]) : ""
    }
    // The plan was changed by hand: show the day it happened on, with a way back.
    readonly property var hand: app.hand
    function byHand(d) { Api.call("trip", { id: d.id }, got => { if (chosen !== d.id) return; t = got; const i = got.days.findIndex(x => x.date === d.date); day = i + 1; pins(); frame(true) }) }
    function showPlace(p) { if (p) { tm.map.selected = p.n - 1; tm.go(p.lat, p.lon, 16.2) } }
    function frame(slow) {
        if (all) { if (placed.length > 1) tm.show(placed.map(x => [x.lat, x.lon]), 90, slow === true); else if (placed.length) tm.jump(placed[0].lat, placed[0].lon, 5); return }
        const way = telling ? told.reduce((all, d) => all.concat(d.seen.map(p => [p.lat, p.lon]), ...d.lines.map(l => l.map(p => [p[0], p[1]]))), []) : []
        if (way.length > 1) { tm.show(way, 70, slow === true); return }
        const spots = (oneDay && oneDay.places && oneDay.places.length ? oneDay.places : whole.length ? whole : t.places).filter(p => p.lat || p.lon).map(p => [p.lat, p.lon])
        if (spots.length > 1) tm.show(spots, 70, slow === true)
        else if (t.lat || t.lon) { if (slow) tm.go(t.lat, t.lon, 11.5); else tm.jump(t.lat, t.lon, 11.5) }
    }
    function plan(request) {
        if (planning) return
        planning = true; planningId = chosen
        Api.call("trip_plan", { id: chosen, request: request || "" }, d => {
            planning = false; stale = false
            if (!d.changed) app.toast(Shell.plain(d.message) || "The plan stayed as it was.", "bad"); else app.toast("The plan is ready", "ok")
            load(d.id)
        }, m => { planning = false; app.toast(m, "bad") })
    }

    TileMap {
        id: tm
        anchors.fill: parent
        coverLeft: panel.x + panel.width
        coverRight: second.visible ? page.width - second.x : 0
        onCoversChanged: settle.restart()
        onWidthChanged: settle.restart()
        onMarkerPicked: i => { if (i < 0) return; if (page.all) page.enter(page.placed[i].id); else if (page.oneDay) page.showPlace(page.oneDay.places[i]); else if (page.whole.length) page.day = page.whole[i].day }
    }
    Timer { id: settle; interval: 80; onTriggered: page.frame() }

    Card {
        id: panel
        glass: true; deep: true; backdrop: tm
        x: 14; y: 14
        width: page.width < 1000 ? 408 : page.twin ? 500 : 472
        height: page.height - 28
        radius: 24; pad: 0; gap: 0

        // --- all trips ---
        ColumnLayout {
            visible: page.all
            Layout.margins: 24
            Layout.topMargin: 20
            Layout.bottomMargin: 8
            spacing: 14
            Heading {
                big: true; title: "Trips"
                sub: { const now = page.trips.filter(x => x.status === "now").length, next = page.trips.filter(x => !["now", "past"].includes(x.status)).length
                       return [now ? now === 1 ? "One going on now" : now + " going on now" : "", next ? Fmt.many(next, "trip") + " ahead" : ""].filter(x => x).join(", ") }
                IconBtn { glyph: "\uE7A7"; tip: "Bring back the trip removed last"; enabled: Api.on; onClicked: Api.call("trip_restore", {}, d => { page.app.toast(d.title + " is back", "ok"); page.load(d.id) }, m => page.app.toast(m, "bad")) }
                Btn { kind: "primary"; text: "New trip"; glyph: "\uE710"; enabled: Api.on; onClicked: add.start(null) }
            }
            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.leftMargin: -10; Layout.rightMargin: -10
                clip: true
                spacing: 4
                bottomMargin: 16
                boundsBehavior: Flickable.StopAtBounds
                model: page.trips
                delegate: AbstractButton {
                    id: row
                    required property var modelData
                    readonly property bool past: modelData.status === "past"
                    width: list.width
                    implicitHeight: 74
                    text: modelData.title + ", " + modelData.dates + (modelData.countdown ? ", " + modelData.countdown : "")
                    focusPolicy: Qt.TabFocus
                    hoverEnabled: true
                    onClicked: page.enter(modelData.id)
                    onActiveFocusChanged: if (activeFocus) list.positionViewAtIndex(index, ListView.Contain)
                    required property int index
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle { radius: 14; color: row.hovered ? Theme.wash(Theme.accent, 0.12) : "transparent"; border.width: row.visualFocus ? 2 : 0; border.color: Theme.accent }
                    contentItem: RowLayout {
                        spacing: 14
                        // The number people look for: how many days until it starts.
                        ColumnLayout {
                            Layout.leftMargin: 10
                            Layout.preferredWidth: 46; Layout.maximumWidth: 46
                            spacing: 0
                            Txt { Layout.alignment: Qt.AlignHCenter; text: row.modelData.status === "now" ? "Now" : row.past ? "\u2713" : row.modelData.days_until === null ? "–" : row.modelData.days_until; font.family: Theme.display; font.pixelSize: row.modelData.status === "now" ? 17 : 24; font.weight: Font.Bold; color: row.past ? Theme.muted : Theme.accent }
                            Txt { Layout.alignment: Qt.AlignHCenter; visible: !row.past && row.modelData.status !== "now" && row.modelData.days_until !== null; text: row.modelData.days_until === 1 ? "day" : "days"; soft: true; font.pixelSize: 11 }
                        }
                        ColumnLayout {
                            spacing: 2
                            Txt { text: row.modelData.title; font.pixelSize: 16; font.weight: Font.DemiBold; color: row.past ? Theme.text2 : Theme.text; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                            Txt { text: row.modelData.dates + (row.past ? "" : row.modelData.planned ? "  ·  planned" : "  ·  no plan yet"); soft: true; font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                        }
                        Icon { visible: row.modelData.focus && page.trips.length > 1; glyph: "\uE735"; size: 14; color: Theme.gold }
                        Ring { Layout.rightMargin: 10; visible: !!row.modelData.ready && row.modelData.ready[1] > 0 && !row.past; done: visible ? row.modelData.ready[0] : 0; all: visible ? row.modelData.ready[1] : 0; size: 34; words: false }
                    }
                }
                Empty { visible: !page.loaded && Api.state === "off"; anchors.centerIn: parent; width: list.width - 40; glyph: "\uE709"; title: "Nothing saved yet"; text: "Your trips stand here once NineS has run on this PC, also later when it is off." }
                Empty { visible: page.loaded && page.trips.length === 0; anchors.centerIn: parent; width: list.width - 40; glyph: "\uE709"; title: "Where to next?"; text: "Save a trip with or without dates. NineS counts down to it, watches the forecast and writes a day-by-day plan with real places."; Btn { kind: "primary"; text: "Plan a trip"; glyph: "\uE710"; enabled: Api.on; onClicked: add.start(null) } }
            }
        }

        // --- one trip ---
        ColumnLayout {
            visible: !page.all
            Layout.margins: 24
            Layout.topMargin: 14
            Layout.bottomMargin: 12
            spacing: 4
            RowLayout {
                Layout.leftMargin: -10; Layout.rightMargin: -8
                spacing: 4
                Btn { small: true; kind: "ghost"; text: "All trips"; glyph: "\uE72B"; onClicked: page.listing = true }
                Item { Layout.fillWidth: true }
                IconBtn { glyph: page.t && page.t.focus ? "\uE735" : "\uE734"; ink: page.t && page.t.focus ? Theme.gold : Theme.text2; tip: page.t && page.t.focus ? "This is your main trip" : "Make it my main trip"; enabled: Api.on; onClicked: if (!page.t.focus) Api.call("trip_use", { id: page.chosen }, () => page.load()) }
                IconBtn { glyph: "\uE70F"; tip: "Edit the trip"; enabled: Api.on; onClicked: add.start(page.t) }
                IconBtn { glyph: "\uE74D"; tip: "Remove the trip"; enabled: Api.on; onClicked: Api.call("trip_remove", { id: page.chosen }, d => { page.app.toast(d.title + " removed. The arrow beside New trip brings it back.", "ok"); page.chosen = ""; page.listing = true; page.load() }, m => page.app.toast(m, "bad")) }
            }
            Txt { text: page.t ? page.t.title : ""; font.family: Theme.display; font.pixelSize: 32; font.weight: Font.Bold; font.letterSpacing: -0.8; Layout.fillWidth: true; elide: Text.ElideRight; maximumLineCount: 1; Accessible.role: Accessible.Heading; Accessible.name: text }
            RowLayout {
                spacing: 10
                Txt { text: page.t ? page.t.dates : ""; color: Theme.text2 }
                Txt { visible: !!page.t && page.t.status !== "undated"; text: page.t ? page.t.countdown : ""; color: Theme.accent; font.weight: Font.DemiBold }
            }
            Segmented {
                visible: !page.twin || page.begun
                Layout.topMargin: 10
                options: [{ key: "days", label: "Days" }]
                    .concat(page.begun ? [{ key: "story", label: page.t.status === "past" ? "How it went" : "So far" }] : [])
                    .concat(page.twin ? [] : [{ key: "money", label: "Money" }])
                    .concat(page.twin || page.t && page.t.status === "past" ? [] : [{ key: "ready", label: page.t && page.t.ready && page.t.ready[1] ? "Ready " + page.t.ready[0] + "/" + page.t.ready[1] : "Get ready" }])
                    .concat(page.twin ? [] : [{ key: "about", label: page.width < 1000 || page.begun ? "Tips" : "Good to know" }])
                value: page.part
                onPicked: k => page.part = k
            }
        }
        Scroll {
            id: detail
            visible: !page.all
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: body.implicitHeight + 40
            Connections { target: page; function onDayChanged() { detail.contentY = 0 } function onPartChanged() { detail.contentY = 0 } }
            ColumnLayout {
                id: body
                x: 24; y: 8; width: parent.width - 48
                spacing: 16
                Days { visible: page.part === "days" || page.twin && !page.telling; Layout.fillWidth: true }
                Loader { active: page.telling; visible: active; Layout.fillWidth: true; sourceComponent: how }
                Loader { active: !page.twin && !!page.t; visible: page.part === "money"; Layout.fillWidth: true; sourceComponent: costs }
                Loader { active: !page.twin && !!page.t; visible: page.part === "ready"; Layout.fillWidth: true; sourceComponent: preparing }
                Loader { active: !page.twin && !!page.t; visible: page.part === "about"; Layout.fillWidth: true; sourceComponent: knowing }
            }
        }
    }
    Card {
        id: second
        visible: page.twin && !page.all
        glass: true; deep: true; backdrop: tm
        y: 14; x: page.width - width - 14
        width: Math.min(520, Math.max(420, page.width * 0.27))
        height: page.height - 28
        radius: 24; pad: 0
        Scroll {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: aside.implicitHeight + 44
            ColumnLayout {
                id: aside
                x: 24; y: 22; width: parent.width - 48
                spacing: 22
                Heading { title: "Money" }
                Loader { active: second.visible; Layout.fillWidth: true; Layout.topMargin: -8; sourceComponent: costs }
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.line }
                Loader { active: second.visible; Layout.fillWidth: true; sourceComponent: preparing }
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.line }
                Loader { active: second.visible; Layout.fillWidth: true; sourceComponent: knowing }
            }
        }
    }

    Component { id: how; Story { app: page.app; d: page.story && page.story.id === page.chosen ? page.story : null; day: page.storyDay; onPicked: x => page.storyDay = x } }

    // --- the plan ---
    FileDialog { id: calendar; property string text; title: "Save the trip for your calendar"; fileMode: FileDialog.SaveFile; nameFilters: ["Calendar file (*.ics)"]; onAccepted: if (Shell.saveText(text, selectedFile)) page.app.toast("Saved. Open the file to add the trip to your calendar.", "ok") }
    component Days: ColumnLayout {
        spacing: 14
        Txt { visible: page.stale; text: "Written before your last change. Write it again to match."; color: Theme.warn; font.pixelSize: 13; Layout.fillWidth: true }
        Thinking { visible: page.planning && page.planningId === page.chosen; job: "trip_plan"; what: "Searching places and events there, then writing the days. About a minute"; lines: 5; Layout.fillWidth: true }
        Flow {
            visible: !!page.t && page.t.days.length > 1
            Layout.fillWidth: true
            spacing: 7
            Chip { text: "All"; on: page.day === 0; onClicked: page.day = 0 }
            Repeater { model: page.t ? page.t.days : []; Chip { required property var modelData; required property int index; text: modelData.label; on: page.day === index + 1; onClicked: page.day = index + 1 } }
        }
        RowLayout {
            visible: !!page.hand && page.hand.id === page.chosen && !page.planning
            spacing: 10
            Icon { glyph: "\uE73E"; size: 14; color: Theme.good }
            Txt { text: page.hand ? page.hand.said : ""; font.pixelSize: 13; Layout.fillWidth: true; Accessible.role: Accessible.AlertMessage; Accessible.name: text }
            Btn { small: true; text: "Undo"; glyph: "\uE7A7"; enabled: Api.on; onClicked: Api.call("trip_hand_undo", { id: page.chosen }, () => { page.app.hand = null; page.pick(page.chosen); page.app.refresh() }, m => { page.app.hand = null; page.app.toast(m, "bad") }) }
        }
        Bookings {
            visible: !!page.t && (page.t.status !== "past" || rows.length > 0)
            Layout.fillWidth: true
            Layout.bottomMargin: 6
            trip: page.t
            day: page.oneDay ? page.oneDay.date : ""
            onChanged: { page.t = Object.assign({}, page.t, { bookings: rows }); page.app.refresh() }
            onKept: date => { if (page.day) { const i = page.t.days.findIndex(x => x.date === date); page.day = i + 1 } }
            onSaid: (text, kind) => page.app.toast(text, kind)
        }
        ColumnLayout {
            visible: !!page.t && !page.t.planned && !page.planning
            spacing: 12
            Txt { text: "No plan yet. NineS looks up real places and events there and fits them to your dates and interests."; soft: true; Layout.fillWidth: true }
            Btn { kind: "primary"; text: "Write the plan"; glyph: "\uE787"; enabled: Api.on && !page.planning; onClicked: page.plan("") }
        }
        ColumnLayout {
            visible: !!page.t && page.t.planned && !(page.planning && page.planningId === page.chosen)
            Layout.fillWidth: true
            spacing: 16
            PlanDay { visible: !!page.oneDay; Layout.fillWidth: true; d: page.oneDay && page.oneDay.parts ? page.oneDay : ({ parts: [], places: [], title: "" }); canEdit: !page.planning
                onPlacePicked: p => page.showPlace(p)
                onPlaceMoved: (p, kind) => page.app.putIn.move(p, page.chosen, page.oneDay.date, kind)
                onPlaceOut: p => Api.call("trip_out", { id: page.chosen, date: page.oneDay.date, name: p.name }, d => page.app.handed(d), m => page.app.toast(m, "bad")) }
            RowLayout {
                readonly property var stops: page.oneDay && page.oneDay.places ? page.oneDay.places : []
                visible: stops.length > 1
                spacing: 12
                Btn { small: true; text: "Open the day's route"; glyph: "\uE816"; onClicked: Shell.openLink(Fmt.route(parent.stops)) }
                Txt { text: { let m = 0; for (let i = 1; i < parent.stops.length; i++) m += Fmt.apart(parent.stops[i - 1], parent.stops[i]); return m.toFixed(m < 10 ? 1 : 0) + " miles from stop to stop, as the crow flies" } soft: true; font.pixelSize: 12; Layout.fillWidth: true }
            }
            // All days at a glance; a plan that has no days to tell apart is shown as it was written.
            Rich { visible: source !== ""; Layout.fillWidth: true; source: !page.t || page.oneDay ? "" : page.t.days.length ? page.t.before || "" : page.t.itinerary }
            Repeater {
                model: page.t && !page.oneDay ? page.t.days : []
                AbstractButton {
                    id: glance
                    required property var modelData
                    required property int index
                    readonly property string stops: (modelData.places || []).map(p => p.name).join(", ")
                    Layout.fillWidth: true
                    Layout.leftMargin: -10; Layout.rightMargin: -10; Layout.topMargin: index ? -8 : 0
                    implicitHeight: said.implicitHeight + 22
                    text: modelData.label + ", " + modelData.title + ": " + stops
                    focusPolicy: Qt.TabFocus
                    hoverEnabled: true
                    onClicked: page.day = index + 1
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle { radius: 14; color: glance.hovered ? Theme.wash(Theme.accent, 0.12) : "transparent"; border.width: glance.visualFocus ? 2 : 0; border.color: Theme.accent }
                    contentItem: Item {
                        Rectangle { x: 10; y: 2; width: 26; height: 26; radius: 13; color: Theme.accent2; Txt { anchors.centerIn: parent; text: glance.index + 1; color: Theme.ink(Theme.accent2); font.pixelSize: 13; font.weight: Font.Bold } }
                        ColumnLayout {
                            id: said
                            x: 50; width: parent.width - 60
                            spacing: 2
                            Txt { text: glance.modelData.title || glance.modelData.label; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                            Txt { visible: glance.modelData.title !== ""; text: glance.modelData.label; color: Theme.accent; font.pixelSize: 12; font.weight: Font.DemiBold }
                            Txt { text: glance.stops || Shell.plain((glance.modelData.parts || []).map(p => p.text).join(" ")); color: Theme.text2; font.pixelSize: 13; Layout.fillWidth: true; maximumLineCount: 3; elide: Text.ElideRight }
                        }
                    }
                }
            }
            Rich { visible: source !== ""; Layout.fillWidth: true; source: page.t && !page.oneDay && page.t.days.length ? page.t.after || "" : "" }
            RowLayout {
                spacing: 8
                Field { id: change; Layout.fillWidth: true; glyph: "\uE70F"; placeholderText: "Change it: swap Thursday for something indoors"; onAccepted: if (text.trim()) page.plan(text); Connections { target: page; function onPlanningChanged() { if (!page.planning) change.clear() } } }
                Btn { text: "Change"; busy: page.planning; enabled: Api.on && !busy && change.text.trim() !== ""; onClicked: page.plan(change.text) }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                Btn { small: true; text: "Write it again"; glyph: "\uE72C"; busy: page.planning; enabled: Api.on && !busy; onClicked: page.plan("") }
                Btn { small: true; visible: !!page.t && page.t.can_undo && !page.planning; text: "Earlier plan"; glyph: "\uE7A7"; onClicked: Api.call("trip_undo", { id: page.chosen }, () => { page.pick(page.chosen); page.app.toast("Switched to the plan before this one", "ok") }) }
                Btn { small: true; text: "Copy"; glyph: "\uE8C8"; onClicked: Shell.copy(Shell.plain(page.t.itinerary), "Plan copied") }
                Btn { small: true; visible: !!page.t && page.t.start !== ""; text: "To my calendar"; glyph: "\uE787"; enabled: Api.on; onClicked: Api.call("trip_calendar", { id: page.chosen }, d => { calendar.text = d.text; calendar.currentFile = Shell.suggestFile(d.name); calendar.open() }, m => page.app.toast(m, "bad")) }
                Btn { small: true; text: "To Discord"; glyph: "\uE8F2"; busy: page.keeping; enabled: Api.on && !busy; onClicked: { page.keeping = true; Api.call("trip_thread", { id: page.chosen }, d => { page.keeping = false; page.app.toast("Saved in Discord as " + d.title, "ok") }, m => { page.keeping = false; page.app.toast(m, "bad") }) } }
            }
        }
        ColumnLayout {
            visible: !!page.t && !!page.t.kept && page.t.kept.length > 0
            Layout.topMargin: 8
            spacing: 2
            Heading { title: "Places you kept there"; sub: "They go into the plan when it is written."; Layout.bottomMargin: 6 }
            Repeater {
                model: page.t && page.t.kept ? page.t.kept : []
                AbstractButton {
                    id: keptRow
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.leftMargin: -10; Layout.rightMargin: -10
                    implicitHeight: 48
                    text: modelData.name + (modelData.note ? ", " + modelData.note : "")
                    focusPolicy: Qt.TabFocus
                    hoverEnabled: true
                    onClicked: page.app.open("kept", { id: modelData.id })
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle { radius: 14; color: keptRow.hovered ? Theme.wash(Theme.accent, 0.12) : "transparent"; border.width: keptRow.visualFocus ? 2 : 0; border.color: Theme.accent }
                    contentItem: Item {
                        Icon { x: 14; anchors.verticalCenter: parent.verticalCenter; glyph: keptRow.modelData.been ? "\uE73E" : "\uE735"; size: 15; color: keptRow.modelData.been ? Theme.muted : Theme.gold }
                        Column {
                            x: 50; width: parent.width - 104; anchors.verticalCenter: parent.verticalCenter
                            Txt { width: parent.width; text: keptRow.modelData.name; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                            Txt { width: parent.width; visible: text !== ""; text: keptRow.modelData.note || keptRow.modelData.category; soft: true; font.pixelSize: 12; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                        }
                        IconBtn { visible: !!page.t && page.t.start !== ""; size: 34; anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } glyph: "\uE787"; tip: "Put it in the plan"; enabled: Api.on && !page.planning; onClicked: page.app.putIn.put(keptRow.modelData, page.chosen) }
                    }
                }
            }
        }
        Heading { Layout.topMargin: 8; title: "Notes for the plan"; sub: "NineS works these into the days it writes." }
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
    }
    Component {
        id: costs
        Spending {
            trip: page.t
            onChanged: spent => { page.t = Object.assign({}, page.t, { spent: spent }); page.app.refresh() }
            onSaid: (text, kind) => page.app.toast(text, kind)
        }
    }
    Component {
        id: preparing
        ColumnLayout {
            GetReady {
                flat: true; pad: 0
                visible: !!page.t && page.t.status !== "past"
                Layout.fillWidth: true
                trip: page.t
                onChanged: ready => { page.t = Object.assign({}, page.t, { ready: ready, todo: items }); page.trips = page.trips.map(x => x.id === page.chosen ? Object.assign({}, x, { ready: ready }) : x); page.app.refresh() }
                onWrong: message => page.app.toast(message, "bad")
            }
            Txt { visible: !!page.t && page.t.status === "past"; text: "This trip is over. Nothing left to prepare."; soft: true; Layout.fillWidth: true }
        }
    }
    Component {
        id: knowing
        ColumnLayout {
            spacing: 22
            ColumnLayout {
                visible: !!page.t && !!page.t.forecast
                spacing: 12
                Heading { icon: "\uE753"; title: "Forecast" }
                Flow {
                    Layout.fillWidth: true
                    spacing: 18
                    Repeater { model: page.t && page.t.forecast ? page.t.forecast : []; Row { required property var modelData; spacing: 8; Weather { size: 32; condition: modelData.condition } Column { Txt { text: Fmt.weekday(modelData.date, 1); font.pixelSize: 12; soft: true } Txt { text: modelData.high_f + "° / " + modelData.low_f + "°"; font.pixelSize: 13; font.weight: Font.DemiBold } } } }
                }
            }
            Expect { flat: true; pad: 0; usual: page.usual; Layout.fillWidth: true }
            ColumnLayout {
                id: facts
                readonly property var m: page.t ? page.t.money : null
                visible: !!m && !!m.currency_code
                spacing: 10
                Heading { icon: "\uE8C7"; title: "Before you go" }
                Repeater {
                    model: facts.m ? [["Money", facts.m.currency_code + (facts.m.usd_to_local_rate && facts.m.currency_code !== "USD" ? ", $1 = " + Fmt.money(facts.m.usd_to_local_rate) : "")], ["Paying", facts.m.payment_norm], ["Tipping", facts.m.tipping_norm], ["Plugs", facts.m.plug_types], ["Emergency", facts.m.emergency_number]] : []
                    RowLayout { required property var modelData; spacing: 12; Txt { text: modelData[0]; color: Theme.accent; font.pixelSize: 13; font.weight: Font.DemiBold; Layout.preferredWidth: 78; Layout.alignment: Qt.AlignTop } Txt { text: modelData[1] || "–"; font.pixelSize: 13; color: Theme.text2; Layout.fillWidth: true } }
                }
                Btn { Layout.topMargin: 6; small: true; text: "Visas, packing and customs"; glyph: "\uE8FD"; onClicked: page.app.open("toolkit", { tool: "prep", place: page.t.title, date: page.t.start }) }
            }
        }
    }
    Shortcut { sequence: "Escape"; enabled: page.app.page === "trips" && !page.all && Theme.sheets === 0; onActivated: page.listing = true }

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
            Api.call(old ? "trip_edit" : "trip_add", p, d => { busy = false; close(); page.listing = false; page.load(d.id); if (d.stale_plan) page.stale = true; page.app.toast("Saved", "ok"); page.app.refresh() }, m => { busy = false; page.app.toast(m, "bad") })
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
