import QtQuick
import QtQuick.Layouts
import NineS

// One day of a trip plan as a timeline: the time of day on a rail, what to do beside it, and the day's numbered
// places, which are the numbers on the map beside it.
ColumnLayout {
    id: day
    property var d: ({ parts: [], places: [], title: "" })
    signal placePicked(var place)
    spacing: 0
    readonly property var looks: ({
        "morning": ["\uEC8A", "#f2a65a"], "noon": ["\uE706", "#f2c14e"], "afternoon": ["\uE706", "#ff8f6b"],
        "evening": ["\uE708", "#9b7bff"], "night": ["\uE708", "#6ea8ff"], "": ["\uE707", "#6ea8ff"] })

    Txt { visible: !!day.d.title; text: day.d.title || ""; font.family: Theme.display; font.pixelSize: 22; font.weight: Font.DemiBold; font.letterSpacing: -0.4; Layout.fillWidth: true; Layout.bottomMargin: 14 }
    Repeater {
        model: day.d.parts
        RowLayout {
            id: part
            required property var modelData
            required property int index
            readonly property var look: day.looks[modelData.kind] || day.looks[""]
            readonly property bool last: index === day.d.parts.length - 1
            Layout.fillWidth: true
            spacing: 16
            Item {
                Layout.preferredWidth: 38
                Layout.fillHeight: true
                Rectangle { visible: !part.last; x: 18; y: 44; width: 2; height: parent.height - 48; radius: 1; gradient: Gradient { GradientStop { position: 0; color: Theme.wash(part.look[1], 0.55) } GradientStop { position: 1; color: Theme.wash(Theme.muted, 0.18) } } }
                Rectangle { width: 38; height: 38; radius: 19; color: Theme.wash(part.look[1], Theme.dark ? 0.16 : 0.2); border.color: Theme.wash(part.look[1], 0.5)
                    Icon { anchors.centerIn: parent; glyph: part.look[0]; size: 17; color: Theme.dark ? part.look[1] : Qt.darker(part.look[1], 1.5) } }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: part.last ? 0 : 22
                spacing: 6
                Txt { visible: text !== ""; text: part.modelData.when; Layout.topMargin: 8; font.pixelSize: 15; font.weight: Font.DemiBold; Layout.fillWidth: true }
                Rich { visible: source !== ""; source: part.modelData.text; Layout.fillWidth: true; Layout.topMargin: part.modelData.when ? 0 : 7 }
                Flow {
                    visible: part.modelData.stops.length > 0
                    Layout.fillWidth: true
                    Layout.topMargin: 4
                    spacing: 8
                    Repeater {
                        model: part.modelData.stops
                        Rectangle {
                            id: pin
                            required property int modelData
                            readonly property var place: day.d.places[modelData - 1]
                            width: Math.min(300, name.implicitWidth + 46); height: 32; radius: 16
                            color: hot.hovered || activeFocus ? Theme.wash(Theme.accent, 0.16) : Theme.inset
                            border.color: hot.hovered || activeFocus ? Theme.wash(Theme.accent, 0.6) : Theme.line
                            activeFocusOnTab: true
                            Keys.onReturnPressed: day.placePicked(place)
                            Keys.onSpacePressed: day.placePicked(place)
                            Accessible.role: Accessible.Button
                            Accessible.name: "Show " + (place ? place.name : "") + " on the map"
                            Rectangle { x: 5; y: 5; width: 22; height: 22; radius: 11; color: Theme.accent2; Txt { anchors.centerIn: parent; text: pin.modelData; color: Theme.ink(Theme.accent2); font.pixelSize: 12; font.weight: Font.Bold } }
                            Txt { id: name; x: 34; anchors.verticalCenter: parent.verticalCenter; width: pin.width - 44; text: pin.place ? pin.place.name : ""; font.pixelSize: 13; wrapMode: Text.NoWrap; elide: Text.ElideRight }
                            HoverHandler { id: hot; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: day.placePicked(pin.place) }
                        }
                    }
                }
            }
        }
    }
}
