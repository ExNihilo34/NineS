pragma Singleton
import QtQuick

// Dates, times and amounts in plain words.
QtObject {
    property int tick: 0                                 // changes every 30 s so "5 min ago" stays true
    property Timer clock: Timer { interval: 30000; running: true; repeat: true; onTriggered: parent.tick++ }

    function when(ts) { return new Date(ts * 1000) }
    // `zone` is the place's own ("Europe/Lisbon"): what happened there is told by the clock there.
    function stamp(ts, zone, form) { return zone ? Shell.stamp(zone, ts, form) : Qt.formatDateTime(when(ts), form) }
    function time(ts, zone) { return stamp(ts, zone, "h:mm AP") }
    // The day by the calendar of the place: five past midnight in Lisbon is a new day there, whatever this PC says.
    function day(ts, zone) {
        const at = t => { const p = stamp(t, zone, "yyyy-MM-dd").split("-"); return new Date(+p[0], +p[1] - 1, +p[2]) }
        const d = at(ts), now = at(Date.now() / 1000), days = Math.round((now - d) / 86400000)
        if (days === 0) return "Today"
        if (days === 1) return "Yesterday"
        if (days > 1 && days < 7) return Qt.formatDate(d, "dddd")
        return Qt.formatDate(d, d.getFullYear() === now.getFullYear() ? "MMMM d" : "MMMM d, yyyy")
    }
    function apart(a, b) {
        const r = Math.PI / 180, h = Math.pow(Math.sin((b.lat - a.lat) * r / 2), 2) + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.pow(Math.sin((b.lon - a.lon) * r / 2), 2)
        return 7917.5 * Math.asin(Math.sqrt(h))
    }
    // The stops of a day, in order, as one route in Google Maps (which takes nine stops between the first and the last).
    function route(stops) {
        const at = p => p.lat + "%2C" + p.lon, some = stops.slice(0, 11), all = some.map(at)
        const near = some.every((p, i) => i === 0 || apart(some[i - 1], p) < 1.6)
        return "https://www.google.com/maps/dir/?api=1&origin=" + all[0] + "&destination=" + all[all.length - 1] + (all.length > 2 ? "&waypoints=" + all.slice(1, -1).join("%7C") : "") + (near ? "&travelmode=walking" : "")
    }
    function month(ts, zone) { return stamp(ts, zone, "MMMM yyyy") }
    function ago(ts, tick) {
        const s = Date.now() / 1000 - ts
        if (s < 90) return "just now"
        if (s < 3600) return Math.floor(s / 60) + " min ago"
        if (s < 172800) return Math.floor(s / 3600) + " h ago"
        return Math.floor(s / 86400) + " days ago"
    }
    function lasted(minutes) {
        if (minutes < 60) return Math.max(1, Math.round(minutes)) + " min"
        if (minutes < 2880) { const h = Math.floor(minutes / 60), m = Math.round(minutes % 60); return h < 10 && m ? h + " h " + m + " min" : h + " h" }
        return Math.round(minutes / 1440) + " days"
    }
    function miles(m) { return m >= 100 ? Math.round(m).toLocaleString(Qt.locale("en_US"), "f", 0) : m.toFixed(1) }
    function money(n, digits) { return Number(n).toLocaleString(Qt.locale("en_US"), "f", digits === undefined ? 2 : digits) }
    function many(n, word) { return n + " " + word + (n === 1 ? "" : "s") }
    function localTime(zone, tick) {
        return Shell.timeIn(zone || "")
    }
    function fullDay(iso) { const p = (iso || "").split("-"); return p.length === 3 ? Qt.formatDate(new Date(+p[0], +p[1] - 1, +p[2]), "ddd, MMM d") : "" }
    function weekday(iso, i) {
        if (i === 0) return "Today"
        const p = iso.split("-")
        return Qt.formatDate(new Date(+p[0], +p[1] - 1, +p[2]), "ddd")
    }
    // The hour (0 to 23) where the traveler is, not where this computer stands.
    function hourAt(zone) { const t = Shell.timeIn(zone || ""); return (parseInt(t) % 12) + (/pm/i.test(t) ? 12 : 0) }
    function greeting(zone, tick) {
        const h = hourAt(zone)
        return h < 5 ? "Up late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"
    }
}
