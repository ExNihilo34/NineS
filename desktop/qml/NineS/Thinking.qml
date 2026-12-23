import QtQuick
import QtQuick.Layouts
import NineS

// "NineS is writing": says what it does, how long it has taken, and shimmers where the text will be.
ColumnLayout {
    id: t
    property string what: "Thinking"
    property int lines: 3
    property int seconds: 0
    spacing: 12
    onVisibleChanged: seconds = 0
    Timer { interval: 1000; repeat: true; running: t.visible; onTriggered: t.seconds++ }
    RowLayout {
        spacing: 10
        Spinner { size: 18 }
        Txt { text: t.what + (t.seconds > 3 ? "  ·  " + t.seconds + " s" : ""); soft: true; font.pixelSize: 13 }
    }
    Repeater {
        model: t.lines
        Rectangle {
            required property int index
            Layout.fillWidth: true
            Layout.maximumWidth: t.width * (index === t.lines - 1 ? 0.55 : 0.96 - index * 0.06)
            height: 11; radius: 6; color: Theme.lineSoft; clip: true
            Rectangle {
                width: parent.width * 0.4; height: parent.height
                gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: "transparent" } GradientStop { position: 0.5; color: Theme.wash(Theme.accent, 0.35) } GradientStop { position: 1; color: "transparent" } }
                NumberAnimation on x { from: -300; to: 900; duration: 1700; loops: Animation.Infinite; running: t.visible }
            }
        }
    }
}
