import QtQuick
import QtQuick.Layouts
import NineS

Item {
    id: page
    property var app
    property string tab: "health"
    property var h: null
    property var news: null
    property var learned: null
    property var room: null
    property string roomShow: "status"
    property bool reflecting: false
    function receive(q) { tab = q }
    function shown() { load() }
    onTabChanged: load()
    Component.onCompleted: load()
    function load() {
        const quiet = m => {}
        Api.call("health", {}, d => h = d, quiet)
        if (tab === "news") Api.call("whatsnew", {}, d => news = d, quiet)
        if (tab === "learned") Api.call("learned", {}, d => learned = d, quiet)
        if (tab === "room") Api.call("meeting", { show: roomShow }, d => room = d.text, quiet)
    }
    Connections { target: Api; function onOnChanged() { page.load() } }
    Timer { interval: 20000; repeat: true; running: page.app.page === "engine" && page.app.visible; onTriggered: if (page.tab === "health") page.load() }

    Scroll {
        anchors.fill: parent
        contentHeight: col.implicitHeight + 60
        ColumnLayout {
            id: col
            x: 28; y: 24
            width: Math.min(parent.width - 56, 1080)
            spacing: 18
            Heading { big: true; title: "How NineS is"; sub: "Its health, what changed, and what it has learned about you." }
            Segmented { options: [{ key: "health", label: "Health" }, { key: "news", label: "What's new" }, { key: "learned", label: "What it learned" }, { key: "room", label: "Meeting room" }]; value: page.tab; onPicked: k => page.tab = k }

            // --- health ---
            Card { visible: page.tab === "health" && !Api.on; Layout.fillWidth: true; Empty { Layout.fillWidth: true; Layout.margins: 14; glyph: "\uE7BA"; title: "NineS is not running"; text: "Start it with the button above. The check-up appears here a few seconds later." } }
            Card {
                visible: page.tab === "health" && Api.on && !!page.h
                Layout.fillWidth: true
                pad: 26
                tint: page.h ? Theme.wash(page.h.check.level === "ok" ? Theme.good : page.h.check.level === "watch" ? Theme.warn : Theme.bad, 0.05) : "transparent"
                RowLayout {
                    spacing: 18
                    Dot { size: 16; level: page.h ? page.h.check.level : "idle"; Layout.margins: 8 }
                    ColumnLayout { spacing: 0; Txt { text: page.h ? page.h.check.title : ""; font.family: Theme.display; font.pixelSize: 25; font.weight: Font.DemiBold; Layout.fillWidth: true } Txt { text: page.h ? "Version " + page.h.version + ", running for " + Fmt.lasted(page.h.up / 60) : ""; soft: true } }
                    Btn { small: true; text: "Restart"; glyph: "\uE777"; visible: !!page.h && page.h.can_restart; onClicked: again.open() }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                Repeater {
                    model: page.h ? page.h.check.lines : []
                    RowLayout { required property var modelData; spacing: 14; Dot { level: modelData.level; Layout.leftMargin: 6 } Txt { text: modelData.name; font.weight: Font.DemiBold; Layout.preferredWidth: 130 } Txt { text: Shell.plain(modelData.text); color: Theme.text2; Layout.fillWidth: true } }
                }
                Repeater { model: page.h ? page.h.extra : []; Rich { required property string modelData; source: modelData; size: 14; Layout.fillWidth: true } }
            }
            GridLayout {
                visible: page.tab === "health" && Api.on && !!page.h
                Layout.fillWidth: true
                columns: page.width > 900 ? 2 : 1
                columnSpacing: 16; rowSpacing: 18
                Card {
                    Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.fillHeight: true
                    Heading { icon: "\uE81D"; title: "Location points, last 7 days" }
                    Bars { Layout.fillWidth: true; values: page.h ? page.h.numbers.pings_per_day : []; labels: page.h ? page.h.numbers.day_keys.map((k, i) => i === 6 ? "Today" : Fmt.weekday(k, 1)) : [] }
                }
                Card {
                    Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.fillHeight: true
                    Heading { icon: "\uE9D9"; title: "The week in numbers" }
                    GridLayout {
                        columns: 2; Layout.fillWidth: true; rowSpacing: 14; columnSpacing: 20
                        Stat { value: page.h ? page.h.numbers.chats : ""; label: "questions answered" }
                        Stat { value: page.h && page.h.numbers.chat_typical_s ? page.h.numbers.chat_typical_s + " s" : "–"; label: "typical answer time" }
                        Stat { value: page.h ? page.h.numbers.failed_total : ""; label: "things that failed"; ink: page.h && page.h.numbers.failed_total > 0 ? Theme.warn : Theme.text }
                        Stat { value: page.h ? page.h.numbers.restarts : ""; label: "starts" }
                    }
                }
            }
            Card {
                visible: page.tab === "health" && Api.on
                Layout.fillWidth: true
                Heading { icon: "\uE943"; title: "Something bothering you?"; sub: "NineS reads its own log and drafts a change for you to review. It never changes its own code." }
                RowLayout { spacing: 10; Field { id: focus; Layout.fillWidth: true; placeholderText: "What to look at (optional): slow replies, failed searches" } Btn { id: draft; text: "Draft a proposal"; onClicked: { busy = true; Api.call("propose", { focus: focus.text }, d => { busy = false; focus.clear(); proposal.file = d.file; proposal.body = d.text; proposal.open() }, m => { busy = false; page.app.toast(m, "bad") }) } } }
            }

            // --- news ---
            Repeater {
                model: page.tab === "news" && page.news ? page.news.notes : []
                Card {
                    id: note
                    required property var modelData
                    required property int index
                    property bool wide: index === 0
                    Layout.fillWidth: true
                    hoverable: !wide
                    onClicked: wide = true
                    Heading { title: { const h = Shell.plain(note.modelData.headline); return h.charAt(0).toUpperCase() + h.slice(1) }
                        sub: "Version " + note.modelData.version + (note.modelData.version === page.news.version ? ", the one you have" : ""); IconBtn { glyph: note.wide ? "\uE70E" : "\uE70D"; tip: note.wide ? "Fold" : "Read"; onClicked: note.wide = !note.wide } }
                    Rich { visible: note.wide; source: note.modelData.text; Layout.fillWidth: true }
                }
            }

            // --- learned ---
            Card {
                visible: page.tab === "learned" && !!page.learned
                Layout.fillWidth: true
                Heading { icon: "\uEB52"; title: "What you like"; sub: page.learned && page.learned.reflection ? page.learned.reflection : ""; Btn { small: true; text: "Think it over now"; busy: page.reflecting; enabled: Api.on && !busy; onClicked: { page.reflecting = true; Api.call("reflect", {}, d => { page.reflecting = false; page.load(); page.app.toast(d.rules.length || d.words.length ? "Learned something new" : "Nothing new this time", "ok") }, m => { page.reflecting = false; page.app.toast(m, "bad") }) } } }
                Repeater { model: page.learned ? page.learned.likes : []; RowLayout { required property string modelData; spacing: 12; Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 7; width: 6; height: 6; radius: 3; color: Theme.accent } Txt { text: Shell.plain(modelData); color: Theme.text2; Layout.fillWidth: true } } }
                Txt { visible: !!page.learned && page.learned.likes.length === 0; text: "Still getting to know you."; soft: true }
            }
            Card {
                visible: page.tab === "learned" && !!page.learned
                Layout.fillWidth: true
                Heading { icon: "\uE8BD"; title: "How it talks to you" }
                Repeater { model: page.learned ? page.learned.manner : []; RowLayout { required property string modelData; spacing: 12; Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 7; width: 6; height: 6; radius: 3; color: Theme.accent2 } Txt { text: Shell.plain(modelData); color: Theme.text2; Layout.fillWidth: true } } }
            }
            Card {
                visible: page.tab === "learned" && !!page.learned
                Layout.fillWidth: true
                Heading { icon: "\uE8FD"; title: "Rules it gave itself"; sub: "Take one off and NineS won't learn it again." }
                Repeater { model: page.learned ? page.learned.rules : []; RowLayout { required property var modelData; spacing: 12; ColumnLayout { spacing: 1; Txt { text: modelData.text; Layout.fillWidth: true } Txt { visible: modelData.reason !== ""; text: modelData.reason; soft: true; font.pixelSize: 12; Layout.fillWidth: true } } IconBtn { glyph: "\uE74D"; tip: "Remove this rule"; onClicked: Api.call("rule_remove", { id: modelData.id }, () => page.load()) } } }
                Txt { visible: !!page.learned && page.learned.rules.length === 0; text: "None yet."; soft: true }
            }
            RowLayout { visible: page.tab === "learned" && !!page.learned; spacing: 10; Btn { small: true; kind: "danger"; text: "Forget what I like"; onClicked: { forget.what = "profile"; forget.open() } } Btn { small: true; kind: "danger"; text: "Remove all its rules"; onClicked: { forget.what = "rules"; forget.open() } } }

            // --- meeting room ---
            Card {
                visible: page.tab === "room"
                Layout.fillWidth: true
                Heading { icon: "\uE716"; title: "The agents' meeting room"; sub: "Where NineS and your other agents compare notes. Your location, trips and journal never go there." }
                Segmented { options: [{ key: "status", label: "Who's there" }, { key: "plans", label: "Plans" }, { key: "memory", label: "What NineS keeps in mind" }]; value: page.roomShow; onPicked: k => { page.roomShow = k; page.load() } }
                Rich { source: page.room || ""; Layout.fillWidth: true }
            }
        }
    }
    Sheet { id: proposal; property string file; property string body; title: "Proposal drafted"; sub: "Saved as proposals\\" + file; wide: 640; Rich { source: proposal.body; Layout.fillWidth: true } }
    Sheet { id: again; title: "Restart NineS?"; sub: "It is away for about 15 seconds, here and on Discord."; footer: [ Item { Layout.fillWidth: true }, Btn { text: "Not now"; onClicked: again.close() }, Btn { kind: "primary"; text: "Restart"; onClicked: { again.close(); Api.call("restart", {}, () => page.app.toast("Restarting…", "ok")) } } ] }
    Sheet { id: forget; property string what; title: "Are you sure?"; sub: what === "profile" ? "NineS starts over with learning what you like. Places, trips and journal stay." : "All the rules NineS gave itself are removed."; footer: [ Item { Layout.fillWidth: true }, Btn { text: "Keep them"; onClicked: forget.close() }, Btn { kind: "danger"; text: "Yes, forget"; onClicked: { forget.close(); Api.call("learned_reset", { what: forget.what }, () => page.load()) } } ] }
}
