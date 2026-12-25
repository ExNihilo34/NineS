import QtQuick
import QtQuick.Particles
import NineS

// The sky over the map: warm light around sunrise and sunset, and the rain or snow that is falling there now.
// It rests when the window is in the background and with calm motion on.
Item {
    id: sky
    property string condition: ""
    property var sun: null
    property bool awake: true
    property real radius: 26
    readonly property string falling: /snow|flurr|sleet|ice/i.test(condition) ? "snow" : /rain|drizzle|shower|thunder/i.test(condition) ? "rain" : ""
    readonly property bool heavy: /heavy|thunder|storm/i.test(condition)
    readonly property real warm: {                       // 1 at sunrise or sunset, 0 an hour away from it
        Fmt.tick
        if (!sun || !sun.rise) return 0
        const now = Date.now() / 1000
        return Math.max(0, 1 - Math.min(Math.abs(now - sun.rise), Math.abs(now - sun.set)) / 3600)
    }
    readonly property bool moving: visible && awake && !Theme.calm && falling !== ""
    clip: true

    Rectangle {
        anchors.fill: parent
        radius: sky.radius
        opacity: sky.warm
        visible: opacity > 0.01
        gradient: Gradient { GradientStop { position: 0.25; color: "transparent" } GradientStop { position: 0.72; color: Theme.dark ? "#1cff6f91" : "#22ff6f91" } GradientStop { position: 1; color: Theme.dark ? "#52ff9a62" : "#5effa36b" } }
    }
    ParticleSystem { id: air; running: sky.moving; paused: false }
    ImageParticle {
        system: air
        source: Assets + (sky.falling === "snow" ? "flake.png" : "drop.png")
        color: Theme.dark ? "#cfe0ff" : "#4a6fa8"
        alpha: sky.falling === "snow" ? 0.75 : 0.42
        alphaVariation: 0.25
        autoRotation: false
        entryEffect: ImageParticle.Fade
    }
    Emitter {
        system: air
        width: parent.width * 1.1; height: 1; y: -20
        emitRate: sky.falling === "snow" ? 26 : sky.heavy ? 150 : 70
        lifeSpan: sky.falling === "snow" ? 9000 : 1100
        size: sky.falling === "snow" ? 8 : 22; sizeVariation: sky.falling === "snow" ? 5 : 8
        velocity: PointDirection { y: sky.falling === "snow" ? 42 : 380; yVariation: sky.falling === "snow" ? 14 : 80; x: sky.falling === "snow" ? 6 : -22; xVariation: sky.falling === "snow" ? 12 : 4 }
    }
}
