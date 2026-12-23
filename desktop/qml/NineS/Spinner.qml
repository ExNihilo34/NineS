import QtQuick
import QtQuick.Shapes
import NineS

Item {
    id: spin
    property real size: 22
    property color color: Theme.accent
    width: size; height: size
    implicitWidth: size; implicitHeight: size
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: spin.color; strokeWidth: Math.max(1.6, spin.size / 11); fillColor: "transparent"; capStyle: ShapePath.RoundCap
            PathAngleArc { centerX: spin.size / 2; centerY: spin.size / 2; radiusX: spin.size / 2 - 2; radiusY: spin.size / 2 - 2; startAngle: 0; sweepAngle: 250 }
        }
        RotationAnimation on rotation { from: 0; to: 360; duration: 900; loops: Animation.Infinite; running: spin.visible }
    }
}
