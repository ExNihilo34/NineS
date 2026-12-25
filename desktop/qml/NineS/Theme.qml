pragma Singleton
import QtQuick

// Every color, size and speed used in NineS lives here.
QtObject {
    property string look: "system"                       // "system", "dark" or "light"
    readonly property bool dark: look === "system" ? Shell.systemDark : look === "dark"

    readonly property color bg: dark ? "#0b1220" : "#f3f6fb"
    readonly property color bgDeep: dark ? "#080d18" : "#e9eef7"
    readonly property color rail: dark ? "#0a101c" : "#eaeff8"
    readonly property color card: dark ? "#131c2e" : "#ffffff"
    readonly property color cardHi: dark ? "#1a2540" : "#f5f8fe"
    readonly property color inset: dark ? "#0e1626" : "#eef2f9"
    readonly property color line: dark ? "#24314a" : "#dbe3f0"
    readonly property color lineSoft: dark ? "#1b2740" : "#e6ecf6"
    readonly property color shine: dark ? "#22ffffff" : "#ffffffff"
    readonly property color text: dark ? "#e8eefb" : "#16213a"
    readonly property color text2: dark ? "#b9c6e0" : "#3d4b68"
    readonly property color muted: dark ? "#8fa0bd" : "#5d6c8a"
    readonly property color accent: dark ? "#6ea8ff" : "#2563eb"
    readonly property color accent2: dark ? "#9b7bff" : "#7c4dff"
    readonly property color accentInk: dark ? "#071022" : "#ffffff"
    readonly property color good: dark ? "#41c98a" : "#0b7343"
    readonly property color warn: dark ? "#e3b341" : "#8a5600"
    readonly property color gold: dark ? "#e3b341" : "#f0a11a"            // for things to look at (stars, the sun), not for text
    readonly property color bad: dark ? "#ff6b6b" : "#c22b2b"
    readonly property color code: dark ? "#1c2740" : "#e8eefa"
    // The ink for a number on a coloured dot: dark on light colours, white on deep ones (the map does the same).
    function ink(c) { const f = v => v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b) > 0.19 ? "#0b1220" : "#ffffff" }
    function wash(c, a) { const k = typeof c === "string" ? Qt.color(c) : c; return Qt.rgba(k.r, k.g, k.b, a) }

    readonly property string display: "Segoe UI Variable Display"
    readonly property string body: "Segoe UI Variable Text"
    readonly property string icons: "Segoe Fluent Icons"

    readonly property int gap: 16
    readonly property int pad: 20
    readonly property int radius: 18
    readonly property int radiusS: 11

    property bool calm: false                            // fewer animations
    readonly property int fast: calm ? 0 : 130
    property int sheets: 0                                  // open dialogs; the page behind goes out of focus
    property real veil: sheets > 0 ? 1 : 0
    Behavior on veil { NumberAnimation { duration: medium; easing.type: Easing.OutCubic } }
    readonly property int medium: calm ? 0 : 240
    readonly property int slow: calm ? 0 : 520
}
