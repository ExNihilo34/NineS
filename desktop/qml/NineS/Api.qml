pragma Singleton
import QtQuick

// Requests to NineS. Api.call("trips", {}, data => ..., message => ...)
QtObject {
    id: api
    readonly property bool on: Link.state === "on"
    readonly property string state: Link.state
    property var waiting: ({})
    signal problem(string message)

    function call(name, params, done, failed) {
        const id = Link.call(name, JSON.stringify(params || {}))
        waiting[id] = { done: done, failed: failed }
        return id
    }
    function cancel(id) {
        delete waiting[id]
        Link.cancel(id)
    }
    property Connections answers: Connections {
        target: Link
        function onAnswered(id, text) {
            const job = api.waiting[id]
            if (!job) return
            delete api.waiting[id]
            const got = JSON.parse(text)
            if (got.ok) { if (job.done) job.done(got.data, !!got.saved) }
            else if (job.failed) job.failed(got.error)
            else api.problem(got.error)
        }
    }
}
