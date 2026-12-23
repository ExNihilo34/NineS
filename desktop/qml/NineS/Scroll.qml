import QtQuick
import QtQuick.Controls.Basic
import NineS

Flickable {
    id: flick
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    contentWidth: width
    flickableDirection: Flickable.VerticalFlick
    ScrollBar.vertical: ScrollBar {
        id: bar
        policy: flick.contentHeight > flick.height + 1 ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff
        width: 10
        contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Theme.wash(Theme.muted, bar.pressed ? 0.8 : bar.hovered ? 0.6 : 0.35) }
        background: null
    }
    // Going through a page with Tab: the page follows.
    readonly property Item keyed: Window.activeFocusItem
    onKeyedChanged: {
        let up = keyed
        while (up && up !== contentItem) up = up.parent
        if (!up) return
        const y = keyed.mapToItem(contentItem, 0, 0).y, room = 24
        if (keyed.height > height - 2 * room) return
        const to = y - room < contentY ? y - room : y + keyed.height + room > contentY + height ? y + keyed.height + room - height : contentY
        if (to !== contentY) { glide.to = Math.max(0, Math.min(Math.max(0, contentHeight - height), to)); glide.restart() }
    }
    // Wheel steps that feel like Windows, not like a phone.
    WheelHandler {
        acceptedDevices: PointerDevice.Mouse
        onWheel: e => {
            const top = Math.max(0, flick.contentHeight - flick.height)
            glide.to = Math.max(0, Math.min(top, (glide.running ? glide.to : flick.contentY) - e.angleDelta.y * 0.9))
            glide.restart()
        }
    }
    NumberAnimation { id: glide; target: flick; property: "contentY"; duration: Theme.calm ? 0 : 180; easing.type: Easing.OutCubic }
}
