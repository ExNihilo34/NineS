import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Effects
import QtQuick.Controls.Basic
import NineS
import "pages"

ApplicationWindow {
    id: win
    width: 1340
    height: 880
    minimumWidth: 960
    minimumHeight: 580
    visible: true
    title: "NineS"
    color: Theme.bg
    font.family: Theme.body
    font.pixelSize: 14

    property string page: "here"
    property var overview: null
    property bool overviewSaved: false
    property var colors: []                              // for tools/desk_access.py
    property bool awake: active                          // what moves by itself rests while the window is in the background
    property var tripsCache: null
    readonly property var pages: [
        { key: "here", label: "Here", glyph: "\uE707", hint: "Where you are and what is around you" },
        { key: "trips", label: "Trips", glyph: "\uE709", hint: "Plans, days and notes" },
        { key: "journal", label: "Journal", glyph: "\uE82D", hint: "What you did and where" },
        { key: "toolkit", label: "Toolkit", glyph: "\uE90F", hint: "Money, phrases, emergencies" },
        { key: "nines", label: "NineS", glyph: "\uE713", hint: "Settings, health, what it learned" }]
    // Things that live inside a page and can be opened by their own name.
    readonly property var ways: ({ today: ["here", { glance: true }], ask: ["here", { talk: true }], map: ["here", { trail: true }], nearby: ["here", { finds: true }], kept: ["here", { kept: true }],
                                   engine: ["nines", { tab: "health" }], settings: ["nines", { tab: "settings" }] })

    function applyTint() { Shell.tint(Theme.dark, String(Theme.rail), String(Theme.text)) }
    function open(key, what) {
        const way = ways[key]
        if (way) { what = Object.assign({}, way[1], typeof what === "string" ? (key === "settings" ? { show: what } : { tab: what }) : what || {}); key = way[0] }
        if (!pages.some(p => p.key === key)) return
        page = key
        const item = holder.item(key)
        if (item && what !== undefined && item.receive) item.receive(what)
        if (item && item.shown) item.shown()
        Qt.callLater(keepKeys)
    }
    // The page that was left takes its focus with it. Without this, Tab would do nothing on the next one.
    function keepKeys() {
        let at = activeFocusItem
        while (at && at.enabled && at.parent) at = at.parent
        if (activeFocusItem && activeFocusItem.parent && activeFocusItem !== contentItem && !at.parent) return
        const entry = nav.children[pages.findIndex(p => p.key === page)]
        if (entry) entry.forceActiveFocus(Qt.OtherFocusReason)
    }
    function off(message) { return message.startsWith("NineS isn't running") }      // the red line at the top says it already
    function refresh() {
        Api.call("overview", {}, (data, saved) => { overview = data; overviewSaved = saved; early = false; if (!saved) Shell.keepScreen(JSON.stringify(data)) }, message => { if ((!overview || early) && !off(message)) toast(message, "bad") })
    }
    // Places kept for later, for every page: the list as it is read, and which ones are on it.
    property var kept: []
    readonly property var keptIds: kept.reduce((all, p) => { all[p.id] = true; return all }, {})
    function loadKept() { Api.call("keeps", {}, d => kept = d.places, () => {}) }
    function keep(place) {
        Api.call("keep", { place: place }, d => { kept = d.places; toast(d.name + " is on your list", "ok") }, m => toast(m, "bad"))
    }
    function unkeep(id) { Api.call("keep_drop", { id: id }, d => { kept = d.places; toast(d.name + " is off your list", "ok") }, m => toast(m, "bad")) }
    function changeKept(id, what) { Api.call("keep_change", Object.assign({ id: id }, what), d => kept = d.places, m => toast(m, "bad")) }
    property bool early: false                            // showing the screen of last time until NineS answers
    function toast(text, kind) { toasts.show(text, kind) }
    // A trip's plan changed by hand: what was done last, so it can be taken back on the Trips page.
    property var hand: null
    property alias putIn: putIn
    function handed(d) { hand = d; const trips = holder.item("trips"); if (trips) trips.byHand(d); if (page !== "trips") toast(d.said, "ok"); refresh() }
    // A coming trip with dates that a place belongs to.
    function tripNear(p) { const t = overview ? overview.trip : null; return !!t && t.start !== "" && t.status !== "past" && (t.lat || t.lon) && Fmt.apart(t, p) < 40 }

    Component.onCompleted: {
        Theme.look = Shell.pref("look") || "system"
        Theme.calm = Shell.pref("calm") === true
        const last = Shell.lastScreen()
        if (last && !overview) { early = true; overview = JSON.parse(last) }
        const g = Shell.pref("window")
        if (g && g.w >= minimumWidth && Shell.onScreen(g.x, g.y, g.w, g.h)) { x = g.x; y = g.y; width = g.w; height = g.h }
        if (g && g.max) visibility = Window.Maximized
        const back = Shell.pref("reopen")                 // back after a change of size: to where that was done
        if (back) { Shell.setPref("reopen", ""); Qt.callLater(() => open(back)) }
    }
    Connections { target: Api; function onOnChanged() { win.loadKept() } }
    onClosing: {
        const max = visibility === Window.Maximized
        const old = Shell.pref("window") || {}
        Shell.setPref("window", max ? { x: old.x || 80, y: old.y || 60, w: old.w || 1340, h: old.h || 880, max: true } : { x: x, y: y, w: width, h: height, max: false })
    }
    Connections { target: Theme; function onDarkChanged() { win.applyTint() } }
    Connections { target: Api; function onProblem(message) { if (!win.off(message)) win.toast(message, "bad") }
                               function onOnChanged() { win.refresh() } }
    Connections { target: Link; function onStateChanged() { if (Link.state === "off" && !win.overview) win.refresh() } }
    Connections { target: Shell; function onToast(text, kind) { win.toast(text, kind) } function onRaiseRequested() { if (win.visibility === Window.Minimized) win.showNormal(); win.raise(); win.requestActivate() }
        function onStartFinished(problem) { starting.busy = false; if (problem) win.toast(problem, "bad"); else win.toast("NineS is starting. This takes a few seconds.", "ok") } }
    Timer { interval: 60000; repeat: true; running: win.visible; onTriggered: win.refresh() }
    onActiveChanged: if (active && overview) refresh()

    // Light in the corners, so the dark is never flat.
    Item {
        anchors.fill: parent
        Repeater {
            model: [{ x: 0.12, y: -0.1, r: 0.55, c: Theme.accent, a: Theme.dark ? 0.13 : 0.10 }, { x: 0.95, y: 0.1, r: 0.5, c: Theme.accent2, a: Theme.dark ? 0.12 : 0.08 }, { x: 0.7, y: 1.1, r: 0.5, c: Theme.good, a: Theme.dark ? 0.045 : 0.05 }]
            Image {
                required property var modelData
                width: win.width * modelData.r * 2; height: width
                x: win.width * modelData.x - width / 2; y: win.height * modelData.y - height / 2
                source: Assets + "glow_" + (modelData.c === Theme.accent ? "blue" : modelData.c === Theme.accent2 ? "violet" : "green") + ".png"
                opacity: modelData.a * 2.2
                smooth: true
            }
        }
    }

    RowLayout {
        id: stage
        anchors.fill: parent
        spacing: 0
        // The window opens with a short breath: everything settles into place once.
        NumberAnimation on opacity { from: 0.45; to: 1; duration: Theme.slow; easing.type: Easing.OutCubic }
        NumberAnimation on scale { from: Theme.calm ? 1 : 0.985; to: 1; duration: Theme.slow; easing.type: Easing.OutCubic }
        layer.enabled: Theme.veil > 0                    // out of focus while a dialog is open
        layer.effect: MultiEffect { autoPaddingEnabled: false; blurEnabled: true; blurMax: 32; blur: Theme.veil * 0.9 }

        // --- the rail ---
        Rectangle {
            id: rail
            Layout.fillHeight: true
            Layout.preferredWidth: 88
            color: Theme.wash(Theme.rail, 0.82)
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.lineSoft }
            ColumnLayout {
                anchors { fill: parent; topMargin: 18; bottomMargin: 14 }
                spacing: 6
                Image { source: Assets + "mark.svg"; sourceSize: Qt.size(88, 88); Layout.preferredWidth: 44; Layout.preferredHeight: 44; Layout.alignment: Qt.AlignHCenter; Layout.bottomMargin: 14; Accessible.ignored: true }
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: nav.implicitHeight
                    Rectangle {
                        y: win.pages.findIndex(p => p.key === win.page) * 68; x: 8; width: parent.width - 16; height: 62; radius: 16
                        gradient: Gradient { GradientStop { position: 0; color: Theme.wash(Theme.accent, 0.24) } GradientStop { position: 1; color: Theme.wash(Theme.accent2, 0.16) } }
                        border.color: Theme.wash(Theme.accent, 0.35)
                        Behavior on y { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
                    }
                    Column {
                        id: nav
                        width: parent.width
                        spacing: 6
                        Repeater {
                            model: win.pages
                            AbstractButton {
                                id: item
                                required property var modelData
                                required property int index
                                readonly property bool on: win.page === modelData.key
                                x: 8; width: nav.width - 16; height: 62
                                text: modelData.label
                                hoverEnabled: true
                                focusPolicy: Qt.TabFocus
                                onClicked: win.open(modelData.key, on && modelData.key === "here" ? { glance: true } : undefined)
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                background: Rectangle { radius: 16; color: item.hovered && !item.on ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: item.visualFocus ? 2 : 0; border.color: Theme.accent }
                                contentItem: Item {
                                    Icon { anchors.horizontalCenter: parent.horizontalCenter; y: 11; glyph: item.modelData.glyph; size: 20; color: item.on ? Theme.accent : item.hovered ? Theme.text : Theme.muted }
                                    Txt { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 8 } text: item.modelData.label; font.pixelSize: 12; font.weight: item.on ? Font.DemiBold : Font.Medium; color: item.on ? Theme.text : Theme.text2; wrapMode: Text.NoWrap }
                                }
                            }
                        }
                    }
                }
                Item { Layout.fillHeight: true }
                Bell { Layout.alignment: Qt.AlignHCenter }
                IconBtn { size: 42; glyph: "\uE721"; tip: "Go or do anything (Ctrl K)"; Layout.alignment: Qt.AlignHCenter; onClicked: palette.open() }
                AbstractButton {
                    id: chip
                    readonly property string level: Api.state === "on" ? (win.overview && win.overview.check && !win.overviewSaved ? win.overview.check.level : "ok") : Api.state === "off" ? "problem" : "idle"
                    readonly property string says: level === "ok" ? "Everything works" : level === "watch" ? "Worth a look" : level === "idle" ? "Connecting…" : Api.state === "off" ? "NineS is not running" : "Needs attention"
                    Layout.preferredWidth: 72; Layout.preferredHeight: 44
                    Layout.alignment: Qt.AlignHCenter
                    focusPolicy: Qt.TabFocus
                    hoverEnabled: true
                    text: says
                    onClicked: win.open("engine")
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle { color: chip.hovered ? Theme.wash(Theme.accent, 0.1) : "transparent"; border.width: chip.visualFocus ? 2 : 0; border.color: Theme.accent; radius: 13 }
                    contentItem: Item {
                        Dot { anchors.horizontalCenter: parent.horizontalCenter; y: 7; level: chip.level }
                        Txt { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 5 } text: chip.level === "ok" ? "All good" : chip.level === "watch" ? "Look" : chip.level === "idle" ? "One moment" : Api.state === "off" ? "Off" : "Problem"; font.pixelSize: 11; color: Theme.text2 }
                    }
                    ToolTip { x: chip.width + 8; visible: chip.hovered; delay: 300; contentItem: Txt { text: chip.says + ". Version " + (Link.version || Shell.version); font.pixelSize: 12; wrapMode: Text.NoWrap } background: Rectangle { color: Theme.cardHi; radius: 8; border.color: Theme.line } }
                }
            }
        }

        // --- the page ---
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0
            Rectangle {
                visible: Api.state === "off"
                Layout.fillWidth: true
                Layout.preferredHeight: 54
                color: Theme.wash(Theme.bad, 0.13)
                RowLayout {
                    anchors { fill: parent; leftMargin: 24; rightMargin: 18 }
                    spacing: 12
                    Dot { level: "problem" }
                    Txt { text: win.overview ? "NineS is not running. You are looking at what it saved." : "NineS is not running."; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                    Btn { id: starting; small: true; kind: "primary"; text: busy ? "Starting…" : "Start NineS"; glyph: "\uE768"; onClicked: { busy = true; Shell.startNines() } }
                }
            }
            Item {
                id: holder
                Layout.fillWidth: true
                Layout.fillHeight: true
                function item(key) { const l = map[key]; if (!l) return null; l.active = true; return l.item }
                property var map: ({ here: p0, trips: p1, journal: p2, toolkit: p3, nines: p4 })
                component PageLoader: Loader {
                    property string key
                    anchors.fill: parent
                    active: false
                    readonly property bool on: win.page === key
                    onOnChanged: if (on) active = true
                    Component.onCompleted: if (on) active = true
                    visible: opacity > 0
                    opacity: on ? 1 : 0
                    enabled: on
                    transform: Translate { y: on ? 0 : 14; Behavior on y { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } } }
                    Behavior on opacity { NumberAnimation { duration: on ? Theme.medium : Theme.fast } }
                }
                PageLoader { id: p0; key: "here"; sourceComponent: Here { app: win } }
                PageLoader { id: p1; key: "trips"; sourceComponent: Trips { app: win } }
                PageLoader { id: p2; key: "journal"; sourceComponent: Journal { app: win } }
                PageLoader { id: p3; key: "toolkit"; sourceComponent: Toolkit { app: win } }
                PageLoader { id: p4; key: "nines"; sourceComponent: Nines { app: win } }
            }
        }
    }

    // --- news from NineS ---
    readonly property var news: overview && overview.news ? overview.news : ({ count: 0, title: "", at: 0 })
    property real told: 0
    onNewsChanged: {
        if (news.count > 0 && news.at > told) {
            if (told > 0 && !active && tray.item) tray.item.say(news.title)
            told = news.at
        } else if (told === 0) told = 1
    }
    component Bell: IconBtn {
        size: 38; glyph: "\uEA8F"
        tip: win.news.count > 0 ? Fmt.many(win.news.count, "new message") : "From NineS"
        onClicked: notices.open()
        Rectangle { visible: win.news.count > 0; anchors { right: parent.right; top: parent.top; margins: 3 } width: Math.max(16, count.implicitWidth + 8); height: 16; radius: 8; gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.accent } GradientStop { position: 1; color: Theme.accent2 } } Txt { id: count; anchors.centerIn: parent; text: win.news.count > 9 ? "9+" : win.news.count; color: Theme.dark ? "#0a1020" : "#ffffff"; font.pixelSize: 10; font.weight: Font.Bold } }
    }
    Loader { id: tray; active: Shell.native; source: Qt.resolvedUrl("pages/Tray.qml"); onLoaded: item.app = win }
    function show1() { if (visibility === Window.Minimized) showNormal(); raise(); requestActivate() }
    function showNotices() { show1(); notices.open() }
    Notices { id: notices; app: win }

    Palette { id: palette; app: win }
    PutIn { id: putIn; app: win; onDone: d => win.handed(d) }
    Toasts { id: toasts; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 26 } }

    Shortcut { sequence: "Ctrl+K"; onActivated: palette.open() }
    Shortcut { sequences: ["Ctrl+F", "Ctrl+L"]; onActivated: { win.open("here"); holder.item("here").focusBox() } }
    Shortcut { sequence: "Ctrl+N"; onActivated: notices.open() }
    Shortcut { sequence: "F5"; onActivated: { win.refresh(); const i = holder.item(win.page); if (i && i.shown) i.shown() } }
    Instantiator { model: win.pages.length; delegate: Shortcut { required property int index; sequence: "Ctrl+" + (index + 1); onActivated: win.open(win.pages[index].key) } }
}
