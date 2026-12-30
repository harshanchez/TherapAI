import QtQuick

// Optional drawing of the face points used for the estimate.
Canvas {
    id: outline

    function mappedX(value) {
        const source = therapaiController.emotion_frame_aspect
        const drawn = source > width / height ? height * source : width
        return (width - drawn) / 2 + value * drawn
    }
    function mappedY(value) {
        const source = therapaiController.emotion_frame_aspect
        const drawn = source < width / height ? width / source : height
        return (height - drawn) / 2 + value * drawn
    }

    onPaint: {
        const context = getContext("2d")
        context.clearRect(0, 0, width, height)
        context.lineWidth = 1
        context.globalAlpha = 0.6
        for (const edge of therapaiController.landmark_connections) {
            context.strokeStyle = edge.group === "face" ? Theme.frameLight : Theme.accent
            context.beginPath()
            context.moveTo(mappedX(edge.x1), mappedY(edge.y1))
            context.lineTo(mappedX(edge.x2), mappedY(edge.y2))
            context.stroke()
        }
    }

    Connections {
        target: therapaiController
        enabled: outline.visible
        function onState_changed() { outline.requestPaint() }
    }
}
