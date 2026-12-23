import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// What NineS said by itself, sliding in from the right: briefs, countdowns, digests, arrivals.
Popup {
    id: panel
    property var app
    property var rows: null
    property real open1: -1                     // the message that is unfolded
    parent: Overlay.overlay
    x: parent ? parent.width - width - 14 : 0; y: 14
    width: Math.min(470, parent ? parent.width - 28 : 470); height: parent ? parent.height - 28 : 600
    padding: 0; modal: true; focus: true
    onAboutToShow: { Theme.sheets++; open1 = -1; load() }
    onAboutToHide: Theme.sheets--
    function load() {
        Api.call("notices", {}, d => {
            rows = d.notices
            if (rows.length) Api.call("notices_seen", { until: rows[0].at }, () => app.refresh(), () => {})
        }, m => { rows = []; app.toast(m, "bad") })
    }
    enter: Transition { ParallelAnimation { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.medium } NumberAnimation { property: "x"; from: panel.parent.width; to: panel.parent.width - panel.width - 14; duration: Theme.medium; easing.type: Easing.OutCubic } } }
    exit: Transition { ParallelAnimation { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.fast } NumberAnimation { property: "x"; to: panel.parent.width; duration: Theme.fast; easing.type: Easing.InCubic } } }
    Overlay.modal: Rectangle { color: Theme.dark ? "#66050912" : "#33203050" }
    background: Rectangle { radius: 26; color: Theme.card; border.color: Theme.line }
    contentItem: ColumnLayout {
        spacing: 0
        Heading { Layout.margins: 24; Layout.bottomMargin: 12; title: "From NineS"; sub: "What it told you by itself. The same messages go to Discord."; IconBtn { glyph: "\uE711"; tip: "Close"; onClicked: panel.close() } }
        Empty { visible: !!panel.rows && panel.rows.length === 0; Layout.fillWidth: true; Layout.margins: 40; Layout.topMargin: 90; glyph: "\uEA8F"; title: "Nothing yet"; text: "Morning briefs, trip countdowns, digests and arrivals in new places show up here." }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.leftMargin: 14; Layout.rightMargin: 14
            clip: true; spacing: 8; bottomMargin: 20
            boundsBehavior: Flickable.StopAtBounds
            model: panel.rows || []
            ScrollBar.vertical: ScrollBar { x: list.width + 4; parent: list.parent; width: 6; visible: size < 1; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Theme.wash(Theme.muted, 0.4) } background: null }
            delegate: AbstractButton {
                id: row
                required property var modelData
                readonly property bool wide: panel.open1 === modelData.at
                width: list.width; height: inside.implicitHeight + 28
                hoverEnabled: true; focusPolicy: Qt.TabFocus
                text: modelData.title
                Accessible.name: modelData.title + (modelData.new ? ", new" : "")
                onClicked: panel.open1 = wide ? -1 : modelData.at
                Behavior on height { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutCubic } }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                clip: true
                background: Rectangle { radius: 16; color: row.modelData.new ? Theme.wash(Theme.accent, 0.11) : row.hovered || row.wide ? Theme.wash(Theme.accent, 0.06) : "transparent"; border.width: row.visualFocus ? 2 : 1; border.color: row.visualFocus ? Theme.accent : row.modelData.new ? Theme.wash(Theme.accent, 0.35) : Theme.lineSoft }
                contentItem: Item {
                    ColumnLayout {
                        id: inside
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
                        spacing: 4
                        RowLayout {
                            spacing: 10
                            Rectangle { visible: row.modelData.new; width: 8; height: 8; radius: 4; color: Theme.accent }
                            Txt { text: row.modelData.title; font.weight: Font.DemiBold; Layout.fillWidth: true }
                            Txt { text: Fmt.ago(row.modelData.at); soft: true; font.pixelSize: 12; Layout.alignment: Qt.AlignTop }
                        }
                        Txt { visible: !row.wide && text !== ""; text: Shell.preview(row.modelData.text); soft: true; font.pixelSize: 13; maximumLineCount: 2; elide: Text.ElideRight; Layout.fillWidth: true }
                        Loader { active: row.wide; visible: active; Layout.fillWidth: true; Layout.topMargin: 6; sourceComponent: Rich { source: row.modelData.text } }
                        RowLayout { visible: row.wide; Item { Layout.fillWidth: true } Btn { small: true; kind: "ghost"; text: "Copy"; glyph: "\uE8C8"; onClicked: Shell.copy(row.modelData.title + "\n" + Shell.plain(row.modelData.text), "Copied") } }
                    }
                }
            }
        }
    }
}
