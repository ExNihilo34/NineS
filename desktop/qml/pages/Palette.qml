import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// Ctrl+K: jump to a page, do a thing, or hand the words to NineS.
Popup {
    id: pal
    property var app
    parent: Overlay.overlay
    x: (parent.width - width) / 2
    y: Math.max(40, parent.height * 0.14)
    width: Math.min(640, parent.width - 80)
    height: Math.min(implicitHeight, parent.height - 120)
    modal: true; focus: true; padding: 12
    onAboutToShow: Theme.sheets++
    onAboutToHide: Theme.sheets--
    property int at: 0
    readonly property var actions: [
        ...app.pages.map((p, i) => ({ label: p.label, hint: p.hint, glyph: p.glyph, key: "Ctrl " + (i + 1), run: () => app.open(p.key) })),
        { label: "Ask NineS", hint: "Questions, photos, plans", glyph: "\uE8BD", run: () => app.open("ask") },
        { label: "Find something nearby", hint: "Food, cash, restrooms, anything", glyph: "\uE721", key: "Ctrl F", run: () => app.open("nearby") },
        { label: "My trail", hint: "Your days and stops on the map", glyph: "\uE81D", run: () => app.open("map") },
        { label: "How NineS is", hint: "Health and restart", glyph: "\uE95E", run: () => app.open("engine") },
        { label: "Brief me on where I am", hint: "A fresh neighborhood report", glyph: "\uE7C3", run: () => app.open("today", { brief: true }) },
        { label: "Check in somewhere", hint: "Tell NineS where you are", glyph: "\uE707", run: () => app.open("today", { checkin: true }) },
        { label: "Write in the journal", hint: "A note, a review, a memory", glyph: "\uE70F", run: () => app.open("journal", { write: true }) },
        { label: "Looking back", hint: "Miles, places and records", glyph: "\uE81C", run: () => app.open("journal", { show: "look" }) },
        { label: "Play my trail", hint: "Watch your days on the map", glyph: "\uE768", run: () => app.open("map", { play: true }) },
        { label: "New trip", hint: "Save a trip and plan it later", glyph: "\uE709", run: () => app.open("trips", { add: true }) },
        { label: "Convert money", hint: "At today's rate", glyph: "\uE8C7", run: () => app.open("toolkit", "money") },
        { label: "Say it in the local language", hint: "Phrase, pronunciation and sound", glyph: "\uE775", run: () => app.open("toolkit", "phrase") },
        { label: "Emergency numbers and hospitals", hint: "Right where you are", glyph: "\uE7BA", run: () => app.open("toolkit", "emergency") },
        { label: "Taxi card for my hotel", hint: "In the local script", glyph: "\uE804", run: () => app.open("toolkit", "hotel") },
        { label: "Offline pack", hint: "Save it before a dead zone", glyph: "\uE896", run: () => app.open("toolkit", "offline") },
        { label: "What's new", hint: "Every version in plain words", glyph: "\uE735", run: () => app.open("engine", "news") },
        { label: "Connect my phone", hint: "Location page, app and OwnTracks", glyph: "\uE8EA", run: () => app.open("settings", "phone") },
        { label: Theme.dark ? "Light look" : "Dark look", hint: "Switch the colors", glyph: Theme.dark ? "\uE706" : "\uE708", run: () => { Theme.look = Theme.dark ? "light" : "dark"; Shell.setPref("look", Theme.look) } }]
    readonly property var found: {
        const q = box.text.trim().toLowerCase()
        const hits = !q ? actions : actions.filter(a => q.split(/\s+/).every(w => (a.label + " " + a.hint).toLowerCase().includes(w)))
        return q ? hits.concat([{ label: "Ask NineS: " + box.text.trim(), hint: "Send it as a question", glyph: "\uE8BD", run: () => app.open("ask", { text: box.text.trim() }) },
                                { label: "Find nearby: " + box.text.trim(), hint: "Search places around you", glyph: "\uE721", run: () => app.open("nearby", { what: box.text.trim() }) }]) : hits
    }
    function choose(i) { const a = found[i]; if (!a) return; const job = a.run; pal.close(); job() }
    onOpened: { box.clear(); at = 0; box.forceActiveFocus() }
    enter: Transition { ParallelAnimation { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.fast } NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: Theme.medium; easing.type: Easing.OutCubic } } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.fast } }
    Overlay.modal: Rectangle { color: Theme.dark ? "#a0050912" : "#55203050" }
    background: Rectangle { radius: 22; color: Theme.card; border.color: Theme.line }
    contentItem: ColumnLayout {
        spacing: 10
        Field {
            id: box
            Layout.fillWidth: true
            implicitHeight: 50
            font.pixelSize: 16
            glyph: "\uE721"
            placeholderText: "Go somewhere, do something, or just ask"
            onTextChanged: pal.at = 0
            Keys.onDownPressed: pal.at = Math.min(pal.found.length - 1, pal.at + 1)
            Keys.onUpPressed: pal.at = Math.max(0, pal.at - 1)
            onAccepted: pal.choose(pal.at)
        }
        ListView {
            id: listing
            Layout.fillWidth: true
            Layout.fillHeight: true
            implicitHeight: Math.min(430, contentHeight)
            clip: true
            model: pal.found
            currentIndex: pal.at
            boundsBehavior: Flickable.StopAtBounds
            onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
            delegate: Rectangle {
                required property var modelData
                required property int index
                width: listing.width; height: 50; radius: 13
                color: index === pal.at ? Theme.wash(Theme.accent, 0.17) : "transparent"
                Icon { x: 16; anchors.verticalCenter: parent.verticalCenter; glyph: modelData.glyph; size: 16; color: parent.index === pal.at ? Theme.accent : Theme.muted }
                Txt { x: 48; anchors.verticalCenter: parent.verticalCenter; text: parent.modelData.label; font.weight: Font.Medium; wrapMode: Text.NoWrap; elide: Text.ElideRight; width: Math.min(implicitWidth, parent.width * 0.55) }
                Txt { anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } text: modelData.key || modelData.hint; soft: true; font.pixelSize: 12; wrapMode: Text.NoWrap }
                HoverHandler { cursorShape: Qt.PointingHandCursor; onHoveredChanged: if (hovered) pal.at = parent.index }
                TapHandler { onTapped: pal.choose(parent.index) }
            }
        }
    }
}
