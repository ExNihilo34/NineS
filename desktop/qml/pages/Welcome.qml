import QtQuick
import QtQuick.Layouts
import NineS

// The first steps on a fresh NineS. Goes away by itself once it knows a place and a trip.
Card {
    id: card
    property var app
    readonly property var o: app.overview
    property bool put: Shell.pref("welcomed") === true          // put away by hand
    readonly property var steps: !o ? [] : [
        { done: !!o.place, glyph: "\uE707", title: "Say where you are", text: "Check in with a place name. Weather, money and tips follow.", go: "Check in", page: "today", what: { checkin: true } },
        { done: !!(o.place && o.pings_today > 1), glyph: "\uE8EA", title: "Connect your phone", text: "Scan a code and NineS follows along by itself.", go: "Show the code", page: "settings", what: "phone" },
        { done: !!o.trip, glyph: "\uE709", title: "Add your next trip", text: "A plan for each day, a list to get ready, and a countdown.", go: "Add a trip", page: "trips", what: { add: true } }]
    visible: !put && !!o && !app.overviewSaved && (!o.place || !o.trip)
    Heading { title: "Three steps to start"; sub: "Your data lives on this computer. Questions go to the AI, positions to the map and weather services."; IconBtn { glyph: "\uE711"; tip: "Put this away"; onClicked: { card.put = true; Shell.setPref("welcomed", true) } } }
    GridLayout {
        columns: card.width > 760 ? 3 : 1
        columnSpacing: 14; rowSpacing: 14
        Layout.fillWidth: true
        Repeater {
            model: card.steps
            Rectangle {
                id: step
                required property var modelData
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.preferredHeight: inside.implicitHeight + 36
                radius: 18
                color: modelData.done ? Theme.wash(Theme.good, 0.08) : Theme.wash(Theme.accent, 0.07)
                border.color: modelData.done ? Theme.wash(Theme.good, 0.35) : Theme.wash(Theme.accent, 0.28)
                ColumnLayout {
                    id: inside
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 18 }
                    spacing: 6
                    Rectangle { width: 40; height: 40; radius: 13; color: Theme.wash(step.modelData.done ? Theme.good : Theme.accent, 0.2); Icon { anchors.centerIn: parent; glyph: step.modelData.done ? "\uE73E" : step.modelData.glyph; size: 18; color: step.modelData.done ? Theme.good : Theme.accent } }
                    Txt { text: step.modelData.title; font.pixelSize: 16; font.weight: Font.DemiBold; Layout.topMargin: 6; Layout.fillWidth: true }
                    Txt { text: step.modelData.text; soft: true; font.pixelSize: 13; Layout.fillWidth: true; Layout.preferredHeight: 38 }
                    Btn { small: true; kind: step.modelData.done ? "ghost" : "primary"; enabled: !step.modelData.done; text: step.modelData.done ? "Done" : step.modelData.go; onClicked: card.app.open(step.modelData.page, step.modelData.what) }
                }
            }
        }
    }
}
