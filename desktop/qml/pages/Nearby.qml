import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

Item {
    id: page
    property var app
    property var d: null
    property bool busy: false
    property string problem: ""
    property int chosen: -1
    property string advice: ""
    property bool advising: false
    property bool openNow: false

    // The first ideas follow the clock at the place where you are.
    readonly property var idea: {
        const o = app.overview, zone = o && o.weather && o.weather.now ? o.weather.now.timezone || "" : ""
        const hour = parseInt(Shell.timeAt(zone, Date.now() / 1000).replace(/^.*?(\d+):\d+\s*(AM|PM).*$/i, (m, h, half) => (h % 12) + (/pm/i.test(half) ? 12 : 0)))
        const rest = ["Restroom", "restroom", "\uE77B", "The nearest one", false], cash = ["Cash", "atm", "\uE8C7", "ATMs around you", false], help = ["Pharmacy", "pharmacy", "\uE95E", "For what you forgot", true]
        if (hour >= 5 && hour < 11) return { title: "Good morning", tiles: [["Breakfast", "breakfast", "\uED56", "Open now", true], ["Good coffee", "coffee", "\uEC32", "Open now", true], ["A walk", "park", "\uE706", "Parks close by", false], ["Groceries", "grocery", "\uE7BF", "For the day", true], rest, help] }
        if (hour >= 11 && hour < 16) return { title: "Middle of the day", tiles: [["Lunch", "lunch", "\uED56", "Open now", true], ["Something to see", "museum", "\uE8B9", "Museums open now", true], ["Good coffee", "coffee", "\uEC32", "Open now", true], ["A place to work", "coworking", "\uE7F8", "Desk and Wi-Fi", true], rest, cash] }
        if (hour >= 16 && hour < 22) return { title: "This evening", tiles: [["Dinner", "restaurant", "\uED56", "Open now", true], ["A drink", "bar", "\uEC4F", "Bars open now", true], ["The sunset", "viewpoint", "\uE706", "Places with a view", false], ["The way home", "transit", "\uE7C0", "Stations close by", false], cash, help] }
        return { title: "Up late", tiles: [["Food at this hour", "restaurant", "\uED56", "Only what is open now", true], ["Late pharmacy", "pharmacy", "\uE95E", "Open now", true], ["The way home", "transit", "\uE7C0", "Stations close by", false], cash, rest, ["Hospital", "hospital", "\uE95E", "If it can't wait", false]] }
    }
    function go(kind, now, place) { openNow = now; what.text = kind; where.text = place; search() }
    function receive(q) { if (q.what) { what.text = q.what; if (q.place !== undefined) where.text = q.place; search() } }
    function shown() { what.forceActiveFocus() }
    function search() {
        if (!what.text.trim() || busy) return
        busy = true; problem = ""; advice = ""; chosen = -1
        Api.call("nearby", { what: what.text, place: where.text, open_now: openNow }, got => {
            busy = false; d = got
            tm.map.markers = JSON.stringify(got.places.map((p, i) => ({ lat: p.lat, lon: p.lon, size: 11, label: String(i + 1) })))
            frame()
        }, m => { busy = false; problem = m })
    }
    function frame() { if (d && tm.width > 0) tm.show(d.places.map(p => [p.lat, p.lon]).concat([[d.lat, d.lon]]), 70, false) }
    function advise() {
        advising = true
        Api.call("nearby_advice", { what: what.text, place: where.text, shown: d ? d.places.map(p => p.name + " (" + [p.hours || (p.open ? "open now" : ""), p.miles.toFixed(2) + " mi"].filter(x => x).join(", ") + ")") : [] }, got => { advising = false; advice = got.text }, m => { advising = false; app.toast(m, "bad") })
    }
    function pick(i) { chosen = i; tm.map.selected = i; if (i >= 0) { list.positionViewAtIndex(i, ListView.Contain) } }

    ColumnLayout {
        anchors { fill: parent; margins: 28; topMargin: 24 }
        spacing: 14
        Heading { big: true; title: "Nearby"; sub: "Real places from the map services, with nothing made up. NineS can then pick for you." }
        RowLayout {
            spacing: 10
            Field { id: what; Layout.fillWidth: true; Layout.preferredWidth: 3; implicitHeight: 46; glyph: "\uE721"; placeholderText: "Vegan ramen, restroom, SIM card, cheap tacos open late…"; onAccepted: page.search() }
            Field { id: where; Layout.fillWidth: true; Layout.preferredWidth: 2; implicitHeight: 46; glyph: "\uE707"; placeholderText: "Around me, or name a place"; onAccepted: page.search() }
            Btn { kind: "primary"; text: "Search"; glyph: "\uE721"; busy: page.busy; implicitHeight: 46; enabled: Api.on && !busy && what.text.trim() !== ""; onClicked: page.search() }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                model: [["Restaurant", "\uED56"], ["Cafe", "\uEC32"], ["Restroom", "\uE77B"], ["Pharmacy", "\uE95E"], ["ATM", "\uE8C7"], ["Bar", "\uEC4F"], ["Transit", "\uE7C0"], ["Grocery", "\uE7BF"], ["Park", "\uE706"], ["Coworking", "\uE7F8"], ["Museum", "\uE8B9"], ["Laundry", "\uE8B1"]]
                Chip { required property var modelData; text: modelData[0]; glyph: modelData[1]; on: what.text.toLowerCase() === modelData[0].toLowerCase(); onClicked: { what.text = modelData[0]; page.search() } }
            }
            Chip { text: "Open now"; glyph: "\uE823"; on: page.openNow; onClicked: { page.openNow = !page.openNow; if (page.d) page.search() } }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Theme.gap
            Item {
                Layout.fillHeight: true
                Layout.fillWidth: true
                Layout.preferredWidth: 5
                Scroll {
                    visible: !page.d && !page.busy && !page.problem
                    anchors.fill: parent
                    contentHeight: start.implicitHeight + 20
                    ColumnLayout {
                        id: start
                        width: parent.width - 12
                        spacing: 14
                        Txt { text: page.idea.title; font.family: Theme.display; font.pixelSize: 20; font.weight: Font.DemiBold; Layout.topMargin: 6 }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2; columnSpacing: 12; rowSpacing: 12
                            Repeater {
                                model: page.idea.tiles
                                Card {
                                    id: tile
                                    required property var modelData
                                    Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.fillHeight: true
                                    hoverable: true; pad: 18
                                    onClicked: page.go(modelData[1], modelData[4], "")
                                    Rectangle { width: 42; height: 42; radius: 14; gradient: Gradient { GradientStop { position: 0; color: Theme.wash(Theme.accent, 0.3) } GradientStop { position: 1; color: Theme.wash(Theme.accent2, 0.3) } } Icon { anchors.centerIn: parent; glyph: tile.modelData[2]; size: 18; color: Theme.accent } }
                                    Txt { text: tile.modelData[0]; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true; Layout.topMargin: 4 }
                                    Txt { text: tile.modelData[3]; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
                                    Item { Layout.fillHeight: true }
                                }
                            }
                        }
                        Card {
                            id: ahead
                            readonly property var trip: page.app.overview ? page.app.overview.trip : null
                            visible: !!trip && trip.status === "upcoming"
                            Layout.fillWidth: true; pad: 18; tint: Theme.wash(Theme.accent2, 0.07)
                            Heading { icon: "\uE709"; title: ahead.trip ? "Scout " + (ahead.trip.city || ahead.trip.title) + " before you go" : ""; sub: ahead.trip ? ahead.trip.countdown : "" }
                            Flow { Layout.fillWidth: true; spacing: 8; Repeater { model: ["Breakfast", "Museum", "Viewpoint", "Local food"]; Chip { required property string modelData; text: modelData; onClicked: page.go(modelData, false, ahead.trip.title) } } }
                        }
                    }
                }
                Empty { visible: page.problem !== "" && !page.busy; anchors.centerIn: parent; width: parent.width - 40; glyph: "\uE7BA"; title: "That didn't work"; text: page.problem; Btn { text: "Try again"; onClicked: page.search() } }
                Empty { visible: !!page.d && page.d.places.length === 0 && !page.busy && !page.problem; anchors.centerIn: parent; width: parent.width - 40; glyph: "\uE721"; title: "Nothing found close by"; text: page.openNow ? "Nothing here is known to be open right now. Turn off “Open now” to see everything." : "Try other words, or widen the search radius in Settings." }
                Thinking { visible: page.busy; width: parent.width; what: "Asking the map services"; lines: 6 }
                ListView {
                    id: list
                    anchors.fill: parent
                    visible: !page.busy && !page.problem && !!page.d && page.d.places.length > 0
                    spacing: 10
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: page.d ? page.d.places : []
                    ScrollBar.vertical: ScrollBar { width: 8; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Theme.wash(Theme.muted, 0.4) } background: null }
                    header: ColumnLayout {
                        width: list.width - 12
                        spacing: 10
                        Card {
                            Layout.fillWidth: true
                            Layout.bottomMargin: 10
                            pad: 16
                            tint: Theme.wash(Theme.accent2, 0.06)
                            Heading { icon: "\uE735"; title: page.advice ? "What NineS would pick" : "Can't decide?"; sub: page.advice ? "" : "NineS weighs these against what you like."; Btn { visible: !page.advice; small: true; kind: "primary"; text: "Pick for me"; busy: page.advising; onClicked: page.advise() } }
                            Thinking { visible: page.advising; job: "nearby_advice"; what: "Weighing them up"; Layout.fillWidth: true }
                            Rich { visible: page.advice !== ""; source: page.advice; Layout.fillWidth: true }
                        }
                    }
                    delegate: Card {
                        id: row
                        required property var modelData
                        required property int index
                        width: list.width - 12
                        pad: 15
                        hoverable: true
                        tint: page.chosen === index ? Theme.wash(Theme.accent, 0.13) : "transparent"
                        onClicked: { page.pick(index); tm.go(modelData.lat, modelData.lon, Math.max(15.5, tm.map.zoom)) }
                        RowLayout {
                            spacing: 13
                            Rectangle { Layout.alignment: Qt.AlignTop; width: 28; height: 28; radius: 14; color: Theme.wash(Theme.accent2, 0.25); Txt { anchors.centerIn: parent; text: row.index + 1; font.pixelSize: 13; font.weight: Font.Bold; color: Theme.accent2 } }
                            ColumnLayout {
                                spacing: 3
                                Txt { text: row.modelData.name; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true }
                                RowLayout {
                                    spacing: 9
                                    Txt { visible: row.modelData.rating > 0; text: "★ " + row.modelData.rating.toFixed(1) + (row.modelData.ratings ? " (" + row.modelData.ratings.toLocaleString(Qt.locale("en_US"), "f", 0) + ")" : ""); color: Theme.warn; font.pixelSize: 13; font.weight: Font.DemiBold }
                                    Txt { visible: row.modelData.price !== ""; text: row.modelData.price; color: Theme.good; font.pixelSize: 13 }
                                    Txt {
                                        readonly property bool known: row.modelData.open !== null && row.modelData.open !== undefined
                                        visible: known || row.modelData.hours !== ""
                                        text: row.modelData.hours !== "" ? row.modelData.hours : row.modelData.open ? "Open now" : "Closed"
                                        color: !known ? Theme.muted : row.modelData.open ? Theme.good : Theme.bad
                                        font.pixelSize: 13; elide: Text.ElideRight; wrapMode: Text.NoWrap; Layout.fillWidth: true
                                    }
                                }
                                Txt { visible: row.modelData.address !== ""; text: row.modelData.address; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
                            }
                            ColumnLayout {
                                Layout.alignment: Qt.AlignTop
                                spacing: 6
                                Txt { text: row.modelData.miles.toFixed(row.modelData.miles < 10 ? 1 : 0) + " mi"; font.weight: Font.DemiBold; Layout.alignment: Qt.AlignRight }
                                Txt { visible: row.modelData.walk <= 60; text: row.modelData.walk + " min walk"; soft: true; font.pixelSize: 12; Layout.alignment: Qt.AlignRight }
                            }
                            IconBtn { glyph: "\uE8F0"; tip: "Directions in Google Maps"; onClicked: Shell.openLink(row.modelData.directions) }
                        }
                    }
                }
            }
            Item {
                Layout.fillHeight: true
                Layout.fillWidth: true
                Layout.preferredWidth: 5
                Rectangle { anchors.fill: parent; radius: Theme.radius; color: Theme.inset; border.color: Theme.line }
                TileMap {
                    id: tm
                    anchors { fill: parent; margins: 1 }
                    radius: Theme.radius - 1
                    here: page.app.overview && page.app.overview.place && !(page.d && page.d.elsewhere) ? [page.app.overview.place.lat, page.app.overview.place.lon] : null
                    onHereChanged: if (!page.d && here) jump(here[0], here[1], 14.5)
                    onMarkerPicked: i => page.pick(i)
                    onHeightChanged: page.frame()
                }
            }
        }
    }
}
