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
    function day(ts) {
        const d = when(ts), now = new Date()
        const days = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate())
                                 - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000)
        if (days === 0) return "Today"
        if (days === 1) return "Yesterday"
        if (days > 1 && days < 7) return Qt.formatDate(d, "dddd")
        return Qt.formatDate(d, d.getFullYear() === now.getFullYear() ? "MMMM d" : "MMMM d, yyyy")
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
