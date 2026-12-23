import QtQuick
import NineS

// The picture for a weather description.
Image {
    property string condition
    property bool night: false
    property real size: 40
    readonly property string kind: {
        const c = condition.toLowerCase()
        if (c.includes("thunder")) return "storm"
        if (c.includes("snow")) return "snow"
        if (c.includes("rain") || c.includes("drizzle") || c.includes("shower")) return "rain"
        if (c.includes("fog")) return "fog"
        if (c.includes("overcast")) return "cloud"
        if (c.includes("partly") || c.includes("mixed")) return night ? "partly-night" : "partly"
        return night ? "night" : "sun"
    }
    source: Assets + "weather/" + kind + ".svg"
    width: size; height: size
    sourceSize: Qt.size(size * 2, size * 2)
    fillMode: Image.PreserveAspectFit
    Accessible.role: Accessible.Graphic
    Accessible.name: condition
}
