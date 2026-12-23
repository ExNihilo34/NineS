import QtQuick
import QtQuick.Shapes
import NineS

// Where the sun is on its way across the day: the arc from sunrise to sunset, lit as far as it has come.
Item {
    id: path
    property var sun: null
    property string zone: ""
    readonly property real gone: { Fmt.tick; return sun && sun.rise ? (Date.now() / 1000 - sun.rise) / (sun.set - sun.rise) : -1 }
    readonly property bool day: gone >= 0 && gone <= 1
    readonly property real at: Math.max(0, Math.min(1, gone))
    readonly property real base: height - 17
    readonly property real rise: base - 8
    function px(t) { return 12 + (width - 24) * t }
    function py(t) { return base - rise * 4 * t * (1 - t) }
    implicitHeight: 62
    visible: !!(sun && sun.rise)
    Accessible.role: Accessible.StaticText
    Accessible.name: "Sunrise " + left.text + ", sunset " + right.text

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath { strokeColor: Theme.wash(Theme.muted, 0.45); strokeWidth: 1.5; strokeStyle: ShapePath.DashLine; dashPattern: [2, 4]; fillColor: "transparent"; startX: path.px(0); startY: path.base
            PathQuad { x: path.px(1); y: path.base; controlX: path.width / 2; controlY: path.base - path.rise * 2 } }
        ShapePath { strokeColor: path.day ? Theme.gold : "transparent"; strokeWidth: 2.5; capStyle: ShapePath.RoundCap; fillColor: "transparent"; startX: path.px(0); startY: path.base
            PathQuad { x: path.px(path.at); y: path.py(path.at); controlX: path.px(path.at / 2); controlY: path.base - path.rise * 2 * path.at } }
    }
    Rectangle { visible: path.day; x: path.px(path.at) - 11; y: path.py(path.at) - 11; width: 22; height: 22; radius: 11; color: Theme.wash(Theme.gold, 0.25) }
    Rectangle { visible: path.day; x: path.px(path.at) - 6; y: path.py(path.at) - 6; width: 12; height: 12; radius: 6; color: Theme.gold }
    Txt { id: left; anchors { left: parent.left; bottom: parent.bottom } text: path.sun && path.sun.rise ? Shell.timeAt(path.zone, path.sun.rise) : ""; soft: true; font.pixelSize: 11 }
    Txt { anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom } font.pixelSize: 11; color: path.day ? Theme.text2 : Theme.muted
        text: { if (!path.sun || !path.sun.rise) return ""; const left = (path.gone < 0 ? path.sun.rise : path.sun.set) - Date.now() / 1000; return path.day ? Fmt.lasted(left / 60) + " of light left" : path.gone < 0 ? "Light in " + Fmt.lasted(left / 60) : "The sun is down" } }
    Txt { id: right; anchors { right: parent.right; bottom: parent.bottom } text: path.sun && path.sun.set ? Shell.timeAt(path.zone, path.sun.set) : ""; soft: true; font.pixelSize: 11 }
}
