import QtQuick
import QtQuick.Shapes
import NineS

// How far along something is: a ring that fills, with a tick at the end.
Item {
    id: ring
    property int done: 0
    property int all: 0
    property real size: 46
    property real thick: Math.max(3, size / 11)
    property bool words: true
    readonly property bool full: all > 0 && done >= all
    property real share: all > 0 ? done / all : 0
    Behavior on share { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
    implicitWidth: size; implicitHeight: size
    Accessible.role: Accessible.ProgressBar
    Accessible.name: done + " of " + all + " done"
    component Arc: ShapePath {
        id: arc
        property real sweep: 360
        fillColor: "transparent"; strokeWidth: ring.thick; capStyle: ShapePath.RoundCap
        PathAngleArc { centerX: ring.size / 2; centerY: ring.size / 2; radiusX: (ring.size - ring.thick) / 2; radiusY: radiusX; startAngle: -90; sweepAngle: arc.sweep }
    }
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        Arc { strokeColor: Theme.wash(Theme.muted, 0.22) }
        Arc { strokeColor: ring.share > 0.004 ? (ring.full ? Theme.good : Theme.accent) : "transparent"; sweep: 360 * ring.share }
    }
    Icon { visible: ring.full; anchors.centerIn: parent; glyph: "\uE73E"; size: ring.size * 0.36; color: Theme.good }
    Txt { visible: ring.words && !ring.full; anchors.centerIn: parent; text: ring.done + "/" + ring.all; font.pixelSize: Math.round(ring.size * 0.25); font.weight: Font.Bold }
}
