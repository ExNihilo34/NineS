import QtQuick
import QtQuick.Effects
import NineSNative
import NineS

// The map with its handling: drag, wheel, double click, buttons, the "you are here" pulse and the credit line.
Item {
    id: tm
    property alias map: view
    property bool interactive: true
    property bool controls: interactive
    property var here: null                              // [lat, lon]
    property real creditRight: 10
    property real radius: 0
    property bool creditTop: false
    property real coverLeft: 0                           // how much of the map panels hide: "the middle" is the middle of the rest
    property real coverRight: 0
    signal coversChanged()
    onCoverLeftChanged: coversChanged()
    onCoverRightChanged: coversChanged()
    signal markerPicked(int index)
    readonly property bool flying: fly.running
    clip: true
    layer.enabled: radius > 0
    layer.effect: MultiEffect { maskEnabled: true; maskSource: shape; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
    Rectangle { id: shape; anchors.fill: parent; radius: tm.radius; visible: false; layer.enabled: tm.radius > 0 }
    function go(lat, lon, zoom) { const c = view.centered(lat, lon, zoom); fly.stop(); flyLat.to = c.y; flyLon.to = c.x; flyZoom.to = zoom; view.expect(c.y, c.x, zoom); fly.start() }
    function jump(lat, lon, zoom) { const c = view.centered(lat, lon, zoom); fly.stop(); view.lat = c.y; view.lon = c.x; view.zoom = zoom }
    function show(points, pad, animate) {
        const v = view.fit(JSON.stringify(points), pad === undefined ? 70 : pad)
        if (!v) return
        const to = JSON.parse(v)
        if (animate) go(to.lat, to.lon, to.zoom); else jump(to.lat, to.lon, to.zoom)
    }
    ParallelAnimation {
        id: fly
        NumberAnimation { id: flyLat; target: view; property: "lat"; duration: Theme.calm ? 0 : 650; easing.type: Easing.InOutCubic }
        NumberAnimation { id: flyLon; target: view; property: "lon"; duration: Theme.calm ? 0 : 650; easing.type: Easing.InOutCubic }
        NumberAnimation { id: flyZoom; target: view; property: "zoom"; duration: Theme.calm ? 0 : 650; easing.type: Easing.InOutCubic }
    }
    MapView {
        id: view
        anchors.fill: parent
        dark: Theme.dark
        flying: fly.running
        accent: Theme.accent
        accent2: Theme.accent2
        coverLeft: tm.coverLeft
        coverRight: tm.coverRight
    }
    MouseArea {
        anchors.fill: parent
        enabled: tm.interactive
        hoverEnabled: true
        property point last
        property real moved: 0
        cursorShape: pressed && moved > 4 ? Qt.ClosedHandCursor : over >= 0 ? Qt.PointingHandCursor : Qt.OpenHandCursor
        property int over: -1
        onPressed: e => { fly.stop(); last = Qt.point(e.x, e.y); moved = 0 }
        onPositionChanged: e => {
            if (pressed) {
                moved += Math.abs(e.x - last.x) + Math.abs(e.y - last.y)
                view.pan(e.x - last.x, e.y - last.y)
                last = Qt.point(e.x, e.y)
            } else over = view.markerAt(e.x, e.y)
        }
        onClicked: e => { if (moved < 5) { const i = view.markerAt(e.x, e.y); view.selected = i; tm.markerPicked(i) } }
        onDoubleClicked: e => zoomer.by(e.x, e.y, 1)
        onWheel: e => zoomer.by(e.x, e.y, e.angleDelta.y / 240)
    }
    QtObject {
        id: zoomer
        property real px; property real py; property real step: 0
        function by(x, y, d) { px = x; py = y; run.stop(); left = Math.max(-3, Math.min(3, left + d)); done = 0; run.start() }
        property real left: 0
        property real done: 0
        property NumberAnimation run: NumberAnimation { target: zoomer; property: "step"; from: 0; to: 1; duration: Theme.calm ? 1 : 200; easing.type: Easing.OutCubic; onStopped: { zoomer.left = zoomer.left * (1 - zoomer.done) } }
        onStepChanged: { const d = step - done; if (d > 0) { view.zoomAt(px, py, left * d); done = step } if (step >= 1) { left = 0; done = 0 } }
    }
    Item {
        id: me
        visible: !!tm.here
        property var spot: { view.lat; view.lon; view.zoom; view.width; view.height; return tm.here ? view.project(tm.here[0], tm.here[1]) : Qt.point(0, 0) }
        x: spot.x; y: spot.y
        Rectangle {
            anchors.centerIn: parent
            width: 20; height: 20; radius: 10
            color: "transparent"; border.color: Theme.accent; border.width: 2
            SequentialAnimation on scale { running: me.visible && !Theme.calm && tm.visible; loops: Animation.Infinite; NumberAnimation { from: 1; to: 3.4; duration: 2200; easing.type: Easing.OutCubic } PauseAnimation { duration: 500 } }
            SequentialAnimation on opacity { running: me.visible && !Theme.calm && tm.visible; loops: Animation.Infinite; NumberAnimation { from: 0.9; to: 0; duration: 2200; easing.type: Easing.OutCubic } PauseAnimation { duration: 500 } }
        }
        Rectangle { anchors.centerIn: parent; width: 44; height: 44; radius: 22; color: Theme.wash(Theme.accent, 0.2) }
        Rectangle { anchors.centerIn: parent; width: 18; height: 18; radius: 9; color: "white"; Rectangle { anchors.centerIn: parent; width: 12; height: 12; radius: 6; color: Theme.accent } }
    }
    Column {
        visible: tm.controls
        anchors { right: parent.right; bottom: parent.bottom; margins: 16; rightMargin: 16 + tm.coverRight; bottomMargin: 36 }
        spacing: 8
        IconBtn { solid: true; size: 38; glyph: "\uE710"; tip: "Zoom in"; onClicked: zoomer.by((tm.width + tm.coverLeft - tm.coverRight) / 2, tm.height / 2, 1) }
        IconBtn { solid: true; size: 38; glyph: "\uE738"; tip: "Zoom out"; onClicked: zoomer.by((tm.width + tm.coverLeft - tm.coverRight) / 2, tm.height / 2, -1) }
        IconBtn { solid: true; size: 38; visible: !!tm.here; glyph: "\uE81D"; tip: "Where I am"; onClicked: tm.go(tm.here[0], tm.here[1], Math.max(14, view.zoom)) }
    }
    Rectangle {
        x: tm.width - width - tm.creditRight - tm.coverRight; y: tm.creditTop ? 10 : tm.height - height - 8
        width: credit.implicitWidth + 14; height: 19; radius: 9
        color: Theme.wash(Theme.card, 0.8)
        Text { id: credit; anchors.centerIn: parent; text: "© OpenStreetMap contributors" + (tm.interactive ? "  ·  Report a problem" : ""); font.family: Theme.body; font.pixelSize: 11; color: Theme.text2 }
        TapHandler { onTapped: p => Shell.openLink("https://www.openstreetmap.org/" + (tm.interactive && p.position.x > credit.width * 0.64 ? "fixthemap" : "copyright")) }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
}
