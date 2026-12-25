import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic
import NineS

// What the trip costs. One line is enough to write something down; the sum, the budget and the kinds follow.
ColumnLayout {
    id: page
    property var trip: null
    property var d: null
    property var out: null                                // the one just taken out
    property bool all: false
    property bool busy: false
    signal said(string text, string kind)
    signal changed(var spent)
    onTripChanged: { const other = !trip || !d || d.of !== trip.id; d = trip && trip.spent ? Object.assign({ of: trip.id }, trip.spent) : null; if (other) { out = null; all = false } }
    readonly property string local: trip && trip.money && trip.money.currency_code ? trip.money.currency_code : ""
    readonly property var looks: ({
        stay: ["\uE80F", Theme.dark ? "#338ced" : "#257de0"], food: ["\uED56", Theme.dark ? "#e76624" : "#f47230"], moving: ["\uE7C0", Theme.dark ? "#00a888" : "#00b894"],
        fun: ["\uE8EC", Theme.dark ? "#d28e05" : "#f2a600"], shop: ["\uE7BF", Theme.dark ? "#e24d8b" : "#ee7fac"], other: ["\uE8A5", Theme.dark ? "#8b96a8" : "#7a8597"] })
    readonly property var order: ["stay", "food", "moving", "fun", "shop", "other"]
    spacing: 16

    function dollars(n) { return (n < 0 ? "-$" : "$") + Fmt.money(Math.abs(n), Math.abs(n) >= 100 || n === Math.round(n) ? 0 : 2) }
    function exact(n, code) { return Fmt.money(n, n === Math.round(n) ? 0 : 2) + " " + code }
    function send(action, params, done) {
        if (busy) return
        busy = true
        const id = trip.id
        Api.call(action, Object.assign({ id: id }, params), got => {
            busy = false
            if (trip && trip.id === id) { d = Object.assign({ of: id }, got); changed(got) }
            if (done) done(got)
        }, m => { busy = false; said(m, "bad") })
    }
    function add() { if (line.text.trim()) send("spent_add", { text: line.text }, got => { out = null; line.clear(); line.forceActiveFocus(); said(dollarsOf(got.added) + ": " + (got.added.what || got.kinds_all[got.added.kind].toLowerCase()), "ok") }) }
    function dollarsOf(r) { return r.currency === "USD" ? "$" + Fmt.money(r.amount) : exact(r.amount, r.currency) }

    RowLayout {
        spacing: 8
        Field { id: line; Layout.fillWidth: true; glyph: "\uE710"; enabled: Api.on; placeholderText: "12.50 lunch"; Accessible.name: "What did you pay? Amount and what for"; onAccepted: page.add() }
        Btn { text: "Add"; busy: page.busy; enabled: Api.on && !busy && line.text.trim() !== ""; onClicked: page.add() }
    }
    Txt {
        Layout.topMargin: -8
        text: (page.local && page.local !== "USD" ? "Without a currency it is " + page.local + ". Write $20 or 20 USD for dollars." : "Other money works too: 20 EUR, ¥1200.") + " The kind is guessed from the words."
        soft: true; font.pixelSize: 12; Layout.fillWidth: true
    }

    // --- the sum ---
    ColumnLayout {
        visible: !!page.d && (page.d.rows.length > 0 || page.d.budget > 0)
        Layout.fillWidth: true
        spacing: 10
        RowLayout {
            spacing: 10
            Txt { text: page.d ? page.dollars(page.d.total) : ""; font.family: Theme.display; font.pixelSize: 38; font.weight: Font.Bold; font.letterSpacing: -1 }
            Txt { text: page.d && page.d.budget ? "of " + page.dollars(page.d.budget) : "so far"; color: Theme.text2; font.pixelSize: 16; Layout.fillWidth: true; Layout.alignment: Qt.AlignBottom; Layout.bottomMargin: 7 }
            Btn { small: true; kind: "ghost"; text: page.d && page.d.budget ? "Change budget" : "Set a budget"; enabled: Api.on; Layout.alignment: Qt.AlignBottom; Layout.bottomMargin: 3; onClicked: plan.start() }
        }
        Txt {
            visible: text !== ""
            text: {
                const d = page.d
                if (!d) return ""
                if (d.left !== null && d.left < 0) return page.dollars(-d.left) + " over the budget"
                if (d.each !== null) return page.dollars(d.each) + " a day for " + (d.days_left === 1 ? "the last day" : Fmt.many(d.days_left, "day")) + (d.today ? ". Today so far: " + page.dollars(d.today) : "")
                return d.left !== null ? page.dollars(d.left) + " left" : d.daily ? "About " + page.dollars(d.daily) + " a day" : ""
            }
            color: page.d && page.d.left !== null && page.d.left < 0 ? Theme.bad : Theme.text; font.weight: Font.DemiBold; Layout.fillWidth: true
        }
        // One bar: each kind has its share, the rest of the budget stays empty.
        Item {
            id: bar
            readonly property real whole: page.d ? Math.max(page.d.total, page.d.budget || 0, 0.01) : 1
            readonly property var parts: page.d ? page.order.map(k => page.d.kinds.find(x => x.kind === k)).filter(x => x) : []
            Layout.fillWidth: true
            implicitHeight: 14
            Accessible.role: Accessible.StaticText
            Accessible.name: parts.map(p => p.name + " " + page.dollars(p.usd)).join(", ")
            Rectangle { anchors.fill: parent; radius: 5; color: Theme.inset; border.color: Theme.lineSoft }
            Row {
                spacing: 2
                Repeater { model: bar.parts; Rectangle { required property var modelData; width: Math.max(3, bar.width * modelData.usd / bar.whole - 2); height: 14; radius: 4; color: page.looks[modelData.kind][1]; Behavior on width { NumberAnimation { duration: Theme.medium } } } }
            }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 14
            Repeater {
                model: page.d ? page.d.kinds : []
                Row {
                    required property var modelData
                    spacing: 7
                    Rectangle { width: 10; height: 10; radius: 3; color: page.looks[modelData.kind][1]; anchors.verticalCenter: parent.verticalCenter }
                    Txt { text: modelData.name; color: Theme.text2; font.pixelSize: 13; wrapMode: Text.NoWrap }
                    Txt { text: page.dollars(modelData.usd); font.pixelSize: 13; font.weight: Font.DemiBold; wrapMode: Text.NoWrap }
                }
            }
        }
        Txt { visible: !!page.d && page.d.unknown > 0; text: page.d ? Fmt.many(page.d.unknown, "cost") + " not in the sum: no exchange rate was there. Open it and keep it again." : ""; color: Theme.warn; font.pixelSize: 13; Layout.fillWidth: true }
    }
    RowLayout {
        visible: !!page.d && page.d.rows.length === 0 && !page.d.budget
        Txt { text: "Nothing written down yet. A budget is optional."; soft: true; Layout.fillWidth: true }
        Btn { small: true; text: "Set a budget"; enabled: Api.on; onClicked: plan.start() }
    }
    RowLayout {
        visible: !!page.out
        Txt { text: page.out ? (page.out.what || "It") + " is out." : ""; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
        Btn { small: true; text: "Bring it back"; onClicked: page.send("spent_save", { cost: Object.assign({ back: true }, page.out) }, () => page.out = null) }
    }

    // --- the list, the newest first ---
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 0
        Repeater {
            model: page.d ? (page.all ? page.d.rows : page.d.rows.slice(0, 8)) : []
            ColumnLayout {
                id: cost
                required property var modelData
                required property int index
                readonly property bool heads: index === 0 || page.d.rows[index - 1].date !== modelData.date
                Layout.fillWidth: true
                spacing: 0
                Txt { visible: cost.heads; text: Fmt.fullDay(cost.modelData.date); color: Theme.accent; font.pixelSize: 12; font.weight: Font.DemiBold; Layout.topMargin: cost.index ? 10 : 0; Layout.bottomMargin: 2 }
                Entry {
                    glyph: page.looks[cost.modelData.kind][0]; tint: page.looks[cost.modelData.kind][1]
                    name: cost.modelData.what || page.d.kinds_all[cost.modelData.kind]
                    more: (cost.modelData.currency === "USD" ? "" : page.exact(cost.modelData.amount, cost.modelData.currency) + "   ") + (cost.modelData.usd === null ? "no rate" : "$" + Fmt.money(cost.modelData.usd))
                    onClicked: edit.start(cost.modelData)
                }
            }
        }
        RowLayout {
            visible: !!page.d && page.d.rows.length > 0
            Layout.topMargin: 10
            spacing: 8
            Btn { visible: !!page.d && page.d.rows.length > 8; small: true; text: page.all ? "Show fewer" : "All " + (page.d ? page.d.rows.length : 0); onClicked: page.all = !page.all }
            Btn { small: true; kind: "ghost"; text: "For a spreadsheet"; glyph: "\uE74E"; enabled: Api.on; onClicked: Api.call("spent_table", { id: page.trip.id }, got => { sheet.text = got.text; sheet.currentFile = Shell.suggestFile(got.name); sheet.open() }, m => page.said(m, "bad")) }
        }
    }

    FileDialog { id: sheet; property string text; title: "Save the costs"; fileMode: FileDialog.SaveFile; nameFilters: ["Table (*.csv)"]; onAccepted: if (Shell.saveText(text, selectedFile)) page.said("Saved", "ok") }
    Sheet {
        id: plan
        title: "Budget for the trip"
        sub: "In dollars, for everything. NineS shows what is left for each day. Empty means none."
        function start() { sum.text = page.d && page.d.budget ? String(page.d.budget) : ""; open(); sum.forceActiveFocus(); sum.selectAll() }
        function save() { page.send("spent_budget", { budget: sum.text }, () => plan.close()) }
        Field { id: sum; Layout.fillWidth: true; glyph: "\uE8C7"; placeholderText: "900"; onAccepted: plan.save() }
        footer: [ Item { Layout.fillWidth: true }, Btn { text: "Cancel"; onClicked: plan.close() }, Btn { kind: "primary"; text: "Save"; busy: page.busy; onClicked: plan.save() } ]
    }
    Sheet {
        id: edit
        property string key
        property string kind
        property string day
        title: "Your cost"
        sub: "The dollars were fixed with the exchange rate of the day it was written down."
        function start(r) { key = r.id; kind = r.kind; day = r.date; sumField.text = String(r.amount); code.text = r.currency; what.text = r.what; open(); what.forceActiveFocus() }
        function save() { page.send("spent_save", { cost: { id: key, amount: sumField.text, currency: code.text, what: what.text, kind: kind, date: day } }, () => edit.close()) }
        Flow { Layout.fillWidth: true; spacing: 8; Repeater { model: page.order; Chip { required property string modelData; text: page.d && page.d.kinds_all ? page.d.kinds_all[modelData] : modelData; glyph: page.looks[modelData][0]; on: edit.kind === modelData; onClicked: edit.kind = modelData } } }
        Field { id: what; Layout.fillWidth: true; placeholderText: "What for"; Accessible.name: "What for"; onAccepted: edit.save() }
        RowLayout {
            spacing: 10
            Field { id: sumField; Layout.preferredWidth: 130; placeholderText: "Amount"; Accessible.name: "Amount"; onAccepted: edit.save() }
            Field { id: code; Layout.preferredWidth: 96; placeholderText: "EUR"; Accessible.name: "Currency"; onAccepted: edit.save() }
            DateField { Layout.fillWidth: true; placeholder: "Day"; value: edit.day; onPicked: x => edit.day = x }
        }
        footer: [ Btn { text: "Take it out"; glyph: "\uE74D"; enabled: Api.on; onClicked: { const r = page.d.rows.find(x => x.id === edit.key); page.send("spent_remove", { cost: edit.key }, () => { page.out = r; edit.close() }) } }, Item { Layout.fillWidth: true }, Btn { kind: "primary"; text: "Keep it"; busy: page.busy; enabled: Api.on && !busy && sumField.text.trim() !== "" && code.text.trim().length === 3; onClicked: edit.save() } ]
    }
}
