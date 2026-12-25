import QtQuick
import QtQuick.Layouts
import NineS
import "intent.js" as Intent

// The heart of the program: one map that stays, and a panel beside it that shows where you are, what is around you,
// where you went, or the conversation. On a wide window the conversation has a panel of its own on the right.
Item {
    id: scene
    property var app
    property string mode: "glance"                        // glance, finds, trail or talk
    property string base: "glance"                        // what the left panel showed before the conversation
    readonly property bool twin: width >= 1400
    readonly property string shows: mode === "talk" && twin ? base : mode
    property real side: width < 1000 ? 384 : 432
    readonly property var o: app.overview
    readonly property var place: o ? o.place : null
    readonly property bool seen: app.page === "here"
    readonly property alias map: tm

    function need(view) { view.active = true; return view.item }
    function show(what) { if (what !== "talk") base = what; mode = what }
    function receive(q) {
        if (q.trail) { show("trail"); need(trail).take(q) }
        else if (q.finds) { show("finds"); if (q.what) need(finds).go(q.what, false, q.place || ""); else box.forceActiveFocus() }
        else if (q.kept) { show("kept"); if (q.id) need(kept).pick(q.id) }
        else if (q.talk) { show("talk"); if (q.text) need(talk).ask(q.text); else need(talk).focusBox() }
        else if (q.glance) { show("glance"); if (q.brief) glance.writeBrief(); if (q.checkin) checkin.open() }
    }
    function shown() { app.refresh(); if (mode === "trail") need(trail).load() }
    function find(what, now, where) { show("finds"); need(finds).go(what, now === true, where || "") }
    function ask(text) { show("talk"); need(talk).ask(text) }
    function back() { show(mode === "talk" ? base : "glance"); if (mode === "glance") box.clear() }
    function focusBox() { if (!head.visible) show(base); box.forceActiveFocus(); box.selectAll() }

    // --- the map belongs to whatever the panel shows ---
    property var today: null
    readonly property var waiting: app.kept.filter(p => !p.been)            // kept places are gold on the map
    onWaitingChanged: drawToday()
    readonly property var plan: o && o.today ? o.today.places : []           // today's stops of a trip, with their numbers
    property var pins: []
    // Where you are; on a trip, together with the next stop.
    function home(slow) {
        if (!place) return
        const next = plan.find(p => p.n === o.today.next && Fmt.apart(place, p) < 40)
        if (next) tm.show([[place.lat, place.lon], [next.lat, next.lon]], 110, slow !== false)
        else if (slow === false) tm.jump(place.lat, place.lon, 14.2)
        else tm.go(place.lat, place.lon, 14.2)
    }
    function lookAt(p) { tm.map.selected = pins.findIndex(x => x.plan === p.n); tm.go(p.lat, p.lon, 16) }
    // The places an answer names. They stay until the panel shows something else.
    property var names: []
    function namePlaces(places, frame) {
        const had = names.length > 0
        names = places
        if (!places.length) { if (had) drawToday(); return }
        tm.map.selected = -1; tm.map.trail = ""
        tm.map.markers = JSON.stringify(places.map((p, i) => ({ lat: p.lat, lon: p.lon, size: 12, label: String(i + 1) })))
        if (frame) tm.show(places.map(p => [p.lat, p.lon]).concat(place && Fmt.apart(place, places[0]) < 40 ? [[place.lat, place.lon]] : []), 90, true)
    }
    function lookName(i) { tm.map.selected = i; if (i >= 0) tm.go(names[i].lat, names[i].lon, Math.max(16, tm.map.zoom)) }
    function drawToday() {
        if (names.length || shows !== "glance" && shows !== "talk") return
        tm.map.selected = -1
        tm.map.trail = today ? JSON.stringify(today.lines) : ""
        const next = o && o.today ? o.today.next : 0
        pins = (today ? today.stops : []).map(s => ({ lat: s.lat, lon: s.lon, at: s.arrived, size: 7, stop: s.id }))
            .concat(waiting.map(p => ({ lat: p.lat, lon: p.lon, size: 7, color: String(Theme.gold), kept: p.id })))
            .concat(plan.map(p => ({ lat: p.lat, lon: p.lon, size: p.n === next ? 14 : 11, label: p.been ? "\u2713" : "" + p.n, color: String(p.been ? Theme.good : p.n === next ? Theme.gold : Theme.accent2), plan: p.n })))
        tm.map.markers = JSON.stringify(pins)
    }
    onOChanged: Api.call("map", { days: 1 }, d => { today = d; drawToday() }, () => {})
    property string placed: ""
    onPlaceChanged: {
        if (!place) return
        const now = place.lat.toFixed(4) + place.lon.toFixed(4)
        if (now !== placed && shows === "glance") home(false)
        placed = now
    }
    onShowsChanged: {
        names = []
        if (shows === "talk") { if (talk.item) talk.item.drawLast(); return }
        if (shows === "glance") { drawToday(); home() }
        else if (shows === "finds") need(finds).draw()
        else if (shows === "trail") need(trail).draw(true)
        else if (shows === "kept") need(kept).draw()
    }
    Connections { target: tm; function onCoversChanged() { settle.restart() } }
    Timer { id: settle; interval: 80; onTriggered: { if (scene.names.length) scene.namePlaces(scene.names, true); else if (scene.shows === "glance" && tm.map.selected < 0) scene.home(false); else if (scene.shows === "finds") need(finds).draw(); else if (scene.shows === "trail") need(trail).draw(true); else if (scene.shows === "kept") need(kept).draw() } }

    TileMap {
        id: tm
        anchors.fill: parent
        coverLeft: panel.x + panel.width
        coverRight: scene.twin ? scene.width - second.x : 0
        here: scene.place && !(scene.shows === "finds" && finds.item && finds.item.elsewhere) && !(scene.shows === "trail" && trail.item && trail.item.playing) ? [scene.place.lat, scene.place.lon] : null
        onMarkerPicked: i => {
            if (scene.names.length) { if (i >= 0) talk.item.pickSpot(talk.item.drawn, i) }
            else if (scene.shows === "finds") need(finds).pick(i)
            else if (scene.shows === "trail") need(trail).chosen = i
            else if (scene.shows === "kept") need(kept).pickAt(i)
            else if (i >= 0) {
                const p = scene.pins[i]
                if (p.plan) tm.map.selected = i
                else scene.receive(p.stop !== undefined ? { trail: true, days: 1, stop: p.stop } : { kept: true, id: p.kept })
            }
        }
    }
    Sky { anchors.fill: parent; radius: 0; condition: scene.o && scene.o.weather && scene.o.weather.now ? scene.o.weather.now.condition : ""; sun: scene.place ? scene.place.sun || null : null; awake: scene.app.awake && scene.seen && scene.shows === "glance" }

    // --- the panel ---
    Card {
        id: panel
        glass: true; deep: true; backdrop: tm
        x: 14; y: 14
        width: scene.side
        height: scene.height - 28
        radius: 24; pad: 0
        gap: 0
        ColumnLayout {
            id: head
            visible: scene.mode !== "talk" || scene.twin
            Layout.margins: 14
            Layout.bottomMargin: 6
            spacing: 6
            RowLayout {
                spacing: 6
                IconBtn { visible: scene.shows !== "glance"; size: 40; glyph: "\uE72B"; tip: "Back to where you are (Esc)"; onClicked: scene.back() }
                Field {
                    id: box
                    property string way: Intent.guess(text)
                    Layout.fillWidth: true
                    implicitHeight: 48
                    font.pixelSize: 15
                    glyph: "\uE721"
                    placeholderText: "Find a place, or ask anything"
                    onTextChanged: way = Intent.guess(text)
                    onAccepted: run(way)
                    function run(how) {
                        const t = text.trim()
                        if (!t) return
                        if (how === "ask") { scene.ask(t); clear() }
                        else { const s = Intent.split(t); scene.find(s.what, false, s.place) }
                    }
                    Keys.onDownPressed: way = "ask"
                    Keys.onUpPressed: way = "find"
                    Keys.onEscapePressed: { if (text) clear(); else scene.back() }
                    Keys.onPressed: e => { if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && (e.modifiers & Qt.ControlModifier)) { e.accepted = true; run("ask") } }
                }
                IconBtn { visible: scene.shows === "glance"; size: 40; glyph: "\uE734"; tip: scene.app.kept.length ? "Your kept places" : "Places you keep"; onClicked: scene.show("kept") }
            }
            // What Enter will do, and the other way right under it.
            Column {
                id: ways
                readonly property var s: Intent.split(box.text)
                visible: box.activeFocus && box.text.trim() !== "" && !(scene.shows === "finds" && finds.item && finds.item.asked === box.text.trim())
                Layout.fillWidth: true
                spacing: 2
                Repeater {
                    model: [{ way: "find", glyph: "\uE707", name: "Find " + ways.s.what, more: ways.s.place ? "in " + ways.s.place : "around you" }, { way: "ask", glyph: "\uE8BD", name: "Ask NineS", more: "as a question" }]
                    Rectangle {
                        id: choice
                        required property var modelData
                        readonly property bool on: box.way === modelData.way
                        width: ways.width; height: 42; radius: 12
                        color: on ? Theme.wash(Theme.accent, 0.18) : over.hovered ? Theme.wash(Theme.accent, 0.08) : "transparent"
                        Accessible.role: Accessible.Button
                        Accessible.name: modelData.name + " " + modelData.more
                        Icon { x: 14; anchors.verticalCenter: parent.verticalCenter; glyph: choice.modelData.glyph; size: 15; color: choice.on ? Theme.accent : Theme.muted }
                        Txt { id: does; x: 42; anchors.verticalCenter: parent.verticalCenter; text: choice.modelData.name; font.weight: Font.DemiBold; wrapMode: Text.NoWrap; elide: Text.ElideRight; width: Math.min(implicitWidth, choice.width - 190) }
                        Txt { x: does.x + does.width + 7; anchors.verticalCenter: parent.verticalCenter; text: choice.modelData.more; soft: true; font.pixelSize: 13; wrapMode: Text.NoWrap; elide: Text.ElideRight; width: Math.max(0, choice.width - x - 84) }
                        Txt { anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } text: choice.on ? "Enter" : choice.modelData.way === "ask" ? "Ctrl Enter" : "Up, Enter"; soft: true; font.pixelSize: 11 }
                        HoverHandler { id: over; cursorShape: Qt.PointingHandCursor }
                        TapHandler { onTapped: box.run(choice.modelData.way) }
                    }
                }
            }
        }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            component View: Loader {
                property string key
                readonly property bool on: scene.shows === key
                anchors.fill: parent
                active: false
                onOnChanged: if (on) active = true
                enabled: on
                visible: opacity > 0
                opacity: on ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: on ? Theme.medium : 0 } }
            }
            Glance { id: glance; anchors.fill: parent; hub: scene; visible: scene.shows === "glance"; onCheckIn: checkin.open() }
            View { id: finds; key: "finds"; sourceComponent: Finds { hub: scene } }
            View { id: kept; key: "kept"; sourceComponent: Kept { hub: scene } }
            View { id: trail; key: "trail"; sourceComponent: Trail { hub: scene } }
            Item { id: talkLeft; anchors.fill: parent; visible: scene.shows === "talk" }
        }
    }
    Card {
        id: second
        visible: scene.twin
        glass: true; deep: true; backdrop: tm
        y: 14; x: scene.width - width - 14
        width: Math.min(560, Math.max(420, scene.width * 0.27))
        height: scene.height - 28
        radius: 24; pad: 0
        Item { id: talkRight; Layout.fillWidth: true; Layout.fillHeight: true }
    }
    // One conversation, wherever it stands: what was typed stays when the window grows or shrinks.
    Loader {
        id: talk
        parent: scene.twin ? talkRight : talkLeft
        anchors.fill: parent
        active: scene.twin || scene.mode === "talk" || begun
        property bool begun: false
        onLoaded: begun = true
        sourceComponent: Talk { hub: scene }
    }

    Sheet {
        id: checkin
        title: "Check in"
        sub: "Tell NineS where you are when your phone can't."
        property bool busy: false
        onOpened: where.forceActiveFocus()
        function send() {
            if (!where.text.trim() || busy) return
            busy = true
            Api.call("checkin", { place: where.text }, d => { busy = false; close(); where.clear(); scene.app.toast("Checked in at " + d.place, "ok"); scene.app.refresh(); if (alsoBrief.on) glance.writeBrief() }, m => { busy = false; scene.app.toast(m, "bad") })
        }
        Field { id: where; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "Neighborhood, landmark, address or map link"; onAccepted: checkin.send() }
        RowLayout { spacing: 12; Toggle { id: alsoBrief; name: "Also write a briefing"; on: true; onFlipped: to => on = to } Txt { text: "Also write a briefing about it" } }
        footer: [ Item { Layout.fillWidth: true }, Btn { text: "Cancel"; onClicked: checkin.close() }, Btn { kind: "primary"; text: "Check in"; busy: checkin.busy; onClicked: checkin.send() } ]
    }
    Shortcut { sequence: "Escape"; enabled: scene.seen && scene.mode !== "glance" && Theme.sheets === 0; onActivated: scene.back() }
}
