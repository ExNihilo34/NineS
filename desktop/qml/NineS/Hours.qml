import QtQuick
import QtQuick.Shapes
import NineS

// The next 24 hours: how warm (the line) and, in a strip of its own below, how likely rain is.
Item {
    id: chart
    property var rows: []
    property int over: -1                                    // the hour under the mouse
    readonly property real step: rows.length > 1 ? (width - 28) / (rows.length - 1) : 0
    readonly property real low: Math.min(...rows.map(r => r.temp))
    readonly property real high: Math.max(...rows.map(r => r.temp))
    readonly property real top0: 26
    readonly property real tall: 64
    readonly property real wetTop: top0 + tall + 46
    readonly property real wetTall: 30
    readonly property int every: step > 44 ? 2 : step > 26 ? 3 : 4
    function px(i) { return 14 + i * step }
    function py(i) { return top0 + tall - (rows[i].temp - low) / Math.max(6, high - low) * tall }
    function name(at) { const h = Number(at.slice(11, 13)); return (h % 12 || 12) + (h < 12 ? " AM" : " PM") }
    readonly property string line: {
        if (rows.length < 2 || step <= 0) return ""
        let d = "M" + px(0) + "," + py(0)
        for (let i = 0; i < rows.length - 1; i++) {          // a smooth line through every hour
            const a = i ? i - 1 : 0, b = Math.min(rows.length - 1, i + 2)
            d += " C" + (px(i) + (px(i + 1) - px(a)) / 6) + "," + (py(i) + (py(i + 1) - py(a)) / 6) + " " + (px(i + 1) - (px(b) - px(i)) / 6) + "," + (py(i + 1) - (py(b) - py(i)) / 6) + " " + px(i + 1) + "," + py(i + 1)
        }
        return d
    }
    implicitHeight: wetTop + wetTall + 22
    Accessible.role: Accessible.Chart
    Accessible.name: "The next hours: " + rows.filter((r, i) => i % 3 === 0).map(r => name(r.at) + " " + r.temp + " degrees, " + r.rain + "% rain").join("; ")

    Repeater {                                              // the night, a shade darker
        model: chart.rows.length
        Rectangle { required property int index; visible: !chart.rows[index].day; x: Math.round(chart.px(index) - chart.step / 2); width: Math.round(chart.px(index) + chart.step / 2) - x; y: 0; height: chart.wetTop + chart.wetTall; color: Theme.wash(Theme.accent2, Theme.dark ? 0.07 : 0.05) }
    }
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath { strokeColor: "transparent"; fillGradient: LinearGradient { y1: chart.top0; y2: chart.top0 + chart.tall + 14; GradientStop { position: 0; color: Theme.wash(Theme.accent, 0.30) } GradientStop { position: 1; color: Theme.wash(Theme.accent, 0.0) } }
            PathSvg { path: chart.line ? chart.line + " L" + chart.px(chart.rows.length - 1) + "," + (chart.top0 + chart.tall + 14) + " L" + chart.px(0) + "," + (chart.top0 + chart.tall + 14) + " Z" : "" } }
        ShapePath { strokeColor: Theme.accent; strokeWidth: 2.5; capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin; fillColor: "transparent"; PathSvg { path: chart.line } }
    }
    Repeater {
        model: chart.rows.length
        Item {
            id: hour
            required property int index
            readonly property var r: chart.rows[index]
            readonly property bool told: index % chart.every === 0
            x: chart.px(index)
            Txt { visible: hour.told; text: hour.r.temp + "°"; font.pixelSize: 12; font.weight: Font.DemiBold; x: -width / 2; y: chart.py(hour.index) - 21; wrapMode: Text.NoWrap }
            Weather { visible: hour.told; condition: hour.r.condition; night: !hour.r.day; size: 24; x: -12; y: chart.top0 + chart.tall + 16 }
            Rectangle { x: -width / 2; y: chart.wetTop + chart.wetTall - height; width: Math.max(4, Math.min(20, chart.step - 4)); height: hour.r.rain > 0 ? Math.max(2, chart.wetTall * hour.r.rain / 100) : 0; radius: 3; color: hour.r.rain >= 50 ? Theme.accent : Theme.wash(Theme.accent, 0.38) }
            Txt { visible: hour.told; text: hour.index === 0 ? "Now" : chart.name(hour.r.at); font.pixelSize: 11; soft: true; x: Math.max(-14, -width / 2); y: chart.wetTop + chart.wetTall + 5; wrapMode: Text.NoWrap }
        }
    }
    Rectangle { x: 0; y: chart.wetTop + chart.wetTall; width: parent.width; height: 1; color: Theme.line }

    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton; onPositionChanged: m => chart.over = Math.max(0, Math.min(chart.rows.length - 1, Math.round((m.x - 14) / chart.step))); onExited: chart.over = -1 }
    Item {
        visible: chart.over >= 0 && chart.over < chart.rows.length
        readonly property var r: visible ? chart.rows[chart.over] : null
        x: visible ? chart.px(chart.over) : 0
        Rectangle { width: 1; x: -0.5; height: chart.wetTop + chart.wetTall; color: Theme.wash(Theme.text, 0.35) }
        Rectangle { width: 10; height: 10; radius: 5; x: -5; y: parent.r ? chart.py(chart.over) - 5 : 0; color: Theme.accent; border.width: 2; border.color: Theme.card }
        Rectangle {
            x: Math.max(-parent.x, Math.min(chart.width - parent.x - width, -width / 2)); y: chart.top0 + chart.tall - 8
            width: tip.implicitWidth + 24; height: tip.implicitHeight + 16; radius: 12; color: Theme.cardHi; border.color: Theme.line
            Column {
                id: tip
                x: 12; y: 8; spacing: 1
                Txt { text: parent.parent.parent.r ? chart.name(parent.parent.parent.r.at) + "  ·  " + parent.parent.parent.r.temp + "°, feels like " + parent.parent.parent.r.feels + "°" : ""; font.pixelSize: 13; font.weight: Font.DemiBold; wrapMode: Text.NoWrap }
                Txt { text: parent.parent.parent.r ? parent.parent.parent.r.condition + ", " + parent.parent.parent.r.rain + "% chance of rain, wind " + parent.parent.parent.r.wind + " mph" : ""; font.pixelSize: 12; soft: true; wrapMode: Text.NoWrap }
            }
        }
    }
}
