.pragma library
// One box for two jobs. These rules guess whether words name a kind of place to find or are a question for NineS.
// The guess only decides what Enter does: both ways are always shown.

var ASKING = /^(what|what's|whats|where|where's|when|who|why|how|is|are|am|can|could|should|do|does|did|will|would|which|tell|plan|explain|compare|translate|write|give|help|remind|remember|i|i'm|i’m|im|i'll|i've|my|we|we're|let's|hi|hello|hey|thanks|thank)\b/i
var AROUND = /\s+(near me|around me|nearby|close by|close to me|around here|near here|here)$/i

function guess(text) {
    var t = text.trim()
    if (!t) return ""
    return /\?/.test(t) || ASKING.test(t) || t.split(/\s+/).length > 6 ? "ask" : "find"
}

// "ramen in Kyoto" is ramen, over there; "coffee near me" is coffee, right here.
function split(text) {
    var t = text.trim().replace(/[?!.]+$/, "").replace(AROUND, "")
    var m = /^(.+?)\s+(?:in|near|around)\s+(.+)$/i.exec(t)
    if (m && !/^(me|here|by|the area)$/i.test(m[2])) return { what: m[1], place: m[2] }
    return { what: t, place: "" }
}
