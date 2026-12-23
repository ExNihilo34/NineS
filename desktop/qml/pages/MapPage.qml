import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

Item {
    id: page
    property var app
    property int days: 30
    property var d: null
    property int chosen: -1
    readonly property var stop: d && chosen >= 0 && chosen < d.stops.length ? d.stops[chosen] : null

    property bool autoplay: false
    function receive(what) { if (what.days) days = what.days; if (what.stop) wanted = what.stop; if (what.play) autoplay = true }
    property int wanted: 0
    // The clock where the trail was at that moment: the one of the stop reached last.
    function zoneAt(ts) { let zone = ""; for (const s of d ? d.stops : []) { if (s.arrived > ts && zone) break; zone = s.zone || zone } return zone }
    function shown() { load() }
    Component.onCompleted: load()
    onDaysChanged: { player.running = false; player.at = -1; load() }
    function load() {
        const asked = days
        Api.call("map", { days: days }, got => {
            if (asked !== days) return
            const kept = wanted || (stop ? stop.id : 0)
            const first = !d || d.days !== got.days
            d = got
            tm.map.trail = JSON.stringify(got.lines)
            tm.map.markers = JSON.stringify(got.stops.map(s => ({ lat: s.lat, lon: s.lon, at: s.arrived, size: Math.min(11, 5 + Math.sqrt(s.minutes / 60)) })))
            chosen = -1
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
    TileMap { id: tm; anchors.fill: parent; here: page.d && player.at < 0 ? page.d.here : null; onMarkerPicked: i => page.chosen = i; onWidthChanged: if (page.d && page.chosen < 0) settle.restart() }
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
        function leave() { running = false; if (at >= 0) { at = -1; page.frame(true) } }
        function follow() {
            if (spot.lat === undefined || tm.flying) return
            const p = tm.map.project(spot.lat, spot.lon), w = tm.width, h = tm.height
            const dx = p.x < w * 0.34 ? p.x - w * 0.34 : p.x > w * 0.72 ? p.x - w * 0.72 : 0
            const dy = p.y < h * 0.25 ? p.y - h * 0.25 : p.y > h * 0.68 ? p.y - h * 0.68 : 0
            const far = p.x < 40 || p.x > w - 40 || p.y < 40 || p.y > h - 110
            if (dx || dy) tm.map.pan(-dx * (far ? 1 : 0.2), -dy * (far ? 1 : 0.2))
        }
    }
    FrameAnimation { running: player.running && page.visible; onTriggered: { if (tm.flying) return; const n = player.at + Math.min(0.1, frameTime) * player.speed / player.seconds; if (n >= 1) { player.at = 1; player.running = false } else player.at = n } }
    Timer { id: settle; interval: 60; onTriggered: page.frame(false) }

    Card {
        glass: true; backdrop: tm
        x: 20; y: 20
        width: 318
        height: Math.min(implicitHeight, page.height - 40)
        Heading { title: "Your trail"; sub: page.d ? Fmt.many(page.d.points, "location point") : "Loading…"; IconBtn { glyph: "\uE9A6"; tip: "Show all of it"; onClicked: page.frame(true) } }
        Segmented { options: [{ key: 1, label: "Day" }, { key: 7, label: "Week" }, { key: 30, label: "Month" }, { key: 365, label: "All" }]; value: page.days; onPicked: k => page.days = k }
        RowLayout {
            Layout.topMargin: 4
            Stat { value: page.d ? Fmt.miles(page.d.miles) : "–"; label: "miles"; size: 22 }
            Stat { value: page.d ? page.d.stops.length : "–"; label: "stops"; size: 22 }
            Stat { value: page.d ? page.d.cities.length : "–"; label: page.d && page.d.cities.length === 1 ? "city" : "cities"; size: 22 }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        Txt { visible: !!page.d && page.d.cities.length === 0; text: "No stops in this time."; soft: true }
        ListView {
            id: cities
            Layout.fillWidth: true
            Layout.fillHeight: true
            implicitHeight: contentHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: page.d ? page.d.cities : []
            delegate: Rectangle {
                required property var modelData
                required property int index
                readonly property real most: Math.max(...page.d.cities.map(c => c.minutes), 1)
                width: cities.width; height: 54; radius: 12
                color: over.hovered ? Theme.wash(Theme.accent, 0.12) : "transparent"
                HoverHandler { id: over; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: tm.go(parent.modelData.lat, parent.modelData.lon, 11.5) }
                Txt { x: 10; y: 7; width: parent.width - 100; text: modelData.city; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                Txt { anchors { right: parent.right; rightMargin: 10 } y: 8; text: Fmt.lasted(modelData.minutes); soft: true; font.pixelSize: 12 }
                Txt { x: 10; y: 27; width: parent.width - 20; text: modelData.country + "  ·  " + Fmt.day(modelData.last); soft: true; font.pixelSize: 12; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                Rectangle { x: 10; y: 48; height: 3; radius: 2; width: Math.max(4, (parent.width - 20) * Math.sqrt(modelData.minutes / parent.most)); gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.accent } GradientStop { position: 1; color: Theme.accent2 } } }
            }
        }
    }
    Card {
        id: bar
        visible: !page.stop && !!page.d && page.d.lines.some(l => l.length > 1)
        glass: true; backdrop: tm
        pad: 12
        anchors { bottom: parent.bottom; bottomMargin: 24 }
        x: Math.max(20, (parent.width - width) / 2)
        width: Math.min(player.at < 0 ? 188 : 620, parent.width - 110)
        Behavior on width { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
        RowLayout {
            spacing: 12
            Btn { visible: player.at < 0; text: "Play the trail"; glyph: "\uE768"; kind: "ghost"; Layout.fillWidth: true; onClicked: player.start() }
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
        visible: !!page.stop
        glass: true; backdrop: tm
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: 150; bottomMargin: 24 }
        width: 430
        Heading { icon: "\uE707"; title: page.stop ? page.stop.place : ""; sub: page.stop ? page.stop.address : ""; IconBtn { glyph: "\uE711"; tip: "Close"; onClicked: page.pickStop(-1) } }
        RowLayout {
            Stat { size: 18; value: page.stop ? Fmt.day(page.stop.arrived) : ""; label: page.stop ? "from " + Fmt.time(page.stop.arrived, page.stop.zone) : "" }
            Stat { size: 18; value: page.stop ? Fmt.lasted(page.stop.minutes) : ""; label: "stayed" }
        }
        RowLayout {
            spacing: 8
            Btn { small: true; text: "Earlier"; glyph: "\uE76B"; enabled: page.chosen > 0; onClicked: page.pickStop(page.chosen - 1) }
            Btn { small: true; text: "Later"; glyph: "\uE76C"; enabled: !!page.d && page.chosen < page.d.stops.length - 1; onClicked: page.pickStop(page.chosen + 1) }
            Item { Layout.fillWidth: true }
            Btn { small: true; kind: "ghost"; text: "Ask about it"; onClicked: page.app.open("ask", { text: "Tell me about " + page.stop.place + ": what is it known for, and what did I do there?" }) }
        }
    }
}
