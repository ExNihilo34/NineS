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
    minimumHeight: 640
    visible: true
    title: "NineS"
    color: Theme.bg
    font.family: Theme.body
    font.pixelSize: 14

    property string page: "today"
    property var overview: null
    property bool overviewSaved: false
    property var colors: []                              // for tools/desk_access.py
    property bool awake: active                          // what moves by itself rests while the window is in the background
    property var tripsCache: null
    readonly property bool roomy: width >= 1180
    readonly property var pages: [
        { key: "today", label: "Today", glyph: "\uE80F", hint: "Where you are, at a glance" },
        { key: "ask", label: "Ask NineS", glyph: "\uE8BD", hint: "Questions, photos, plans" },
        { key: "map", label: "Map", glyph: "\uE707", hint: "Your trail and stops" },
        { key: "nearby", label: "Nearby", glyph: "\uE721", hint: "Food, cash, restrooms, anything" },
        { key: "trips", label: "Trips", glyph: "\uE709", hint: "Plans, days and notes" },
        { key: "journal", label: "Journal", glyph: "\uE82D", hint: "What you did and where" },
        { key: "toolkit", label: "Toolkit", glyph: "\uE90F", hint: "Money, phrases, emergencies" },
        { key: "engine", label: "How NineS is", glyph: "\uE95E", hint: "Health, news, what it learned" },
        { key: "settings", label: "Settings", glyph: "\uE713", hint: "Alerts, phone, look" }]

    function applyTint() { Shell.tint(Theme.dark, String(Theme.rail), String(Theme.text)) }
    function open(key, what) {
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
    function refresh() {
        Api.call("overview", {}, (data, saved) => { overview = data; overviewSaved = saved; early = false; if (!saved) Shell.keepScreen(JSON.stringify(data)) }, message => { if (!overview || early) toast(message, "bad") })
    }
    property bool early: false                            // showing the screen of last time until NineS answers
    function toast(text, kind) { toasts.show(text, kind) }

    Component.onCompleted: {
        Theme.look = Shell.pref("look") || "system"
        Theme.calm = Shell.pref("calm") === true
        const last = Shell.lastScreen()
        if (last && !overview) { early = true; overview = JSON.parse(last) }
        const g = Shell.pref("window")
        if (g && g.w >= minimumWidth && Shell.onScreen(g.x, g.y, g.w, g.h)) { x = g.x; y = g.y; width = g.w; height = g.h }
        if (g && g.max) visibility = Window.Maximized
    }
    onClosing: {
        const max = visibility === Window.Maximized
        const old = Shell.pref("window") || {}
        Shell.setPref("window", max ? { x: old.x || 80, y: old.y || 60, w: old.w || 1340, h: old.h || 880, max: true } : { x: x, y: y, w: width, h: height, max: false })
    }
    Connections { target: Theme; function onDarkChanged() { win.applyTint() } }
    Connections { target: Api; function onProblem(message) { win.toast(message, "bad") } function onOnChanged() { win.refresh() } }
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
            Layout.preferredWidth: win.roomy ? 232 : 78
            color: Theme.wash(Theme.rail, 0.82)
            Behavior on Layout.preferredWidth { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.lineSoft }
            ColumnLayout {
                anchors { fill: parent; margins: 14; topMargin: 18 }
                spacing: 4
                RowLayout {
                    Layout.bottomMargin: 18
                    Layout.leftMargin: 5
                    Layout.maximumWidth: rail.width - 33
                    spacing: 10
                    Image { source: Assets + "mark.svg"; sourceSize: Qt.size(80, 80); Layout.preferredWidth: 40; Layout.preferredHeight: 40; Accessible.ignored: true }
                    ColumnLayout {
                        visible: win.roomy
                        spacing: -2
                        Txt { text: "NineS"; font.family: Theme.display; font.pixelSize: 21; font.weight: Font.Bold; font.letterSpacing: -0.4 }
                        Txt { text: "Travel companion"; soft: true; font.pixelSize: 12 }
                    }
                    Item { visible: win.roomy; Layout.fillWidth: true }
                    Bell { visible: win.roomy }
                }
                Bell { visible: !win.roomy; Layout.alignment: Qt.AlignHCenter; Layout.bottomMargin: 8 }
                Item {
                    Layout.fillWidth: true
                    Layout.preferredHeight: nav.implicitHeight
                    Rectangle {
                        readonly property int index: win.pages.findIndex(p => p.key === win.page)
                        y: index * 48; width: parent.width; height: 44; radius: 13
                        gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.wash(Theme.accent, 0.24) } GradientStop { position: 1; color: Theme.wash(Theme.accent2, 0.13) } }
                        border.color: Theme.wash(Theme.accent, 0.35)
                        Behavior on y { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
                        Rectangle { x: 0; width: 3; height: 20; radius: 2; anchors.verticalCenter: parent.verticalCenter; color: Theme.accent }
                    }
                    Column {
                        id: nav
                        width: parent.width
                        spacing: 4
                        Repeater {
                            model: win.pages
                            AbstractButton {
                                id: item
                                required property var modelData
                                required property int index
                                readonly property bool on: win.page === modelData.key
                                width: nav.width; height: 44
                                text: modelData.label
                                hoverEnabled: true
                                focusPolicy: Qt.TabFocus
                                onClicked: win.open(modelData.key)
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                                background: Rectangle { radius: 13; color: item.hovered && !item.on ? Theme.wash(Theme.accent, 0.08) : "transparent"; border.width: item.visualFocus ? 2 : 0; border.color: Theme.accent }
                                contentItem: Item {
                                    Icon { x: win.roomy ? 14 : (parent.width - width) / 2; anchors.verticalCenter: parent.verticalCenter; glyph: item.modelData.glyph; size: 18; color: item.on ? Theme.accent : item.hovered ? Theme.text : Theme.muted }
                                    Txt { visible: win.roomy; x: 46; anchors.verticalCenter: parent.verticalCenter; text: item.modelData.label; font.pixelSize: 15; font.weight: item.on ? Font.DemiBold : Font.Medium; color: item.on ? Theme.text : Theme.text2; wrapMode: Text.NoWrap }
                                }
                                ToolTip { x: item.width + 10; y: (item.height - height) / 2; visible: item.hovered && !win.roomy; delay: 300; contentItem: Txt { text: item.modelData.label; font.pixelSize: 12 } background: Rectangle { color: Theme.cardHi; radius: 8; border.color: Theme.line } }
                            }
                        }
                    }
                }
                Item { Layout.fillHeight: true }
                AbstractButton {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 46
                    focusPolicy: Qt.TabFocus
                    hoverEnabled: true
                    text: "Search and jump, Control K"
                    onClicked: palette.open()
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle { radius: 13; color: Theme.inset; border.color: parent.hovered || parent.visualFocus ? Theme.wash(Theme.accent, 0.6) : Theme.line }
                    contentItem: Item {
                        Icon { x: win.roomy ? 12 : (parent.width - width) / 2; anchors.verticalCenter: parent.verticalCenter; glyph: "\uE721"; size: 15; color: Theme.muted }
                        Txt { visible: win.roomy; x: 38; anchors.verticalCenter: parent.verticalCenter; text: "Search or do…"; soft: true; font.pixelSize: 13 }
                        Rectangle { visible: win.roomy; anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter } width: 46; height: 22; radius: 6; color: Theme.cardHi; border.color: Theme.line; Txt { anchors.centerIn: parent; text: "Ctrl K"; font.pixelSize: 11; soft: true } }
                    }
                }
                AbstractButton {
                    id: chip
                    readonly property string level: Api.state === "on" ? (win.overview && win.overview.check && !win.overviewSaved ? win.overview.check.level : "ok") : Api.state === "off" ? "problem" : "idle"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 50
                    Layout.topMargin: 6
                    focusPolicy: Qt.TabFocus
                    text: label.text
                    onClicked: win.open("engine")
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle { color: "transparent"; border.width: chip.visualFocus ? 2 : 0; border.color: Theme.accent; radius: 13 }
                    contentItem: Item {
                        Dot { x: win.roomy ? 16 : (parent.width - width) / 2; anchors.verticalCenter: parent.verticalCenter; level: chip.level }
                        Column {
                            visible: win.roomy
                            x: 38; anchors.verticalCenter: parent.verticalCenter
                            Txt { id: label; text: chip.level === "ok" ? "Everything works" : chip.level === "watch" ? "Worth a look" : chip.level === "idle" ? "Connecting…" : Api.state === "off" ? "NineS is not running" : "Needs attention"; font.pixelSize: 13; font.weight: Font.DemiBold }
                            Txt { text: "Version " + (Link.version || Shell.version); soft: true; font.pixelSize: 11 }
                        }
                    }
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
                    Txt { text: "NineS is not running. You are looking at what it saved."; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                    Btn { id: starting; small: true; kind: "primary"; text: busy ? "Starting…" : "Start NineS"; glyph: "\uE768"; onClicked: { busy = true; Shell.startNines() } }
                }
            }
            Item {
                id: holder
                Layout.fillWidth: true
                Layout.fillHeight: true
                function item(key) { const l = map[key]; if (!l) return null; l.active = true; return l.item }
                property var map: ({ today: p0, ask: p1, map: p2, nearby: p3, trips: p4, journal: p5, toolkit: p6, engine: p7, settings: p8 })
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
                PageLoader { id: p0; key: "today"; sourceComponent: Today { app: win } }
                PageLoader { id: p1; key: "ask"; sourceComponent: Ask { app: win } }
                PageLoader { id: p2; key: "map"; sourceComponent: MapPage { app: win } }
                PageLoader { id: p3; key: "nearby"; sourceComponent: Nearby { app: win } }
                PageLoader { id: p4; key: "trips"; sourceComponent: Trips { app: win } }
                PageLoader { id: p5; key: "journal"; sourceComponent: Journal { app: win } }
                PageLoader { id: p6; key: "toolkit"; sourceComponent: Toolkit { app: win } }
                PageLoader { id: p7; key: "engine"; sourceComponent: Engine { app: win } }
                PageLoader { id: p8; key: "settings"; sourceComponent: Settings { app: win } }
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
    Toasts { id: toasts; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 26 } }

    Shortcut { sequence: "Ctrl+K"; onActivated: palette.open() }
    Shortcut { sequence: "Ctrl+N"; onActivated: notices.open() }
    Shortcut { sequence: "F5"; onActivated: { win.refresh(); const i = holder.item(win.page); if (i && i.shown) i.shown() } }
    Instantiator { model: 9; delegate: Shortcut { required property int index; sequence: "Ctrl+" + (index + 1); onActivated: win.open(win.pages[index].key) } }
}
