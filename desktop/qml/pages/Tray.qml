import QtQuick
import Qt.labs.platform
import NineS

// The icon near the clock and its messages. Main.qml loads it only in a real window on Windows.
SystemTrayIcon {
    id: tray
    property var app
    property bool wanted: Shell.pref("notify") !== false
    readonly property int news: app ? app.news.count : 0
    function say(title) { if (wanted) showMessage("NineS", title, SystemTrayIcon.NoIcon, 8000) }
    visible: wanted
    icon.source: Assets + "nines.ico"
    tooltip: "NineS" + (news > 0 ? ": " + Fmt.many(news, "new message") : "")
    onActivated: reason => { if (reason !== SystemTrayIcon.Context) app.show1() }
    onMessageClicked: app.showNotices()
    property Connections prefs: Connections { target: Shell; function onPrefsChanged() { tray.wanted = Shell.pref("notify") !== false } }
    menu: Menu {
        MenuItem { text: "Open NineS"; onTriggered: tray.app.show1() }
        MenuItem { text: "What's nearby"; onTriggered: { tray.app.show1(); tray.app.open("nearby") } }
        MenuItem { text: "Ask something"; onTriggered: { tray.app.show1(); tray.app.open("ask") } }
        MenuSeparator {}
        MenuItem { text: "Close"; onTriggered: tray.app.close() }
    }
}
