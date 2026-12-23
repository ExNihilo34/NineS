import QtQuick
import QtQuick.Layouts
import NineS

Item {
    id: page
    property var app
    property int days: 30
    property var d: null
    property int chosen: -1
    readonly property var stop: d && chosen >= 0 && chosen < d.stops.length ? d.stops[chosen] : null

    function receive(what) { if (what.days) days = what.days; if (what.stop) wanted = what.stop }
    property int wanted: 0
    function shown() { load() }
    Component.onCompleted: load()
    onDaysChanged: load()
    function load() {
        const asked = days
        Api.call("map", { days: days }, got => {
            if (asked !== days) return
            const first = !d || d.days !== got.days
            d = got
            tm.map.trail = JSON.stringify(got.lines)
            tm.map.markers = JSON.stringify(got.stops.map(s => ({ lat: s.lat, lon: s.lon, size: Math.min(11, 5 + Math.sqrt(s.minutes / 60)) })))
            chosen = -1
            if (wanted) { const i = got.stops.findIndex(s => s.id === wanted); wanted = 0; if (i >= 0) { pickStop(i); return } }
            if (first) frame(false)
        })
    }
    function pickStop(i) { chosen = i; tm.map.selected = i; if (i >= 0) tm.go(d.stops[i].lat, d.stops[i].lon, Math.max(14.5, tm.map.zoom)) }
    function frame(animate) {
        if (!d) return
        const spots = d.stops.map(s => [s.lat, s.lon])
        d.lines.forEach(l => { for (let i = 0; i < l.length; i += Math.max(1, Math.floor(l.length / 40))) spots.push([l[i][0], l[i][1]]) })
        if (d.here) spots.push(d.here)
        if (spots.length) tm.show(spots, 90, animate)
    }
    TileMap { id: tm; anchors.fill: parent; here: page.d ? page.d.here : null; onMarkerPicked: i => page.chosen = i; onWidthChanged: if (page.d && page.chosen < 0) settle.restart() }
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
        visible: !!page.stop
        glass: true; backdrop: tm
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; horizontalCenterOffset: 150; bottomMargin: 24 }
        width: 430
        Heading { icon: "\uE707"; title: page.stop ? page.stop.place : ""; sub: page.stop ? page.stop.address : ""; IconBtn { glyph: "\uE711"; tip: "Close"; onClicked: page.pickStop(-1) } }
        RowLayout {
            Stat { size: 18; value: page.stop ? Fmt.day(page.stop.arrived) : ""; label: page.stop ? "from " + Fmt.time(page.stop.arrived) : "" }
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
