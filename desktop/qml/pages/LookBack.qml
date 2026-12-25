import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// The journal's third view: where the time went, counted from the saved trail.
Item {
    id: look
    property var app
    property int days: 90
    property var d: null
    property bool mapped: false                          // a map stands beside it: a place is shown there, and numbered like its pin
    property int lit: 0
    signal picked(int i)
    function load() { const asked = days; Api.call("lookback", { days: days }, got => { if (asked === days) d = got }) }
    onVisibleChanged: if (visible) load()
    onDaysChanged: load()
    Component.onCompleted: if (visible) load()

    function date(iso) { const p = iso.split("-"); return new Date(+p[0], +p[1] - 1, +p[2]) }
    function hour(h) { return (h % 12 || 12) + (h < 12 ? " AM" : " PM") }
    readonly property int busiest: d ? d.hours.indexOf(Math.max(...d.hours)) : 0

    readonly property bool beside: days <= 90 && width > 860           // a short calendar leaves room for the records

    component Best: Card {
        visible: !!look.d && !!look.d.best
        Heading { icon: "\uE8F0"; title: "Your biggest day on the ground" }
        Item { Layout.fillHeight: true }
        Stat { value: look.d && look.d.best ? Fmt.miles(look.d.best.miles) + " miles" : ""; label: look.d && look.d.best ? Qt.formatDate(look.date(look.d.best.d), "dddd, MMMM d, yyyy") : "" }
    }
    component Far: Card {
        visible: !!look.d && !!look.d.far
        Heading { icon: "\uE909"; title: "Farthest stop" }
        Item { Layout.fillHeight: true }
        Stat { value: look.d && look.d.far ? Fmt.miles(look.d.far.miles) + " miles away" : ""; label: look.d && look.d.far ? (look.d.far.place.includes(look.d.far.name) ? look.d.far.place : look.d.far.name.includes(look.d.far.place) ? look.d.far.name : look.d.far.name + ", " + look.d.far.place) : "" }
    }
    component Tip: Rectangle {
        id: tip
        property string text
        z: 10
        visible: text !== ""
        width: words.implicitWidth + 20; height: words.implicitHeight + 12
        radius: 9; color: Theme.cardHi; border.color: Theme.line
        Txt { id: words; anchors.centerIn: parent; text: tip.text; font.pixelSize: 12; wrapMode: Text.NoWrap }
    }

    Empty { visible: !!look.d && look.d.tracked === 0; anchors.centerIn: parent; width: 420; glyph: "\uE81D"; title: "Nothing to look back on yet"; text: "This fills up by itself once your phone sends its location." }
    Scroll {
        anchors.fill: parent
        visible: !!look.d && look.d.tracked > 0
        contentHeight: body.implicitHeight + 30
        ColumnLayout {
            id: body
            width: parent.width - 14
            spacing: 16

            Card {
                Layout.fillWidth: true
                RowLayout {
                    spacing: 20
                    Stat { value: look.d ? Fmt.miles(look.d.miles) : ""; label: look.d && look.d.flown ? "miles, plus " + Fmt.miles(look.d.flown) + " flown" : "miles"; size: 34 }
                    Stat { value: look.d ? look.d.tracked + "" : ""; label: look.d ? "days with your phone, of " + look.d.span : ""; size: 34 }
                    Stat { value: look.d ? look.d.stops + "" : ""; label: "stops"; size: 34 }
                    Stat { value: look.d ? look.d.cities + "" : ""; label: look.d ? (look.d.cities === 1 ? "city" : "cities") + " in " + (look.d.countries === 1 ? "one country" : look.d.countries + " countries") : ""; size: 34 }
                    Stat { value: look.d ? look.d.notes + "" : ""; label: "journal entries"; size: 34 }
                }
            }

            RowLayout {
                spacing: 16
                Card {
                    Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
                    Heading { icon: "\uE787"; title: "Miles, day by day"
                        RowLayout {
                            spacing: 5
                            Txt { text: "0"; soft: true; font.pixelSize: 12 }
                            Repeater { model: 5; Rectangle { required property int index; width: 12; height: 12; radius: 3; color: grid.shade(index / 4 * grid.most, true) } }
                            Txt { text: Fmt.miles(grid.most) + " mi"; soft: true; font.pixelSize: 12 }
                        }
                    }
                    Item {
                        id: grid
                        Layout.fillWidth: true
                        readonly property var cells: look.d ? look.d.calendar : []
                        readonly property int lead: cells.length ? look.date(cells[0].d).getDay() : 0
                        readonly property int weeks: Math.ceil((cells.length + lead) / 7)
                        readonly property real box: Math.min(28, (width - 40) / Math.max(1, weeks))
                        // The scale tops out at a big day, not the biggest, so one road trip doesn't turn the rest grey.
                        readonly property real most: { const v = cells.map(c => c.miles).filter(m => m > 0).sort((a, b) => a - b); return v.length ? Math.max(1, v[Math.floor(v.length * 0.9)]) : 1 }
                        function shade(m, seen) { return m <= 0 ? (seen ? Theme.wash(Theme.muted, 0.22) : Theme.lineSoft) : Theme.wash(Theme.accent, 0.28 + 0.72 * Math.min(1, Math.sqrt(m / most))) }
                        Layout.preferredHeight: box * 7 + 22
                        Repeater { model: ["Mon", "Wed", "Fri"]; Txt { required property string modelData; required property int index; y: 20 + (1 + index * 2) * grid.box + (grid.box - height) / 2 - 1; text: modelData; soft: true; font.pixelSize: 11 } }
                        Repeater {
                            model: grid.cells
                            Item {
                                id: cell
                                required property var modelData
                                required property int index
                                readonly property int slot: index + grid.lead
                                readonly property var day: look.date(modelData.d)
                                x: 36 + Math.floor(slot / 7) * grid.box; y: 20 + (slot % 7) * grid.box
                                width: grid.box; height: grid.box
                                Txt { visible: cell.day.getDate() === 1; y: -20 - (cell.slot % 7) * grid.box; text: Qt.formatDate(cell.day, "MMM"); soft: true; font.pixelSize: 11; wrapMode: Text.NoWrap }
                                Rectangle { anchors.fill: parent; anchors.margins: 1.5; radius: 4; color: grid.shade(cell.modelData.miles, cell.modelData.seen); border.width: over.hovered ? 2 : 0; border.color: Theme.text }
                                TapHandler { enabled: cell.modelData.seen || cell.modelData.miles > 0; onTapped: look.app.open("journal", { day: cell.modelData.d }) }
                                HoverHandler { id: over; cursorShape: cell.modelData.seen || cell.modelData.miles > 0 ? Qt.PointingHandCursor : Qt.ArrowCursor; onHoveredChanged: if (hovered) { grid.at = cell } else if (grid.at === cell) grid.at = null }
                            }
                        }
                        property Item at: null
                        Tip {
                            text: grid.at ? Qt.formatDate(grid.at.day, "dddd, MMMM d") + ": " + (grid.at.modelData.miles > 0 ? Fmt.miles(grid.at.modelData.miles) + " miles" : grid.at.modelData.seen ? "stayed put" : "no location that day") + (grid.at.modelData.seen || grid.at.modelData.miles > 0 ? ". Click to read that day." : "") : ""
                            x: grid.at ? Math.max(0, Math.min(grid.width - width, grid.at.x + grid.box / 2 - width / 2)) : 0
                            y: grid.at ? (grid.at.y - height - 6 < -20 ? grid.at.y + grid.box + 6 : grid.at.y - height - 6) : 0
                        }
                    }
                }
                ColumnLayout {
                    visible: look.beside
                    Layout.preferredWidth: 1
                    spacing: 16
                    Best { Layout.fillWidth: true; Layout.fillHeight: true }
                    Far { Layout.fillWidth: true; Layout.fillHeight: true }
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: look.width > 860 ? 2 : 1
                columnSpacing: 16; rowSpacing: 16
                Card {
                    Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
                    Heading { icon: "\uE823"; title: "When you move"; sub: look.d && look.d.miles > 0 ? "Mostly around " + look.hour(look.busiest) + ". Miles by hour of the day." : "Miles by hour of the day." }
                    Item {
                        id: hours
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredHeight: 170
                        readonly property real floor: height - 24
                        readonly property real highest: look.d ? Math.max(0.1, ...look.d.hours) : 1
                        property int at: -1
                        Rectangle { y: hours.floor; width: parent.width; height: 1; color: Theme.line }
                        Repeater {
                            model: 24
                            Item {
                                required property int index
                                readonly property real v: look.d ? look.d.hours[index] : 0
                                x: index * hours.width / 24; width: hours.width / 24; height: hours.floor
                                Rectangle { anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter } width: Math.min(16, parent.width - 3); radius: 4; height: v > 0 ? Math.max(4, (hours.floor - 14) * v / hours.highest) : 0; color: hours.at === index ? Theme.accent2 : Theme.accent; Behavior on height { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
                                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Math.min(4, parent.height); color: parent.color } }
                                Txt { visible: index % 6 === 0; anchors.horizontalCenter: index ? parent.horizontalCenter : undefined; y: hours.floor + 6; text: look.hour(index); soft: true; font.pixelSize: 11; wrapMode: Text.NoWrap }
                                HoverHandler { onHoveredChanged: if (hovered) hours.at = index; else if (hours.at === index) hours.at = -1 }
                            }
                        }
                        Tip { text: hours.at >= 0 ? look.hour(hours.at) + " to " + look.hour((hours.at + 1) % 24) + ": " + Fmt.miles(look.d.hours[hours.at]) + " miles" : ""; x: Math.max(0, Math.min(hours.width - width, (hours.at + 0.5) * hours.width / 24 - width / 2)); y: -14 }
                    }
                }
                Card {
                    Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
                    Heading { icon: "\uE707"; title: "Where your time goes"; sub: "Click one to see it on the map." }
                    Repeater {
                        model: look.d ? look.d.top : []
                        Rectangle {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            Layout.leftMargin: -8; Layout.rightMargin: -8
                            Layout.preferredHeight: 44
                            radius: 11
                            color: look.lit === modelData.id && look.mapped ? Theme.wash(Theme.accent, 0.18) : hot.hovered ? Theme.wash(Theme.accent, 0.1) : "transparent"
                            HoverHandler { id: hot; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: look.mapped ? look.picked(index) : look.app.open("map", { days: 365, stop: modelData.id }) }
                            Txt { x: 8; y: 4; width: parent.width - 190; text: (look.mapped ? (index + 1) + "   " : "") + modelData.name; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                            Txt { anchors { right: parent.right; rightMargin: 8 } y: 5; text: Fmt.lasted(modelData.minutes) + "  ·  " + Fmt.many(modelData.visits, "visit"); soft: true; font.pixelSize: 12; wrapMode: Text.NoWrap }
                            Rectangle { x: 8; y: 31; width: parent.width - 16; height: 5; radius: 3; color: Theme.lineSoft
                                Rectangle { height: 5; radius: 3; width: Math.max(5, parent.width * modelData.minutes / look.d.top[0].minutes); color: Theme.accent2; Behavior on width { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } } } }
                        }
                    }
                    Txt { visible: !!look.d && look.d.top.length === 0; text: "No stops in this time."; soft: true }
                    Item { Layout.fillHeight: true }
                }
            }
            RowLayout {
                visible: !look.beside
                spacing: 16
                Best { Layout.fillWidth: true; Layout.preferredWidth: 1 }
                Far { Layout.fillWidth: true; Layout.preferredWidth: 1 }
            }
        }
    }
    Spinner { visible: !look.d; anchors.centerIn: parent }
}
