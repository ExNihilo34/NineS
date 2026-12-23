import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import QtQuick.Controls.Basic
import NineS

// The phone's pictures as moments: one mosaic for each time and place. The pictures come from the owner's own Mac,
// are kept in memory only, and nothing is sent anywhere.
Item {
    id: page
    property var app
    property var moments: []
    property var pics: ({})
    property var asked: ({})
    property var queue: []
    property real more: 0
    property bool busy: false
    property string wrong: ""
    onVisibleChanged: if (visible && !moments.length) load(0)
    function load(before) {
        if (busy) return
        busy = true; wrong = ""
        Api.call("photos", before ? { before: before } : {}, d => { busy = false; moments = before ? moments.concat(d.moments) : d.moments; more = d.more }, m => { busy = false; wrong = m })
    }
    function want(ids) { const fresh = ids.filter(i => !asked[i]); fresh.forEach(i => asked[i] = true); if (fresh.length) { queue = queue.concat(fresh); soon.restart() } }
    Timer { id: soon; interval: 60; onTriggered: { const now = page.queue.slice(0, 40); page.queue = page.queue.slice(40); Api.call("thumbs", { ids: now }, d => page.pics = Object.assign({}, page.pics, d.pictures), () => now.forEach(i => delete page.asked[i])); if (page.queue.length) restart() } }
    function counted(m) { return [m.photos ? Fmt.many(m.photos, "photo") : "", m.videos ? Fmt.many(m.videos, "video") : ""].filter(x => x).join(", ") }
    // the best picture first, then the others in the order they were taken
    function order(m) { return [m.shots.find(s => s.id === m.best)].concat(m.shots.filter(s => s.id !== m.best)).filter(s => s) }
    readonly property var shapes: [[[0, 0, 1, 1]], [[0, 0, .5, 1], [.5, 0, .5, 1]], [[0, 0, .64, 1], [.64, 0, .36, .5], [.64, .5, .36, .5]], [[0, 0, .5, 1], [.5, 0, .5, .5], [.5, .5, .25, .5], [.75, .5, .25, .5]], [[0, 0, .5, 1], [.5, 0, .25, .5], [.75, 0, .25, .5], [.5, .5, .25, .5], [.75, .5, .25, .5]]]

    GridView {
        id: grid
        anchors.fill: parent
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        readonly property int across: Math.max(1, Math.round((width - 14) / 520))
        cellWidth: Math.floor((width - 14) / across)
        cellHeight: Math.round(cellWidth * 0.6)
        cacheBuffer: 900
        model: page.moments
        ScrollBar.vertical: ScrollBar { width: 10; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Theme.wash(Theme.muted, 0.4) } background: null }
        footer: Item { width: grid.width; height: page.more ? 70 : 20; Btn { visible: page.more > 0; anchors.centerIn: parent; text: "Show earlier photos"; glyph: "\uE81C"; busy: page.busy; onClicked: page.load(page.more) } }
        delegate: AbstractButton {
            id: cell
            required property var modelData
            required property int index
            readonly property var shots: page.order(modelData).slice(0, 5)
            readonly property var shape: page.shapes[shots.length - 1]
            width: grid.cellWidth; height: grid.cellHeight
            hoverEnabled: true
            focusPolicy: Qt.TabFocus
            text: (modelData.place || "Somewhere") + ", " + page.counted(modelData)
            Accessible.name: text
            Component.onCompleted: page.want(shots.map(s => s.id))
            onClicked: viewer.show(index, 0)
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            Item {
                id: tiles
                anchors { fill: parent; rightMargin: 14; bottomMargin: 14 }
                visible: false
                Rectangle { anchors.fill: parent; color: Theme.card }
                Repeater {
                    model: cell.shots
                    Item {
                        id: tile
                        required property var modelData
                        required property int index
                        readonly property var at: cell.shape[index]
                        readonly property string data64: page.pics[modelData.id] || ""
                        x: at[0] * tiles.width + (at[0] ? 1.5 : 0); y: at[1] * tiles.height + (at[1] ? 1.5 : 0)
                        width: at[2] * tiles.width - (at[0] ? 1.5 : 0) - (at[0] + at[2] < 0.99 ? 1.5 : 0); height: at[3] * tiles.height - (at[1] ? 1.5 : 0) - (at[1] + at[3] < 0.99 ? 1.5 : 0)
                        clip: true
                        Rectangle { anchors.fill: parent; color: Theme.inset }
                        Image {
                            anchors.fill: parent
                            source: tile.data64 ? "data:image/jpeg;base64," + tile.data64 : ""
                            fillMode: Image.PreserveAspectCrop; asynchronous: true
                            opacity: status === Image.Ready ? 1 : 0
                            scale: cell.hovered && !Theme.calm ? 1.04 : 1
                            Behavior on opacity { NumberAnimation { duration: 260 } }
                            Behavior on scale { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }
                        }
                        Icon { visible: tile.modelData.video; anchors { right: parent.right; top: parent.top; margins: 10 } glyph: "\uE768"; size: 14; color: "#ffffff" }
                        Rectangle { visible: tile.index === 4 && cell.modelData.shots.length > 5; anchors.fill: parent; color: "#8a050912"; Txt { anchors.centerIn: parent; text: "+" + (cell.modelData.shots.length - 5); color: "#ffffff"; font.family: Theme.display; font.pixelSize: 22; font.weight: Font.DemiBold } }
                    }
                }
                Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: Math.min(130, parent.height * 0.55); gradient: Gradient { GradientStop { position: 0; color: "#00050912" } GradientStop { position: 1; color: "#d9050912" } } }
                Column {
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 18 }
                    spacing: 2
                    Txt { width: parent.width; text: cell.modelData.place || "Place not known"; color: "#ffffff"; font.family: Theme.display; font.pixelSize: 19; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                    Txt { width: parent.width; text: Qt.formatDate(Fmt.when(cell.modelData.start), "ddd, MMM d") + ", " + Fmt.time(cell.modelData.start) + "  ·  " + page.counted(cell.modelData); color: "#dfe6f5"; font.pixelSize: 13; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                    Txt { width: parent.width; visible: text !== ""; text: cell.modelData.caption; color: "#c3cde2"; font.pixelSize: 12; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                }
            }
            contentItem: Item {}
            background: Item {
                Rectangle { id: round; anchors.fill: shown; radius: 22; visible: false; layer.enabled: true }
                MultiEffect { id: shown; anchors { fill: parent; rightMargin: 14; bottomMargin: 14 } source: tiles; maskEnabled: true; maskSource: round; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
                Rectangle { anchors.fill: shown; radius: 22; color: "transparent"; border.width: cell.visualFocus ? 2 : 1; border.color: cell.visualFocus ? Theme.accent : cell.hovered ? Theme.wash(Theme.accent, 0.6) : Theme.lineSoft }
            }
        }
    }
    Column { visible: page.busy && !page.moments.length; anchors.centerIn: parent; spacing: 14; Spinner { anchors.horizontalCenter: parent.horizontalCenter } Txt { text: "Asking your Mac for the latest photos"; soft: true } }
    Empty { visible: !page.busy && !page.moments.length; anchors.centerIn: parent; width: 560; glyph: page.wrong ? "\uE72E" : "\uE91B"; title: page.wrong ? "No photos to show yet" : "No photos from your phone"; text: page.wrong || "Pictures you take with the phone show up here, sorted by time and place."; Btn { visible: page.wrong !== ""; text: "Try again"; glyph: "\uE72C"; onClicked: page.load(0) } }

    Popup {
        id: viewer
        parent: Overlay.overlay
        width: parent ? parent.width : 0; height: parent ? parent.height : 0
        modal: true; focus: true; padding: 0
        property int moment: 0
        property int shot: 0
        property var big: ({})
        readonly property var m: page.moments[moment] || null
        readonly property var shots: m ? page.order(m) : []
        readonly property var s: shots[shot] || null
        function show(where, which) { moment = where; shot = which; open(); look() }
        function look() {
            if (!s) return
            const id = s.id
            page.want(shots.slice(0, 40).map(x => x.id))
            strip.positionViewAtIndex(shot, ListView.Contain)
            if (!big[id]) Api.call("photo", { id: id }, d => { const kept = Object.keys(big).slice(-12); const next = {}; kept.forEach(k => next[k] = big[k]); next[id] = d.picture; big = next }, () => {})
        }
        function step(by) {
            if (shot + by >= 0 && shot + by < shots.length) shot += by
            else if (page.moments[moment + by]) { moment += by; shot = by > 0 ? 0 : shots.length - 1 } else return
            look()
        }
        onAboutToShow: Theme.sheets++
        onAboutToHide: Theme.sheets--
        onClosed: big = {}
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.medium } }
        exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.fast } }
        background: Rectangle { color: "#f2050810" }
        contentItem: Item {
            focus: true
            Keys.onLeftPressed: viewer.step(-1)
            Keys.onRightPressed: viewer.step(1)
            Image {
                id: soft
                anchors.fill: photo; visible: photo.status !== Image.Ready
                source: viewer.s && page.pics[viewer.s.id] ? "data:image/jpeg;base64," + page.pics[viewer.s.id] : ""
                fillMode: Image.PreserveAspectFit
            }
            Image {
                id: photo
                anchors { fill: parent; topMargin: 76; bottomMargin: 132; leftMargin: 84; rightMargin: 84 }
                source: viewer.s && viewer.big[viewer.s.id] ? "data:image/jpeg;base64," + viewer.big[viewer.s.id] : ""
                fillMode: Image.PreserveAspectFit; asynchronous: true
                Accessible.name: viewer.m ? "Photo from " + viewer.m.place : ""
            }
            Column {
                anchors { left: parent.left; top: parent.top; margins: 22; right: parent.right; rightMargin: 80 }
                Txt { width: parent.width; text: viewer.m ? viewer.m.place || "Place not known" : ""; color: "#ffffff"; font.family: Theme.display; font.pixelSize: 19; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                Txt { width: parent.width; text: viewer.s ? Qt.formatDate(Fmt.when(viewer.s.at), "dddd, MMMM d, yyyy") + ", " + Fmt.time(viewer.s.at) + (viewer.s.video ? "  ·  a video of " + viewer.s.seconds + " s (first picture)" : "") : ""; color: "#c3cde2"; font.pixelSize: 13; elide: Text.ElideRight; wrapMode: Text.NoWrap }
            }
            IconBtn { anchors { right: parent.right; top: parent.top; margins: 20 } glyph: "\uE711"; tip: "Close"; onClicked: viewer.close() }
            IconBtn { anchors { left: parent.left; verticalCenter: photo.verticalCenter; margins: 22 } glyph: "\uE76B"; tip: "Previous"; onClicked: viewer.step(-1) }
            IconBtn { anchors { right: parent.right; verticalCenter: photo.verticalCenter; margins: 22 } glyph: "\uE76C"; tip: "Next"; onClicked: viewer.step(1) }
            Txt { anchors { horizontalCenter: parent.horizontalCenter; bottom: strip.top; bottomMargin: 10 } text: viewer.m ? viewer.m.caption : ""; color: "#dfe6f5"; font.pixelSize: 13; width: Math.min(implicitWidth, parent.width - 160); elide: Text.ElideRight; wrapMode: Text.NoWrap }
            ListView {
                id: strip
                anchors { bottom: parent.bottom; bottomMargin: 20; horizontalCenter: parent.horizontalCenter }
                width: Math.min(contentWidth, parent.width - 80); height: 64
                orientation: ListView.Horizontal; spacing: 6; clip: true
                model: viewer.shots
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: 64; height: 64; color: "transparent"; border.width: 2; border.color: index === viewer.shot ? Theme.accent : "transparent"; radius: 4
                    Image { anchors { fill: parent; margins: 3 } source: page.pics[modelData.id] ? "data:image/jpeg;base64," + page.pics[modelData.id] : ""; fillMode: Image.PreserveAspectCrop; clip: true; opacity: index === viewer.shot ? 1 : 0.55 }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: { viewer.shot = index; viewer.look() } }
                }
            }
        }
    }
}
