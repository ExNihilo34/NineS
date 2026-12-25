import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// The settings, one part at a time: "window", "phone", "words", or the name of a section NineS sends.
Item {
    id: page
    property var app
    property string part: "window"
    property string at: ""                                // the setting to point at, found with Ctrl+K
    property var s: null
    property var words: null
    property var phone: null
    property var kinds: []
    property string tried: ""
    readonly property var titles: ({ "Notes I send by myself": "Notes it sends by itself" })
    readonly property var about: ({ "Searches": "How far to look, and how many places to show.", "Briefings": "A short report when you arrive somewhere new.",
                                    "Notes I send by myself": "What NineS may tell you on Discord without being asked.", "Thinking": "What writes NineS's words." })
    readonly property var sections: s ? s.settings.reduce((a, x) => { if (!a.includes(x.section)) a.push(x.section); return a }, []) : []
    onPartChanged: { scroll.contentY = 0; phone = null }
    Connections { target: page.app; function onPageChanged() { page.phone = null } }      // a private code never waits behind another page
    function shown() { load() }
    Component.onCompleted: load()
    Connections { target: Api; function onOnChanged() { page.load() } }
    function load() {
        const quiet = m => {}
        Api.call("settings", {}, d => s = d, quiet)
        Api.call("learned", {}, d => words = d, quiet)
        if (!kinds.length) Api.call("categories", {}, d => kinds = d, quiet)
    }
    function set(key, value) { Api.call("setting_set", { key: key, value: value }, d => load(), m => { app.toast(m, "bad"); load() }) }

    component Part: Card { flat: true; pad: 0; gap: 0; Layout.fillWidth: true }
    component Line: Rectangle {                           // one setting: what it is, and on the right what it is set to
        id: row
        property string name
        property string hint
        property bool changed: false
        property string key: ""
        default property alias extra: right.data
        Layout.fillWidth: true
        implicitHeight: Math.max(64, words.implicitHeight + 22)
        radius: 12
        color: page.at !== "" && page.at === key ? Theme.wash(Theme.accent, 0.16) : "transparent"
        RowLayout {
            anchors { fill: parent; leftMargin: row.color.a > 0 ? 14 : 0; rightMargin: anchors.leftMargin }
            spacing: 16
            ColumnLayout {
                id: words
                spacing: 1
                Txt { text: row.name; font.weight: Font.DemiBold; Layout.fillWidth: true }
                Txt { visible: row.hint !== ""; text: row.hint; soft: true; font.pixelSize: 13; Layout.fillWidth: true }
            }
            IconBtn { visible: row.changed; size: 28; glyph: "\uE7A7"; tip: "Back to the default"; onClicked: Api.call("setting_reset", { key: row.key }, () => page.load()) }
            RowLayout { id: right; spacing: 8 }
        }
        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Theme.line }
    }

    Scroll {
        id: scroll
        anchors.fill: parent
        contentHeight: col.implicitHeight + 50
        ColumnLayout {
            id: col
            x: 28; y: 22
            width: Math.min(parent.width - 56, 860)
            spacing: 18

            Part {
                visible: page.part === "window"
                Heading { big: true; title: "This window"; sub: "How NineS looks on this PC."; Layout.bottomMargin: 10 }
                Line { name: "Look"; hint: "Follow Windows, or always one or the other"; Segmented { options: [{ key: "system", label: "Windows" }, { key: "dark", label: "Dark" }, { key: "light", label: "Light" }]; value: Theme.look; onPicked: k => { Theme.look = k; Shell.setPref("look", k) } } }
                Line {
                    id: sizing
                    readonly property var sizes: Shell.textSizes()
                    visible: sizes.length > 0
                    name: "Text and buttons"
                    hint: sizes.length > 1 ? "The window closes for a moment and comes back in the new size" : "This screen has no room for a larger size"
                    Segmented { options: sizing.sizes.map(s => ({ key: s, label: s + "%" })); value: Shell.textSize(); onPicked: k => Shell.setTextSize(k, "settings") }
                }
                Line { name: "Windows notifications"; hint: "A small message from Windows when NineS has news and this window is open but not in front"; Toggle { name: "Windows notifications"; on: Shell.pref("notify") !== false; onFlipped: to => { on = to; Shell.setPref("notify", to) } } }
                Line { name: "Calm motion"; hint: "Turns off sliding, pulsing and fading"; Toggle { name: "Calm motion"; on: Theme.calm; onFlipped: to => { Theme.calm = to; Shell.setPref("calm", to) } } }
                Line { name: "On your desktop"; hint: "Puts a NineS shortcut there"; Btn { small: true; text: "Add shortcut"; glyph: "\uE718"; onClicked: Shell.addToDesktop() } }
            }

            Card { visible: !Api.on && page.part !== "window"; flat: true; pad: 0; Layout.fillWidth: true; Empty { Layout.fillWidth: true; Layout.margins: 12; glyph: "\uE713"; title: "The rest needs NineS running"; text: "Start it with the button above, and its settings appear here." } }

            Card {                                         // the phone: what to do on the left, the code to scan on the right
                id: phones
                visible: Api.on && page.part === "phone"
                flat: true; pad: 0; gap: 18; Layout.fillWidth: true
                property string way: "app"
                readonly property var ways: ({
                    app: { name: "The iPhone app", about: "Today's plan, costs, notes and phrases on your phone. It opens without a signal.",
                           steps: ["Show the code and point the iPhone's camera at it.", "Tap the link that appears. It needs to open in Safari.", "Tap Share, then Add to Home Screen.", "Open NineS from its new icon and tap Check in once, so it may use your location."] },
                    owntracks: { name: "OwnTracks", about: "A free app that sends where you are by itself, also when nothing is open.",
                           steps: ["Install OwnTracks from the App Store.", "In its settings, set the mode to HTTP.", "Scan the code, copy the link it shows and paste it as the URL.", "Allow it to use your location always."] },
                    page: { name: "Location page", about: "Sends where you are while the page is open. Nothing to install.",
                           steps: ["Show the code and point the phone's camera at it.", "Tap the link and allow the location.", "Leave the page open while you walk."] },
                    status: { name: "Status page", about: "Is NineS all right? One look, from anywhere.",
                           steps: ["Show the code and point the phone's camera at it.", "Tap the link and keep it as a bookmark."] }
                })
                readonly property string link: page.phone ? page.phone[way] : ""
                readonly property string code: link ? Shell.code(link) : ""
                function reveal() { Api.call("phone", {}, d => { page.phone = d; away.restart() }) }
                Timer { id: away; interval: 180000; onTriggered: page.phone = null }      // a private code does not stay on the screen
                Heading { big: true; title: "Your phone"; sub: page.app.overview && page.app.overview.phone_known ? "Connected. Here you can add another way, or a new phone." : "Not connected yet. The iPhone app is the best start." }
                Flow { Layout.fillWidth: true; spacing: 8; Repeater { model: ["app", "owntracks", "page", "status"]; Chip { required property string modelData; text: phones.ways[modelData].name; on: phones.way === modelData; onClicked: phones.way = modelData } } }
                GridLayout {
                    Layout.fillWidth: true
                    columns: width > 640 ? 2 : 1
                    columnSpacing: 40; rowSpacing: 22
                    ColumnLayout {
                        Layout.fillWidth: true; Layout.alignment: Qt.AlignTop
                        spacing: 14
                        Txt { text: phones.ways[phones.way].about; font.pixelSize: 17; Layout.fillWidth: true; Layout.bottomMargin: 6 }
                        Repeater {
                            model: phones.ways[phones.way].steps
                            RowLayout {
                                required property string modelData
                                required property int index
                                spacing: 14
                                Rectangle { width: 30; height: 30; radius: 15; color: Theme.wash(Theme.accent, 0.16); Layout.alignment: Qt.AlignTop; Txt { anchors.centerIn: parent; text: index + 1; color: Theme.accent; font.weight: Font.DemiBold } }
                                Txt { text: modelData; Layout.fillWidth: true; Layout.topMargin: 4 }
                            }
                        }
                    }
                    ColumnLayout {
                        Layout.alignment: Qt.AlignTop | Qt.AlignHCenter
                        Layout.preferredWidth: 280; Layout.maximumWidth: 280
                        spacing: 12
                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            width: 280; height: 280; radius: 22
                            color: phones.code ? "#ffffff" : Theme.inset
                            border { width: phones.code ? 0 : 1; color: Theme.line }
                            Image { visible: phones.code !== ""; anchors { fill: parent; margins: 8 } source: phones.code; smooth: false; fillMode: Image.PreserveAspectFit; Accessible.name: "Code for " + phones.ways[phones.way].name }
                            ColumnLayout {
                                visible: !phones.code
                                anchors.centerIn: parent
                                width: 220; spacing: 14
                                Icon { glyph: "\uED14"; size: 40; color: Theme.text2; Layout.alignment: Qt.AlignHCenter }
                                Btn { visible: !page.phone; kind: "primary"; text: "Show the code"; Layout.alignment: Qt.AlignHCenter; onClicked: phones.reveal() }
                                Txt { visible: !!page.phone; text: "The code maker isn't installed. Copy the link instead."; soft: true; horizontalAlignment: Text.AlignHCenter; Layout.fillWidth: true }
                            }
                        }
                        RowLayout {
                            visible: !!page.phone
                            Layout.alignment: Qt.AlignHCenter
                            spacing: 8
                            Btn { small: true; text: "Copy link"; glyph: "\uE8C8"; onClicked: Shell.copy(phones.link, "Link copied. Treat it like a password.") }
                            Btn { small: true; kind: "ghost"; text: "Hide"; onClicked: page.phone = null }
                        }
                        Txt { text: page.phone ? "Private, like a password. It hides by itself after three minutes." : "The code is private. Show it when your phone is in your hand."; color: page.phone ? Theme.warn : Theme.text2; font.pixelSize: 13; horizontalAlignment: Text.AlignHCenter; Layout.fillWidth: true }
                    }
                }
            }

            Repeater {
                model: Api.on ? page.sections : []
                Part {
                    id: sec
                    required property string modelData
                    required property int index
                    visible: page.part === modelData
                    Heading { big: true; title: page.titles[sec.modelData] || sec.modelData; sub: page.about[sec.modelData] || ""; Layout.bottomMargin: 10 }
                    Line { visible: sec.index === 1; name: "Briefings by themselves"; hint: "A short report on Discord when you settle somewhere new"; Toggle { name: "Briefings by themselves"; on: page.s ? page.s.proactive : false; onFlipped: to => Api.call("proactive", { on: to }, () => page.load()) } }
                    Repeater {
                        model: page.s ? page.s.settings.filter(x => x.section === sec.modelData) : []
                        Line {
                            id: line
                            required property var modelData
                            name: modelData.label; hint: modelData.help; changed: modelData.changed; key: modelData.key
                            Toggle { visible: line.modelData.kind === "bool"; name: line.modelData.label; on: line.modelData.value === true; onFlipped: to => page.set(line.key, to) }
                            Segmented { visible: line.modelData.kind === "model"; options: page.s.models.map(m => ({ key: m, label: m.charAt(0).toUpperCase() + m.slice(1) })); value: line.modelData.value; onPicked: k => page.set(line.key, k) }
                            RowLayout {
                                visible: !["bool", "model"].includes(line.modelData.kind)
                                spacing: 8
                                Field { id: num; clearable: false; implicitWidth: 84; Layout.preferredWidth: 84; horizontalAlignment: Text.AlignHCenter; text: line.modelData.value === null || line.modelData.value === undefined ? "" : line.modelData.value; onEditingFinished: if (text !== "" && +text !== +line.modelData.value) page.set(line.key, text); Accessible.name: line.modelData.label }
                                Txt { text: ({ miles: "miles", minutes: "minutes", hours: "hours", int: "" })[line.modelData.kind] || ""; soft: true; Layout.preferredWidth: 52 }
                            }
                        }
                    }
                    Txt { visible: sec.modelData === "Thinking" && !!page.s && page.s.writer === "Oracle"; text: "Oracle, on your Mac, writes NineS's words now. The two models above only step in when Oracle can't be reached."; soft: true; font.pixelSize: 13; Layout.fillWidth: true; Layout.topMargin: 14 }
                }
            }

            Part {
                visible: Api.on && !!page.words && page.part === "words"
                gap: 14
                Heading { big: true; title: "Your words for places"; sub: "Teach NineS what you mean: “boba” can count as a cafe." }
                Flow {
                    visible: !!page.words && (page.words.words.length > 0 || page.words.off.length > 0)
                    Layout.fillWidth: true; spacing: 8
                    Repeater { model: page.words ? page.words.words : []; Chip { required property var modelData; text: modelData.word + " → " + modelData.label; removable: true; onRemoved: Api.call("word_remove", { word: modelData.word }, () => page.load()) } }
                    Repeater { model: page.words ? page.words.off : []; Chip { required property string modelData; text: modelData + " (off)"; opacity: 0.6 } }
                }
                RowLayout {
                    spacing: 10
                    Field { id: word; Layout.fillWidth: true; placeholderText: "A word, such as boba or karaoke" }
                    ComboBox {
                        id: kind
                        Layout.preferredWidth: 236; implicitHeight: 42
                        model: ["Search for the word itself"].concat(page.kinds.map(k => k.label))
                        font.family: Theme.body; font.pixelSize: 13
                        Accessible.name: "Kind of place"
                        background: Rectangle { radius: Theme.radiusS; color: Theme.inset; border.color: kind.visualFocus ? Theme.accent : Theme.line }
                        contentItem: Txt { leftPadding: 14; text: kind.displayText; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                        indicator: Icon { x: kind.width - 28; anchors.verticalCenter: parent.verticalCenter; glyph: "\uE70D"; size: 11 }
                        delegate: ItemDelegate { required property string modelData; required property int index; width: kind.width; height: 36; highlighted: kind.highlightedIndex === index; background: Rectangle { color: highlighted ? Theme.wash(Theme.accent, 0.18) : "transparent" } contentItem: Txt { text: modelData; font.pixelSize: 13; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; wrapMode: Text.NoWrap } }
                        popup: Popup { y: kind.height + 4; width: kind.width; height: Math.min(contentItem.implicitHeight + 12, 320); padding: 6; background: Rectangle { radius: 12; color: Theme.cardHi; border.color: Theme.line } contentItem: ListView { clip: true; implicitHeight: contentHeight; model: kind.popup.visible ? kind.delegateModel : null; currentIndex: kind.highlightedIndex } }
                    }
                    Btn { text: "Teach"; enabled: word.text.trim() !== ""; onClicked: Api.call("word_add", { word: word.text, category: kind.currentIndex > 0 ? page.kinds[kind.currentIndex - 1].key : "" }, d => { page.app.toast("Learned “" + d.word + "”", "ok"); word.clear(); kind.currentIndex = 0; page.load() }) }
                }
                RowLayout {
                    spacing: 10
                    Field { id: test; Layout.fillWidth: true; glyph: "\uE9CE"; placeholderText: "Try a sentence: any boba near me?"; onTextChanged: page.tried = ""; onAccepted: Api.call("word_test", { text: text }, d => page.tried = d.label ? "Searches for: " + d.label + (d.filters ? " (" + d.filters + ")" : "") : "No place search, just an answer") }
                    Btn { text: "Try it"; enabled: test.text.trim() !== ""; onClicked: test.accepted() }
                }
                Txt { visible: page.tried !== ""; text: page.tried; color: Theme.accent; font.weight: Font.DemiBold }
                RowLayout { Field { id: off; Layout.fillWidth: true; placeholderText: "Switch off a built-in word, such as house" } Btn { text: "Switch off"; enabled: off.text.trim() !== ""; onClicked: Api.call("word_remove", { word: off.text }, () => { off.clear(); page.load() }) } Btn { kind: "ghost"; text: "Reset words"; onClicked: Api.call("learned_reset", { what: "words" }, () => { page.load(); page.app.toast("Back to the built-in words", "ok") }) } }
            }
        }
    }
}
