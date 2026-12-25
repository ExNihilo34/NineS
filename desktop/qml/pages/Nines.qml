import QtQuick
import QtQuick.Layouts
import NineS

// NineS itself: its settings, its health, what changed and what it learned.
Item {
    id: page
    property var app
    property string tab: "settings"
    function receive(q) { if (q.tab) tab = q.tab; if (q.show) settings.receive(q.show) }
    function shown() { if (tab === "settings") settings.shown(); else engine.shown() }
    ColumnLayout {
        anchors.fill: parent
        spacing: 14
        RowLayout {
            Layout.margins: 28; Layout.topMargin: 22; Layout.bottomMargin: 0
            Layout.maximumWidth: 1080
            spacing: 20
            Txt { text: "NineS"; font.family: Theme.display; font.pixelSize: 30; font.weight: Font.DemiBold; font.letterSpacing: -0.5; Accessible.role: Accessible.Heading; Accessible.name: text }
            Item { Layout.fillWidth: true }
            Segmented { options: [{ key: "settings", label: "Settings" }, { key: "health", label: "Health" }, { key: "news", label: "What's new" }, { key: "learned", label: "What it learned" }, { key: "room", label: "Meeting room" }]; value: page.tab; onPicked: k => { page.tab = k; page.shown() } }
        }
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            Settings { id: settings; anchors.fill: parent; app: page.app; visible: page.tab === "settings" }
            Engine { id: engine; anchors.fill: parent; app: page.app; visible: page.tab !== "settings"; tab: page.tab === "settings" ? "health" : page.tab }
        }
    }
}
