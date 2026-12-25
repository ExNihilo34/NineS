import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// Where you are, read from top to bottom: the place, what you might want now, the sky, your day, what comes next.
Item {
    id: page
    property var hub
    signal checkIn()
    readonly property var app: hub.app
    readonly property var o: app.overview
    readonly property var place: o ? o.place : null
    readonly property var now: o && o.weather ? o.weather.now || null : null
    readonly property bool abroad: !!(place && place.code && place.code.toUpperCase() !== "US")
    property var brief: o ? o.briefing : null
    property bool briefing: false
    property bool showBrief: false

    readonly property bool bare: Api.state === "off" && !o              // off, and nothing on this PC to show
    function writeBrief() {
        if (briefing) return
        briefing = true; showBrief = true
        Api.call("briefing", {}, d => { briefing = false; brief = d; app.refresh() }, m => { briefing = false; app.toast(m, "bad") })
    }
    function tick(p, been) { Api.call("trip_been", { id: o.today.id, date: o.today.date, name: p.name, been: been }, () => app.refresh(), m => app.toast(m, "bad")) }
    // The first ideas follow the clock at the place where you are.
    readonly property var ideas: {
        Fmt.tick
        const hour = Fmt.hourAt(now ? now.timezone || "" : "")
        const rest = ["Restroom", "restroom", "\uE77B", false], cash = ["Cash", "atm", "\uE8C7", false], help = ["Pharmacy", "pharmacy", "\uE95E", true]
        if (hour >= 5 && hour < 11) return [["Breakfast", "breakfast", "\uED56", true], ["Coffee", "coffee", "\uEC32", true], ["A walk", "park", "\uE706", false], ["Groceries", "grocery", "\uE7BF", true], rest, help]
        if (hour >= 11 && hour < 16) return [["Lunch", "lunch", "\uED56", true], ["Something to see", "museum", "\uE8B9", true], ["Coffee", "coffee", "\uEC32", true], ["A place to work", "coworking", "\uE7F8", true], rest, cash]
        if (hour >= 16 && hour < 22) return [["Dinner", "restaurant", "\uED56", true], ["A drink", "bar", "\uEC4F", true], ["The sunset", "viewpoint", "\uE706", false], ["The way home", "transit", "\uE7C0", false], cash, help]
        return [["Food at this hour", "restaurant", "\uED56", true], ["Late pharmacy", "pharmacy", "\uE95E", true], ["The way home", "transit", "\uE7C0", false], cash, rest, ["Hospital", "hospital", "\uE95E", false]]
    }

    component Part: ColumnLayout {
        id: part
        property string title
        property string more
        property string glyph
        signal opened()
        Layout.fillWidth: true
        spacing: 10
        Rectangle { Layout.fillWidth: true; Layout.topMargin: 8; height: 1; color: Theme.line }
        RowLayout {
            visible: part.title !== ""
            spacing: 8
            Txt { text: part.title; font.family: Theme.display; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true; Layout.topMargin: 4; Accessible.role: Accessible.Heading; Accessible.name: part.title }
            Btn { visible: part.more !== ""; small: true; kind: "ghost"; text: part.more; onClicked: part.opened() }
        }
    }

    Scroll {
        anchors.fill: parent
        contentHeight: col.implicitHeight + 34
        ColumnLayout {
            id: col
            x: 24; y: 10
            width: parent.width - 48
            spacing: 12

            // --- the place ---
            ColumnLayout {
                spacing: 2
                Txt { text: Fmt.greeting(page.now ? page.now.timezone : "", Fmt.tick) + (page.app.overviewSaved ? ", from what I saved" : page.app.early ? ", one moment" : ""); color: Theme.accent; font.weight: Font.DemiBold }
                Txt {
                    text: page.place ? (page.place.neighborhood || page.place.city || page.place.name) : page.o ? "Where are you?" : page.bare ? "Nothing saved yet" : "One moment…"
                    font.family: Theme.display; font.pixelSize: 40; font.weight: Font.Bold; font.letterSpacing: -1.2; lineHeight: 1
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: 26
                    maximumLineCount: 2; elide: Text.ElideRight; Layout.fillWidth: true
                }
                Txt { visible: text !== ""; text: page.place ? [page.place.neighborhood ? page.place.city : "", page.place.country].filter(x => x).join(", ") : ""; font.pixelSize: 16; color: Theme.text2; Layout.fillWidth: true }
                Txt { visible: page.bare; text: "NineS has not run on this PC, or not yet with a place. Press Start NineS above. Then check in with a place name or connect your phone, and this page fills by itself."; soft: true; Layout.fillWidth: true; Layout.topMargin: 6 }
                Txt { visible: !!page.o && !page.place; text: "Check in with a place name, or connect your phone and NineS follows along."; soft: true; Layout.fillWidth: true }
            }
            RowLayout {
                visible: !!page.place
                spacing: 14
                Stat { visible: !!page.now; size: 21; value: page.now ? Fmt.localTime(page.now.timezone, Fmt.tick) : ""; label: "Local time" }
                Stat { size: 21; value: page.place && page.place.since ? Fmt.lasted((Date.now() / 1000 - page.place.since) / 60 + Fmt.tick * 0) : "–"; label: "Here for" }
                Stat { size: 21; value: page.place ? Fmt.ago(page.place.updated, Fmt.tick) : ""; label: "Phone seen" }
            }
            RowLayout {
                spacing: 8
                visible: !page.bare
                Btn { kind: "primary"; text: "Brief me"; glyph: "\uE7C3"; busy: page.briefing; enabled: !!page.place && Api.on && !busy; Layout.fillWidth: true; onClicked: page.writeBrief() }
                Btn { text: "Check in"; glyph: "\uE707"; enabled: Api.on; Layout.fillWidth: true; onClicked: page.checkIn() }
            }
            // --- the plan for today, while a trip is on ---
            Part {
                id: plan
                readonly property var d: page.o ? page.o.today || null : null
                readonly property var ahead: d ? d.places.find(p => p.n === d.next) || null : null
                visible: !!d
                title: d ? d.title || "Today's plan" : ""
                more: "Whole day"
                onOpened: page.app.open("trips", { id: d.id, day: d.date })
                Txt { text: plan.d ? plan.d.label + (plan.d.places.length ? "  ·  " + (plan.ahead ? plan.d.places.filter(p => p.been).length + " of " + plan.d.places.length + " seen" : "all seen, well done") : "") : ""; color: Theme.warn; font.weight: Font.DemiBold; font.pixelSize: 13; Layout.topMargin: -8; Layout.bottomMargin: 8 }
                Bookings {
                    visible: some.length > 0
                    Layout.fillWidth: true
                    Layout.bottomMargin: 10
                    plain: true
                    trip: plan.d ? { id: plan.d.id, start: plan.d.date, bookings: plan.d.booked } : null
                    day: plan.d ? plan.d.date : ""
                    onChanged: page.app.refresh()
                    onSaid: (text, kind) => page.app.toast(text, kind)
                }
                Txt { visible: !!plan.d && plan.d.places.length === 0 && plan.d.parts.length > 0; text: plan.d ? Shell.preview(plan.d.parts.map(p => (p.when ? p.when + ": " : "") + p.text).join("\n")) : ""; color: Theme.text2; Layout.fillWidth: true }
                Repeater {
                    model: plan.d ? plan.d.places : []
                    AbstractButton {
                        id: stop
                        required property var modelData
                        required property int index
                        readonly property bool next: !!plan.ahead && plan.ahead.n === modelData.n
                        readonly property bool last: index === plan.d.places.length - 1
                        Layout.fillWidth: true
                        Layout.topMargin: -10
                        implicitHeight: words.implicitHeight + 20
                        text: modelData.n + ". " + modelData.name + (modelData.been ? ", seen" : next ? ", next" : "")
                        focusPolicy: Qt.TabFocus
                        hoverEnabled: true
                        onClicked: page.hub.lookAt(modelData)
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        background: Rectangle { x: 34; width: parent.width - 34; radius: 11; color: stop.hovered ? Theme.wash(Theme.accent, 0.1) : "transparent"; border.width: stop.visualFocus ? 2 : 0; border.color: Theme.accent }
                        contentItem: Item {
                            Rectangle { visible: !stop.last; x: 13; y: 24; width: 2; height: stop.height - 12; color: stop.modelData.been ? Theme.good : Theme.line }
                            Rectangle {
                                y: 4; width: 28; height: 28; radius: 14
                                color: stop.modelData.been ? Theme.good : stop.next ? Theme.gold : Theme.accent2
                                Txt { visible: !stop.modelData.been; anchors.centerIn: parent; text: stop.modelData.n; color: Theme.ink(stop.next ? Theme.gold : Theme.accent2); font.pixelSize: 13; font.weight: Font.Bold }
                                Icon { visible: stop.modelData.been; anchors.centerIn: parent; glyph: "\uE73E"; size: 13; color: Theme.ink(Theme.good) }
                            }
                            ColumnLayout {
                                id: words
                                x: 42; y: 2; width: parent.width - 48
                                spacing: 1
                                Txt { text: stop.modelData.name; font.pixelSize: stop.next ? 18 : 14; font.weight: stop.next ? Font.Bold : Font.DemiBold; color: stop.modelData.been ? Theme.text2 : Theme.text; Layout.fillWidth: true }
                                Txt { visible: text !== ""; text: [stop.modelData.when, stop.modelData.been || !page.place ? "" : Fmt.apart(page.place, stop.modelData).toFixed(1) + " mi away"].filter(x => x).join("  ·  "); soft: true; font.pixelSize: 12; Layout.fillWidth: true }
                                RowLayout {
                                    visible: stop.next
                                    spacing: 8
                                    Layout.topMargin: 6; Layout.bottomMargin: 4
                                    Btn { kind: "primary"; small: true; text: "Take me there"; glyph: "\uE816"; onClicked: Shell.openLink(Fmt.route([page.place || stop.modelData, stop.modelData])) }
                                    Btn { small: true; text: "Been there"; glyph: "\uE73E"; enabled: Api.on; onClicked: page.tick(stop.modelData, true) }
                                }
                            }
                            IconBtn { visible: !stop.next && Api.on && (stop.hovered || stop.visualFocus || hovered || visualFocus); anchors { right: parent.right; rightMargin: 4; top: parent.top } size: 30; glyph: stop.modelData.been ? "\uE7A7" : "\uE73E"; tip: stop.modelData.been ? "Not yet" : "Been there"; onClicked: page.tick(stop.modelData, !stop.modelData.been) }
                        }
                    }
                }
                Entry {
                    readonly property var s: plan.d ? plan.d.spent || null : null
                    glyph: "\uE8C7"; tint: Theme.good
                    name: s && s.today ? "$" + Fmt.money(s.today, 0) + " spent today" : "Write down what you spend"
                    more: s && s.each !== null ? "of $" + Fmt.money(Math.max(0, s.each), 0) : ""
                    onClicked: page.app.open("trips", { id: plan.d.id, part: "money" })
                }
            }
            Flow {
                visible: !!page.place
                Layout.fillWidth: true
                spacing: 7
                Repeater { model: page.ideas; Chip { required property var modelData; text: modelData[0]; glyph: modelData[2]; onClicked: page.hub.find(modelData[1], modelData[3], "") } }
            }
            Welcome { app: page.app; Layout.fillWidth: true }

            // --- kept places in reach ---
            Part {
                id: reach
                readonly property var rows: page.app.kept.filter(p => p.group === "Close by")
                visible: rows.length > 0
                title: "You kept these close by"
                more: "All kept"
                onOpened: page.hub.show("kept")
                Repeater {
                    model: reach.rows.slice(0, 3)
                    Entry { required property var modelData; glyph: "\uE735"; tint: Theme.gold; name: modelData.name; more: modelData.miles.toFixed(1) + " mi"; onClicked: page.hub.receive({ kept: true, id: modelData.id }) }
                }
            }

            // --- the briefing ---
            Part {
                visible: !!page.brief || page.briefing
                title: page.briefing || !page.brief ? "Your briefing" : "Briefing: " + page.brief.place
                more: page.briefing ? "" : page.showBrief ? "Show less" : "Read it"
                onOpened: page.showBrief = !page.showBrief
                Thinking { visible: page.briefing; job: "briefing"; what: "Looking around: weather, places and what's on"; lines: 4; Layout.fillWidth: true }
                Txt { visible: !page.briefing && !page.showBrief && !!page.brief; text: page.brief ? Shell.preview(page.brief.text) : ""; color: Theme.text2; font.pixelSize: 13; maximumLineCount: 3; elide: Text.ElideRight; Layout.fillWidth: true }
                Rich { visible: !page.briefing && page.showBrief && !!page.brief; source: page.brief ? page.brief.text : ""; Layout.fillWidth: true }
                RowLayout { visible: !page.briefing && !!page.brief; Txt { text: page.brief ? "Written " + Fmt.ago(page.brief.at, Fmt.tick) : ""; soft: true; font.pixelSize: 12; Layout.fillWidth: true } IconBtn { glyph: "\uE8C8"; size: 28; tip: "Copy"; onClicked: Shell.copy(Shell.plain(page.brief.text), "Briefing copied") } }
            }

            // --- the sky ---
            Part {
                id: sky
                readonly property var w: page.o && page.o.weather && page.o.weather.now ? page.o.weather : null
                readonly property var ahead: w && w.outlook && w.outlook.rain ? w.outlook : null
                visible: !!w
                RowLayout {
                    spacing: 14
                    Weather { size: 52; condition: page.now ? page.now.condition : ""; night: !!(page.place && page.place.sun && !page.place.sun.up); Layout.preferredWidth: 52; Layout.preferredHeight: 52 }
                    ColumnLayout {
                        spacing: -2
                        Txt { text: page.now ? Math.round(page.now.temp_f) + "°F, " + page.now.condition.toLowerCase() : ""; font.family: Theme.display; font.pixelSize: 21; font.weight: Font.DemiBold; Layout.fillWidth: true }
                        Txt { text: page.now ? "Feels like " + Math.round(page.now.feels_like_f) + "°" + (sky.ahead ? ". " + sky.ahead.rain : "") : ""; color: Theme.text2; font.pixelSize: 13; Layout.fillWidth: true }
                    }
                }
                Txt { visible: !!sky.ahead; text: sky.ahead ? sky.ahead.warm + " " + sky.ahead.wear : ""; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
                Hours { visible: !!sky.ahead; Layout.fillWidth: true; rows: sky.ahead ? sky.w.hours : [] }
                RowLayout {
                    spacing: 0
                    Layout.topMargin: 6
                    Repeater {
                        model: sky.w && sky.w.days ? sky.w.days.slice(0, 5) : []
                        ColumnLayout {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.maximumWidth: 200
                            spacing: 2
                            Txt { text: Fmt.weekday(modelData.date, index); font.pixelSize: 12; soft: true; Layout.alignment: Qt.AlignHCenter }
                            Weather { condition: modelData.condition; size: 28; Layout.preferredWidth: 28; Layout.preferredHeight: 28; Layout.alignment: Qt.AlignHCenter }
                            Txt { text: modelData.high_f + "° " + modelData.low_f + "°"; font.weight: Font.DemiBold; font.pixelSize: 12; Layout.alignment: Qt.AlignHCenter }
                        }
                    }
                }
                SunPath { Layout.fillWidth: true; Layout.topMargin: 4; sun: page.place ? page.place.sun || null : null; zone: page.now ? page.now.timezone || "" : "" }
            }

            // --- the day so far ---
            Part {
                visible: !!page.o && !!page.place
                title: "Your day"
                more: "Whole trail"
                onOpened: page.hub.receive({ trail: true })
                Txt { text: !page.o ? "" : page.o.stops.length ? Fmt.miles(page.o.miles_today) + " miles, " + Fmt.many(page.o.stops.length, "stop") : "No stops yet today. They appear once you stay somewhere a while."; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
                Repeater {
                    model: page.o ? page.o.stops.slice(-4) : []
                    Entry { required property var modelData; glyph: "\uE707"; name: modelData.place; more: Fmt.lasted(modelData.minutes); onClicked: page.hub.receive({ trail: true, days: 1, stop: modelData.id }) }
                }
            }

            // --- what comes next ---
            Part {
                readonly property var t: page.o ? page.o.trip : null
                visible: !!page.o
                title: "Next trip"
                more: t ? "Open" : "Plan a trip"
                onOpened: page.app.open("trips", t ? { id: t.id } : { add: true })
                RowLayout {
                    visible: !!page.o && !!page.o.trip
                    readonly property var t: page.o ? page.o.trip : null
                    spacing: 14
                    Ring { visible: !!parent.t && !!parent.t.ready && parent.t.ready[1] > 0; done: visible ? parent.t.ready[0] : 0; all: visible ? parent.t.ready[1] : 0; size: 46; words: false }
                    ColumnLayout {
                        spacing: 1
                        Txt { text: page.o && page.o.trip ? page.o.trip.title : ""; font.family: Theme.display; font.pixelSize: 19; font.weight: Font.DemiBold; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight }
                        Txt { text: page.o && page.o.trip ? [page.o.trip.countdown, page.o.trip.dates].filter(x => x).join("  ·  ") : ""; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
                        Txt { visible: text !== ""; text: { const r = page.o && page.o.trip ? page.o.trip.ready : null; return r && r[1] ? r[0] === r[1] ? "All set to go" : r[0] + " of " + r[1] + " ready" : "" } color: Theme.text2; font.pixelSize: 13 }
                    }
                }
                Txt { visible: !!page.o && !page.o.trip; text: "Nothing planned. Save a trip and NineS counts down, watches the forecast and writes the days."; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
            }

            // --- good to know ---
            Part {
                id: facts
                readonly property var m: page.o ? page.o.money : null
                visible: !!m && !!m.currency_code
                title: page.abroad ? "Good to know in " + page.place.country : "Good to know here"
                Repeater {
                    model: facts.m ? [
                        page.abroad && facts.m.usd_to_local_rate ? ["Money", "$1 = " + Fmt.money(facts.m.usd_to_local_rate) + " " + facts.m.currency_code + ". " + (facts.m.payment_norm || "")] : ["Money", facts.m.payment_norm],
                        ["Tipping", facts.m.tipping_norm], ["Emergency", facts.m.emergency_number],
                        page.abroad ? ["Plugs", facts.m.plug_types + ", " + facts.m.voltage_info] : ["Tap water", facts.m.tap_water]] : []
                    RowLayout {
                        required property var modelData
                        spacing: 10
                        Txt { text: modelData[0]; color: Theme.accent; font.pixelSize: 13; font.weight: Font.DemiBold; Layout.preferredWidth: 78; Layout.alignment: Qt.AlignTop }
                        Txt { text: modelData[1] || "–"; font.pixelSize: 13; color: Theme.text2; Layout.fillWidth: true }
                    }
                }
            }

            // --- the journal ---
            Part {
                readonly property var j: page.o ? page.o.journal : null
                visible: !!page.o
                title: "Latest in your journal"
                more: "Open"
                onOpened: page.app.open("journal")
                Txt { visible: !!parent.j; text: parent.j ? Fmt.day(parent.j.at, parent.j.zone) + (parent.j.city ? ", " + parent.j.city : "") : ""; soft: true; font.pixelSize: 12 }
                Txt { text: parent.j ? Shell.preview(parent.j.body) : "Empty so far. Write a line about today, or let NineS write the digest."; color: Theme.text2; font.pixelSize: 13; Layout.fillWidth: true; maximumLineCount: 5; elide: Text.ElideRight }
            }
        }
    }
}
