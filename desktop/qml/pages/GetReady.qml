import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import NineS

// The "get ready" list of one trip: tick things off, add your own, see what is due now.
Card {
    id: card
    property var trip: null
    property var items: []
    property bool edit: false
    readonly property int done: items.filter(i => i.done).length
    readonly property int days: trip && trip.days_until !== null && trip.days_until !== undefined ? trip.days_until : 9999
    signal changed(var ready)
    onTripChanged: items = trip && trip.todo ? trip.todo : []
    function send(what, text, by) {
        const id = trip.id
        // the tick shows at once; if NineS says no, the list goes back to what it was
        const before = items
        if (what === "tick" || what === "untick") items = items.map(i => i.text === text ? Object.assign({}, i, { done: what === "tick" }) : i)
        Api.call("trip_todo", { id: id, do: what, text: text || "", by: by === undefined ? 1 : by }, d => { if (trip && trip.id === id) items = d.todo; changed(d.ready) }, m => { items = before; wrong(m) })
    }
    signal wrong(string message)

    RowLayout {
        spacing: 16
        Ring { visible: card.items.length > 0; done: card.done; all: card.items.length; size: 58 }
        Heading {
            title: card.items.length === 0 ? "Get ready" : card.done === card.items.length ? "All set" : "Get ready"
            sub: card.items.length === 0 ? "A list to tick off before you leave, made for this destination. Add your own things to it."
                 : card.done === card.items.length ? "Everything on the list is done. Have a good trip!"
                 : Fmt.many(card.items.length - card.done, "thing") + " left" + (card.due > 0 ? ", " + card.due + " due now" : "")
            Btn { visible: card.items.length === 0; kind: "primary"; small: true; text: "Start the list"; glyph: "\uE73A"; enabled: Api.on; onClicked: card.send("start") }
            IconBtn { visible: card.items.length > 0; glyph: card.edit ? "\uE73E" : "\uE70F"; tip: card.edit ? "Done editing" : "Take things off the list"; enabled: Api.on; onClicked: card.edit = !card.edit }
        }
    }
    // What is still to do comes first; the rest folds away.
    property bool all: false
    readonly property var sorted: items.filter(i => !i.done).concat(items.filter(i => i.done))
    readonly property int due: items.filter(i => !i.done && i.by >= days).length
    GridLayout {
        visible: card.items.length > 0
        Layout.fillWidth: true
        columns: card.width > 620 ? 2 : 1
        columnSpacing: 22; rowSpacing: 2
        Repeater {
            model: card.all || card.edit ? card.sorted : card.sorted.slice(0, 6)
            AbstractButton {
                id: line
                required property var modelData
                readonly property bool late: !modelData.done && modelData.by >= card.days
                Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop
                implicitHeight: Math.max(42, words.implicitHeight + 18)
                hoverEnabled: true; enabled: Api.on; focusPolicy: Qt.TabFocus
                checkable: false
                text: modelData.text
                Accessible.role: Accessible.CheckBox
                Accessible.name: modelData.text
                Accessible.checked: modelData.done
                onClicked: card.edit ? card.send("remove", modelData.text) : card.send(modelData.done ? "untick" : "tick", modelData.text)
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                background: Rectangle { radius: 12; color: line.hovered ? Theme.wash(card.edit ? Theme.bad : Theme.accent, 0.1) : "transparent"; border.width: line.visualFocus ? 2 : 0; border.color: Theme.accent }
                contentItem: RowLayout {
                    spacing: 12
                    Item {
                        Layout.leftMargin: 8; Layout.alignment: Qt.AlignVCenter
                        implicitWidth: 22; implicitHeight: 22
                        Rectangle { anchors.fill: parent; radius: 11; color: "transparent"; border.width: 2; border.color: card.edit ? Theme.bad : line.late ? Theme.warn : Theme.wash(Theme.muted, 0.6); visible: !line.modelData.done || card.edit }
                        Rectangle { anchors.fill: parent; radius: 11; visible: !card.edit; scale: line.modelData.done ? 1 : 0; gradient: Gradient { GradientStop { position: 0; color: Theme.accent } GradientStop { position: 1; color: Theme.accent2 } } Behavior on scale { NumberAnimation { duration: Theme.medium; easing.type: Easing.OutBack } } }
                        Icon { anchors.centerIn: parent; visible: line.modelData.done || card.edit; glyph: card.edit ? "\uE711" : "\uE73E"; size: 11; color: card.edit ? Theme.bad : "#ffffff" }
                    }
                    Txt { id: words; text: line.modelData.text; color: line.modelData.done ? Theme.muted : Theme.text; font.strikeout: line.modelData.done; Layout.fillWidth: true; Layout.alignment: Qt.AlignVCenter }
                    Txt { visible: line.late; text: "now"; color: Theme.warn; font.pixelSize: 12; font.weight: Font.DemiBold; Layout.rightMargin: 8 }
                }
            }
        }
    }
    RowLayout {
        visible: card.items.length > 0
        spacing: 8
        Field { id: own; Layout.fillWidth: true; glyph: "\uE710"; placeholderText: "Add something of your own"; enabled: Api.on; onAccepted: if (text.trim()) { card.send("add", text); clear() } }
        Btn { visible: card.items.length > 6 && !card.edit; kind: "ghost"; text: card.all ? "Show less" : "Show all " + card.items.length; onClicked: card.all = !card.all }
        Btn { text: "Add"; enabled: Api.on && own.text.trim() !== ""; onClicked: own.accepted() }
    }
}
