import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Controls.Basic
import NineS

Item {
    id: page
    property var app
    property var pictures: []
    property int running: 0
    property string summary: ""
    property bool loaded: false

    function receive(what) { if (what.text) { box.text = what.text; if (Api.on) send() } }
    function shown() { box.edit.forceActiveFocus(); if (!loaded) load() }
    Component.onCompleted: load()
    function load() {
        Api.call("conversation", { limit: 60 }, d => {
            if (running) return
            loaded = true
            summary = d.summary
            talk.clear()
            d.turns.forEach(t => talk.append({ role: t.role, body: t.text, at: t.at, waiting: false, pics: 0 }))
            bottom.restart()
        }, m => {})
    }
    function addPicture(json) {
        if (!json) { app.toast("That isn't a picture I can read.", "bad"); return }
        if (pictures.length >= 4) { app.toast("Four pictures at a time.", "bad"); return }
        pictures = pictures.concat([JSON.parse(json)])
    }
    function send() {
        const text = box.text.trim()
        if (running || (!text && !pictures.length)) return
        const pics = pictures
        talk.append({ role: "user", body: text || "What is this?", at: Date.now() / 1000, waiting: false, pics: pics.length })
        talk.append({ role: "assistant", body: "", at: 0, waiting: true, pics: 0 })
        box.text = ""; pictures = []
        bottom.restart()
        running = Api.call("ask", { text: text, images: pics.map(p => ({ type: p.type, data: p.data })) }, d => {
            running = 0
            talk.set(talk.count - 1, { role: "assistant", body: d.text, at: d.at, waiting: false, pics: 0 })
            bottom.restart()
        }, m => {
            running = 0
            talk.remove(talk.count - 1); talk.remove(talk.count - 1)
            box.text = text; pictures = pics
            app.toast(m, "bad")
        })
    }
    function stop() { if (!running) return; Api.cancel(running); running = 0; box.text = talk.get(talk.count - 2).body; talk.remove(talk.count - 1); talk.remove(talk.count - 1) }
    Timer { id: bottom; interval: 40; onTriggered: { list.positionViewAtEnd(); again.start() } }
    Timer { id: again; interval: 120; onTriggered: list.positionViewAtEnd() }
    // Follow the answer while it grows, unless the reader has scrolled up.
    Connections { target: Api; enabled: page.running > 0; function onWritingChanged() { if (list.contentHeight - list.contentY - list.height < 260) bottom.restart() } }
    ListModel { id: talk }

    ColumnLayout {
        anchors { fill: parent; margins: 28; topMargin: 24; bottomMargin: 20 }
        spacing: 14
        Heading {
            big: true; title: "Ask NineS"; sub: "It knows where you are, your trips and what you like. Drop a photo in to ask about it."
            Btn { small: true; visible: page.summary !== ""; text: "What it remembers"; glyph: "\uE8F1"; onClicked: remember.open() }
            Btn { small: true; visible: talk.count > 0; text: "Start fresh"; glyph: "\uE72C"; enabled: Api.on && !page.running; onClicked: fresh.open() }
        }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                visible: talk.count === 0
                anchors.centerIn: parent
                width: Math.min(parent.width, 720)
                spacing: 22
                Empty { Layout.fillWidth: true; glyph: "\uE8BD"; title: "What do you want to know?"; text: "Ask in your own words. Here are a few to start with." }
                Flow {
                    Layout.fillWidth: true
                    Layout.maximumWidth: 640
                    Layout.alignment: Qt.AlignHCenter
                    spacing: 9
                    Repeater {
                        model: ["What's worth doing tonight?", "Quiet cafe to work from for two hours", "I'm going to Tokyo March 3–10", "How much should I tip here?", "Where did I spend my time last week?", "Vegetarian dinner within a 10 minute walk"]
                        Chip { required property string modelData; text: modelData; onClicked: { box.text = modelData; page.send() } }
                    }
                }
            }
            ListView {
                id: list
                anchors.fill: parent
                visible: talk.count > 0
                model: talk
                spacing: 16
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                cacheBuffer: 4000
                ScrollBar.vertical: ScrollBar { width: 10; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Theme.wash(Theme.muted, 0.4) } background: null }
                delegate: Item {
                    id: turn
                    required property string role
                    required property string body
                    required property double at
                    required property bool waiting
                    required property int pics
                    readonly property bool mine: role === "user"
                    width: list.width - 14
                    height: bubble.height + 20
                    Image { visible: !turn.mine; source: Assets + "mark.svg"; sourceSize: Qt.size(64, 64); width: 32; height: 32; y: 2 }
                    Rectangle {
                        id: bubble
                        readonly property real most: Math.min(780, turn.width - 60)
                        x: turn.mine ? turn.width - width : 46
                        width: turn.mine ? Math.min(most, Math.max(60, probe.implicitWidth + 36)) : most
                        height: inner.implicitHeight + 28
                        radius: 18
                        color: turn.mine ? "transparent" : Theme.card
                        border.width: turn.mine ? 0 : 1
                        border.color: Theme.line
                        Rectangle { visible: turn.mine; anchors.fill: parent; radius: 18; gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.wash(Theme.accent, Theme.dark ? 0.32 : 0.2) } GradientStop { position: 1; color: Theme.wash(Theme.accent2, Theme.dark ? 0.32 : 0.2) } } }
                        Text { id: probe; visible: false; text: turn.body; font.family: Theme.body; font.pixelSize: 15; textFormat: Text.PlainText }
                        ColumnLayout {
                            id: inner
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14; leftMargin: 18; rightMargin: 18 }
                            spacing: 8
                            Thinking { visible: turn.waiting; job: turn.waiting ? "ask" : ""; Layout.fillWidth: true; what: seconds > 25 ? "Still working on it" : "Thinking" }
                            Txt { visible: turn.mine; text: turn.body; font.pixelSize: 15; Layout.fillWidth: true }
                            Txt { visible: turn.pics > 0; text: "With " + Fmt.many(turn.pics, "picture"); soft: true; font.pixelSize: 12 }
                            Rich { visible: !turn.mine && !turn.waiting; source: turn.mine || turn.waiting ? "" : turn.body; Layout.fillWidth: true }
                        }
                    }
                    Row {
                        visible: !turn.waiting && turn.at > 0
                        x: turn.mine ? turn.width - width - 4 : 50
                        y: bubble.height + 3
                        spacing: 6
                        Txt { text: Fmt.day(turn.at) + ", " + Fmt.time(turn.at); soft: true; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                        IconBtn { visible: !turn.mine; size: 22; glyph: "\uE8C8"; tip: "Copy"; onClicked: Shell.copy(Shell.plain(turn.body), "Answer copied") }
                    }
                }
            }
            DropArea {
                id: drop
                anchors.fill: parent
                onDropped: e => { if (e.hasUrls) e.urls.forEach(u => page.addPicture(Shell.picture(u))) }
                Rectangle { anchors.fill: parent; visible: drop.containsDrag; radius: 22; color: Theme.wash(Theme.accent, 0.13); border.width: 2; border.color: Theme.accent; Txt { anchors.centerIn: parent; text: "Drop the picture here"; font.pixelSize: 18; font.weight: Font.DemiBold } }
            }
        }
        Card {
            Layout.fillWidth: true
            pad: 10
            Flow {
                visible: page.pictures.length > 0
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: page.pictures
                    Rectangle {
                        required property var modelData
                        required property int index
                        width: 76; height: 60; radius: 12; color: Theme.inset; border.color: Theme.line; clip: true
                        Image { anchors { fill: parent; margins: 3 } source: "data:image/jpeg;base64," + parent.modelData.data; fillMode: Image.PreserveAspectCrop; sourceSize.width: 160 }
                        IconBtn { anchors { right: parent.right; top: parent.top; margins: 3 } solid: true; size: 22; glyph: "\uE711"; tip: "Remove"; onClicked: page.pictures = page.pictures.filter((p, i) => i !== parent.index) }
                    }
                }
            }
            RowLayout {
                spacing: 8
                IconBtn { size: 40; glyph: "\uE723"; tip: "Add a picture"; Layout.alignment: Qt.AlignBottom; onClicked: pick.open() }
                Area {
                    id: box
                    Layout.fillWidth: true
                    bare: true
                    minHeight: 42
                    maxHeight: 180
                    placeholder: Api.on ? "Write a question. Enter sends it, Shift+Enter starts a new line." : "NineS has to be running to answer."
                    onSubmitted: page.send()
                    edit.Keys.onShortcutOverride: e => { if (e.matches(StandardKey.Paste)) { const p = Shell.pastedPicture(); if (p) { page.addPicture(p); e.accepted = true } } }
                }
                Btn { visible: !page.running; kind: "primary"; glyph: "\uE724"; text: "Send"; enabled: Api.on && (box.text.trim() !== "" || page.pictures.length > 0); Layout.alignment: Qt.AlignBottom; onClicked: page.send() }
                Btn { visible: page.running > 0; glyph: "\uE71A"; text: "Stop"; Layout.alignment: Qt.AlignBottom; onClicked: page.stop() }
            }
        }
    }
    FileDialog { id: pick; title: "Pick pictures"; fileMode: FileDialog.OpenFiles; nameFilters: ["Pictures (*.jpg *.jpeg *.png *.webp *.gif *.bmp)"]; onAccepted: selectedFiles.forEach(u => page.addPicture(Shell.picture(u))) }
    Sheet { id: remember; title: "What NineS remembers"; sub: "Older chats, boiled down. The latest ones are kept word for word."; wide: 640; Rich { source: page.summary; Layout.fillWidth: true } }
    Sheet {
        id: fresh
        title: "Start fresh?"
        sub: "NineS forgets this conversation and its summary, here and on Discord. Trips, journal and places stay."
        footer: [ Item { Layout.fillWidth: true }, Btn { text: "Keep it"; onClicked: fresh.close() }, Btn { kind: "danger"; text: "Forget the conversation"; onClicked: { fresh.close(); Api.call("forget", {}, () => { talk.clear(); page.summary = ""; page.app.toast("Forgotten", "ok") }) } } ]
    }
}
