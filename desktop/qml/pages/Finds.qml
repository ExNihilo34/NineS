import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// Real places around you (or somewhere else), numbered like the pins on the map beside them.
Item {
    id: page
    property var hub
    readonly property var app: hub.app
    property string what: ""
    property string where: ""
    property string asked: ""                             // the words in the box above that this list answers
    property var d: null
    property bool busy: false
    property string problem: ""
    property int chosen: -1
    property string advice: ""
    property bool advising: false
    property bool openNow: false
    property int turn: 0
    readonly property bool elsewhere: !!d && d.elsewhere

    function go(kind, now, place) { openNow = now; what = kind; where = place; asked = kind + (place ? " in " + place : ""); search() }
    function search() {
        if (!what.trim()) return
        const mine = ++turn                               // a newer search wins over a slow older one
        busy = true; problem = ""; late = ""; advice = ""; advising = false; chosen = -1; d = null; draw(false)
        const q = { what: what, place: where, open_now: openNow }
        // The last answer to the same question is there at once; the services are asked all the same.
        Api.call("nearby_last", q, got => { if (mine === turn && busy && got.places && got.places.length) { d = got; draw(true) } }, () => {})
        Api.call("nearby", q, got => {
            if (mine !== turn) return
            const seen = d !== null, at = chosen >= 0 && d ? d.places[chosen].key : ""
            busy = false; d = got; chosen = at ? got.places.findIndex(p => p.key === at) : -1
            draw(!seen); loadRecent()
        }, m => { if (mine !== turn) return; busy = false; if (d) late = m; else problem = m })
    }
    property string late: ""                              // why the older answer is still there
    property var recent: []
    function loadRecent() { Api.call("finds", {}, got => recent = got.recent, () => {}) }
    Component.onCompleted: loadRecent()
    function draw(frame) {
        hub.map.map.trail = ""
        hub.map.map.markers = d ? JSON.stringify(d.places.map((p, i) => ({ lat: p.lat, lon: p.lon, size: 12, label: String(i + 1) }))) : ""
        hub.map.map.selected = chosen
        if (d && frame !== false) hub.map.show(d.places.map(p => [p.lat, p.lon]).concat([[d.lat, d.lon]]), 70, true)
    }
    function advise() {
        const mine = turn
        advising = true
        Api.call("nearby_advice", { what: what, place: where, shown: d ? d.places.map(p => p.name + " (" + [p.hours || (p.open ? "open now" : ""), p.miles.toFixed(2) + " mi"].filter(x => x).join(", ") + ")") : [] },
                 got => { if (mine !== turn) return; advising = false; advice = got.text; list.positionViewAtBeginning() }, m => { if (mine !== turn) return; advising = false; app.toast(m, "bad") })
    }
    function pick(i) { chosen = i; hub.map.map.selected = i; if (i >= 0) list.positionViewAtIndex(i, ListView.Contain) }
    function fly(i) { pick(i); const p = d.places[i]; if (p) hub.map.go(p.lat, p.lon, Math.max(16, hub.map.map.zoom)) }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        ListView {
            id: kinds
            Layout.fillWidth: true
            implicitHeight: 34
            leftMargin: 14; rightMargin: 14
            orientation: ListView.Horizontal
            spacing: 7
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: [["Restaurant", "\uED56"], ["Cafe", "\uEC32"], ["Restroom", "\uE77B"], ["Pharmacy", "\uE95E"], ["ATM", "\uE8C7"], ["Bar", "\uEC4F"], ["Transit", "\uE7C0"], ["Grocery", "\uE7BF"], ["Park", "\uE706"], ["Coworking", "\uE7F8"], ["Museum", "\uE8B9"], ["Laundry", "\uE8B1"]]
            delegate: Chip { required property var modelData; required property int index; text: modelData[0]; glyph: modelData[1]; on: page.what.toLowerCase() === modelData[0].toLowerCase(); onClicked: page.go(modelData[0], page.openNow, page.where); onActiveFocusChanged: if (activeFocus) kinds.positionViewAtIndex(index, ListView.Contain) }
            WheelHandler { onWheel: e => kinds.contentX = Math.max(-14, Math.min(kinds.contentWidth - kinds.width + 14, kinds.contentX - e.angleDelta.y * 0.8)) }
        }
        RowLayout {
            Layout.leftMargin: 24; Layout.rightMargin: 14
            spacing: 8
            ColumnLayout {
                spacing: 0
                Txt { text: page.d ? page.d.what : page.what ? page.what.charAt(0).toUpperCase() + page.what.slice(1) : "Find a place"; font.family: Theme.display; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight; maximumLineCount: 1; Accessible.role: Accessible.Heading; Accessible.name: text }
                Txt { visible: page.what !== ""; text: page.busy && !page.d ? (page.where ? "in " + page.where : "around you") : page.d ? Fmt.many(page.d.places.length, "place") + (page.d.elsewhere ? " in " : " around ") + page.d.where : ""; soft: true; font.pixelSize: 13; Layout.fillWidth: true; elide: Text.ElideRight; maximumLineCount: 1 }
            }
            Chip { text: "Open now"; glyph: "\uE823"; on: page.openNow; onClicked: { page.openNow = !page.openNow; page.search() } }
        }
        RowLayout {
            visible: !!page.d && !!page.d.old
            Layout.leftMargin: 24; Layout.rightMargin: 14
            spacing: 9
            Spinner { visible: page.busy; size: 15 }
            Icon { visible: !page.busy; glyph: "\uE81C"; size: 14; color: Theme.warn }
            Txt { text: page.d && page.d.old ? "From " + Fmt.ago(page.d.at, Fmt.tick) + ". " + (page.busy ? "Looking again…" : page.late ? page.late : "NineS is off, so this is the last answer.") : ""; color: page.busy ? Theme.text2 : Theme.warn; font.pixelSize: 13; Layout.fillWidth: true }
            Btn { visible: !page.busy && Api.on; small: true; text: "Try again"; onClicked: page.search() }
        }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                id: ahead
                readonly property var trip: page.app.overview ? page.app.overview.trip : null
                visible: !page.what
                x: 24; width: parent.width - 48
                spacing: 12
                Txt { text: "Pick a kind above, or type your own words: vegan ramen, SIM card, tacos in Austin. Everything comes from the map services, nothing is made up."; color: Theme.text2; Layout.fillWidth: true }
                RowLayout {
                    visible: page.recent.length > 0
                    Layout.topMargin: 10
                    Txt { text: "You looked for"; font.weight: Font.DemiBold; Layout.fillWidth: true; Accessible.role: Accessible.Heading; Accessible.name: text }
                    Btn { small: true; kind: "ghost"; text: "Forget these"; enabled: Api.on; onClicked: Api.call("finds", { forget: true }, got => { page.recent = got.recent; page.app.toast("Forgotten", "ok") }, m => page.app.toast(m, "bad")) }
                }
                ColumnLayout {
                    visible: page.recent.length > 0
                    spacing: 0
                    Repeater { model: page.recent.slice(0, 6); Entry { required property var modelData; glyph: "\uE81C"; name: modelData.what.charAt(0).toUpperCase() + modelData.what.slice(1) + (modelData.where ? (modelData.place ? " in " : " around ") + modelData.where : ""); more: Fmt.ago(modelData.at, Fmt.tick); onClicked: page.go(modelData.what, false, modelData.place) } }
                }
                Txt { visible: !!ahead.trip && ahead.trip.status === "upcoming"; text: ahead.trip ? "Scout " + (ahead.trip.city || ahead.trip.title) + " before you go" : ""; font.weight: Font.DemiBold; Layout.fillWidth: true; Layout.topMargin: 10 }
                Flow { visible: !!ahead.trip && ahead.trip.status === "upcoming"; Layout.fillWidth: true; spacing: 7; Repeater { model: ["Breakfast", "Museum", "Viewpoint", "Local food"]; Chip { required property string modelData; text: modelData; onClicked: page.go(modelData, false, ahead.trip.title) } } }
            }
            Empty { visible: page.problem !== "" && !page.busy; anchors.centerIn: parent; width: parent.width - 48; glyph: "\uE7BA"; title: "That didn't work"; text: page.problem; Btn { text: "Try again"; onClicked: page.search() } }
            Empty { visible: !!page.d && page.d.places.length === 0 && !page.busy && !page.problem; anchors.centerIn: parent; width: parent.width - 48; glyph: "\uE721"; title: "Nothing found close by"; text: page.openNow ? "Nothing here is known to be open right now." : "Try other words, or widen the search radius in Settings."
                Btn { visible: page.openNow; text: "Show closed ones too"; onClicked: { page.openNow = false; page.search() } } }
            Thinking { visible: page.busy && !page.d; x: 24; width: parent.width - 48; what: "Asking the map services"; lines: 6 }
            ListView {
                id: list
                anchors { fill: parent; leftMargin: 14; rightMargin: 4 }
                visible: !page.problem && !!page.d && page.d.places.length > 0
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: page.d ? page.d.places : []
                bottomMargin: 14
                keyNavigationEnabled: true
                ScrollBar.vertical: Slide {}
                header: ColumnLayout {
                    width: list.width - 10
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.bottomMargin: 8
                        implicitHeight: tip.implicitHeight + 24
                        radius: 14
                        color: Theme.wash(Theme.accent2, 0.13)
                        ColumnLayout {
                            id: tip
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
                            spacing: 8
                            RowLayout {
                                Txt { text: page.advice ? "What NineS would pick" : page.advising ? "Weighing them up" : "Can't decide?"; font.weight: Font.DemiBold; Layout.fillWidth: true }
                                Btn { visible: !page.advice; small: true; kind: "primary"; text: "Pick for me"; busy: page.advising; enabled: Api.on && !busy; onClicked: page.advise() }
                            }
                            Thinking { visible: page.advising; job: "nearby_advice"; what: "Reading hours, distance and what you like"; Layout.fillWidth: true }
                            Rich { visible: page.advice !== ""; size: 14; source: page.advice; Layout.fillWidth: true }
                        }
                    }
                }
                delegate: AbstractButton {
                    id: row
                    required property var modelData
                    required property int index
                    readonly property bool on: page.chosen === index
                    readonly property bool saved: !!page.app.keptIds[modelData.key]
                    function star() { if (saved) page.app.unkeep(modelData.key); else page.app.keep(modelData) }
                    readonly property bool known: modelData.open !== null && modelData.open !== undefined
                    width: list.width - 10
                    implicitHeight: words.implicitHeight + 24
                    text: (index + 1) + ", " + modelData.name + ", " + modelData.miles.toFixed(1) + " miles" + (modelData.hours ? ", " + modelData.hours : "")
                    focusPolicy: Qt.TabFocus
                    hoverEnabled: true
                    onHoveredChanged: hub.map.map.selected = hovered ? index : page.chosen
                    onClicked: page.fly(index)
                    onActiveFocusChanged: if (activeFocus) list.positionViewAtIndex(index, ListView.Contain)
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle {
                        radius: 14; color: row.on ? Theme.wash(Theme.accent, 0.18) : row.hovered ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: row.visualFocus ? 2 : 0; border.color: Theme.accent
                        Rectangle { visible: !row.on && !row.hovered && row.index < list.count - 1; x: 48; width: parent.width - 58; height: 1; y: parent.height - 1; color: Theme.lineSoft }
                    }
                    contentItem: Item {
                        Rectangle { x: 10; y: 13; width: 26; height: 26; radius: 13; color: row.on ? Theme.accent2 : Theme.wash(Theme.accent2, 0.28); Txt { anchors.centerIn: parent; text: row.index + 1; font.pixelSize: 12; font.weight: Font.Bold; color: row.on ? "white" : Theme.text } }
                        ColumnLayout {
                            id: words
                            x: 48; y: 12
                            width: parent.width - 58
                            spacing: 2
                            RowLayout {
                                spacing: 8
                                Txt { text: row.modelData.name; font.pixelSize: 15; font.weight: Font.DemiBold; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight }
                                Icon { visible: row.saved; glyph: "\uE735"; size: 13; color: Theme.gold; Layout.alignment: Qt.AlignTop; Layout.topMargin: 3 }
                                Txt { text: row.modelData.walk <= 60 ? row.modelData.walk + " min walk" : row.modelData.miles.toFixed(row.modelData.miles < 10 ? 1 : 0) + " mi"; font.pixelSize: 13; color: Theme.text2; Layout.alignment: Qt.AlignTop }
                            }
                            Txt {
                                visible: row.known || row.modelData.hours !== ""
                                text: row.modelData.hours !== "" ? row.modelData.hours : row.modelData.open ? "Open now" : "Closed"
                                color: !row.known ? Theme.muted : row.modelData.open ? Theme.good : Theme.bad
                                font.pixelSize: 13; elide: Text.ElideRight; wrapMode: Text.NoWrap; Layout.fillWidth: true
                            }
                            RowLayout {
                                visible: row.modelData.rating > 0 || row.modelData.price !== ""
                                spacing: 9
                                Txt { visible: row.modelData.rating > 0; text: "★ " + row.modelData.rating.toFixed(1) + (row.modelData.ratings ? " (" + row.modelData.ratings.toLocaleString(Qt.locale("en_US"), "f", 0) + ")" : ""); color: Theme.warn; font.pixelSize: 13; font.weight: Font.DemiBold }
                                Txt { visible: row.modelData.price !== ""; text: row.modelData.price; color: Theme.text2; font.pixelSize: 13 }
                            }
                            Txt { visible: row.modelData.address !== ""; text: row.modelData.address; soft: true; font.pixelSize: 13; Layout.fillWidth: true; elide: Text.ElideRight; maximumLineCount: row.on ? 3 : 1 }
                            RowLayout {
                                visible: row.on
                                spacing: 8
                                Layout.topMargin: 6
                                Btn { small: true; kind: "primary"; text: "Directions"; glyph: "\uE8F0"; onClicked: Shell.openLink(row.modelData.directions) }
                                Btn { small: true; text: row.saved ? "Kept" : "Keep"; glyph: row.saved ? "\uE735" : "\uE734"; enabled: Api.on; Accessible.name: row.saved ? "Take it off your list" : "Keep it for later"; onClicked: row.star() }
                                Btn { small: true; text: "Ask"; glyph: "\uE8BD"; enabled: Api.on; onClicked: page.hub.ask("Tell me about " + row.modelData.name + (row.modelData.address ? " (" + row.modelData.address + ")" : "") + ": what is it known for, and is it right for me now?") }
                                IconBtn { visible: page.app.tripNear(row.modelData); size: 30; glyph: "\uE787"; tip: "Put it in the trip's plan"; enabled: Api.on; onClicked: page.app.putIn.put(row.modelData) }
                                IconBtn { size: 30; glyph: "\uE8C8"; tip: "Copy name and address"; onClicked: Shell.copy(row.modelData.name + (row.modelData.address ? ", " + row.modelData.address : ""), "Copied") }
                            }
                        }
                    }
                }
            }
        }
    }
}
