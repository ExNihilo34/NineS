import QtQuick
import QtQuick.Layouts
import NineS

// A small bar chart: values with a label under each bar and the number above it.
RowLayout {
    id: bars
    property var values: []
    property var labels: []
    property real tall: 90
    readonly property real highest: Math.max(1, ...values)
    spacing: 10
    Repeater {
        model: bars.values.length
        ColumnLayout {
            required property int index
            readonly property real v: bars.values[index]
            spacing: 5
            Layout.fillWidth: true
            Layout.preferredWidth: 1
            Txt { text: v > 0 ? v : ""; font.pixelSize: 12; soft: true; Layout.alignment: Qt.AlignHCenter }
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: bars.tall
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 3; radius: 2; color: Theme.lineSoft }
                Rectangle {
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(parent.width, 34); radius: 6
                    height: v > 0 ? Math.max(6, bars.tall * v / bars.highest) : 0
                    gradient: Gradient { GradientStop { position: 0; color: Theme.accent } GradientStop { position: 1; color: Theme.wash(Theme.accent2, 0.75) } }
                    Behavior on height { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
                }
            }
            Txt { text: bars.labels[index] || ""; font.pixelSize: 12; soft: true; Layout.alignment: Qt.AlignHCenter }
        }
    }
}
