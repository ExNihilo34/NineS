import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// Places kept for later, in the order they are useful: close by, for a coming trip, the rest, and where you have been.
Item {
    id: page
    property var hub
    readonly property var app: hub.app
    readonly property var places: app.kept
    property string chosen: ""

    onPlacesChanged: if (hub && hub.shows === "kept") draw()
    // The map shows the group you are looking at; with nothing chosen, what is close by or else the first group.
    function draw() {
        hub.map.map.trail = ""
        hub.map.map.markers = JSON.stringify(places.map(p => ({ lat: p.lat, lon: p.lon, size: p.been ? 7 : 10, color: p.been ? String(Theme.muted) : String(Theme.gold) })))
        const at = places.findIndex(p => p.id === chosen)
        hub.map.map.selected = at
        if (at >= 0 || !places.length) return
        const group = places.filter(p => p.group === places[0].group).map(p => [p.lat, p.lon])
        if (group.length > 1) hub.map.show(group, 80, true); else hub.map.go(group[0][0], group[0][1], 14.5)
    }
    function pick(id) { chosen = id; pickAt(places.findIndex(p => p.id === id)) }
    function pickAt(i) {
        const p = places[i]
        chosen = p ? p.id : ""
        hub.map.map.selected = p ? i : -1
        if (p) { list.positionViewAtIndex(i, ListView.Contain); hub.map.go(p.lat, p.lon, Math.max(15, hub.map.map.zoom)) }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        RowLayout {
            Layout.leftMargin: 24; Layout.rightMargin: 14
            spacing: 6
            ColumnLayout {
                spacing: 0
                Txt { text: "Kept places"; font.family: Theme.display; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true; Accessible.role: Accessible.Heading; Accessible.name: text }
                Txt { visible: page.places.length > 0; text: Fmt.many(page.places.length, "place"); soft: true; font.pixelSize: 13; Layout.fillWidth: true }
            }
            IconBtn { glyph: "\uE7A7"; tip: "Bring back the place taken off last"; enabled: Api.on; onClicked: Api.call("keep_restore", {}, d => { page.app.kept = d.places; page.app.toast(d.name + " is back", "ok") }, m => page.app.toast(m, "bad")) }
        }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Empty { visible: page.places.length === 0; anchors.centerIn: parent; width: parent.width - 48; glyph: "\uE734"; title: "Nothing kept yet"; text: "Find a place and choose Keep. It stays on this map, NineS remembers it when you are close, and it goes into the plan of a trip there."
                Btn { kind: "primary"; text: "Find a place"; glyph: "\uE721"; onClicked: page.hub.receive({ finds: true }) } }
            ListView {
                id: list
                anchors { fill: parent; leftMargin: 14; rightMargin: 4 }
                visible: page.places.length > 0
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: page.places
                bottomMargin: 14
                ScrollBar.vertical: Slide {}
                delegate: Column {
                    id: cell
                    required property var modelData
                    required property int index
                    readonly property bool first: index === 0 || page.places[index - 1] && page.places[index - 1].group !== modelData.group
                    width: list.width - 10
                    Txt { visible: cell.first; text: cell.modelData.group; leftPadding: 10; topPadding: cell.index ? 16 : 4; bottomPadding: 4; color: Theme.accent; font.pixelSize: 13; font.weight: Font.DemiBold; Accessible.role: Accessible.Heading; Accessible.name: text }
                    AbstractButton {
                        id: row
                        readonly property var p: cell.modelData
                        readonly property bool on: page.chosen === p.id
                        width: parent.width
                        implicitHeight: words.implicitHeight + 24
                        text: p.name + (p.category ? ", " + p.category : "") + (p.note ? ", " + p.note : "")
                        focusPolicy: Qt.TabFocus
                        hoverEnabled: true
                        onClicked: page.pickAt(on ? -1 : cell.index)
                        onActiveFocusChanged: if (activeFocus) list.positionViewAtIndex(cell.index, ListView.Contain)
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        background: Rectangle { radius: 14; color: row.on ? Theme.wash(Theme.accent, 0.18) : row.hovered ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: row.visualFocus ? 2 : 0; border.color: Theme.accent }
                        contentItem: Item {
                            Icon { x: 13; y: 15; glyph: row.p.been ? "\uE73E" : "\uE735"; size: 16; color: row.p.been ? Theme.muted : Theme.gold }
                            ColumnLayout {
                                id: words
                                x: 44; y: 12
                                width: parent.width - 54
                                spacing: 3
                                RowLayout {
                                    spacing: 8
                                    Txt { text: row.p.name; font.pixelSize: 15; font.weight: Font.DemiBold; color: row.p.been ? Theme.text2 : Theme.text; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight }
                                    Txt { visible: row.p.miles !== null && row.p.miles < 100; text: visible ? row.p.miles.toFixed(1) + " mi" : ""; font.pixelSize: 13; color: Theme.text2; Layout.alignment: Qt.AlignTop }
                                }
                                Txt { visible: text !== ""; text: [row.p.category, row.p.rating ? "★ " + row.p.rating.toFixed(1) : "", row.on ? row.p.address : ""].filter(x => x).join("  ·  "); soft: true; font.pixelSize: 13; Layout.fillWidth: true }
                                Txt { visible: row.p.note !== "" && !row.on; text: row.p.note; color: Theme.text2; font.pixelSize: 13; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight }
                                RowLayout {
                                    visible: row.on
                                    Layout.topMargin: 6
                                    Field { id: note; Layout.fillWidth: true; implicitHeight: 40; text: row.p.note; enabled: Api.on; maximumLength: 300; placeholderText: "A note: why, when, what to order"; Component.onCompleted: cursorPosition = 0; Accessible.name: "Note"; onEditingFinished: if (text.trim() !== row.p.note) page.app.changeKept(row.p.id, { note: text }) }
                                }
                                RowLayout {
                                    visible: row.on
                                    spacing: 8
                                    Layout.topMargin: 6
                                    Btn { small: true; kind: "primary"; text: "Directions"; glyph: "\uE8F0"; onClicked: Shell.openLink("https://www.google.com/maps/dir/?api=1&destination=" + encodeURIComponent(row.p.address ? row.p.name + ", " + row.p.address : row.p.lat.toFixed(6) + "," + row.p.lon.toFixed(6))) }
                                    Btn { small: true; text: row.p.been ? "Not yet" : "Been there"; glyph: "\uE73E"; enabled: Api.on; onClicked: page.app.changeKept(row.p.id, { been: !row.p.been }) }
                                    IconBtn { visible: page.app.tripNear(row.p); size: 30; glyph: "\uE787"; tip: "Put it in the trip's plan"; enabled: Api.on; onClicked: page.app.putIn.put(row.p) }
                                    IconBtn { size: 30; glyph: "\uE8BD"; tip: "Ask about it"; enabled: Api.on; onClicked: page.hub.ask("Tell me about " + row.p.name + (row.p.address ? " (" + row.p.address + ")" : "") + ": what is it known for, and when is a good time to go?") }
                                    IconBtn { size: 30; glyph: "\uE74D"; tip: "Take it off the list"; enabled: Api.on; onClicked: page.app.unkeep(row.p.id) }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
