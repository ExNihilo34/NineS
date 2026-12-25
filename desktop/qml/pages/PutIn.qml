import QtQuick
import QtQuick.Layouts
import NineS

// Which day, and when on it? For a place that goes into a trip's plan, and for one that moves to another day.
Sheet {
    id: sheet
    property var app
    property var place: null
    property string trip: ""
    property var days: []
    property string from: ""                              // the day it is on now; empty for a new one
    property string date: ""
    property string when: "afternoon"
    property bool busy: false
    signal done(var got)
    title: from ? "Move it" : "Put it in the plan"
    sub: place ? place.name + (tripName ? "  ·  " + tripName : "") : ""
    property string tripName: ""
    wide: 560

    // For a place anywhere: the coming trip there is looked up. For one of a trip's own places: that trip and day.
    function put(p, id) { ask(p, id ? { id: id } : { lat: p.lat, lon: p.lon }, "", "") }
    function move(p, id, day, kind) { ask(p, { id: id }, day, kind) }
    function ask(p, where, day, kind) {
        Api.call("trip_days", where, d => {
            place = p; trip = d.id; tripName = d.title; days = d.days; from = day
            when = kind === "noon" ? "afternoon" : kind === "night" ? "evening" : kind || "afternoon"
            date = day || (near ? near.date : (d.days.find(x => !x.past) || d.days[0]).date)
            open()
        }, m => app.toast(m, "bad"))
    }
    // The day still to come whose places are closest: going there costs the least time.
    readonly property var near: {
        let best = null
        if (place) days.filter(d => !d.past).forEach(d => d.places.forEach(p => {
            if (p.name === place.name) return
            const far = Fmt.apart(p, place)
            if (!best || far < best.far) best = { date: d.date, label: d.label, far: far, to: p.name }
        }))
        return best && best.far < 25 ? best : null
    }
    readonly property var chosen: days.find(d => d.date === date) || null
    readonly property bool there: !!chosen && !!place && date !== from && chosen.places.some(p => p.name === place.name)
    function go() {
        if (busy || !chosen || there) return
        busy = true
        const what = from ? ["trip_move", { id: trip, date: from, name: place.name, to: date, when: when }]
                          : ["trip_put", { id: trip, date: date, when: when, place: { name: place.name, lat: place.lat, lon: place.lon, category: place.category || "", address: place.address || "" } }]
        Api.call(what[0], what[1], d => { busy = false; close(); done(d) }, m => { busy = false; app.toast(m, "bad") })
    }

    Txt { text: "Day"; font.weight: Font.DemiBold }
    Flow {
        Layout.fillWidth: true
        spacing: 8
        Repeater { model: sheet.days; Chip { required property var modelData; text: modelData.label; on: sheet.date === modelData.date; glyph: sheet.near && sheet.near.date === modelData.date ? "\uE707" : ""; onClicked: sheet.date = modelData.date } }
    }
    Txt {
        Layout.fillWidth: true
        Layout.minimumHeight: 38
        font.pixelSize: 13
        color: sheet.there ? Theme.warn : Theme.text2
        text: !sheet.chosen ? "" : sheet.there ? "It is on that day already."
            : (sheet.near && sheet.near.date === sheet.date ? "The closest day: " + sheet.near.far.toFixed(1) + " miles from " + sheet.near.to + ". " : "")
              + (sheet.chosen.places.length ? "On it now: " + sheet.chosen.places.filter(p => !sheet.place || p.name !== sheet.place.name).map(p => p.name).join(", ") : "Nothing on it yet.")
    }
    Txt { text: "When"; font.weight: Font.DemiBold }
    Segmented { options: [{ key: "morning", label: "Morning" }, { key: "afternoon", label: "Afternoon" }, { key: "evening", label: "Evening" }]; value: sheet.when; onPicked: key => sheet.when = key }
    footer: [ Item { Layout.fillWidth: true }, Btn { text: "Cancel"; onClicked: sheet.close() }, Btn { kind: "primary"; text: sheet.from ? "Move it" : "Put it there"; busy: sheet.busy; enabled: Api.on && !busy && !sheet.there; onClicked: sheet.go() } ]
}
