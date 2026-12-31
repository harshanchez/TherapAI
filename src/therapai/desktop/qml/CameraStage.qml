import QtQuick
import QtQuick.Layouts
import QtMultimedia
import TherapAI 1.0

// A large window in front of the valley, flat and still. It shows the camera, or the view
// when the camera is off.
Item {
    id: stage

    objectName: "cameraStage"

    property bool showOutline: false
    property bool showExpression: true
    property bool restartPaused: false
    signal guideRequested()
    readonly property bool on: therapaiController.camera_enabled
    readonly property bool live: on && therapaiController.camera_live
    // Without a graphics card the corners cannot be cut, so the line has to hide them.
    readonly property int edge: Theme.plainGraphics ? 3 : 0
    readonly property int corner: Theme.plainGraphics ? 10 : 28

    function selectedCamera() {
        const wanted = therapaiController.selected_camera_name.toLowerCase()
        for (const camera of devices.videoInputs) {
            if (camera.description.toLowerCase() === wanted)
                return camera
        }
        return devices.defaultVideoInput
    }

    function publishCameras() {
        const choices = []
        for (const camera of devices.videoInputs)
            choices.push({ "id": String(camera.id), "name": camera.description })
        therapaiController.sync_qt_camera_devices(choices)
    }

    MediaDevices {
        id: devices
        Component.onCompleted: Qt.callLater(stage.publishCameras)
        onVideoInputsChanged: stage.publishCameras()
    }

    CaptureSession {
        camera: Camera {
            cameraDevice: stage.selectedCamera()
            active: therapaiController.qt_camera_enabled && !stage.restartPaused
            onErrorOccurred: (error, errorString) => therapaiController.report_qt_camera_error(errorString)
        }
        videoOutput: cameraPreview
    }

    Timer {
        id: restart
        interval: 450
        onTriggered: stage.restartPaused = false
    }
    Connections {
        target: therapaiController
        function onCamera_restart_requested() {
            stage.restartPaused = true
            restart.restart()
        }
    }
    Timer {
        interval: 1500
        repeat: true
        running: stage.live
                 && therapaiController.camera_mode === "shared"
                 && therapaiController.shared_preview_backend === "video_sink"
                 && !therapaiController.preview_probe_complete
        onTriggered: cameraPreview.grabToImage(
            result => therapaiController.inspect_preview_image(result.image), Qt.size(64, 36))
    }

    BorderImage {
        visible: stage.on // It is solid in the middle, so it would darken the open window.
        anchors.fill: parent
        anchors.margins: -64
        anchors.topMargin: -34
        anchors.bottomMargin: -96
        source: "world/shadow.png"
        border { left: 118; right: 118; top: 118; bottom: 118 }
    }
    Item {
        id: glass
        anchors.fill: parent
        anchors.margins: stage.edge
        layer.enabled: stage.on && !Theme.plainGraphics
        layer.effect: ShaderEffect {
            property size size: Qt.size(width, height)
            property real radius: stage.corner
            fragmentShader: "shaders/rounded.frag.qsb"
        }

        Rectangle {
            anchors.fill: parent
            visible: stage.on
            color: Theme.background
        }
        // People expect to see themselves as in a mirror. Only the picture is turned around:
        // the expression model still gets it the way the camera sees it.
        Item {
            id: mirror
            anchors.fill: parent
            transform: Scale { origin.x: mirror.width / 2; xScale: -1 }

            VideoOutput {
                id: cameraPreview
                objectName: "cameraPreview"
                anchors.fill: parent
                visible: stage.on && (therapaiController.camera_mode !== "shared"
                                      || therapaiController.shared_preview_backend === "video_sink")
                fillMode: VideoOutput.PreserveAspectCrop
                Component.onCompleted: videoSink.objectName = "cameraVideoSink"
            }
            SharedCameraView {
                objectName: "sharedCameraPreview"
                anchors.fill: parent
                visible: stage.on && therapaiController.camera_mode === "shared"
                         && therapaiController.shared_preview_backend === "painted"
            }
            FaceOutline {
                objectName: "faceOutline"
                anchors.fill: parent
                visible: stage.live && stage.showOutline
            }
        }
    }

    Rectangle {
        objectName: "cameraEdge"
        anchors.fill: parent
        visible: stage.on
        radius: stage.corner
        antialiasing: true
        color: "transparent"
        border.width: Theme.plainGraphics ? stage.edge : 1
        border.color: Theme.plainGraphics ? Theme.frameLight : "#3dffffff"
    }

    AppText {
        anchors.centerIn: parent
        width: Math.min(420, parent.width - 80)
        visible: stage.on && !stage.live
        horizontalAlignment: Text.AlignHCenter
        text: therapaiController.camera_status
    }

    GlassPanel {
        anchors { top: parent.top; right: parent.right; margins: 18 }
        casting: false
        overCamera: stage.on
        radius: height / 2
        width: controls.implicitWidth + 32
        height: controls.implicitHeight + 16

        RowLayout {
            id: controls
            anchors.centerIn: parent
            spacing: 18

            AppText {
                visible: !stage.on
                Layout.fillWidth: false
                lineHeight: 1
                text: "Camera is off"
            }
            AppComboBox {
                visible: stage.on && therapaiController.camera_devices.length > 1
                Layout.preferredWidth: 190
                Accessible.name: "Camera"
                model: therapaiController.camera_devices
                textRole: "name"
                valueRole: "id"
                currentIndex: therapaiController.selected_camera_index
                onActivated: therapaiController.select_camera(String(currentValue))
            }
            AppButton {
                visible: stage.on && !stage.live
                kind: "link"
                text: "Try again"
                Accessible.name: "Try the camera again"
                onClicked: therapaiController.retry_camera()
            }
            AppButton {
                kind: "link"
                text: stage.on ? "Turn camera off" : "Turn camera on"
                onClicked: therapaiController.set_camera_enabled(!stage.on)
            }
        }
    }

    ExpressionNote {
        objectName: "expressionNote"
        visible: stage.live && stage.showExpression
        anchors { left: parent.left; bottom: parent.bottom; margins: 18 }
        width: Math.min(270, stage.width / 2 - 112)
        onGuideRequested: stage.guideRequested()
    }
}
