import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import NineS

Item {
    id: page
    property var app
    property string tool: "money"
    readonly property var tools: [{ key: "money", label: "Money", glyph: "\uE8C7" }, { key: "phrase", label: "Say it", glyph: "\uE775" }, { key: "emergency", label: "Emergency", glyph: "\uE7BA" }, { key: "hotel", label: "Taxi card", glyph: "\uE804" }, { key: "prep", label: "Before a trip", glyph: "\uE8FD" }, { key: "report", label: "Report on a place", glyph: "\uE7C3" }, { key: "offline", label: "Offline pack", glyph: "\uE896" }]
    readonly property var home: app.overview ? app.overview.money : null
    property var results: ({})
    property var waiting: ({})
    function receive(q) { if (typeof q === "string") tool = q; else { tool = q.tool; if (q.tool === "prep") { prepWhere.text = q.place; prepDay.value = q.date || "" } } shown() }
    function shown() { if (tool === "emergency" && !results.emergency && Api.on) run("emergency", "emergency", {}); if (tool === "money" && !results.money) convert() }
    onToolChanged: shown()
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
    Connections { target: page.app; function onOverviewChanged() { if (page.home && page.home.currency_code && !from.text) { from.text = page.home.currency_code === "USD" ? "EUR" : page.home.currency_code; if (page.tool === "money") page.convert() } } }
    Component.onCompleted: { if (home && home.currency_code) from.text = home.currency_code === "USD" ? "EUR" : home.currency_code; shown() }

    component Answer: Card {
        property string slot
        property string what
        visible: !!page.waiting[slot] || !!(page.results[slot] && page.results[slot].text)
        Layout.fillWidth: true
        Thinking { visible: !!page.waiting[parent.parent.slot]; job: ({ sosText: "emergency_advice", prep: "prep", report: "briefing", hotelTips: "hotel_tips" })[parent.parent.slot] || ""; what: parent.parent.what; lines: 4; Layout.fillWidth: true }
        RowLayout {
            visible: !page.waiting[parent.parent.slot]
            Rich { source: page.results[parent.parent.parent.slot] && page.results[parent.parent.parent.slot].text || ""; Layout.fillWidth: true }
            IconBtn { glyph: "\uE8C8"; tip: "Copy"; Layout.alignment: Qt.AlignTop; onClicked: Shell.copy(Shell.plain(page.results[parent.parent.parent.slot].text), "Copied") }
        }
    }

    Scroll {
        anchors.fill: parent
        contentHeight: col.implicitHeight + 60
        ColumnLayout {
            id: col
            x: 28; y: 24
            width: Math.min(parent.width - 56, 1080)
            spacing: 18
            Heading { big: true; title: "Toolkit"; sub: "Small things that matter a lot when you're far from home." }
            Flow { Layout.fillWidth: true; spacing: 9; Repeater { model: page.tools; Chip { required property var modelData; implicitHeight: 38; text: modelData.label; glyph: modelData.glyph; on: page.tool === modelData.key; onClicked: page.tool = modelData.key } } }

            // money
            Card {
                visible: page.tool === "money"
                Layout.fillWidth: true
                pad: 28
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
            Card {
                id: moves
                readonly property var r: page.rates && page.results.money && page.rates.from === page.results.money.from && page.rates.to === page.results.money.to && page.rates.points.length ? page.rates : null
                visible: page.tool === "money" && !!r
                Layout.fillWidth: true
                Heading { icon: "\uE9D2"; title: moves.r ? moves.r.text : ""; sub: moves.r ? "1 " + moves.r.from + " in " + moves.r.to + ", the European Central Bank's daily rate. Cards and cash cost a little more." : "" }
                Spark { Layout.fillWidth: true; points: moves.r ? moves.r.points : []; write: v => Fmt.money(v, v < 0.1 ? 5 : v < 20 ? 3 : 2) }
            }
            Card { visible: page.tool === "money" && !!page.home && !!page.home.tipping_norm; Layout.fillWidth: true; Heading { icon: "\uE946"; title: "Paying where you are" } Txt { text: page.home && page.home.tipping_norm || ""; color: Theme.text2; Layout.fillWidth: true } Txt { text: page.home && page.home.payment_norm || ""; color: Theme.text2; Layout.fillWidth: true } }

            // phrase
            Card {
                visible: page.tool === "phrase"
                Layout.fillWidth: true
                Heading { icon: "\uE775"; title: "What do you need to say?"; sub: "In the language of where you are, or of your next trip, with sound." }
                RowLayout { spacing: 10; Field { id: say; Layout.fillWidth: true; placeholderText: "Ask for the check, no peanuts, where is the restroom"; onAccepted: go() ; function go() { if (text.trim()) page.run("phrase", "phrase", { text: text }) } } Btn { kind: "primary"; text: "Translate"; busy: !!page.waiting.phrase; enabled: Api.on && !busy && say.text.trim() !== ""; onClicked: say.go() } }
                Flow { Layout.fillWidth: true; spacing: 8; Repeater { model: ["The check, please", "I'm allergic to nuts", "Where is the restroom?", "Do you take cards?", "Thank you, it was delicious"]; Chip { required property string modelData; text: modelData; onClicked: { say.text = modelData; say.go() } } } }
            }
            Btn { visible: page.tool === "phrase" && !!page.results.phrase && !!page.results.phrase.audio && !page.waiting.phrase; kind: "primary"; text: "Hear it"; glyph: "\uE768"; onClicked: Shell.play(page.results.phrase.audio) }
            Answer { slot: "phrase"; what: "Finding the right words"; visible: page.tool === "phrase" && (!!page.waiting.phrase || !!page.results.phrase) }

            // emergency
            Card {
                id: sos
                visible: page.tool === "emergency"
                // The number and the address are known already and stand here at once, also while NineS is off; hospitals follow.
                readonly property var here: page.app.overview ? page.app.overview.place : null
                readonly property var r: page.results.emergency || (here ? { number: page.home ? page.home.emergency_number || "" : "", place: here.name, address: here.address || "" } : null)
                Layout.fillWidth: true
                tint: Theme.wash(Theme.bad, 0.07)
                pad: 28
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
            Card { visible: page.tool === "emergency" && !!page.waiting.emergency; Layout.fillWidth: true; Thinking { what: "Looking for hospitals and pharmacies around you"; Layout.fillWidth: true } }
            GridLayout {
                visible: page.tool === "emergency" && !!page.results.emergency && !page.waiting.emergency
                Layout.fillWidth: true
                columns: page.width > 860 ? 2 : 1
                columnSpacing: 16; rowSpacing: 16
                Repeater {
                    model: page.results.emergency ? [["Hospitals", page.results.emergency.hospitals, "\uE95E"], ["Pharmacies", page.results.emergency.pharmacies, "\uE8C9"]] : []
                    Card {
                        id: kinds
                        required property var modelData
                        Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.fillHeight: true
                        Heading { icon: kinds.modelData[2]; title: kinds.modelData[0] }
                        Txt { visible: kinds.modelData[1].length === 0; text: "The map services gave none just now."; soft: true; Layout.fillWidth: true }
                        Repeater { model: kinds.modelData[1]; RowLayout { required property var modelData; spacing: 10; ColumnLayout { spacing: 0; Txt { text: modelData.name; font.weight: Font.DemiBold; Layout.fillWidth: true } Txt { text: [modelData.er ? "Emergency room" : "", modelData.miles.toFixed(1) + " mi", modelData.address, modelData.er && !modelData.open ? "" : modelData.hours].filter(x => x).join("  ·  "); soft: true; font.pixelSize: 13; Layout.fillWidth: true } } IconBtn { glyph: "\uE8F0"; tip: "Directions"; onClicked: Shell.openLink(modelData.directions) } } }
                        Item { Layout.fillHeight: true }
                    }
                }
            }
            RowLayout { visible: page.tool === "emergency"; spacing: 10; Btn { text: "Full advice and the embassy"; glyph: "\uE8BD"; busy: !!page.waiting.sosText; enabled: Api.on && !busy; onClicked: page.run("sosText", "emergency_advice", {}) } Btn { kind: "ghost"; text: "Look again"; enabled: Api.on && !page.waiting.emergency; onClicked: page.run("emergency", "emergency", {}) } }
            Answer { slot: "sosText"; what: "Checking hospitals, numbers and the embassy"; visible: page.tool === "emergency" && (!!page.waiting.sosText || !!page.results.sosText) }

            // hotel
            Card {
                visible: page.tool === "hotel"
                Layout.fillWidth: true
                Heading { icon: "\uE804"; title: "A card to show the taxi driver"; sub: page.app.overview && page.app.overview.hotel ? "Your base now: " + page.app.overview.hotel.name : "Saves your hotel as home base and writes its address in the local script." }
                RowLayout { spacing: 10; Field { id: hotel; Layout.fillWidth: true; glyph: "\uE80F"; placeholderText: "Hotel name and city, or its address"; onAccepted: go(); function go() { if (text.trim()) { page.results = Object.assign({}, page.results, { hotelTips: null }); page.run("hotel", "hotel", { place: text }, d => { page.app.refresh(); page.run("hotelTips", "hotel_tips", { name: d.name, address: d.address, city: d.city, country: d.country }) }) } } } Btn { kind: "primary"; text: "Make the card"; busy: !!page.waiting.hotel; enabled: Api.on && !busy && hotel.text.trim() !== ""; onClicked: hotel.go() } }
            }
            Card {
                visible: page.tool === "hotel" && (!!page.waiting.hotel || !!page.results.hotel)
                Layout.fillWidth: true
                pad: 30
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
                    Txt { visible: !!taxi.c && taxi.c.english !== ""; text: taxi.c ? taxi.c.english : ""; soft: true; Layout.fillWidth: true; Layout.topMargin: 6 }
                    RowLayout {
                        Layout.topMargin: 8
                        spacing: 10
                        Btn { small: true; text: "Copy"; glyph: "\uE8C8"; onClicked: Shell.copy([taxi.c.please, taxi.c.name, taxi.c.address].join("\n"), "Card copied") }
                        Btn { small: true; text: "Open in Google Maps"; glyph: "\uE8A7"; onClicked: Shell.openLink(taxi.c.maps) }
                        Txt { visible: !!taxi.c && taxi.c.miles !== undefined; text: taxi.c && taxi.c.miles !== undefined ? Fmt.miles(taxi.c.miles) + " miles from you" : ""; soft: true }
                        Item { Layout.fillWidth: true }
                    }
                    Txt { text: "The address comes straight from the map. Compare it once with your booking."; soft: true; font.pixelSize: 12; Layout.fillWidth: true }
                }
            }
            Answer { slot: "hotelTips"; what: "Looking up how to get back at night"; visible: page.tool === "hotel" && (!!page.waiting.hotelTips || !!page.results.hotelTips) }

            // prep
            Card {
                visible: page.tool === "prep"
                Layout.fillWidth: true
                Heading { icon: "\uE8FD"; title: "Before you leave the country"; sub: "Visas, plugs, money, customs and packing." }
                RowLayout { spacing: 10; Field { id: prepWhere; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "City or country" } DateField { id: prepDay; Layout.preferredWidth: 220; placeholder: "Leaving on"; onPicked: d => value = d } }
                Field { id: prepNotes; Layout.fillWidth: true; glyph: "\uE70B"; placeholderText: "Anything special: 10 days, prescription meds, remote work" }
                Btn { kind: "primary"; text: "Get me ready"; busy: !!page.waiting.prep; enabled: Api.on && !busy && prepWhere.text.trim() !== ""; onClicked: page.run("prep", "prep", { destination: prepWhere.text, date: prepDay.value, notes: prepNotes.text }) }
            }
            Answer { slot: "prep"; what: "Checking the rules and packing for you"; visible: page.tool === "prep" && (!!page.waiting.prep || !!page.results.prep) }

            // report
            Card {
                visible: page.tool === "report"
                Layout.fillWidth: true
                Heading { icon: "\uE7C3"; title: "What is it like there?"; sub: "The full report on a place you are not at: character, weather, spots, what's on." }
                RowLayout { spacing: 10; Field { id: there; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "Shibuya, Tokyo"; onAccepted: go(); function go() { if (text.trim()) page.run("report", "briefing", { place: text }) } } Btn { kind: "primary"; text: "Write it"; busy: !!page.waiting.report; enabled: Api.on && !busy && there.text.trim() !== ""; onClicked: there.go() } }
            }
            Answer { slot: "report"; what: "Reading up on it"; visible: page.tool === "report" && (!!page.waiting.report || !!page.results.report) }

            // offline
            Card {
                visible: page.tool === "offline"
                Layout.fillWidth: true
                Empty { Layout.fillWidth: true; Layout.margins: 20; glyph: "\uE896"; title: "For when there is no signal"; text: "One page with the rate chart, emergency numbers, your hotel's taxi card and places nearby. Save it, then send it to your phone."
                    Btn { kind: "primary"; text: "Make the pack"; glyph: "\uE896"; busy: !!page.waiting.offline; enabled: Api.on && !busy; onClicked: page.run("offline", "offline", {}, d => { saver.currentFile = Shell.suggestFile(d.files[0].name); saver.open() }) } }
            }
        }
    }
    FileDialog { id: saver; title: "Save the offline pack"; fileMode: FileDialog.SaveFile; nameFilters: ["A page to read offline (*.html)"]; onAccepted: Shell.saveText(page.results.offline.files[0].text, selectedFile) }
}
