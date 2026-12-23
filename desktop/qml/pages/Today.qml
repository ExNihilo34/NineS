import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import NineS

Item {
    id: page
    property var app
    readonly property var o: app.overview
    readonly property var place: o ? o.place : null
    readonly property var now: o && o.weather ? o.weather.now : null
    readonly property bool abroad: !!(place && place.code && place.code.toUpperCase() !== "US")
    property var brief: o ? o.briefing : null
    property bool briefing: false
    property bool showBrief: false

    function receive(what) { if (what.brief) writeBrief(); if (what.checkin) checkin.open() }
    function shown() { app.refresh() }
    function writeBrief() {
        if (briefing) return
        briefing = true
        showBrief = true
        Api.call("briefing", {}, d => { briefing = false; brief = d; app.refresh() }, m => { briefing = false; app.toast(m, "bad") })
    }
    onPlaceChanged: if (place) hero.jump(place.lat, place.lon, 14.2)

    Scroll {
        anchors.fill: parent
        contentHeight: col.implicitHeight + 56
        ColumnLayout {
            id: col
            x: 28; y: 24
            width: Math.min(parent.width - 56, 1360)
            spacing: Theme.gap + 4

            // --- where you are ---
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 344
                Item {
                    id: heroBody
                    anchors.fill: parent
                    layer.enabled: true
                    layer.effect: MultiEffect { maskEnabled: true; maskSource: heroMask; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
                    TileMap { id: hero; anchors.fill: parent; interactive: false; creditRight: heroBody.width * 0.14 + 16; here: page.place ? [page.place.lat, page.place.lon] : null
                        // The place sits right of the words.
                        transform: Translate { x: heroBody.width * 0.14 } }
                    Rectangle { anchors.fill: parent; gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.wash(Theme.card, 0.98) } GradientStop { position: 0.36; color: Theme.wash(Theme.card, 0.86) } GradientStop { position: 0.62; color: Theme.wash(Theme.card, 0.12) } GradientStop { position: 1; color: Theme.wash(Theme.card, 0.0) } } }
                    Rectangle { anchors.fill: parent; gradient: Gradient { GradientStop { position: 0.6; color: "transparent" } GradientStop { position: 1; color: Theme.wash(Theme.bg, 0.55) } } }
                }
                Sky { anchors.fill: parent; anchors.margins: 1; condition: page.now ? page.now.condition : ""; sun: page.place ? page.place.sun || null : null; awake: page.app.awake && page.app.page === "today" }
                Rectangle { id: heroMask; anchors.fill: parent; radius: 26; visible: false; layer.enabled: true }
                Rectangle { anchors.fill: parent; radius: 26; color: "transparent"; border.color: Theme.line }

                ColumnLayout {
                    anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 32 }
                    width: parent.width * 0.52
                    spacing: 6
                    Txt { text: Fmt.greeting(page.now ? page.now.timezone : "", Fmt.tick) + (page.app.overviewSaved ? ", from what I saved" : page.app.early ? ", one moment" : ""); color: Theme.accent; font.weight: Font.DemiBold; font.pixelSize: 15 }
                    Txt {
                        text: page.place ? (page.place.neighborhood || page.place.city || page.place.name) : page.o ? "Where are you?" : "One moment…"
                        font.family: Theme.display; font.pixelSize: 46; font.weight: Font.Bold; font.letterSpacing: -1.4; lineHeight: 0.98
                        maximumLineCount: 2; elide: Text.ElideRight; Layout.fillWidth: true
                    }
                    Txt { visible: !!page.place; text: page.place ? [page.place.neighborhood ? page.place.city : "", page.place.country].filter(x => x).join(", ") : ""; font.pixelSize: 17; color: Theme.text2 }
                    Txt { visible: !!page.o && !page.place; text: "Check in with a place name, or connect your phone and NineS follows along."; soft: true; Layout.fillWidth: true }
                    Item { Layout.fillHeight: true }
                    RowLayout {
                        visible: !!page.place
                        spacing: 26
                        Stat { visible: !!page.now; value: page.now ? Fmt.localTime(page.now.timezone, Fmt.tick) : ""; label: "Local time"; Layout.fillWidth: false }
                        Stat { value: page.place && page.place.since ? Fmt.lasted((Date.now() / 1000 - page.place.since) / 60 + Fmt.tick * 0) : "–"; label: "Here for"; Layout.fillWidth: false }
                        Stat { value: page.place ? Fmt.ago(page.place.updated, Fmt.tick) : ""; label: "Last from your phone"; Layout.fillWidth: false }
                    }
                    RowLayout {
                        Layout.topMargin: 14
                        spacing: 10
                        Btn { kind: "primary"; text: "Brief me"; glyph: "\uE7C3"; busy: page.briefing; enabled: !!page.place && Api.on && !busy; onClicked: page.writeBrief() }
                        Btn { text: "Check in"; glyph: "\uE707"; enabled: Api.on; onClicked: checkin.open() }
                        Btn { text: "What's nearby"; glyph: "\uE721"; onClicked: page.app.open("nearby") }
                    }
                }

                // --- the weather, as glass over the map ---
                Card {
                    visible: !!page.now
                    glass: true; backdrop: heroBody
                    anchors { right: parent.right; top: parent.top; margins: 18 }
                    width: Math.min(326, parent.width * 0.36)
                    pad: 18
                    RowLayout {
                        spacing: 12
                        Weather { size: 58; condition: page.now ? page.now.condition : ""; night: !!(page.place && page.place.sun && !page.place.sun.up); Layout.preferredWidth: 58; Layout.preferredHeight: 58 }
                        ColumnLayout {
                            spacing: -3
                            Txt { text: page.now ? Math.round(page.now.temp_f) + "°F" : ""; font.family: Theme.display; font.pixelSize: 33; font.weight: Font.DemiBold; font.letterSpacing: -1 }
                            Txt { text: page.now ? page.now.condition + ", feels like " + Math.round(page.now.feels_like_f) + "°" : ""; soft: true; font.pixelSize: 12; Layout.fillWidth: true }
                        }
                    }
                    SunPath { Layout.fillWidth: true; sun: page.place ? page.place.sun || null : null; zone: page.now ? page.now.timezone || "" : "" }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                    RowLayout {
                        spacing: 0
                        Layout.fillWidth: true
                        Repeater {
                            model: page.o && page.o.weather.days ? page.o.weather.days.slice(0, 5) : []
                            ColumnLayout {
                                required property var modelData
                                required property int index
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.maximumWidth: 200
                                spacing: 2
                                Txt { text: Fmt.weekday(modelData.date, index); font.pixelSize: 11; soft: true; Layout.alignment: Qt.AlignHCenter }
                                Weather { condition: modelData.condition; size: 26; Layout.preferredWidth: 26; Layout.preferredHeight: 26; Layout.alignment: Qt.AlignHCenter }
                                Txt { text: modelData.high_f + "°"; font.weight: Font.DemiBold; font.pixelSize: 13; Layout.alignment: Qt.AlignHCenter }
                                Txt { text: modelData.low_f + "°"; soft: true; font.pixelSize: 12; Layout.alignment: Qt.AlignHCenter }
                            }
                        }
                    }
                }
            }

            // --- ask ---
            Card {
                Layout.fillWidth: true
                pad: 12
                RowLayout {
                    spacing: 10
                    Field {
                        id: quick
                        Layout.fillWidth: true
                        implicitHeight: 46
                        glyph: "\uE8BD"
                        placeholderText: "Ask about where you are, somewhere else, or a trip"
                        onAccepted: if (text.trim()) { page.app.open("ask", { text: text.trim() }); clear() }
                    }
                    Repeater {
                        model: page.width > 1050 ? ["What's worth doing tonight?", "Good coffee near me"] : []
                        Chip { required property string modelData; text: modelData; onClicked: page.app.open("ask", { text: modelData }) }
                    }
                    Btn { kind: "primary"; glyph: "\uE724"; text: "Ask"; enabled: quick.text.trim() !== "" && Api.on; onClicked: quick.accepted() }
                }
            }

            Welcome { app: page.app; Layout.fillWidth: true }

            // --- the next hours ---
            Card {
                id: hours
                readonly property var w: page.o && page.o.weather && page.o.weather.outlook && page.o.weather.outlook.rain ? page.o.weather : null
                visible: !!w
                Layout.fillWidth: true
                Heading { icon: "\uE823"; title: hours.w ? hours.w.outlook.rain : ""; sub: hours.w ? hours.w.outlook.warm + " " + hours.w.outlook.wear : ""
                    Rectangle { width: 16; height: 3; radius: 2; color: Theme.accent } Txt { text: "Temperature"; soft: true; font.pixelSize: 12; Layout.rightMargin: 8 }
                    Rectangle { width: 9; height: 12; radius: 3; color: Theme.accent } Txt { text: "Chance of rain"; soft: true; font.pixelSize: 12 } }
                Hours { Layout.fillWidth: true; Layout.topMargin: 4; rows: hours.w ? hours.w.hours : [] }
            }

            // --- the briefing ---
            Card {
                visible: !!page.brief || page.briefing
                Layout.fillWidth: true
                Heading {
                    icon: "\uE7C3"; title: page.briefing ? "Your briefing" : page.brief ? "Briefing: " + page.brief.place : ""
                    sub: page.briefing || !page.brief ? "" : "Written " + Fmt.ago(page.brief.at, Fmt.tick)
                    IconBtn { visible: !page.briefing; glyph: "\uE8C8"; tip: "Copy"; onClicked: Shell.copy(Shell.plain(page.brief.text), "Briefing copied") }
                    Btn { visible: !page.briefing; small: true; kind: "ghost"; text: page.showBrief ? "Show less" : "Read it"; onClicked: page.showBrief = !page.showBrief }
                }
                Thinking { visible: page.briefing; job: "briefing"; what: "Looking around: weather, places and what's on"; lines: 4; Layout.fillWidth: true }
                Rich { visible: !page.briefing && page.showBrief && !!page.brief; source: page.brief ? page.brief.text : ""; Layout.fillWidth: true; Layout.maximumWidth: 860 }
                Txt { visible: !page.briefing && !page.showBrief && !!page.brief; text: page.brief ? Shell.preview(page.brief.text) : ""; soft: true; maximumLineCount: 2; elide: Text.ElideRight; Layout.fillWidth: true }
            }

            // --- the day in cards ---
            GridLayout {
                Layout.fillWidth: true
                columns: page.width > 1020 ? 3 : 2
                columnSpacing: Theme.gap
                rowSpacing: Theme.gap + 4
                component Tile: Card { Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1; Layout.minimumHeight: 214 }

                Tile {
                    hoverable: true
                    onClicked: page.app.open("map", { days: 1 })
                    Heading { icon: "\uE707"; title: "Today's trail" }
                    RowLayout {
                        Layout.fillWidth: true
                        Stat { value: page.o ? Fmt.miles(page.o.miles_today) : "–"; label: "miles" }
                        Stat { value: page.o ? page.o.stops.length : "–"; label: page.o && page.o.stops.length === 1 ? "stop" : "stops" }
                    }
                    Repeater {
                        model: page.o ? page.o.stops.slice(-3) : []
                        RowLayout {
                            required property var modelData
                            spacing: 10
                            Rectangle { width: 7; height: 7; radius: 4; color: Theme.accent2 }
                            Txt { text: modelData.place; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap; font.pixelSize: 13 }
                            Txt { text: Fmt.lasted(modelData.minutes); soft: true; font.pixelSize: 13 }
                        }
                    }
                    Txt { visible: !!page.o && page.o.stops.length === 0; text: "No stops yet today. They appear once you stay somewhere a while."; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
                    Item { Layout.fillHeight: true }
                }
                Tile {
                    hoverable: true
                    onClicked: page.app.open("trips", page.o && page.o.trip ? { id: page.o.trip.id } : { add: true })
                    readonly property var t: page.o ? page.o.trip : null
                    Heading { icon: "\uE709"; title: "Next trip" }
                    Txt { visible: !!parent.parent.t; text: parent.parent.t ? parent.parent.t.title : ""; font.family: Theme.display; font.pixelSize: 23; font.weight: Font.DemiBold; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight }
                    Txt { visible: !!parent.parent.t; text: parent.parent.t ? parent.parent.t.dates : ""; soft: true; Layout.fillWidth: true }
                    Chip { visible: !!parent.parent.t && parent.parent.t.countdown !== ""; on: true; text: parent.parent.t ? parent.parent.t.countdown : ""; glyph: "\uE787"; enabled: false }
                    RowLayout {
                        id: readiness
                        readonly property var r: page.o && page.o.trip && page.o.trip.ready ? page.o.trip.ready : [0, 0]
                        visible: r[1] > 0; spacing: 10; Layout.topMargin: 4
                        Ring { done: readiness.r[0]; all: readiness.r[1]; size: 34; words: false }
                        Txt { text: readiness.r[0] === readiness.r[1] ? "All set to go" : readiness.r[0] + " of " + readiness.r[1] + " ready"; font.pixelSize: 13; color: Theme.text2; Layout.fillWidth: true }
                    }
                    Txt { visible: !parent.parent.t; text: "Nothing planned. Save a trip and NineS counts down, watches the forecast and writes the days."; soft: true; Layout.fillWidth: true }
                    Item { Layout.fillHeight: true }
                    Btn { visible: !parent.parent.t; small: true; text: "Plan a trip"; glyph: "\uE710"; onClicked: page.app.open("trips", { add: true }) }
                }
                Tile {
                    hoverable: true
                    onClicked: page.app.open("journal")
                    readonly property var j: page.o ? page.o.journal : null
                    Heading { icon: "\uE82D"; title: "Latest in your journal"; sub: parent.parent.j ? Fmt.day(parent.parent.j.at) + (parent.parent.j.city ? ", " + parent.parent.j.city : "") : "" }
                    Txt { text: parent.parent.j ? Shell.preview(parent.parent.j.body) : "Empty so far. Write a line about today, or let NineS write the digest."; color: Theme.text2; font.pixelSize: 13; Layout.fillWidth: true; Layout.fillHeight: true; maximumLineCount: 6; elide: Text.ElideRight; verticalAlignment: Text.AlignTop }
                }
                Tile {
                    id: facts
                    Layout.columnSpan: page.width > 1020 ? 3 : 2
                    Layout.minimumHeight: 0
                    readonly property var m: page.o ? page.o.money : null
                    visible: !!m && !!m.currency_code
                    Heading { icon: "\uE946"; title: page.abroad ? "Good to know in " + page.place.country : "Good to know here" }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: page.width > 1020 ? 4 : 2
                        columnSpacing: 26; rowSpacing: 14
                        Repeater {
                            model: facts.m ? [
                                page.abroad && facts.m.usd_to_local_rate ? ["Money", "$1 = " + Fmt.money(facts.m.usd_to_local_rate) + " " + facts.m.currency_code] : ["Money", facts.m.payment_norm],
                                ["Tipping", facts.m.tipping_norm], ["Emergency", facts.m.emergency_number],
                                page.abroad ? ["Plugs", facts.m.plug_types + ", " + facts.m.voltage_info] : ["Tap water", facts.m.tap_water]] : []
                            ColumnLayout {
                                required property var modelData
                                Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop
                                spacing: 3
                                Txt { text: modelData[0]; color: Theme.accent; font.pixelSize: 12; font.weight: Font.DemiBold }
                                Txt { text: modelData[1] || "–"; font.pixelSize: 13; color: Theme.text2; Layout.fillWidth: true }
                            }
                        }
                    }
                }
            }
        }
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
            Api.call("checkin", { place: where.text }, d => { busy = false; close(); where.clear(); page.app.toast("Checked in at " + d.place, "ok"); page.app.refresh(); if (alsoBrief.on) page.writeBrief() }, m => { busy = false; page.app.toast(m, "bad") })
        }
        Field { id: where; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "Neighborhood, landmark, address or map link"; onAccepted: checkin.send() }
        RowLayout { spacing: 12; Toggle { id: alsoBrief; name: "Also write a briefing"; on: true; onFlipped: to => on = to } Txt { text: "Also write a briefing about it" } }
        footer: [ Item { Layout.fillWidth: true }, Btn { text: "Cancel"; onClicked: checkin.close() }, Btn { kind: "primary"; text: "Check in"; busy: checkin.busy; onClicked: checkin.send() } ]
    }
}
