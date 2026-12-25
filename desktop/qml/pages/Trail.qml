import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// Where you went: days, cities and stops, drawn on the map beside it, and played back like a film.
Item {
    id: page
    property var hub
    readonly property var app: hub.app
    readonly property var tm: hub.map
    readonly property bool playing: player.at >= 0
    property int days: 30
    property var d: null
    property int chosen: -1
    readonly property var stop: d && chosen >= 0 && chosen < d.stops.length ? d.stops[chosen] : null

    property bool autoplay: false
    function take(what) { if (what.stop) wanted = what.stop; if (what.play) autoplay = true; if (what.days && what.days !== days) days = what.days; else load() }
    property int wanted: 0
    // The clock where the trail was at that moment: the one of the stop reached last.
    function zoneAt(ts) { let zone = ""; for (const s of d ? d.stops : []) { if (s.arrived > ts && zone) break; zone = s.zone || zone } return zone }
    onDaysChanged: { player.running = false; player.at = -1; load() }
    function load() {
        const asked = days
        Api.call("map", { days: days }, got => {
            if (asked !== days) return
            const kept = wanted || (stop ? stop.id : 0)
            const first = !d || d.days !== got.days
            d = got
            chosen = -1
            if (hub.shows !== "trail") return
            draw(false)
            if (kept) { const i = got.stops.findIndex(s => s.id === kept), fresh = wanted > 0; wanted = 0; if (i >= 0) { if (fresh) pickStop(i); else { chosen = i; tm.map.selected = i }; return } }
            if (first) frame(false)
            if (autoplay) { autoplay = false; player.start() }
        })
    }
    onChosenChanged: if (chosen >= 0) player.leave()
    function pickStop(i) { chosen = i; tm.map.selected = i; if (i >= 0) tm.go(d.stops[i].lat, d.stops[i].lon, Math.max(14.5, tm.map.zoom)) }
    function frame(animate) {
        if (!d) return
        const spots = d.stops.map(s => [s.lat, s.lon])
        d.lines.forEach(l => { for (let i = 0; i < l.length; i += Math.max(1, Math.floor(l.length / 40))) spots.push([l[i][0], l[i][1]]) })
        if (d.here) spots.push(d.here)
        if (spots.length) tm.show(spots, 90, animate)
    }
    function draw(framed) {
        if (!d) { load(); return }
        tm.map.trail = JSON.stringify(d.lines)
        tm.map.markers = JSON.stringify(d.stops.map(s => ({ lat: s.lat, lon: s.lon, at: s.arrived, size: Math.min(11, 5 + Math.sqrt(s.minutes / 60)) })))
        tm.map.selected = chosen
        if (framed && chosen < 0) frame(true)
    }
    Connections { target: hub; function onShowsChanged() { if (hub.shows !== "trail") player.leave() } }
    // Play the trail back: by distance, so nights take a blink. The map follows when the dot nears the edge.
    QtObject {
        id: player
        property real at: -1                             // -1 off, else 0 to 1
        property bool running: false
        property real speed: 1
        property var spot: ({})
        readonly property real seconds: page.d ? Math.max(12, Math.min(60, page.d.points / 14)) : 20
        onAtChanged: { tm.map.replay = at; spot = at >= 0 ? tm.map.head() : {}; if (at >= 0) follow() }
        function start() { if (!page.d || !page.d.lines.some(l => l.length > 1)) { page.app.toast("There is no movement to play in this time.", "bad"); return } page.pickStop(-1); if (at < 0 || at >= 1) { at = 0; tm.go(spot.lat, spot.lon, Math.max(12.5, Math.min(14, tm.map.zoom))) } running = true }
        function leave() { running = false; if (at >= 0) { at = -1; if (hub.shows === "trail") page.frame(true) } }
        function follow() {
            if (spot.lat === undefined || tm.flying) return
            const p = tm.map.project(spot.lat, spot.lon), h = tm.height, l = tm.coverLeft, w = tm.width - l - tm.coverRight
            const dx = p.x < l + w * 0.2 ? p.x - l - w * 0.2 : p.x > l + w * 0.8 ? p.x - l - w * 0.8 : 0
            const dy = p.y < h * 0.25 ? p.y - h * 0.25 : p.y > h * 0.68 ? p.y - h * 0.68 : 0
            const far = p.x < l + 20 || p.x > l + w - 40 || p.y < 40 || p.y > h - 110
            if (dx || dy) tm.map.pan(-dx * (far ? 1 : 0.2), -dy * (far ? 1 : 0.2))
        }
    }
    FrameAnimation { running: player.running && page.visible; onTriggered: { if (tm.flying) return; const n = player.at + Math.min(0.1, frameTime) * player.speed / player.seconds; if (n >= 1) { player.at = 1; player.running = false } else player.at = n } }

    ColumnLayout {
        anchors { fill: parent; leftMargin: 24; rightMargin: 4; topMargin: 6 }
        spacing: 12
        RowLayout {
            Txt { text: "Your trail"; font.family: Theme.display; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true; Accessible.role: Accessible.Heading; Accessible.name: text }
            IconBtn { glyph: "\uE9A6"; tip: "Show all of it"; onClicked: page.frame(true) }
        }
        Segmented { options: [{ key: 1, label: "Day" }, { key: 7, label: "Week" }, { key: 30, label: "Month" }, { key: 365, label: "All" }]; value: page.days; onPicked: k => page.days = k }
        Txt { text: !page.d ? "Loading…" : page.d.stops.length || page.d.points ? Fmt.miles(page.d.miles) + " miles, " + Fmt.many(page.d.stops.length, "stop") + ", " + (page.d.cities.length === 1 ? "1 city" : page.d.cities.length + " cities") + ", from " + Fmt.many(page.d.points, "location point") : "Nothing recorded in this time."; soft: true; font.pixelSize: 13; Layout.fillWidth: true; Layout.rightMargin: 10 }
        Btn { visible: page.d && page.d.lines.some(l => l.length > 1) && player.at < 0; text: "Play the trail"; glyph: "\uE768"; Layout.rightMargin: 10; onClicked: player.start() }
        ListView {
            id: listing
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -10
            clip: true
            bottomMargin: 14
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Slide {}
            // Newest first, by day; `i` is the stop's place in the list the map has.
            model: page.d ? page.d.stops.map((s, i) => ({ s: s, i: i })).reverse() : []
            header: Column {
                width: listing.width - 10
                Repeater {
                    model: page.d && page.d.cities.length > 1 ? page.d.cities : []
                    Entry { required property var modelData; width: listing.width - 10; glyph: "\uE774"; name: modelData.city; under: modelData.country + ", " + Fmt.day(modelData.last, modelData.zone); more: Fmt.lasted(modelData.minutes); onClicked: tm.go(modelData.lat, modelData.lon, 11.5) }
                }
            }
            onModelChanged: positionViewAtBeginning()
            delegate: Column {
                id: row
                required property var modelData
                required property int index
                readonly property string day: Fmt.day(modelData.s.arrived, modelData.s.zone)
                readonly property bool first: index === 0 || day !== Fmt.day(listing.model[index - 1].s.arrived, listing.model[index - 1].s.zone)
                width: listing.width - 10
                Txt { visible: row.first; text: row.day; font.weight: Font.DemiBold; font.pixelSize: 13; color: Theme.accent; leftPadding: 10; topPadding: row.index ? 14 : 4; bottomPadding: 4 }
                Entry { width: parent.width; glyph: "\uE707"; name: row.modelData.s.place; more: Fmt.time(row.modelData.s.arrived, row.modelData.s.zone) + ", " + Fmt.lasted(row.modelData.s.minutes); on: page.chosen === row.modelData.i; onClicked: page.pickStop(row.modelData.i); onActiveFocusChanged: if (activeFocus) listing.positionViewAtIndex(row.index, ListView.Contain) }
            }
        }
    }
    Card {
        id: bar
        parent: hub
        visible: page.playing && hub.shows === "trail"
        glass: true; backdrop: tm
        pad: 12
        anchors { bottom: parent.bottom; bottomMargin: 24 }
        x: tm.coverLeft + 16
        width: Math.min(620, parent.width - tm.coverLeft - tm.coverRight - 90)
        RowLayout {
            spacing: 12
            IconBtn { visible: player.at >= 0; size: 40; solid: true; glyph: player.running ? "\uE769" : "\uE768"; tip: player.running ? "Pause" : "Play"; onClicked: { if (player.running) player.running = false; else player.start() } }
            ColumnLayout {
                visible: player.at >= 0
                spacing: 4
                Txt { text: player.spot.at ? Fmt.stamp(player.spot.at, page.zoneAt(player.spot.at), "dddd, MMMM d   h:mm AP") : ""; font.weight: Font.DemiBold; font.pixelSize: 13; wrapMode: Text.NoWrap }
                Slider {
                    id: slide
                    Layout.fillWidth: true
                    implicitHeight: 18
                    from: 0; to: 1; value: Math.max(0, player.at)
                    onMoved: { player.running = false; player.at = value }
                    Accessible.name: "Time"
                    background: Rectangle { x: 0; y: 7; width: slide.width; height: 4; radius: 2; color: Theme.wash(Theme.muted, 0.35)
                        Rectangle { width: slide.visualPosition * parent.width; height: 4; radius: 2; gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.accent } GradientStop { position: 1; color: Theme.accent2 } } } }
                    handle: Rectangle { x: slide.visualPosition * (slide.width - width); y: 1; width: 16; height: 16; radius: 8; color: "white"; border.width: slide.visualFocus || slide.pressed ? 4 : 3; border.color: Theme.accent2 }
                }
            }
            Btn { visible: player.at >= 0; small: true; text: player.speed + "×"; onClicked: player.speed = player.speed >= 4 ? 1 : player.speed * 2; Accessible.name: "Speed" }
            IconBtn { visible: player.at >= 0; glyph: "\uE711"; tip: "Back to the whole trail"; onClicked: player.leave() }
        }
    }
    Card {
        parent: hub
        visible: !!page.stop && hub.shows === "trail"
        glass: true; backdrop: tm
        anchors { bottom: parent.bottom; bottomMargin: 24 }
        x: tm.coverLeft + 16
        width: Math.min(430, parent.width - tm.coverLeft - tm.coverRight - 90)
        Heading { icon: "\uE707"; title: page.stop ? page.stop.place : ""; sub: page.stop ? page.stop.address : ""; IconBtn { glyph: "\uE711"; tip: "Close"; onClicked: page.pickStop(-1) } }
        RowLayout {
            Stat { size: 18; value: page.stop ? Fmt.day(page.stop.arrived, page.stop.zone) : ""; label: page.stop ? "from " + Fmt.time(page.stop.arrived, page.stop.zone) : "" }
            Stat { size: 18; value: page.stop ? Fmt.lasted(page.stop.minutes) : ""; label: "stayed" }
        }
        RowLayout {
            spacing: 8
            Btn { small: true; text: "Earlier"; glyph: "\uE76B"; enabled: page.chosen > 0; onClicked: page.pickStop(page.chosen - 1) }
            Btn { small: true; text: "Later"; glyph: "\uE76C"; enabled: !!page.d && page.chosen < page.d.stops.length - 1; onClicked: page.pickStop(page.chosen + 1) }
            Item { Layout.fillWidth: true }
            Btn { small: true; kind: "ghost"; text: "Ask about it"; onClicked: hub.ask("Tell me about " + page.stop.place + ": what is it known for, and what did I do there?") }
        }
    }
}
