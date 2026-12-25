import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic
import NineS

// The toolkit: the tools stand in a list that already says what you mostly come for (the number to call, today's rate, your
// hotel). The chosen one is beside it; what has a place in the world (help near you, your hotel) is on the map.
Item {
    id: page
    property var app
    property string tool: "money"
    readonly property var money: app.overview ? app.overview.money : null
    readonly property var hotelNow: app.overview ? app.overview.hotel : null
    readonly property var sosNow: String(page.money && page.money.emergency_number || "").split(" / ").map(t => (/^[\d ]+/.exec(t.trim()) || [""])[0].trim()).filter((t, i, l) => t && l.indexOf(t) === i).slice(0, 3).join(", ")
    readonly property var tools: [
        { key: "money", label: "Money", glyph: "\uE8C7", now: money && money.local_to_usd_rate && money.currency_code !== "USD" ? "1 " + money.currency_code + " is " + Fmt.money(money.local_to_usd_rate, money.local_to_usd_rate < 0.1 ? 4 : 2) + " USD" : "Convert any two currencies" },
        { key: "phrase", label: "Say it", glyph: "\uE775", now: book && book.phrases.length ? Fmt.many(book.phrases.length, "phrase") + " in your book" : "In the language of the place" },
        { key: "emergency", label: "Emergency", glyph: "\uE7BA", now: sosNow ? "Call " + sosNow : "Numbers, hospitals, pharmacies" },
        { key: "hotel", label: "Taxi card", glyph: "\uE804", now: hotelNow ? hotelNow.name : "Your hotel, in the local script" },
        { key: "prep", label: "Before a trip", glyph: "\uE8FD", now: "Visas, plugs, money, packing" },
        { key: "report", label: "Report on a place", glyph: "\uE7C3", now: "What it is like there" },
        { key: "offline", label: "Offline pack", glyph: "\uE896", now: "One page for your phone" }]
    readonly property bool pinned: tool === "emergency" || tool === "hotel"        // what it says has a place in the world
    readonly property bool going: tool === "prep" || tool === "report"
    readonly property bool mapped: pinned || width >= 1900                          // a very wide window keeps the map in any case
    readonly property bool narrow: width < 1000
    property var results: ({})
    property var waiting: ({})
    function receive(q) { if (typeof q === "string") tool = q; else { tool = q.tool; if (q.tool === "prep") { prepWhere.text = q.place; prepDay.value = q.date || "" } } shown() }
    // What your trips already say: the stays you booked, where you are going, and the towns you may ask about.
    property var trips: []
    readonly property var ahead: trips.filter(t => t.status !== "past")
    readonly property var stays: [].concat(...ahead.map(t => t.bookings.filter(b => b.kind === "stay").map(b => ({ trip: t.id, city: t.city || t.title, booking: b.id, title: b.title, day: b.date }))))
    function loadTrips() { Api.call("trips", {}, d => { trips = d.trips; if (going) draw() }, () => {}) }
    function shown() { if (["hotel", "prep", "report"].includes(tool)) loadTrips(); if (tool === "emergency" && !results.emergency && Api.on) run("emergency", "emergency", {}, () => draw()); if (tool === "money" && !results.money) convert(); loadBook() }
    onToolChanged: Qt.callLater(() => { shown(); draw() })      // once everything that hangs on the tool has settled
    function run(slot, action, params, then) {
        if (waiting[slot]) return
        waiting = Object.assign({}, waiting, { [slot]: true })
        const done = () => waiting = Object.assign({}, waiting, { [slot]: false })
        Api.call(action, params, d => { done(); results = Object.assign({}, results, { [slot]: d }); if (then) then(d) }, m => { done(); app.toast(m, "bad") })
    }
    function convert() { if (!Api.on || !(+amount.text > 0)) return; run("money", "convert", { amount: +amount.text, from: from.text, to: to.text }); lookBack() }
    property var rates: null
    function lookBack() {
        const a = from.text.toUpperCase(), b = to.text.toUpperCase()
        if (a.length === 3 && b.length === 3 && !(rates && rates.from === a && rates.to === b)) Api.call("rates", { from: a, to: b }, d => rates = d, () => rates = null)
    }
    Connections { target: page.app; function onOverviewChanged() { page.draw(); if (page.money && page.money.currency_code && page.unsure) { page.local(); if (page.tool === "money") page.convert() } } }
    property bool unsure: true                             // no place yet: euros stand there until the money of the place is known
    function local() { unsure = !(money && money.currency_code); from.text = unsure || money.currency_code === "USD" ? "EUR" : money.currency_code }
    Component.onCompleted: { local(); shown() }


    // --- the phrasebook ---
    property var book: null
    property string country: ""                           // the country code the next phrase is for
    property string open: ""                              // the phrase on the big card
    readonly property var land: book ? book.places.find(p => p.code === country) || null : null
    readonly property var said: book ? book.phrases.filter(p => !country || p.code === country) : []
    readonly property var phrase: said.find(p => p.id === open) || said[0] || null
    function loadBook() { Api.call("phrases", {}, d => { book = d; if (!d.places.some(p => p.code === country)) country = d.places.length ? d.places[0].code : "" }, () => {}) }
    function sayIt(text, again) {
        if (!text.trim() || !land) return
        run("phrase", "phrase", { text: text, country: land.country, code: land.code, again: !!again }, d => { open = d.phrase.id; say.text = ""; loadBook() })
    }
    property string sounding: ""
    function hear(p) { if (sounding) return; sounding = p.id; Api.call("phrase_sound", { id: p.id }, d => { sounding = ""; Shell.play(d.audio); if (!p.heard) loadBook() }, m => { sounding = ""; app.toast(m, "bad") }) }

    // --- the map: help near you, or the hotel ---
    property var pins: []
    property int pin: -1
    readonly property var me: app.overview && app.overview.place ? [app.overview.place.lat, app.overview.place.lon] : null
    function draw() {
        const e = results.emergency, c = results.hotel || hotelNow
        pin = -1
        if (tool === "emergency") pins = e ? e.hospitals.map(p => ({ lat: p.lat, lon: p.lon, size: 11, label: "H", color: String(Theme.bad), p: p })).concat(e.pharmacies.map(p => ({ lat: p.lat, lon: p.lon, size: 9, label: "+", color: String(Theme.good), p: p }))) : []
        else if (going) pins = ahead.filter(t => t.lat || t.lon).map(t => ({ lat: t.lat, lon: t.lon, size: 12, p: { name: t.title }, trip: t }))
        else pins = tool === "hotel" && c && (c.lat || c.lon) ? [{ lat: c.lat, lon: c.lon, size: 12, color: String(Theme.gold), p: c }] : []
        tm.map.markers = JSON.stringify(pins.map(p => ({ lat: p.lat, lon: p.lon, size: p.size, label: p.label, color: p.color })))
        tm.map.selected = -1
        frame(false)
    }
    function frame(slow) {
        const at = pins.map(p => [p.lat, p.lon])
        if (tm.here && (tool === "emergency" || !at.length)) at.push(tm.here)
        if (at.length > 1) tm.show(at, 80, slow); else if (at.length) { if (slow) tm.go(at[0][0], at[0][1], 15); else tm.jump(at[0][0], at[0][1], 15) }
    }
    function toPin(p) { pin = pins.findIndex(x => x.lat === p.lat && x.lon === p.lon && x.p.name === p.name); tm.map.selected = pin; if (pin >= 0) tm.go(p.lat, p.lon, Math.max(15, tm.map.zoom)) }
    TileMap {
        id: tm
        anchors.fill: parent
        visible: page.mapped
        here: page.me
        coverLeft: work.x + work.width
        onCoversChanged: settle.restart()
        onWidthChanged: settle.restart()
        onMarkerPicked: i => { page.pin = i; tm.map.selected = i; const t = i >= 0 ? page.pins[i].trip : null; if (t && page.tool === "prep") { prepWhere.text = t.title; prepDay.value = t.start } else if (t) there.text = t.title }
    }
    Timer { id: settle; interval: 200; onTriggered: if (page.mapped && page.pin < 0) page.frame(false) }

    component Answer: ColumnLayout {
        id: answer
        property string slot
        property string what
        visible: !!page.waiting[slot] || !!(page.results[slot] && page.results[slot].text)
        Layout.fillWidth: true
        Layout.topMargin: 6
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        Thinking { visible: !!page.waiting[answer.slot]; job: ({ sosText: "emergency_advice", prep: "prep", report: "briefing", hotelTips: "hotel_tips" })[answer.slot] || ""; what: answer.what; lines: 4; Layout.fillWidth: true; Layout.topMargin: 10 }
        RowLayout {
            visible: !page.waiting[answer.slot]
            Layout.topMargin: 6
            Rich { source: page.results[answer.slot] && page.results[answer.slot].text || ""; Layout.fillWidth: true }
            IconBtn { glyph: "\uE8C8"; tip: "Copy"; Layout.alignment: Qt.AlignTop; onClicked: Shell.copy(Shell.plain(page.results[answer.slot].text), "Copied") }
        }
    }
    component Known: ColumnLayout {                         // what NineS knows already, so nobody types it a second time
        property string label
        default property alias chips: row.data
        Layout.fillWidth: true
        spacing: 8
        Txt { text: parent.label; soft: true; font.pixelSize: 13 }
        Flow { id: row; Layout.fillWidth: true; spacing: 8 }
    }
    component Tool: ColumnLayout {                          // one tool's page: a title and what belongs to it
        property string key
        property string title
        property string sub
        visible: page.tool === key
        Layout.fillWidth: true
        Layout.maximumWidth: page.pinned ? -1 : 1120
        spacing: 16
        Heading { big: true; title: parent.title; sub: parent.sub; Layout.bottomMargin: 2 }
        Txt { visible: Api.state === "off" && parent.key !== "phrase"; text: "This one works while NineS is running. Start it with the button above."; color: Theme.warn; Layout.fillWidth: true }
    }

    // --- the list ---
    Card {
        id: list
        glass: true; deep: true; backdrop: page.mapped ? tm : null
        x: 14; y: 14
        width: page.narrow ? 76 : 292
        height: page.height - 28
        radius: 24; pad: 0; gap: 0
        ColumnLayout {
            Layout.margins: page.narrow ? 8 : 12
            Layout.topMargin: 20
            spacing: 4
            Txt { visible: !page.narrow; text: "Toolkit"; font.family: Theme.display; font.pixelSize: 28; font.weight: Font.Bold; font.letterSpacing: -0.5; Layout.leftMargin: 12; Layout.bottomMargin: 10; Accessible.role: Accessible.Heading; Accessible.name: text }
            Repeater {
                model: page.tools
                AbstractButton {
                    id: entry
                    required property var modelData
                    readonly property bool on: page.tool === modelData.key
                    Layout.fillWidth: true
                    implicitHeight: page.narrow ? 52 : 62
                    text: modelData.label
                    Accessible.name: modelData.label + ". " + modelData.now
                    Accessible.description: on ? "Open" : ""
                    focusPolicy: Qt.TabFocus
                    hoverEnabled: true
                    onClicked: page.tool = modelData.key
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    ToolTip.visible: page.narrow && (hovered || visualFocus)
                    ToolTip.text: modelData.label
                    ToolTip.delay: 300
                    background: Rectangle { radius: 14; color: entry.on ? Theme.wash(Theme.accent, 0.18) : entry.hovered ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: entry.visualFocus ? 2 : 0; border.color: Theme.accent }
                    contentItem: Item {
                        Icon { x: page.narrow ? (parent.width - width) / 2 : 14; anchors.verticalCenter: parent.verticalCenter; glyph: entry.modelData.glyph; size: 19; color: entry.modelData.key === "emergency" ? Theme.bad : entry.on ? Theme.accent : Theme.text2 }
                        Column {
                            visible: !page.narrow
                            x: 50; width: parent.width - 60
                            anchors.verticalCenter: parent.verticalCenter
                            Txt { text: entry.modelData.label; width: parent.width; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                            Txt { text: entry.modelData.now; width: parent.width; soft: true; font.pixelSize: 13; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                        }
                    }
                }
            }
            Item { Layout.fillHeight: true }
        }
    }

    Card {
        id: work
        glass: true; deep: true; backdrop: page.mapped ? tm : null
        x: list.x + list.width + 12; y: 14
        width: page.pinned ? Math.min(560, Math.max(420, (page.width - x) * 0.5)) : Math.min(page.mapped ? 1080 : 1240, page.width - x - 14)
        height: page.height - 28
        radius: 24; pad: 0; gap: 0
        Scroll {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: col.implicitHeight + 50
            ColumnLayout {
                id: col
                x: 28; y: 22
                width: parent.width - 56
                spacing: 16

                // money
                Tool {
                    key: "money"; title: "Money"; sub: "At today's rate, and what the notes in your hand are worth."
                    GridLayout {
                        Layout.fillWidth: true
                        columns: work.width > 940 ? 2 : 1
                        columnSpacing: 44; rowSpacing: 22
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop
                            spacing: 14
                            RowLayout {
                                spacing: 14
                                Field { id: amount; text: "100"; Layout.fillWidth: true; implicitHeight: 62; font.pixelSize: 28; font.family: Theme.display; font.weight: Font.DemiBold; placeholderText: "Amount"; validator: DoubleValidator { bottom: 0; notation: DoubleValidator.StandardNotation; locale: "en_US" } onTextChanged: slow.restart(); onAccepted: page.convert() }
                                Field { id: from; Layout.preferredWidth: 104; implicitHeight: 62; clearable: false; maximumLength: 3; font.pixelSize: 21; font.weight: Font.DemiBold; font.capitalization: Font.AllUppercase; horizontalAlignment: Text.AlignHCenter; placeholderText: "From"; onTextChanged: if (text.length === 3) slow.restart(); onAccepted: page.convert() }
                                IconBtn { size: 44; glyph: "\uE8AB"; tip: "Swap"; onClicked: { const a = from.text; from.text = to.text; to.text = a } }
                                Field { id: to; text: "USD"; Layout.preferredWidth: 104; implicitHeight: 62; clearable: false; maximumLength: 3; font.pixelSize: 21; font.weight: Font.DemiBold; font.capitalization: Font.AllUppercase; horizontalAlignment: Text.AlignHCenter; placeholderText: "To"; onTextChanged: if (text.length === 3) slow.restart(); onAccepted: page.convert() }
                                Timer { id: slow; interval: 450; onTriggered: page.convert() }
                            }
                            Flow { Layout.fillWidth: true; spacing: 8; Repeater { model: ["EUR", "GBP", "JPY", "MXN", "CAD", "THB", "KRW", "CHF", "AUD"]; Chip { required property string modelData; text: modelData; on: from.text.toUpperCase() === modelData; onClicked: from.text = modelData } } }
                            ColumnLayout {
                                readonly property var r: page.results.money || null
                                visible: !!r
                                spacing: 4
                                Layout.topMargin: 8
                                Txt { text: parent.r ? Fmt.money(parent.r.result) + " " + parent.r.to : ""; font.family: Theme.display; font.pixelSize: 50; font.weight: Font.Bold; font.letterSpacing: -1.5; color: Theme.accent; Layout.fillWidth: true; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 24; wrapMode: Text.NoWrap }
                                Txt { text: parent.r ? "1 " + parent.r.from + " = " + Fmt.money(parent.r.rate, parent.r.rate < 0.1 ? 5 : 4) + " " + parent.r.to + ", today's rate" : ""; soft: true }
                            }
                            RowLayout {
                                visible: !!page.results.money
                                Layout.topMargin: 8
                                spacing: 10
                                Repeater { model: [5, 20, 50, 100]; Rectangle { required property int modelData; Layout.fillWidth: true; height: 62; radius: 13; color: Theme.inset; border.color: Theme.line; ColumnLayout { anchors.centerIn: parent; spacing: 0; Txt { text: modelData + " " + (page.results.money ? page.results.money.to : ""); soft: true; font.pixelSize: 12; Layout.alignment: Qt.AlignHCenter } Txt { text: page.results.money && page.results.money.rate ? "≈ " + Fmt.money(modelData / page.results.money.rate, modelData / page.results.money.rate > 100 ? 0 : 2) + " " + page.results.money.from : ""; font.weight: Font.DemiBold; Layout.alignment: Qt.AlignHCenter } } } }
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop
                            spacing: 14
                            visible: !!moves.r || !!(page.money && page.money.tipping_norm)      // from the data: a child of something hidden never counts as visible
                            ColumnLayout {
                                id: moves
                                readonly property var r: page.rates && page.results.money && page.rates.from === page.results.money.from && page.rates.to === page.results.money.to && page.rates.points.length ? page.rates : null
                                visible: !!r
                                Layout.fillWidth: true
                                spacing: 14
                                Heading { icon: "\uE9D2"; title: moves.r ? moves.r.text : ""; sub: moves.r ? "1 " + moves.r.from + " in " + moves.r.to + ", the European Central Bank's daily rate. Cards and cash cost a little more." : "" }
                                Spark { Layout.fillWidth: true; points: moves.r ? moves.r.points : []; write: v => Fmt.money(v, v < 0.1 ? 5 : v < 20 ? 3 : 2) }
                            }
                            ColumnLayout {
                                id: paying
                                visible: !!page.money && !!page.money.tipping_norm
                                Layout.fillWidth: true
                                Layout.topMargin: 10
                                Heading { icon: "\uE946"; title: "Paying where you are" }
                                Txt { text: page.money && page.money.tipping_norm || ""; color: Theme.text2; Layout.fillWidth: true }
                                Txt { text: page.money && page.money.payment_norm || ""; color: Theme.text2; Layout.fillWidth: true }
                            }
                        }
                    }
                }

                // phrases
                Tool {
                    key: "phrase"; title: "Say it"; sub: "Every phrase stays in your book with its sound, so it works again with no signal."
                    Flow {
                        visible: !!page.book && page.book.places.length > 0
                        Layout.fillWidth: true
                        spacing: 8
                        Repeater { model: page.book ? page.book.places : []; Chip { required property var modelData; text: modelData.country + (modelData.why === "in your book" ? "" : ", " + modelData.why); on: page.country === modelData.code; onClicked: { page.country = modelData.code; page.open = "" } } }
                        Chip { text: "Another country"; glyph: "\uE710"; on: other.visible; onClicked: { other.visible = !other.visible; if (other.visible) otherName.forceActiveFocus() } }
                    }
                    RowLayout {
                        id: other
                        visible: !!page.book && page.book.places.length === 0
                        spacing: 10
                        Field { id: otherName; Layout.fillWidth: true; Layout.maximumWidth: 380; glyph: "\uE707"; placeholderText: "Country"; onAccepted: go(); function go() { if (text.trim()) page.run("essentials", "phrase_essentials", { country: text }, () => { text = ""; other.visible = false; page.country = ""; page.loadBook() }) } }
                        Btn { text: "Get " + (page.book ? page.book.essentials : 12) + " phrases for it"; busy: !!page.waiting.essentials; enabled: Api.on && !busy && otherName.text.trim() !== ""; onClicked: otherName.go() }
                    }
                    RowLayout {
                        visible: !!page.land
                        spacing: 10
                        Field { id: say; Layout.fillWidth: true; placeholderText: "What do you need to say? In English"; onAccepted: page.sayIt(text) }
                        Btn { kind: "primary"; text: "Translate"; busy: !!page.waiting.phrase; enabled: Api.on && !busy && say.text.trim() !== ""; onClicked: page.sayIt(say.text) }
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: work.width > 860 ? 2 : 1
                        columnSpacing: 32; rowSpacing: 20
                        ColumnLayout {
                            visible: !!page.phrase
                            Layout.fillWidth: true; Layout.preferredWidth: 5; Layout.alignment: Qt.AlignTop
                            Layout.row: 0; Layout.column: parent.columns - 1
                            spacing: 8
                            Txt { text: page.phrase ? page.phrase.said : ""; soft: true; Layout.fillWidth: true }
                            Txt { text: page.phrase ? page.phrase.local : ""; font.pixelSize: text.length > 60 ? 28 : 38; font.weight: Font.Bold; lineHeight: 1.15; Layout.fillWidth: true }
                            Txt { visible: text !== ""; text: page.phrase ? page.phrase.sound : ""; color: Theme.accent; font.pixelSize: 19; font.weight: Font.DemiBold; Layout.fillWidth: true }
                            Txt { visible: text !== ""; text: page.phrase ? page.phrase.tip : ""; color: Theme.text2; Layout.fillWidth: true; Layout.topMargin: 4 }
                            Flow {
                                Layout.fillWidth: true
                                Layout.topMargin: 10
                                spacing: 8
                                Btn { visible: !!page.phrase && page.phrase.lang !== ""; kind: "primary"; text: "Hear it"; glyph: "\uE768"; busy: !!page.phrase && page.sounding === page.phrase.id; onClicked: page.hear(page.phrase) }
                                Btn { text: "Show it big"; glyph: "\uE740"; onClicked: big.show(page.phrase.local, page.phrase.said) }
                                IconBtn { size: 40; glyph: "\uE8C8"; tip: "Copy"; onClicked: Shell.copy(page.phrase.local, "Copied") }
                                IconBtn { size: 40; glyph: "\uE72C"; tip: "Write it anew"; enabled: Api.on && !page.waiting.phrase; onClicked: page.sayIt(page.phrase.said, true) }
                                IconBtn { size: 40; glyph: "\uE74D"; tip: "Take it out of the book"; enabled: Api.on; onClicked: page.run("drop", "phrase_drop", { id: page.phrase.id }, () => { page.open = ""; undo.restart(); page.loadBook() }) }
                                Btn { visible: undo.running; kind: "ghost"; text: "Bring it back"; onClicked: { undo.stop(); page.run("drop", "phrase_restore", {}, d => { page.open = d.phrase.id; page.loadBook() }) } Timer { id: undo; interval: 12000 } }
                            }
                            Txt { text: (page.phrase && page.phrase.language ? page.phrase.language + ". " : "") + "Written by NineS, not by a person who speaks it. For allergies and medicine, show the words and make sure they were understood."; soft: true; font.pixelSize: 12; Layout.fillWidth: true; Layout.topMargin: 8 }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.preferredWidth: 4; Layout.alignment: Qt.AlignTop
                            Layout.row: parent.columns > 1 ? 0 : 1; Layout.column: 0
                            spacing: 2
                            Repeater {
                                model: page.said
                                AbstractButton {
                                    id: line
                                    required property var modelData
                                    readonly property bool on: !!page.phrase && page.phrase.id === modelData.id
                                    Layout.fillWidth: true
                                    implicitHeight: 58
                                    text: modelData.said
                                    Accessible.name: modelData.said + ": " + modelData.local
                                    focusPolicy: Qt.TabFocus
                                    hoverEnabled: true
                                    onClicked: page.open = modelData.id
                                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                                    background: Rectangle { radius: 12; color: line.on ? Theme.wash(Theme.accent, 0.18) : line.hovered ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: line.visualFocus ? 2 : 0; border.color: Theme.accent }
                                    contentItem: RowLayout {
                                        spacing: 6
                                        Column {
                                            Layout.fillWidth: true; Layout.leftMargin: 12
                                            Txt { width: parent.width; text: line.modelData.said; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                                            Txt { width: parent.width; text: line.modelData.local; color: Theme.text2; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                                        }
                                        IconBtn { visible: line.modelData.lang !== "" && (line.modelData.heard || Api.on); Layout.rightMargin: 6; size: 34; glyph: "\uE767"; tip: "Hear “" + line.modelData.said + "”"; onClicked: page.hear(line.modelData) }
                                    }
                                }
                            }
                            Btn {
                                visible: !!page.land && Api.on && page.said.length < (page.book ? page.book.essentials : 12)
                                Layout.topMargin: 8
                                text: page.waiting.essentials ? "Writing them" : page.said.length ? "Add the essentials" : "Start with the essentials"
                                glyph: "\uE710"; busy: !!page.waiting.essentials; enabled: !busy
                                onClicked: page.run("essentials", "phrase_essentials", { country: page.land.country, code: page.land.code }, d => { page.app.toast(d.added ? Fmt.many(d.added, "phrase") + " added. Their sounds follow." : "They are all there", "ok"); page.open = ""; page.loadBook() })
                            }
                        }
                    }
                }

                // emergency
                Tool {
                    key: "emergency"; title: "Emergency"
                    ColumnLayout {
                        id: sos
                        // The number and the address are known already and stand here at once, also while NineS is off; hospitals follow.
                        readonly property var here: page.app.overview ? page.app.overview.place : null
                        readonly property var r: page.results.emergency || (here ? { number: page.money ? page.money.emergency_number || "" : "", place: here.name, address: here.address || "" } : null)
                        Layout.fillWidth: true
                        spacing: 8
                        Txt { visible: !!sos.r; text: "Call"; soft: true }
                        Flow {
                            visible: !!sos.r
                            Layout.fillWidth: true
                            spacing: 44
                            Repeater {
                                // "110 (Police) / 119 (Ambulance & Fire)" becomes two big numbers with a word under each
                                model: sos.r ? String(sos.r.number || "Ask anyone near you for the local number. 112 works from many cell phones.").split(" / ").map(t => /^([\d ]+(?:or [\d ]+)?)(?:\((.*)\))?$/.exec(t.trim()) || ["", "", t]) : []
                                Column {
                                    required property var modelData
                                    Txt { visible: text !== ""; text: (modelData[1] || "").trim(); font.family: Theme.display; font.pixelSize: 58; font.weight: Font.Bold; font.letterSpacing: -1; color: Theme.bad; wrapMode: Text.NoWrap }
                                    Txt { text: modelData[2] ? modelData[2].charAt(0).toUpperCase() + modelData[2].slice(1) : "For any emergency"; width: Math.min(implicitWidth, 560); color: Theme.text2; font.weight: Font.DemiBold }
                                }
                            }
                        }
                        Txt { visible: !!sos.r && /^\d/.test(sos.r.number); text: "Numbers can change. These come from public lists that agree with each other; the front desk can confirm."; soft: true; font.pixelSize: 12; Layout.fillWidth: true }
                        Txt { visible: !!sos.r; text: "You are at"; soft: true; Layout.topMargin: 6 }
                        RowLayout { visible: !!sos.r; Txt { text: sos.r ? (sos.r.address || sos.r.place) : ""; font.pixelSize: 18; font.weight: Font.DemiBold; Layout.fillWidth: true } IconBtn { glyph: "\uE8C8"; tip: "Copy the address"; onClicked: Shell.copy(sos.r.address || sos.r.place, "Address copied") } }
                    }
                    Thinking { visible: !!page.waiting.emergency; what: "Looking for hospitals and pharmacies around you"; Layout.fillWidth: true }
                    Repeater {
                        model: page.results.emergency && !page.waiting.emergency ? [["Hospitals", page.results.emergency.hospitals, Theme.bad], ["Pharmacies", page.results.emergency.pharmacies, Theme.good]] : []
                        ColumnLayout {
                            id: kinds
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 2
                            RowLayout { spacing: 9; Rectangle { width: 11; height: 11; radius: 6; color: kinds.modelData[2] } Txt { text: kinds.modelData[0]; font.pixelSize: 17; font.weight: Font.DemiBold; Accessible.role: Accessible.Heading; Accessible.name: text } }
                            Txt { visible: kinds.modelData[1].length === 0; text: "The map services gave none just now."; soft: true; Layout.fillWidth: true }
                            Repeater {
                                model: kinds.modelData[1]
                                AbstractButton {
                                    id: help
                                    required property var modelData
                                    readonly property bool on: page.pin >= 0 && page.pins[page.pin] && page.pins[page.pin].p.name === modelData.name && page.pins[page.pin].lat === modelData.lat
                                    Layout.fillWidth: true
                                    implicitHeight: words.implicitHeight + 18
                                    text: modelData.name
                                    focusPolicy: Qt.TabFocus
                                    hoverEnabled: true
                                    onClicked: page.toPin(modelData)
                                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                                    background: Rectangle { radius: 12; x: -8; width: parent.width + 8; color: help.on ? Theme.wash(Theme.accent, 0.18) : help.hovered ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: help.visualFocus ? 2 : 0; border.color: Theme.accent }
                                    contentItem: RowLayout {
                                        ColumnLayout { id: words; spacing: 0; Txt { text: help.modelData.name; font.weight: Font.DemiBold; Layout.fillWidth: true } Txt { text: [help.modelData.er ? "Emergency room" : "", help.modelData.miles.toFixed(1) + " mi", help.modelData.address, help.modelData.er && !help.modelData.open ? "" : help.modelData.hours].filter(x => x).join("  ·  "); soft: true; font.pixelSize: 13; Layout.fillWidth: true } }
                                        IconBtn { glyph: "\uE8F0"; tip: "Directions to " + help.modelData.name; onClicked: Shell.openLink(help.modelData.directions) }
                                    }
                                }
                            }
                        }
                    }
                    Flow { Layout.fillWidth: true; spacing: 10; Btn { text: "Full advice and the embassy"; glyph: "\uE8BD"; busy: !!page.waiting.sosText; enabled: Api.on && !busy; onClicked: page.run("sosText", "emergency_advice", {}) } Btn { kind: "ghost"; text: "Look again"; enabled: Api.on && !page.waiting.emergency; onClicked: page.run("emergency", "emergency", {}, () => page.draw()) } }
                    Answer { slot: "sosText"; what: "Checking hospitals, numbers and the embassy" }
                }

                // hotel
                Tool {
                    key: "hotel"; title: "Taxi card"; sub: page.hotelNow ? "Your base now: " + page.hotelNow.name : "Saves your hotel as home base and writes its address in the local script."
                    RowLayout { spacing: 10; Field { id: hotel; Layout.fillWidth: true; glyph: "\uE80F"; placeholderText: "Hotel and city, or its address"; onAccepted: go(); function go() { if (text.trim()) make({ place: text }) } function make(what) { { page.results = Object.assign({}, page.results, { hotelTips: null }); page.run("hotel", "hotel", what, d => { page.draw(); page.app.refresh(); page.run("hotelTips", "hotel_tips", { name: d.name, address: d.address, city: d.city, country: d.country }) }) } } } Btn { kind: "primary"; text: "Make the card"; busy: !!page.waiting.hotel; enabled: Api.on && !busy && hotel.text.trim() !== ""; onClicked: hotel.go() } }
                    Known {
                        visible: page.stays.length > 0; label: "In your bookings"
                        Repeater { model: page.stays; Chip { required property var modelData; text: modelData.title + ", " + modelData.city; glyph: "\uE804"; enabled: Api.on && !page.waiting.hotel; on: !!page.results.hotel && page.results.hotel.name === modelData.title; onClicked: hotel.make({ id: modelData.trip, booking: modelData.booking }) } }
                    }
                    Btn { visible: !!page.hotelNow && !page.stays.some(s => s.title === page.hotelNow.name) && !page.results.hotel && !page.waiting.hotel; text: "Make it for " + (page.hotelNow ? page.hotelNow.name : ""); glyph: "\uE804"; enabled: Api.on; onClicked: { hotel.text = page.hotelNow.name + (page.hotelNow.address ? ", " + page.hotelNow.address : ""); hotel.go() } }
                    Thinking { visible: !!page.waiting.hotel; what: "Finding the exact address on the map"; Layout.fillWidth: true }
                    ColumnLayout {
                        id: taxi
                        readonly property var c: page.results.hotel || null
                        visible: !!c && !page.waiting.hotel
                        Layout.fillWidth: true
                        spacing: 10
                        Txt { text: taxi.c ? taxi.c.please : ""; font.pixelSize: 21; color: Theme.accent; font.weight: Font.DemiBold; Layout.fillWidth: true }
                        Txt { text: taxi.c ? taxi.c.name : ""; font.family: Theme.display; font.pixelSize: 40; font.weight: Font.Bold; font.letterSpacing: -0.8; Layout.fillWidth: true }
                        Txt { text: taxi.c ? taxi.c.address : ""; font.pixelSize: 24; lineHeight: 1.2; Layout.fillWidth: true }
                        Flow {
                            Layout.fillWidth: true
                            Layout.topMargin: 8
                            spacing: 10
                            Btn { small: true; kind: "primary"; text: "Show it big"; glyph: "\uE740"; onClicked: big.show([taxi.c.please, taxi.c.name, taxi.c.address].join("\n"), taxi.c.english) }
                            Btn { small: true; text: "Copy"; glyph: "\uE8C8"; onClicked: Shell.copy([taxi.c.please, taxi.c.name, taxi.c.address].join("\n"), "Card copied") }
                            Btn { small: true; text: "Open in Google Maps"; glyph: "\uE8A7"; onClicked: Shell.openLink(taxi.c.maps) }
                            Txt { visible: !!taxi.c && taxi.c.miles !== undefined; text: taxi.c && taxi.c.miles !== undefined ? Fmt.miles(taxi.c.miles) + " miles from you" : ""; soft: true }
                        }
                        Txt { visible: !!taxi.c && taxi.c.english !== ""; text: taxi.c ? taxi.c.english : ""; soft: true; Layout.fillWidth: true; Layout.topMargin: 6 }
                        Txt { text: taxi.c && taxi.c.booked ? "In your booking it says: " + taxi.c.booked + ". The address above comes from the map." : "The address comes straight from the map. Compare it once with your booking."; soft: true; font.pixelSize: 12; Layout.fillWidth: true }
                    }
                    Answer { slot: "hotelTips"; what: "Looking up how to get back at night" }
                }

                // before a trip
                Tool {
                    key: "prep"; title: "Before a trip"; sub: "Visas, plugs, money, customs and packing."
                    RowLayout { spacing: 10; Field { id: prepWhere; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "City or country" } DateField { id: prepDay; Layout.preferredWidth: 220; placeholder: "Leaving on"; onPicked: d => value = d } }
                    RowLayout { spacing: 10
                        Field { id: prepNotes; Layout.fillWidth: true; glyph: "\uE70B"; placeholderText: "Anything special: 10 days, prescription meds, remote work" }
                        Btn { kind: "primary"; text: "Get me ready"; busy: !!page.waiting.prep; enabled: Api.on && !busy && prepWhere.text.trim() !== ""; onClicked: page.run("prep", "prep", { destination: prepWhere.text, date: prepDay.value, notes: prepNotes.text }) } }
                    Known {
                        visible: page.ahead.length > 0; label: "Your trips"
                        Repeater { model: page.ahead; Chip { required property var modelData; text: modelData.title + (modelData.start ? ", " + Qt.formatDate(new Date(modelData.start + "T12:00:00"), "MMM d") : ""); glyph: "\uE709"; on: prepWhere.text === modelData.title; onClicked: { prepWhere.text = modelData.title; prepDay.value = modelData.start } } }
                    }
                    Answer { slot: "prep"; what: "Checking the rules and packing for you"; Layout.maximumWidth: 780 }
                }

                // report
                Tool {
                    key: "report"; title: "Report on a place"; sub: "What it is like there: character, weather, spots and what's on."
                    RowLayout { spacing: 10; Field { id: there; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "Shibuya, Tokyo"; onAccepted: go(); function go() { if (text.trim()) page.run("report", "briefing", { place: text }) } } Btn { kind: "primary"; text: "Write it"; busy: !!page.waiting.report; enabled: Api.on && !busy && there.text.trim() !== ""; onClicked: there.go() } }
                    Known {
                        visible: page.ahead.length > 0; label: "Where you are going"
                        Repeater { model: page.ahead; Chip { required property var modelData; text: modelData.title; glyph: "\uE707"; enabled: Api.on && !page.waiting.report; on: there.text === modelData.title; onClicked: { there.text = modelData.title; there.go() } } }
                    }
                    Answer { slot: "report"; what: "Reading up on it"; Layout.maximumWidth: 780 }
                }

                // offline
                Tool {
                    key: "offline"; title: "Offline pack"; sub: "One page for when there is no signal. Save it, then send it to your phone."
                    Repeater {
                        model: [["\uE7BA", "The numbers to call", page.sosNow || "For the country you are in"], ["\uE8C7", "What dollars are worth", page.money && page.money.currency_code ? "In " + page.money.currency_code + ", at today's rate" : "At today's rate"], ["\uE775", "Your phrases", page.book && page.book.phrases.length ? "With how to say them" : "None in your book yet"], ["\uE804", "Your hotel's taxi card", page.hotelNow ? page.hotelNow.name : "No hotel saved yet"], ["\uE707", "Places to eat nearby", "The closest ones, with addresses"]]
                        RowLayout { required property var modelData; spacing: 14; Icon { glyph: modelData[0]; size: 18; color: Theme.accent; Layout.preferredWidth: 26 } ColumnLayout { spacing: 0; Txt { text: modelData[1]; font.weight: Font.DemiBold; Layout.fillWidth: true } Txt { text: modelData[2]; soft: true; font.pixelSize: 13; Layout.fillWidth: true } } }
                    }
                    Btn { kind: "primary"; text: "Make the pack"; glyph: "\uE896"; Layout.topMargin: 6; busy: !!page.waiting.offline; enabled: Api.on && !busy; onClicked: page.run("offline", "offline", {}, d => { saver.currentFile = Shell.suggestFile(d.files[0].name); saver.open() }) }
                }
            }
        }
    }

    // A phrase or the taxi card as large as the window allows, to hold up to somebody.
    Popup {
        id: big
        property string words
        property string under
        function show(a, b) { words = a; under = b || ""; open() }
        parent: Overlay.overlay
        width: parent ? parent.width : 0; height: parent ? parent.height : 0
        modal: true; focus: true; padding: 50
        onAboutToShow: Theme.sheets++
        onAboutToHide: Theme.sheets--
        background: Rectangle { color: "#ffffff" }
        contentItem: Item {
            TapHandler { onTapped: big.close() }
            Text { anchors { left: parent.left; right: parent.right; top: parent.top; bottom: small.top; bottomMargin: 20 } text: big.words; color: "#0b1220"; font.family: Theme.body; font.pixelSize: 200; minimumPixelSize: 30; fontSizeMode: Text.Fit; font.weight: Font.Bold; wrapMode: Text.WordWrap; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; Accessible.role: Accessible.StaticText; Accessible.name: text }
            Text { id: small; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } text: (big.under ? big.under + "   ·   " : "") + "Esc or a click closes this"; color: "#4a5a75"; font.family: Theme.body; font.pixelSize: 17; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap }
        }
    }
    FileDialog { id: saver; title: "Save the offline pack"; fileMode: FileDialog.SaveFile; nameFilters: ["A page to read offline (*.html)"]; onAccepted: Shell.saveText(page.results.offline.files[0].text, selectedFile) }
}
