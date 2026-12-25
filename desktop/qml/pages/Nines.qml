import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// NineS itself. The list says how each thing stands, so most visits end there; the chosen one is beside it.
Item {
    id: page
    property var app
    property string tab: "health"
    readonly property bool narrow: width < 1000
    readonly property var engineTabs: ["health", "news", "learned", "room"]
    readonly property bool about: engineTabs.includes(tab)
    readonly property var s: settings.s
    function receive(q) {
        settings.at = q.at || ""
        if (q.show === "phone") tab = "phone"
        else if (q.tab) tab = q.tab === "settings" ? "window" : q.tab
    }
    function shown() { settings.shown(); engine.shown(); }

    readonly property real room: width - (narrow ? 76 : 320) - 40               // beside the list
    readonly property var beside: ["health", "news", "learned"].filter(k => k !== tab).slice(0, Math.max(0, Math.floor(room / 900) - 1))

    function value(key) { const r = s ? s.settings.find(x => x.key === key) : null; return r ? r.value : undefined }
    function onOff(yes) { return yes ? "On" : "Off" }
    readonly property int known: settings.words ? settings.words.likes.length + settings.words.rules.length : 0
    // Every setting NineS sends has a place, also a section this window does not know yet.
    readonly property var places: [
        { key: "health", label: "Health", glyph: "\uE95E", now: !Api.on ? "Not running" : engine.h ? (engine.h.check.level === "ok" ? "Everything works" : engine.h.check.level === "watch" ? "Worth a look" : "Needs attention") : "" },
        { key: "news", label: "What's new", glyph: "\uE735", now: engine.h ? engine.h.version : "" },
        { key: "learned", label: "What it learned", glyph: "\uEB52", now: known ? Fmt.many(known, "thing") : "" },
        { key: "room", label: "Meeting room", glyph: "\uE716", now: "" },
        { key: "window", label: "This window", glyph: "\uE790", now: (Theme.look === "system" ? "Windows" : Theme.look === "dark" ? "Dark" : "Light") + ", " + Shell.textSize() + "%", part: "Settings" },
        { key: "phone", label: "Your phone", glyph: "\uE8EA", now: page.app.overview && page.app.overview.place ? Fmt.ago(page.app.overview.place.updated, Fmt.tick) : "" }
    ].concat(!Api.on || !s ? [] : settings.sections.map(name => ({ key: name, label: settings.titles[name] || name,
        glyph: ({ "Searches": "\uE721", "Briefings": "\uE707", "Notes I send by myself": "\uE715", "Thinking": "\uE99A" })[name] || "\uE713",
        now: name === "Searches" ? value("search_radius_miles") + " miles" : name === "Briefings" ? onOff(s.proactive) : name === "Notes I send by myself" ? (value("proactive_updates") ? "On" : "Off") : name === "Thinking" ? s.writer || "" : "" })))
     .concat(!Api.on ? [] : [{ key: "words", label: "Your words for places", glyph: "\uE8D2", now: settings.words && settings.words.words.length ? String(settings.words.words.length) : "" }])

    Card {
        id: list
        x: 14; y: 14
        width: page.narrow ? 76 : 320
        height: page.height - 28
        radius: 24; pad: 0; gap: 0
        Txt { visible: !page.narrow; text: "NineS"; font.family: Theme.display; font.pixelSize: 28; font.weight: Font.Bold; font.letterSpacing: -0.5; Layout.leftMargin: 24; Layout.topMargin: 20; Layout.bottomMargin: 6; Accessible.role: Accessible.Heading; Accessible.name: text }
        Scroll {
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.topMargin: page.narrow ? 12 : 0
            contentHeight: rows.implicitHeight + 16
            Column {
                id: rows
                x: page.narrow ? 8 : 12
                width: parent.width - x * 2
                spacing: 2
                Repeater {
                    model: page.places
                    Column {
                        id: slot
                        required property var modelData
                        width: rows.width
                        Txt { visible: !!slot.modelData.part && !page.narrow; text: slot.modelData.part || ""; color: Theme.accent; font.pixelSize: 13; font.weight: Font.DemiBold; leftPadding: 14; topPadding: 14; bottomPadding: 6 }
                        Rectangle { visible: !!slot.modelData.part && page.narrow; width: parent.width; height: 1; color: Theme.line }
                        AbstractButton {
                            id: entry
                            readonly property var it: slot.modelData
                            readonly property bool on: page.tab === it.key
                            width: parent.width; height: 44
                            text: it.label
                            Accessible.name: it.label + (it.now ? ". " + it.now : "")
                            Accessible.description: on ? "Open" : ""
                            focusPolicy: Qt.TabFocus
                            hoverEnabled: true
                            onClicked: { settings.at = ""; page.tab = it.key }
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            ToolTip.visible: page.narrow && (hovered || visualFocus)
                            ToolTip.text: it.label + (it.now ? ": " + it.now : "")
                            ToolTip.delay: 300
                            background: Rectangle { radius: 12; color: entry.on ? Theme.wash(Theme.accent, 0.18) : entry.hovered ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: entry.visualFocus ? 2 : 0; border.color: Theme.accent }
                            contentItem: Item {
                                Icon { x: page.narrow ? (parent.width - width) / 2 : 14; anchors.verticalCenter: parent.verticalCenter; glyph: entry.it.glyph; size: 17; color: entry.on ? Theme.accent : Theme.text2 }
                                Txt { id: name; visible: !page.narrow; x: 46; anchors.verticalCenter: parent.verticalCenter; text: entry.it.label; font.weight: Font.DemiBold; wrapMode: Text.NoWrap }
                                Txt { visible: !page.narrow; anchors { left: name.right; leftMargin: 10; right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } text: entry.it.now; soft: true; font.pixelSize: 13; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                            }
                        }
                    }
                }
            }
        }
    }
    Card {
        id: chosen
        x: list.x + list.width + 12; y: 14
        width: page.beside.length ? (page.room - 12 * page.beside.length) / (page.beside.length + 1) : Math.min(1000, page.room)
        height: page.height - 28
        radius: 24; pad: 0; gap: 0
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            Settings { id: settings; anchors.fill: parent; app: page.app; visible: !page.about; part: page.about ? "window" : page.tab }
            Engine { id: engine; anchors.fill: parent; app: page.app; visible: page.about; tab: page.about ? page.tab : "health" }
        }
    }
    // A very wide window has room for more than the chosen part: how it is doing, what is new, what it learned.
    Repeater {
        id: others
        model: page.beside
        Card {
            required property string modelData
            required property int index
            x: chosen.x + (chosen.width + 12) * (index + 1); y: 14
            width: chosen.width
            height: page.height - 28
            radius: 24; pad: 0; gap: 0
            Item { Layout.fillWidth: true; Layout.fillHeight: true; Engine { anchors.fill: parent; app: page.app; tab: modelData } }
        }
    }
}
