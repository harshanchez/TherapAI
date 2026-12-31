pragma Singleton

import QtQuick

QtObject {
    function handle(area, event) {
        const lowest = Math.max(area.originY, area.originY + area.contentHeight - area.height)
        const steps = {
            [Qt.Key_Up]: -48, [Qt.Key_Down]: 48,
            [Qt.Key_PageUp]: 48 - area.height, [Qt.Key_PageDown]: area.height - 48,
            [Qt.Key_Home]: -area.contentHeight, [Qt.Key_End]: area.contentHeight
        }
        if (steps[event.key] === undefined)
            return
        area.contentY = Math.max(area.originY, Math.min(lowest, area.contentY + steps[event.key]))
        event.accepted = true
    }

    // Keyboard users must see the control they tab to, even in a scrolling area, or in one
    // inside another: a text box scrolls by itself within a page that scrolls.
    function reveal(item) {
        for (let area = item ? item.parent : null; area; area = area.parent)
            if (area instanceof Flickable && !(area instanceof ListView) && area.height > 0)
                show(item, area)
    }

    function show(item, area) {
        const top = item.mapToItem(area.contentItem, 0, 0).y
        const bottom = top + item.height
        if (top - 12 < area.contentY)
            area.contentY = Math.max(0, top - 12)
        else if (bottom + 12 > area.contentY + area.height)
            area.contentY = Math.max(0, Math.min(area.contentHeight - area.height, bottom + 12 - area.height))
    }
}
