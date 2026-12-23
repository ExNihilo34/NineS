import QtQuick
import QtQuick.Layouts
import NineS

// What a trip's dates were like in past years: the usual range inside the coldest and hottest, and rainy days out of ten.
Card {
    id: card
    property var usual: null
    readonly property bool there: !!usual && usual.high_f !== undefined
    readonly property bool wide: width > 620
    visible: there
    Heading {
        icon: "\uE9CA"
        title: "What to expect"
        sub: card.there ? "Weather records for these dates, " + card.usual.from + " to " + card.usual.to + ". The forecast follows two weeks before." : ""
    }
    GridLayout {
        Layout.fillWidth: true
        columns: card.wide ? 2 : 1
        columnSpacing: 36
        rowSpacing: 18
        ColumnLayout {
            Layout.fillWidth: true
            Layout.preferredWidth: 3
            spacing: 6
            Txt { text: card.there ? card.usual.high_f + "° by day, " + card.usual.low_f + "° at night" : ""; font.pixelSize: 20; font.weight: Font.DemiBold }
            Item {
                id: band
                Layout.fillWidth: true
                Layout.topMargin: 8
                implicitHeight: 34
                readonly property real cold: card.there ? card.usual.coldest_f : 0
                readonly property real hot: card.there ? Math.max(card.usual.hottest_f, cold + 1) : 1
                function at(f) { return (f - cold) / (hot - cold) * width }
                Accessible.role: Accessible.StaticText
                Accessible.name: card.there ? "From " + cold + "° on the coldest night to " + hot + "° on the hottest day" : ""
                Rectangle { width: parent.width; height: 8; radius: 4; color: Theme.wash(Theme.muted, 0.18) }
                Rectangle {
                    x: card.there ? band.at(card.usual.low_f) : 0
                    width: card.there ? Math.max(8, band.at(card.usual.high_f) - x) : 0
                    height: 8
                    radius: 4
                    gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: Theme.accent } GradientStop { position: 1; color: Theme.gold } }
                }
                Txt { y: 16; text: band.cold + "° coldest"; soft: true; font.pixelSize: 12 }
                Txt { y: 16; anchors.right: parent.right; text: band.hot + "° hottest"; soft: true; font.pixelSize: 12 }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.preferredWidth: 2
            spacing: 10
            Txt { text: !card.there ? "" : card.usual.wet_of_ten === 0 ? "Almost always dry" : card.usual.wet_of_ten >= 9 ? "Rain or snow almost every day" : "Rain or snow on " + card.usual.wet_of_ten + " of 10 days"; font.pixelSize: 15; font.weight: Font.DemiBold; Layout.fillWidth: true; wrapMode: Text.Wrap }
            Row {
                spacing: 7
                Repeater {
                    model: 10
                    Rectangle {
                        required property int index
                        readonly property bool wet: card.there && index < card.usual.wet_of_ten
                        width: 13; height: 13
                        topLeftRadius: 7; bottomLeftRadius: 7; bottomRightRadius: 7; topRightRadius: 1
                        rotation: -45
                        color: wet ? Theme.accent : Theme.wash(Theme.muted, 0.2)
                    }
                }
            }
            Txt { visible: text !== ""; text: card.there ? card.usual.pack : ""; soft: true; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.Wrap }
        }
    }
}
