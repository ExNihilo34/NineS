import QtQuick
import QtQuick.Shapes
import NineS

// One value over time: [[date, value], …]. The highest and lowest are written on it, the mouse shows every day.
Item {
    id: spark
    property var points: []
    property var write: v => String(v)                       // how a value is written
    property int over: -1
    readonly property var values: points.map(p => p[1])
    readonly property real low: Math.min(...values)
    readonly property real high: Math.max(...values)
    readonly property real top0: 24
    readonly property real tall: height - top0 - 40
    function px(i) { return 6 + i * (width - 12) / Math.max(1, points.length - 1) }
    function py(v) { return top0 + (high > low ? (high - v) / (high - low) : 0.5) * tall }
    function day(iso) { return new Date(iso + "T12:00:00").toLocaleDateString(Qt.locale("en_US"), "MMM d") }
    readonly property string line: points.length > 1 && width > 40 ? points.map((p, i) => (i ? "L" : "M") + px(i) + "," + py(p[1])).join(" ") : ""
    implicitHeight: 150
    Accessible.role: Accessible.Chart
    Accessible.name: points.length ? "From " + write(values[0]) + " to " + write(values[values.length - 1]) + ", lowest " + write(low) + ", highest " + write(high) : ""
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath { strokeColor: "transparent"; fillGradient: LinearGradient { y1: spark.top0; y2: spark.top0 + spark.tall + 16; GradientStop { position: 0; color: Theme.wash(Theme.accent, 0.28) } GradientStop { position: 1; color: Theme.wash(Theme.accent, 0) } }
            PathSvg { path: spark.line ? spark.line + " L" + spark.px(spark.points.length - 1) + "," + (spark.top0 + spark.tall + 16) + " L" + spark.px(0) + "," + (spark.top0 + spark.tall + 16) + " Z" : "" } }
        ShapePath { strokeColor: Theme.accent; strokeWidth: 2; joinStyle: ShapePath.RoundJoin; capStyle: ShapePath.RoundCap; fillColor: "transparent"; PathSvg { path: spark.line } }
    }
    component Mark: Item {
        property int at
        property bool below: false
        visible: at >= 0 && spark.over < 0
        x: visible ? spark.px(at) : 0; y: visible ? spark.py(spark.values[at]) : 0
        Rectangle { width: 9; height: 9; radius: 5; x: -4.5; y: -4.5; color: Theme.accent; border.width: 2; border.color: Theme.card }
        Txt { text: parent.visible ? spark.write(spark.values[parent.at]) : ""; font.pixelSize: 12; font.weight: Font.DemiBold; wrapMode: Text.NoWrap; x: Math.max(-parent.x, Math.min(spark.width - parent.x - width, -width / 2)); y: parent.below ? 7 : -24 }
    }
    Mark { at: spark.values.indexOf(spark.high) }
    Mark { at: spark.high > spark.low ? spark.values.indexOf(spark.low) : -1; below: true }
    Txt { anchors { left: parent.left; bottom: parent.bottom } text: spark.points.length ? spark.day(spark.points[0][0]) : ""; soft: true; font.pixelSize: 11 }
    Txt { anchors { right: parent.right; bottom: parent.bottom } text: spark.points.length ? spark.day(spark.points[spark.points.length - 1][0]) : ""; soft: true; font.pixelSize: 11 }
    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton; onPositionChanged: m => spark.over = Math.max(0, Math.min(spark.points.length - 1, Math.round((m.x - 6) / (spark.width - 12) * (spark.points.length - 1)))); onExited: spark.over = -1 }
    Item {
        visible: spark.over >= 0 && spark.over < spark.points.length
        x: visible ? spark.px(spark.over) : 0
        Rectangle { width: 1; height: spark.top0 + spark.tall + 16; color: Theme.wash(Theme.text, 0.35) }
        Rectangle { width: 10; height: 10; radius: 5; x: -5; y: parent.visible ? spark.py(spark.values[spark.over]) - 5 : 0; color: Theme.accent; border.width: 2; border.color: Theme.card }
        Rectangle { x: Math.max(-parent.x, Math.min(spark.width - parent.x - width, -width / 2)); y: -6; width: told.implicitWidth + 20; height: 26; radius: 9; color: Theme.cardHi; border.color: Theme.line
            Txt { id: told; anchors.centerIn: parent; text: spark.over >= 0 && spark.over < spark.points.length ? spark.day(spark.points[spark.over][0]) + "  ·  " + spark.write(spark.values[spark.over]) : ""; font.pixelSize: 12; font.weight: Font.DemiBold; wrapMode: Text.NoWrap } }
    }
}
