pragma Singleton
import QtQuick

// Requests to NineS. Api.call("trips", {}, data => ..., message => ...)
QtObject {
    id: api
    readonly property bool on: Link.state === "on"
    readonly property string state: Link.state
    property var waiting: ({})
    signal problem(string message)

    // Long answers can be read while NineS writes them: writing[name] is the text so far.
    readonly property var written: ["ask", "briefing", "nearby_advice", "trip_plan", "digest", "story", "recap", "prep", "emergency_advice", "hotel_tips"]
    property var writing: ({})

    function call(name, params, done, failed) {
        const live = written.indexOf(name) >= 0, draft = live ? name + "-" + Date.now() : ""
        const id = Link.call(name, JSON.stringify(live ? Object.assign({ draft: draft }, params) : params || {}))
        waiting[id] = { done: done, failed: failed, name: name, draft: draft }
        if (live) { show(name, ""); peek.start() }
        return id
    }
    function cancel(id) {
        const job = waiting[id]
        delete waiting[id]
        if (job && job.draft) { Link.call("stop", JSON.stringify({ id: job.draft })); show(job.name, "") }
        Link.cancel(id)
    }
    function show(name, text) { if ((writing[name] || "") !== text) writing = Object.assign({}, writing, { [name]: text }) }
    property Timer peek: Timer {
        interval: 220; repeat: true
        onTriggered: {
            const jobs = Object.values(api.waiting).filter(j => j.draft && !j.asked)
            if (!Object.values(api.waiting).some(j => j.draft)) { stop(); return }
            jobs.forEach(j => {
                j.asked = true
                api.call("draft", { id: j.draft }, d => { j.asked = false; if (d.text && Object.values(api.waiting).indexOf(j) >= 0) api.show(j.name, d.text) }, () => j.asked = false)
            })
        }
    }
    property Connections answers: Connections {
        target: Link
        function onAnswered(id, text) {
            const job = api.waiting[id]
            if (!job) return
            delete api.waiting[id]
            if (job.draft) api.show(job.name, "")
            const got = JSON.parse(text)
            if (got.ok) { if (job.done) job.done(got.data, !!got.saved) }
            else if (job.failed) job.failed(got.error)
            else api.problem(got.error)
        }
    }
}
