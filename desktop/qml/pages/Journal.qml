import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic
import NineS

// The journal, day by day: where you stopped and what you wrote, in the order it happened. The map beside it shows the day
// you are reading. Photos and the look back over months take the whole width.
Item {
    id: page
    property var app
    property var d: null
    property string show: "days"                          // days, photos or look
    property string find: ""
    property bool writing: false
    property string job
    property string made: ""
    property string madeTitle: ""
    property var toSave: null
    property string day: ""                               // the day on the map
    property string lit: ""                               // the stop or entry chosen on the map or in the list
    readonly property bool seen: app.page === "journal"
    readonly property var days: {
        if (!d) return []
        const q = find.trim().toLowerCase()
        const all = d.stops.map(s => ({ key: "s" + s.id, at: s.arrived, zone: s.zone, s: s, e: null }))
            .concat(d.entries.map(e => ({ key: "e" + e.id, at: e.at, zone: e.zone, s: null, e: e })))
            .filter(i => !q || JSON.stringify(i.s ? [i.s.place, i.s.country, i.s.address] : [i.e.title, i.e.body, i.e.place, i.e.country]).toLowerCase().includes(q))
        const by = {}
        all.forEach(i => { const date = Fmt.stamp(i.at, i.zone, "yyyy-MM-dd"); (by[date] = by[date] || []).push(i) })
        let month = ""
        return Object.keys(by).sort().reverse().map(date => {
            const rows = by[date].sort((a, b) => a.at - b.at)
            let n = 0
            rows.forEach(i => { if (i.s) i.n = ++n })
            const cities = rows.map(i => (i.s || i.e).city).filter((c, i, l) => c && l.indexOf(c) === i)
            const m = Fmt.month(rows[0].at, rows[0].zone), head = m !== month ? m : ""
            month = m
            return { date: date, zone: rows[0].zone || "", at: rows[0].at, head: head, rows: rows, cities: cities.slice(0, 3).join(", "), stops: n }
        })
    }
    onDaysChanged: { if (!days.some(x => x.date === day)) day = days.length ? days[0].date : ""; }
    readonly property var open: days.find(x => x.date === day) || null
    property string drawn: ""
    onOpenChanged: { const other = !open || open.date !== drawn; drawn = open ? open.date : ""; if (other && !(open && open.rows.some(i => i.key === lit))) lit = ""; draw(other) }

    function receive(q) { if (q.at) q.day = Fmt.stamp(q.at, q.zone, "yyyy-MM-dd"); if (q.write) compose.start(null); if (q.show) show = ({ words: "days", stops: "days" })[q.show] || q.show; if (q.day) { show = "days"; wanted = q.day; go() } }
    property string wanted: ""
    function go() { if (!wanted || !d) return; const i = days.findIndex(x => x.date === wanted); if (i >= 0) { held = true; list.positionViewAtIndex(i, ListView.Beginning); day = wanted } else app.toast("Nothing is on record for that day.", ""); wanted = "" }
    function shown() { load() }
    Component.onCompleted: load()
    function load() { Api.call("journal", { days: 3650 }, got => { if (d && !wanted && list.contentY > list.originY + 20) wanted = day; d = got; Qt.callLater(go) }) }
    function make(action, params, title) {
        writing = true; job = action; made = ""; madeTitle = title; result.open()
        Api.call(action, params, got => { writing = false; made = got.text; load() }, m => { writing = false; result.close(); app.toast(m, "bad") })
    }

    // --- the map: one day, its stops numbered as in the list, its notes in gold ---
    property var lines: ({})
    property var walked: ({})                             // miles by day, once a day has been looked at
    // Notes first: a stop where you also wrote something is drawn over its note and gets a golden ring.
    property var spots: []
    function spotsOf(o) { return !o ? [] : o.rows.filter(i => (i.s || i.e).lat || (i.s || i.e).lon).sort((a, b) => (a.s ? 1 : 0) - (b.s ? 1 : 0) || a.at - b.at) }
    function stopAt(e) { return spots.findIndex(x => x.s && Math.abs(x.s.lat - e.lat) < 0.0008 && Math.abs(x.s.lon - e.lon) < 0.001) }
    function pinOf(key) { const i = spots.findIndex(x => x.key === key); return i >= 0 && spots[i].e && stopAt(spots[i].e) >= 0 ? stopAt(spots[i].e) : i }
    function draw(move) {
        if (show !== "days") return
        const o = open
        spots = spotsOf(o)
        tm.map.markers = JSON.stringify(spots.map(i => i.s ? { lat: i.s.lat, lon: i.s.lon, size: 11, label: String(i.n) } : { lat: i.e.lat, lon: i.e.lon, size: stopAt(i.e) >= 0 ? 15 : 7, color: String(Theme.gold) }))
        tm.map.selected = pinOf(lit)
        tm.map.trail = o && lines[o.date] ? JSON.stringify(lines[o.date]) : ""
        if (move) look(true)
        if (o && !lines[o.date] && o.stops) {
            const date = o.date
            Api.call("day_trail", { date: date, zone: o.zone }, got => { lines[date] = got.lines; walked = Object.assign({}, walked, { [date]: got.miles }); if (day === date) { tm.map.trail = JSON.stringify(got.lines); if (!lit) frame(true) } }, () => {})
        }
    }
    function frame(slow) {
        const at = spots.map(i => [(i.s || i.e).lat, (i.s || i.e).lon])
        const walk = open && lines[open.date] ? lines[open.date] : []
        walk.forEach(l => { for (let i = 0; i < l.length; i += Math.max(1, Math.floor(l.length / 30))) at.push([l[i][0], l[i][1]]) })
        if (at.length > 1) tm.show(at, 90, slow); else if (at.length) { if (slow) tm.go(at[0][0], at[0][1], 14.5); else tm.jump(at[0][0], at[0][1], 14.5) }
    }
    function look(slow) {                                 // at the chosen line, or at the whole day
        const i = spots.find(x => x.key === lit)
        if (!i) { frame(slow); return }
        const at = i.s || i.e
        if (slow) tm.go(at.lat, at.lon, Math.max(15, tm.map.zoom)); else tm.jump(at.lat, at.lon, Math.max(15, tm.map.zoom))
    }
    function light(date, key) {
        held = true
        lit = key
        if (day !== date) { day = date; return }          // the new day draws itself and looks at the chosen line
        tm.map.selected = pinOf(key)
        if (!key || spots.some(x => x.key === key)) look(true)
    }
    // A very wide window keeps the map beside "Looking back" too: the places where the time went.
    readonly property bool wide: width >= 1900
    readonly property bool mapped: show === "days" || (show === "look" && wide)
    onMappedChanged: Qt.callLater(redraw)
    onShowChanged: Qt.callLater(redraw)
    function redraw() { if (show === "days") draw(true); else if (mapped) drawTop(-1) }
    function drawTop(chosen) {
        const top = back.d ? back.d.top.filter(t => t.lat || t.lon) : []
        tm.map.trail = ""
        tm.map.markers = JSON.stringify(top.map((t, i) => ({ lat: t.lat, lon: t.lon, size: 11, label: String(i + 1) })))
        tm.map.selected = chosen
        back.lit = chosen >= 0 ? top[chosen].id : 0
        if (chosen >= 0) tm.go(top[chosen].lat, top[chosen].lon, Math.max(15, tm.map.zoom))
        else if (top.length > 1) tm.show(top.map(t => [t.lat, t.lon]), 110, true); else if (top.length) tm.go(top[0].lat, top[0].lon, 14.5)
    }
    TileMap {
        id: tm
        anchors.fill: parent
        visible: page.mapped
        coverLeft: panel.x + panel.width
        onCoversChanged: settle.restart()
        onWidthChanged: settle.restart()
        onMarkerPicked: i => { if (page.show === "look") page.drawTop(i); else page.light(page.day, i >= 0 ? page.spots[i].key : "") }
    }
    Timer { id: settle; interval: 220; onTriggered: if (page.show === "days") page.look(false); else if (page.mapped) page.drawTop(-1) }

    Card {
        id: panel
        glass: true; deep: true; backdrop: page.mapped ? tm : null
        x: 14; y: 14
        width: page.show !== "days" ? (page.mapped ? Math.min(1320, page.width * 0.5) : page.width - 28) : page.width < 1000 ? 470 : Math.min(640, Math.max(540, page.width * 0.32))
        height: page.height - 28
        radius: 24; pad: 0; gap: 0
        ColumnLayout {
            Layout.margins: 24
            Layout.topMargin: 20
            Layout.bottomMargin: 10
            spacing: 14
            Heading {
                big: true; title: "Journal"; sub: page.d ? page.find.trim() ? "Found on " + Fmt.many(page.days.length, "day") : Fmt.many(page.days.length, "day") + ", " + Fmt.many(page.d.entries.length, "entry").replace("entrys", "entries") : ""
                IconBtn { size: 38; glyph: "\uE8D2"; tip: "Let NineS write"; enabled: Api.on; onClicked: menu.open()
                    Popup {
                        id: menu
                        y: parent.height + 8; x: parent.width - width; width: 330; padding: 8
                        background: Rectangle { radius: 16; color: Theme.cardHi; border.color: Theme.line }
                        contentItem: Column {
                            Repeater {
                                model: [["Digest of today", "Saved to the journal", "digest", { days: 1 }], ["Digest of the last week", "Saved to the journal", "digest", { days: 7 }], ["Tonight's recap", "The places you stopped at today", "recap", { hours: 18 }], ["Story of the last week", "A travelogue, told like a story", "story", { days: 7 }], ["Story of the last month", "A longer one", "story", { days: 30 }]]
                                AbstractButton {
                                    required property var modelData
                                    width: 314; height: 54; hoverEnabled: true; focusPolicy: Qt.TabFocus; text: modelData[0]
                                    onClicked: { menu.close(); page.make(modelData[2], modelData[3], modelData[0]) }
                                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                                    background: Rectangle { radius: 11; color: parent.hovered || parent.visualFocus ? Theme.wash(Theme.accent, 0.14) : "transparent" }
                                    contentItem: Column { leftPadding: 10; topPadding: 6; Txt { text: modelData[0]; font.weight: Font.DemiBold } Txt { text: modelData[1]; soft: true; font.pixelSize: 12 } }
                                }
                            }
                        }
                    }
                }
                IconBtn { size: 38; glyph: "\uE74E"; tip: "Save it as a page to read or print"; enabled: Api.on && !!page.d && page.d.entries.length > 0; onClicked: Api.call("export", { days: 3650 }, got => { page.toSave = got.files; saver.currentFile = Shell.suggestFile(got.files[0].name); saver.open() }, m => page.app.toast(m, "bad")) }
                Btn { kind: "primary"; text: "Write"; glyph: "\uE70F"; enabled: Api.on; onClicked: compose.start(null) }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 12
                Segmented { options: [{ key: "days", label: "Days" }, { key: "photos", label: "Photos" }, { key: "look", label: "Looking back" }]; value: page.show; onPicked: k => page.show = k }
                Segmented { visible: page.show === "look"; options: [{ key: 30, label: "Month" }, { key: 90, label: "3 months" }, { key: 365, label: "Year" }, { key: 3650, label: "All" }]; value: back.days; onPicked: k => back.days = k }
            }
            Field { visible: page.show === "days"; glyph: "\uE721"; placeholderText: "Find a place or a word"; Layout.fillWidth: true; onTextChanged: page.find = text }
        }
        Photos { id: photos; app: page.app; visible: page.show === "photos"; Layout.fillWidth: true; Layout.fillHeight: true; Layout.leftMargin: 24; Layout.rightMargin: 10 }
        LookBack { id: back; app: page.app; mapped: page.mapped; onDChanged: if (page.show === "look" && page.mapped) page.drawTop(-1); onPicked: i => page.drawTop(i); visible: page.show === "look"; Layout.fillWidth: true; Layout.fillHeight: true; Layout.leftMargin: 24; Layout.rightMargin: 10 }
        ListView {
            id: list
            visible: page.show === "days"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 14; Layout.rightMargin: 6
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: page.days
            bottomMargin: 30
            cacheBuffer: 1200
            ScrollBar.vertical: Slide {}
            // Reading on moves the map to the day being read.
            onContentYChanged: if (!page.held) reading.restart()
            onMovementStarted: page.held = false
            WheelHandler { onWheel: e => { page.held = false; e.accepted = false } }
            Timer { id: reading; interval: 260; onTriggered: { const i = list.atYEnd && list.contentHeight > list.height ? -1 : list.indexAt(20, list.contentY + 90); if (i >= 0) page.day = page.days[i].date } }
            readonly property Item keyed: Window.activeFocusItem          // Tab: the list follows
            onKeyedChanged: {
                let up = keyed
                while (up && up.parent !== contentItem) up = up.parent
                if (!up || keyed.visualFocus === false) return
                const y = keyed.mapToItem(list, 0, 0).y
                if (y < 10) contentY = Math.max(originY, contentY + y - 20); else if (y + keyed.height > height - 10) contentY += y + keyed.height - height + 20
            }
            delegate: Column {
                id: block
                required property var modelData
                required property int index
                readonly property bool on: page.day === modelData.date
                width: list.width - 12
                Txt { visible: block.modelData.head !== ""; text: block.modelData.head; leftPadding: 10; topPadding: block.index ? 26 : 4; bottomPadding: 2; font.family: Theme.display; font.pixelSize: 21; font.weight: Font.DemiBold; Accessible.role: Accessible.Heading; Accessible.name: text }
                AbstractButton {
                    id: title
                    width: parent.width; implicitHeight: 50
                    text: Fmt.stamp(block.modelData.at, block.modelData.zone, "dddd, MMMM d") + ", " + block.modelData.cities
                    focusPolicy: Qt.TabFocus
                    hoverEnabled: true
                    onClicked: page.light(block.modelData.date, "")
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle { y: 8; height: parent.height - 10; radius: 12; color: title.hovered ? Theme.wash(Theme.accent, 0.1) : "transparent"; border.width: title.visualFocus ? 2 : 0; border.color: Theme.accent }
                    contentItem: Item {
                        Txt { id: date; x: 10; y: 17; text: Fmt.stamp(block.modelData.at, block.modelData.zone, "dddd d"); font.pixelSize: 15; font.weight: Font.DemiBold; color: block.on ? Theme.accent : Theme.text; wrapMode: Text.NoWrap }
                        Txt { x: date.x + date.width + 10; y: 18; width: Math.max(0, parent.width - x - 36); text: [block.modelData.cities, page.walked[block.modelData.date] >= 0.1 ? Fmt.miles(page.walked[block.modelData.date]) + " miles" : ""].filter(x => x).join("  ·  "); soft: true; font.pixelSize: 13; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                        Icon { visible: block.on; anchors { right: parent.right; rightMargin: 12 } y: 20; glyph: "\uE707"; size: 14; color: Theme.accent }
                    }
                }
                Repeater {
                    model: block.modelData.rows
                    AbstractButton {
                        id: item
                        required property var modelData
                        required property int index
                        readonly property var e: modelData.e
                        readonly property var s: modelData.s
                        readonly property bool on: page.lit === modelData.key
                        property bool wide: false
                        width: block.width
                        implicitHeight: (e ? said.implicitHeight : stay.implicitHeight) + (e ? 26 : 16)
                        text: e ? (e.title || e.place) + ", " + (e.type === "digest" ? "digest by NineS" : "your note") : "Stop " + modelData.n + ", " + stay.name + ", " + Fmt.lasted(s.minutes)
                        focusPolicy: Qt.TabFocus
                        hoverEnabled: true
                        onClicked: page.light(block.modelData.date, on ? "" : modelData.key)
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        background: Rectangle { x: 50; width: parent.width - 50; radius: 12; color: item.on ? Theme.wash(Theme.accent, 0.18) : item.hovered ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: item.visualFocus ? 2 : 0; border.color: Theme.accent }
                        contentItem: Item {
                            // the line of the day
                            Rectangle { x: 30; width: 2; y: item.index ? 0 : 14; height: parent.height - y - (item.index === block.modelData.rows.length - 1 ? parent.height - 20 : 0); color: Theme.line }
                            Rectangle {
                                x: 31 - width / 2; y: item.s ? 7 : 12
                                width: item.s ? 24 : 18; height: width; radius: width / 2
                                color: item.s ? block.on ? Theme.accent2 : Theme.wash(Theme.accent2, 0.35) : Theme.card
                                Txt { visible: !!item.s; anchors.centerIn: parent; text: item.modelData.n || ""; color: block.on ? "white" : Theme.text; font.pixelSize: 11; font.weight: Font.Bold }
                                Icon { visible: !!item.e; anchors.centerIn: parent; glyph: item.e && item.e.type === "digest" ? "\uE8D2" : "\uE70B"; size: 14; color: Theme.gold }
                            }
                            RowLayout {
                                id: stay
                                readonly property string name: item.s ? page.nameOf(item.s) : ""
                                visible: !!item.s
                                x: 60; y: 8; width: parent.width - 72
                                spacing: 10
                                Txt { text: stay.name; font.weight: Font.Medium; elide: Text.ElideRight; wrapMode: Text.NoWrap; Layout.fillWidth: true }
                                IconBtn { size: 24; visible: !!item.s && Api.on; opacity: item.hovered || item.visualFocus || hovered || visualFocus || item.on ? 1 : 0; glyph: "\uE70F"; tip: "Write about this stop"; onClicked: compose.start(null, item.s) }
                                Txt { text: item.s ? Fmt.lasted(item.s.minutes) : ""; color: Theme.text2; font.pixelSize: 13 }
                                Txt { text: Fmt.time(item.modelData.at, item.modelData.zone); soft: true; font.pixelSize: 13; horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 66 }
                            }
                            ColumnLayout {
                                id: said
                                visible: !!item.e
                                x: 60; y: 11; width: parent.width - 72
                                spacing: 4
                                RowLayout {
                                    spacing: 10
                                    Txt { text: item.e ? (item.e.title || item.e.place) : ""; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.fillWidth: true }
                                    Stars { visible: !!item.e && item.e.rating > 0; value: item.e ? item.e.rating : 0 }
                                    Txt { text: Fmt.time(item.modelData.at, item.modelData.zone); soft: true; font.pixelSize: 13; horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 66; Layout.alignment: Qt.AlignTop }
                                }
                                Rich { id: words; readonly property bool long: source.length > 420; visible: !long || item.wide; source: item.e ? item.e.body : ""; Layout.fillWidth: true }
                                Txt { visible: words.long && !item.wide; text: words.long ? Shell.preview(words.source) : ""; color: Theme.text2; maximumLineCount: 4; elide: Text.ElideRight; Layout.fillWidth: true }
                                RowLayout {
                                    spacing: 2
                                    Layout.leftMargin: -8
                                    Btn { visible: words.long; small: true; kind: "ghost"; text: item.wide ? "Show less" : "Read on"; onClicked: item.wide = !item.wide }
                                    Txt { text: item.e ? [item.e.type === "digest" ? "Digest by NineS" : item.e.type === "photo" ? "Photo" : "", item.e.weather].filter(x => x).join("  ·  ") : ""; soft: true; font.pixelSize: 12; Layout.fillWidth: true; Layout.leftMargin: 8; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                                    IconBtn { size: 28; glyph: "\uE8C8"; tip: "Copy"; onClicked: Shell.copy(Shell.plain(item.e.body), "Entry copied") }
                                    IconBtn { size: 28; visible: !!item.e && item.e.type !== "photo"; glyph: "\uE70F"; tip: "Change it"; enabled: Api.on; onClicked: compose.start(item.e) }
                                    IconBtn { size: 28; glyph: "\uE74D"; tip: "Take it out"; enabled: Api.on; onClicked: page.takeOut(item.e) }
                                }
                            }
                        }
                    }
                }
            }
            Empty { visible: !page.d && Api.state === "off"; anchors.centerIn: parent; width: Math.min(420, list.width - 40); glyph: "\uE82D"; title: "Nothing saved yet"; text: "Your days stand here once NineS has run on this PC, also later when it is off." }
            Empty { visible: !!page.d && page.days.length === 0; anchors.centerIn: parent; width: Math.min(420, list.width - 40); glyph: "\uE82D"; title: page.find ? "Nothing matches" : "A blank page"; text: page.find ? "Try fewer letters or another word." : "Write a line about today, or let NineS write the digest from where you've been." }
        }
    }
    property bool held: false                             // a day or a line was chosen by hand: the map stays on it until you scroll
    property int gone: 0
    function takeOut(e) { Api.call("journal_remove", { id: e.id }, () => { gone = e.id; load(); undo.restart(); app.refresh() }, m => app.toast(m, "bad")) }
    Timer { id: undo; interval: 12000 }
    Card {
        visible: undo.running
        pad: 12
        anchors { bottom: parent.bottom; bottomMargin: 34; horizontalCenter: panel.horizontalCenter }
        width: 300
        RowLayout {
            spacing: 10
            Txt { text: "Taken out of the journal"; Layout.fillWidth: true; Layout.leftMargin: 8 }
            Btn { small: true; text: "Undo"; onClicked: { undo.stop(); Api.call("journal_restore", { id: page.gone }, () => { page.load(); page.app.refresh() }, m => page.app.toast(m, "bad")) } }
        }
    }

    Sheet {
        id: compose
        title: old ? "Change this entry" : "Write in the journal"
        sub: old ? "" : from ? "From earlier. It was not saved yet." : ""
        wide: 620
        property var old: null
        property bool busy: false
        property bool from: false                         // the words come from an unfinished note
        property int stop: 0                              // the stop it is about; 0 is here and now
        property bool other: false                        // a place or a day that is typed in
        property string day: ""
        readonly property var stops: {                    // where you were lately, each place once
            const seen = {}, now = Date.now() / 1000
            return (page.d ? page.d.stops : []).filter(s => s.id === stop || (now - s.left > 900 && now - s.arrived < 40 * 3600)).filter(s => { const k = page.nameOf(s); if (seen[k]) return false; seen[k] = true; return true }).slice(0, 4)
        }
        function start(entry, s) {
            old = entry || null; stop = s ? s.id : 0; other = false; day = ""; where.clear(); from = false
            if (entry) { words2.text = entry.body; stars.value = entry.rating }
            else {
                let kept = null
                try { kept = JSON.parse(Shell.pref("draft") || "null") } catch (e) { }
                words2.text = kept ? kept.text : ""; stars.value = kept ? kept.stars : 0; from = !!kept
            }
            open()
        }
        // What is being written stays on this PC until it is saved, even if the window is closed.
        function hold() { if (!old) Shell.setPref("draft", words2.text.trim() ? JSON.stringify({ text: words2.text, stars: stars.value }) : "") }
        function empty() { words2.text = ""; stars.value = 0; from = false; hold() }
        Timer { id: holding; interval: 600; onTriggered: compose.hold() }
        onOpened: { words2.edit.forceActiveFocus(); words2.edit.cursorPosition = words2.text.length }
        onAboutToHide: { holding.stop(); hold() }
        function save() {
            if (busy || !words2.text.trim()) return
            busy = true
            const wrong = m => { busy = false; page.app.toast(m, "bad") }
            if (old) { Api.call("journal_edit", { id: old.id, note: words2.text, rating: stars.value }, () => { busy = false; close(); page.app.toast("Changed", "ok"); page.load(); page.app.refresh() }, wrong); return }
            Api.call("journal_add", { note: words2.text, rating: stars.value, place: other ? where.text : "", when: other ? day : "", stop: other ? 0 : stop }, got => {
                busy = false; empty(); close()
                page.find = ""; page.lit = "e" + got.id; page.wanted = Fmt.stamp(got.at, got.zone, "yyyy-MM-dd")
                page.app.toast("In your journal", "ok"); page.load(); page.app.refresh()
                if (!other && !stop) weather.restart()
            }, wrong)
        }
        Area { id: words2; Layout.fillWidth: true; minHeight: 150; placeholder: "The tiny ramen place, the view, what it cost…"; onSubmitted: compose.save(); onTextChanged: if (compose.opened) holding.restart() }
        RowLayout { spacing: 12; Txt { text: "Rating"; soft: true } Stars { id: stars; editable: true; size: 21; onPicked: n => { value = n; holding.restart() } } Item { Layout.fillWidth: true } Btn { visible: compose.from; small: true; kind: "ghost"; text: "Start over"; onClicked: { compose.empty(); words2.edit.forceActiveFocus() } } }
        ColumnLayout {
            visible: !compose.old
            spacing: 10
            Layout.fillWidth: true
            Txt { text: "Where"; soft: true; font.pixelSize: 13 }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                Chip { readonly property var o: page.app.overview; text: o && o.place ? "Here, " + o.place.name.split(",")[0] : "Here"; glyph: "\uE707"; on: !compose.other && !compose.stop; onClicked: { compose.other = false; compose.stop = 0 } }
                Repeater { model: compose.stops; Chip { required property var modelData; text: page.nameOf(modelData).split(",")[0].slice(0, 32) + "  " + Fmt.time(modelData.arrived, modelData.zone); glyph: "\uE81D"; on: !compose.other && compose.stop === modelData.id; onClicked: { compose.other = false; compose.stop = modelData.id } } }
                Chip { text: "Somewhere else"; glyph: "\uE721"; on: compose.other; onClicked: { compose.other = true; where.forceActiveFocus() } }
            }
            RowLayout { visible: compose.other; spacing: 12; Field { id: where; Layout.fillWidth: true; glyph: "\uE707"; placeholderText: "Name the place" } DateField { Layout.preferredWidth: 220; placeholder: "Today"; pastOnly: true; value: compose.day; onPicked: iso => compose.day = iso } }
        }
        footer: [ Txt { text: "Ctrl+Enter saves"; soft: true; font.pixelSize: 12; Layout.fillWidth: true }, Btn { text: compose.old ? "Cancel" : "Later"; onClicked: compose.close() }, Btn { kind: "primary"; text: "Save"; busy: compose.busy; enabled: Api.on && !compose.busy && words2.text.trim() !== ""; onClicked: compose.save() } ]
    }
    Timer { id: weather; interval: 7000; onTriggered: page.load() }   // the weather is added to a note a little after it was saved
    function nameOf(s) { return s.address ? s.address.split(",")[0] : s.place }
    Sheet {
        id: result
        title: page.madeTitle
        wide: 720
        Thinking { visible: page.writing; job: page.job; what: "Reading your days and writing"; lines: 6; Layout.fillWidth: true }
        Rich { visible: !page.writing; source: page.made; Layout.fillWidth: true }
        footer: [ Item { Layout.fillWidth: true }, Btn { text: "Copy"; glyph: "\uE8C8"; enabled: !page.writing; onClicked: Shell.copy(Shell.plain(page.made), "Copied") }, Btn { kind: "primary"; text: "Done"; onClicked: result.close() } ]
    }
    FileDialog { id: saver; title: "Save your journal"; fileMode: FileDialog.SaveFile; nameFilters: ["A page to read or print (*.html)", "Plain text with marks (*.md)"]; onAccepted: { const md = String(selectedFile).toLowerCase().endsWith(".md"); Shell.saveText(page.toSave[md ? 1 : 0].text, selectedFile) } }
}
