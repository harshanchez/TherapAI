pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia
import QtCore
import TherapAI 1.0

ApplicationWindow {
    id: root
    width: 1440
    height: 900
    minimumWidth: 1120
    minimumHeight: 720
    visible: true
    title: "TherapAI"
    color: "#070d14"

    property int currentPage: 0
    property color canvas: "#070d14"
    property color rail: "#0b141e"
    property color card: "#101d2a"
    property color raised: "#142638"
    property color stroke: "#294255"
    property color ink: "#f2f8fb"
    property color muted: "#92a6b8"
    property color mint: "#65dbc7"
    property color blue: "#73adff"
    property color danger: "#ee8e9d"
    property bool voiceRecordingRequested: false
    property bool qtCameraRestartPaused: false
    property string pendingVoicePath: ""
    property int sessionSeconds: 0
    property string selectedScene: "None"
    property color sceneAccent: selectedScene === "Quiet focus" ? "#73adff"
                                      : selectedScene === "Soft evening" ? "#b28cff"
                                      : selectedScene === "Gentle reset" ? "#65dbc7"
                                      : "#294255"

    function sessionClock() {
        var minutes = Math.floor(sessionSeconds / 60)
        var seconds = sessionSeconds % 60
        return (minutes < 10 ? "0" : "") + minutes + ":" + (seconds < 10 ? "0" : "") + seconds
    }

    function chooseScene(name) {
        selectedScene = name
        therapaiController.preview_room_scene(name)
    }

    function selectedQtCamera() {
        var cameras = mediaDevices.videoInputs
        var selectedName = therapaiController.selected_camera_name.toLowerCase()
        for (var i = 0; i < cameras.length; i++) {
            if (cameras[i].description.toLowerCase() === selectedName)
                return cameras[i]
        }
        return mediaDevices.defaultVideoInput
    }

    function publishQtCameras() {
        var cameras = mediaDevices.videoInputs
        var choices = []
        for (var i = 0; i < cameras.length; i++) {
            choices.push({"id": String(cameras[i].id), "name": cameras[i].description})
        }
        therapaiController.sync_qt_camera_devices(choices)
    }

    Timer {
        interval: 1000
        repeat: true
        running: therapaiController.age_confirmed
        onTriggered: root.sessionSeconds += 1
    }

    Timer {
        id: previewIntegrityTimer
        interval: 1500
        repeat: true
        running: therapaiController.camera_live
                 && therapaiController.camera_mode === "shared"
                 && therapaiController.shared_preview_backend === "video_sink"
                 && !therapaiController.preview_probe_complete
        onTriggered: {
            cameraPreview.grabToImage(function(result) {
                therapaiController.inspect_preview_image(result.image)
            }, Qt.size(64, 36))
        }
    }

    MediaDevices {
        id: mediaDevices
        Component.onCompleted: Qt.callLater(root.publishQtCameras)
        onVideoInputsChanged: root.publishQtCameras()
    }

    AudioInput {
        id: microphone
        device: mediaDevices.defaultAudioInput
    }

    MediaRecorder {
        id: voiceRecorder
        outputLocation: ""
        mediaFormat.fileFormat: MediaFormat.Wave
        onRecorderStateChanged: {
            if (recorderState === MediaRecorder.StoppedState && !root.voiceRecordingRequested && root.pendingVoicePath !== "") {
                voiceFinalizeTimer.start()
            }
        }
        onErrorOccurred: {
            if (errorString.length > 0) {
                therapaiController.voice_recording_error(errorString)
            }
        }
    }

    Timer {
        id: voiceFinalizeTimer
        interval: 180
        repeat: false
        onTriggered: {
            // actualLocation is a string on some Qt multimedia backends, not a QUrl.
            // The requested output path is stable and is the path the transcriber needs.
            var finishedPath = root.pendingVoicePath || String(voiceRecorder.actualLocation)
            root.pendingVoicePath = ""
            therapaiController.finish_voice_recording(finishedPath)
        }
    }

    CaptureSession {
        id: cameraSession
        camera: Camera {
            id: liveCamera
            cameraDevice: root.selectedQtCamera()
            active: therapaiController.qt_camera_enabled && !root.qtCameraRestartPaused
            onErrorOccurred: function(error, errorString) {
                therapaiController.report_qt_camera_error(errorString)
            }
        }
        videoOutput: cameraPreview
    }

    Timer {
        id: cameraRestartTimer
        interval: 450
        repeat: false
        onTriggered: root.qtCameraRestartPaused = false
    }

    Connections {
        target: therapaiController
        function onCamera_restart_requested() {
            root.qtCameraRestartPaused = true
            cameraRestartTimer.restart()
        }
    }

    // Keep the recorder audio-only. Sharing the camera session makes Qt select
    // an MP4 video encoder and can prevent a .m4a voice file from finalizing.
    CaptureSession {
        id: audioSession
        audioInput: microphone
        recorder: voiceRecorder
    }

    component TitleText: Label {
        color: root.ink
        font.pixelSize: 27
        font.weight: Font.DemiBold
    }

    component BodyText: Label {
        color: root.muted
        font.pixelSize: 14
        wrapMode: Text.WordWrap
    }

    component PrimaryButton: Button {
        id: button
        padding: 12
        font.weight: Font.DemiBold
        hoverEnabled: true
        scale: down ? 0.98 : (hovered ? 1.015 : 1)
        Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
        background: Rectangle {
            radius: 10
            color: button.enabled ? (button.down ? "#45bba9" : (button.hovered ? "#79ead6" : root.mint)) : root.stroke
            Behavior on color { ColorAnimation { duration: 140 } }
        }
        contentItem: Text {
            text: button.text
            color: "#061512"
            font: button.font
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }

    component GhostButton: Button {
        id: button
        padding: 11
        font.weight: Font.DemiBold
        hoverEnabled: true
        scale: down ? 0.98 : (hovered ? 1.01 : 1)
        Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
        background: Rectangle {
            radius: 10
            color: button.down ? "#203449" : (button.hovered ? "#193044" : root.raised)
            border.color: button.hovered ? root.blue : root.stroke
            border.width: 1
            Behavior on color { ColorAnimation { duration: 140 } }
            Behavior on border.color { ColorAnimation { duration: 140 } }
        }
        contentItem: Text {
            text: button.text
            color: root.ink
            font: button.font
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }

    component NavButton: Button {
        id: nav
        required property string label
        required property int page
        property string glyph: ""
        Layout.fillWidth: true
        text: label
        checkable: true
        checked: root.currentPage === page
        padding: 12
        hoverEnabled: true
        onClicked: root.currentPage = page
        background: Rectangle {
            radius: 10
            color: nav.checked ? "#203549" : (nav.hovered ? "#142536" : "transparent")
            border.color: nav.checked ? "#315a70" : "transparent"
            border.width: 1
            Behavior on color { ColorAnimation { duration: 150 } }
            Rectangle {
                width: 3
                height: nav.checked ? parent.height - 18 : 0
                radius: 2
                color: root.mint
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                Behavior on height { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
            }
        }
        contentItem: Row {
            spacing: 10
            leftPadding: 4
            Text { text: nav.glyph; color: nav.checked ? root.mint : root.blue; font.pixelSize: 14; width: 18; verticalAlignment: Text.AlignVCenter }
            Text {
                text: nav.text
                color: nav.checked ? root.mint : root.muted
                font.pixelSize: 15
                font.weight: nav.checked ? Font.DemiBold : Font.Normal
                verticalAlignment: Text.AlignVCenter
                Behavior on color { ColorAnimation { duration: 150 } }
            }
        }
    }

    component MetricSlider: ColumnLayout {
        id: metric
        required property string label
        property color accent: root.mint
        property int value: Math.round(metricSlider.value)
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Label { text: metric.label; color: root.muted; font.pixelSize: 12 }
            Item { Layout.fillWidth: true }
            Rectangle {
                Layout.preferredWidth: 32; Layout.preferredHeight: 26; radius: 9
                color: Qt.rgba(metric.accent.r, metric.accent.g, metric.accent.b, 0.14)
                Label { anchors.centerIn: parent; text: metric.value; color: metric.accent; font.weight: Font.Bold }
            }
        }
        Slider {
            id: metricSlider
            Layout.fillWidth: true
            from: 1; to: 5; stepSize: 1; value: 3; snapMode: Slider.SnapAlways
            background: Rectangle {
                x: metricSlider.leftPadding
                y: metricSlider.topPadding + metricSlider.availableHeight / 2 - height / 2
                width: metricSlider.availableWidth; height: 5; radius: 3; color: root.stroke
                Rectangle { width: metricSlider.visualPosition * parent.width; height: parent.height; radius: 3; color: metric.accent; Behavior on width { NumberAnimation { duration: 120 } } }
            }
            handle: Rectangle {
                x: metricSlider.leftPadding + metricSlider.visualPosition * (metricSlider.availableWidth - width)
                y: metricSlider.topPadding + metricSlider.availableHeight / 2 - height / 2
                width: 20; height: 20; radius: 10; color: root.ink; border.color: metric.accent; border.width: 4
                scale: metricSlider.pressed ? 1.18 : 1
                Behavior on scale { NumberAnimation { duration: 120 } }
            }
        }
    }

    Dialog {
        id: deleteDialog
        anchors.centerIn: parent
        width: 420
        modal: true
        title: "Delete local data?"
        standardButtons: Dialog.Cancel | Dialog.Ok
        onAccepted: therapaiController.delete_all_data()
        background: Rectangle { color: root.card; radius: 14; border.color: root.stroke; border.width: 1 }
        header: Label { text: deleteDialog.title; color: root.ink; font.pixelSize: 18; font.weight: Font.DemiBold; padding: 20 }
        contentItem: Label {
            text: "This permanently removes local check-ins and retained conversations. It cannot be undone."
            color: root.muted
            wrapMode: Text.WordWrap
            padding: 20
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 258
            color: root.rail
            border.color: root.stroke
            border.width: 1

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 22
                spacing: 14

                ColumnLayout {
                    spacing: 3
                    Label { text: "TherapAI"; color: root.ink; font.pixelSize: 29; font.weight: Font.Bold }
                    Label { text: "PRIVATE WELLBEING SPACE"; color: root.mint; font.pixelSize: 10; font.letterSpacing: 1.6 }
                }

                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: root.stroke; Layout.topMargin: 8; Layout.bottomMargin: 8 }
                NavButton { label: "Live conversation"; glyph: "●"; page: 0 }
                NavButton { label: "Daily check-in"; glyph: "◇"; page: 1 }
                NavButton { label: "Insights"; glyph: "⌁"; page: 2 }
                NavButton { label: "Environment"; glyph: "◌"; page: 3 }
                NavButton { label: "Chat model & privacy"; glyph: "⌘"; page: 4 }

                Item { Layout.fillHeight: true }

                Rectangle {
                    Layout.fillWidth: true
                    radius: 12
                    color: root.card
                    border.color: liveCamera.active ? "#27594f" : root.stroke
                    border.width: 1
                    implicitHeight: 122
                    Behavior on border.color { ColorAnimation { duration: 250 } }
                    Column {
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 7
                        Row {
                            spacing: 8
                            Rectangle {
                                width: 8; height: 8; radius: 4; color: liveCamera.active ? root.mint : root.danger
                                SequentialAnimation on opacity { loops: Animation.Infinite; running: liveCamera.active; NumberAnimation { to: 0.35; duration: 850 } NumberAnimation { to: 1; duration: 850 } }
                            }
                            Label { text: "Live setup"; color: root.ink; font.weight: Font.DemiBold }
                        }
                        Label { text: liveCamera.active ? "Camera preview active" : "Camera unavailable"; color: liveCamera.active ? root.mint : root.danger; font.pixelSize: 12 }
                        Label { text: root.voiceRecordingRequested ? "Voice recording active" : "Voice controls ready"; color: root.voiceRecordingRequested ? root.blue : root.muted; font.pixelSize: 12 }
                        Label { text: therapaiController.provider_label; color: root.muted; font.pixelSize: 11; width: parent.width; elide: Text.ElideRight }
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#09131d" }
                GradientStop { position: 0.55; color: "#070d14" }
                GradientStop { position: 1.0; color: "#0b1119" }
            }

            Rectangle {
                width: 430; height: 430; radius: 215
                x: parent.width - 330; y: -190
                color: "#142d42"
                SequentialAnimation on opacity { loops: Animation.Infinite; NumberAnimation { from: 0.14; to: 0.24; duration: 4200; easing.type: Easing.InOutSine } NumberAnimation { to: 0.11; duration: 4200; easing.type: Easing.InOutSine } }
                SequentialAnimation on scale { loops: Animation.Infinite; NumberAnimation { to: 1.08; duration: 5200; easing.type: Easing.InOutSine } NumberAnimation { to: 0.96; duration: 5200; easing.type: Easing.InOutSine } }
            }
            Rectangle {
                width: 320; height: 320; radius: 160
                y: parent.height - 190
                color: "#123a36"; opacity: 0.09
                SequentialAnimation on x { loops: Animation.Infinite; NumberAnimation { from: 120; to: 180; duration: 7000; easing.type: Easing.InOutSine } NumberAnimation { to: 120; duration: 7000; easing.type: Easing.InOutSine } }
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 28
                spacing: 18

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 56
                    radius: 16
                    color: "#102421"
                    border.color: "#22645b"
                    border.width: 1
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 16
                        anchors.rightMargin: 16
                        spacing: 10
                        Item {
                            Layout.preferredWidth: 16; Layout.preferredHeight: 16
                            Rectangle { anchors.centerIn: parent; width: 9; height: 9; radius: 5; color: root.mint }
                            Rectangle {
                                anchors.centerIn: parent; width: 9; height: 9; radius: 5; color: "transparent"; border.color: root.mint; border.width: 1
                                SequentialAnimation on scale { loops: Animation.Infinite; NumberAnimation { from: 1; to: 1.8; duration: 1100; easing.type: Easing.OutCubic } PauseAnimation { duration: 450 } }
                                SequentialAnimation on opacity { loops: Animation.Infinite; NumberAnimation { from: 0.75; to: 0; duration: 1100 } PauseAnimation { duration: 450 } }
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Label { text: "LIVE SESSION"; color: root.mint; font.pixelSize: 9; font.weight: Font.Bold; font.letterSpacing: 1.2 }
                            Label { Layout.fillWidth: true; text: therapaiController.status; color: root.ink; elide: Text.ElideRight; font.pixelSize: 12 }
                        }
                        Rectangle {
                            visible: therapaiController.age_confirmed
                            Layout.preferredWidth: 70; Layout.preferredHeight: 30; radius: 10; color: root.raised; border.color: root.stroke
                            Label { anchors.centerIn: parent; text: root.sessionClock(); color: root.blue; font.pixelSize: 11; font.family: "Consolas" }
                        }
                        CheckBox {
                            id: ageGate
                            text: "I am 18+"
                            checked: therapaiController.age_confirmed
                            onToggled: therapaiController.set_age_confirmed(checked)
                            contentItem: Text { text: ageGate.text; color: root.muted; leftPadding: ageGate.indicator.width + ageGate.spacing; verticalAlignment: Text.AlignVCenter }
                        }
                    }
                }

                StackLayout {
                    id: pageStack
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: root.currentPage
                    onCurrentIndexChanged: pageEnter.restart()
                    ParallelAnimation {
                        id: pageEnter
                        NumberAnimation { target: pageStack; property: "opacity"; from: 0.25; to: 1; duration: 220; easing.type: Easing.OutCubic }
                        NumberAnimation { target: pageStack; property: "scale"; from: 0.992; to: 1; duration: 240; easing.type: Easing.OutCubic }
                    }

                    Item {
                        RowLayout {
                            anchors.fill: parent
                            spacing: 20

                            Rectangle {
                                Layout.preferredWidth: 365
                                Layout.fillHeight: true
                                radius: 20
                                color: root.card
                                border.color: root.stroke
                                border.width: 1
                                clip: true

                                ColumnLayout {
                                    anchors.fill: parent
                                    spacing: 0
                                    Item {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 280
                                        VideoOutput {
                                            id: cameraPreview
                                            objectName: "cameraPreview"
                                            anchors.fill: parent
                                            visible: therapaiController.camera_mode !== "shared"
                                                     || therapaiController.shared_preview_backend === "video_sink"
                                            fillMode: VideoOutput.PreserveAspectCrop
                                            Component.onCompleted: videoSink.objectName = "cameraVideoSink"
                                        }
                                        SharedCameraView {
                                            id: sharedCameraPreview
                                            objectName: "sharedCameraPreview"
                                            anchors.fill: parent
                                            visible: therapaiController.camera_mode === "shared"
                                                     && therapaiController.shared_preview_backend === "painted"
                                        }
                                        Rectangle {
                                            id: cameraScan
                                            visible: therapaiController.camera_live
                                            width: parent.width - 34; height: 1
                                            x: 17; y: 22
                                            color: root.mint; opacity: 0.35
                                            SequentialAnimation on y {
                                                loops: Animation.Infinite
                                                running: cameraScan.visible
                                                NumberAnimation { from: 22; to: cameraPreview.height - 22; duration: 3600; easing.type: Easing.InOutSine }
                                                NumberAnimation { from: cameraPreview.height - 22; to: 22; duration: 3600; easing.type: Easing.InOutSine }
                                            }
                                        }
                                        Canvas {
                                            id: landmarkOverlay
                                            anchors.fill: parent
                                            visible: therapaiController.landmark_overlay.length > 0
                                            function mappedX(normalizedX) {
                                                var sourceAspect = therapaiController.emotion_frame_aspect
                                                var viewAspect = width / height
                                                if (sourceAspect > viewAspect) {
                                                    var renderedWidth = height * sourceAspect
                                                    return (width - renderedWidth) / 2 + normalizedX * renderedWidth
                                                }
                                                return normalizedX * width
                                            }
                                            function mappedY(normalizedY) {
                                                var sourceAspect = therapaiController.emotion_frame_aspect
                                                var viewAspect = width / height
                                                if (sourceAspect < viewAspect) {
                                                    var renderedHeight = width / sourceAspect
                                                    return (height - renderedHeight) / 2 + normalizedY * renderedHeight
                                                }
                                                return normalizedY * height
                                            }
                                            onPaint: {
                                                var context = getContext("2d")
                                                context.clearRect(0, 0, width, height)
                                                var points = therapaiController.landmark_overlay
                                                if (points.length === 0)
                                                    return
                                                context.lineWidth = 1
                                                context.globalAlpha = 0.70
                                                var connections = therapaiController.landmark_connections
                                                for (var i = 0; i < connections.length; i++) {
                                                    var edge = connections[i]
                                                    context.strokeStyle = edge.group === "face" ? "#65dbc7" : "#73adff"
                                                    context.beginPath()
                                                    context.moveTo(mappedX(edge.x1), mappedY(edge.y1))
                                                    context.lineTo(mappedX(edge.x2), mappedY(edge.y2))
                                                    context.stroke()
                                                }
                                                context.globalAlpha = 1.0
                                            }
                                        }
                                        Connections {
                                            target: therapaiController
                                            function onState_changed() { landmarkOverlay.requestPaint() }
                                        }
                                        Rectangle { anchors.fill: parent; color: "#091018"; opacity: therapaiController.camera_live ? 0 : 0.72 }
                                        Label {
                                            anchors.centerIn: parent
                                            width: parent.width - 54
                                            visible: !therapaiController.camera_live
                                            text: therapaiController.camera_status
                                            color: root.muted
                                            horizontalAlignment: Text.AlignHCenter
                                            wrapMode: Text.WordWrap
                                        }
                                        Rectangle {
                                            anchors.left: parent.left
                                            anchors.top: parent.top
                                            anchors.margins: 14
                                            radius: 12
                                            color: "#0e221f"
                                            border.color: "#237266"
                                            border.width: 1
                                            width: 130
                                            height: 30
                                            Row {
                                                anchors.centerIn: parent
                                                spacing: 7
                                                Rectangle {
                                                    width: 7; height: 7; radius: 4; color: root.mint
                                                    SequentialAnimation on opacity { loops: Animation.Infinite; NumberAnimation { to: 0.3; duration: 700 } NumberAnimation { to: 1; duration: 700 } }
                                                }
                                                Label {
                                                    text: therapaiController.camera_live
                                                          ? (therapaiController.camera_mode === "shared" ? "SHARED CAMERA" : "CAMERA LIVE")
                                                          : "CONNECTING"
                                                    color: root.ink
                                                    font.pixelSize: 10
                                                    font.weight: Font.DemiBold
                                                }
                                            }
                                        }
                                        ComboBox {
                                            id: cameraPicker
                                            anchors.left: parent.left
                                            anchors.bottom: parent.bottom
                                            anchors.margins: 14
                                            width: Math.min(236, parent.width - 28)
                                            height: 34
                                            visible: therapaiController.camera_devices.length > 0
                                            model: therapaiController.camera_devices
                                            textRole: "name"
                                            valueRole: "id"
                                            currentIndex: therapaiController.selected_camera_index
                                            onActivated: therapaiController.select_camera(String(currentValue))
                                            contentItem: Text {
                                                leftPadding: 11
                                                rightPadding: 28
                                                text: cameraPicker.displayText
                                                color: root.ink
                                                font.pixelSize: 11
                                                verticalAlignment: Text.AlignVCenter
                                                elide: Text.ElideRight
                                            }
                                            background: Rectangle {
                                                radius: 9
                                                color: "#d9101d2a"
                                                border.color: cameraPicker.activeFocus ? root.mint : root.stroke
                                                border.width: cameraPicker.activeFocus ? 2 : 1
                                            }
                                        }
                                    }

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        Layout.margins: 18
                                        spacing: 14
                                        Label { text: "Voice space"; color: root.ink; font.pixelSize: 20; font.weight: Font.DemiBold }
                                        BodyText { Layout.fillWidth: true; text: therapaiController.voice_status }
                                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: root.stroke }
                                        Rectangle {
                                            id: voiceButton
                                            Layout.fillWidth: true
                                            implicitHeight: 74
                                            opacity: therapaiController.age_confirmed && !therapaiController.is_thinking ? 1 : 0.55
                                            radius: 14
                                            color: root.voiceRecordingRequested ? "#234456" : (voiceMouse.containsMouse ? "#1d3d4e" : "#183343")
                                            border.color: root.voiceRecordingRequested ? root.mint : (voiceMouse.containsMouse ? root.blue : root.stroke)
                                            border.width: 1
                                            Behavior on color { ColorAnimation { duration: 160 } }
                                            Behavior on border.color { ColorAnimation { duration: 160 } }
                                            Row {
                                                anchors.centerIn: parent
                                                spacing: 12
                                                Row {
                                                    spacing: 3
                                                    Repeater {
                                                        model: 4
                                                        Rectangle {
                                                            id: voiceBar
                                                            required property int index
                                                            width: 3; height: 7; radius: 2; color: root.voiceRecordingRequested ? root.mint : root.blue
                                                            anchors.verticalCenter: parent.verticalCenter
                                                            SequentialAnimation on height {
                                                                running: root.voiceRecordingRequested
                                                                loops: Animation.Infinite
                                                                NumberAnimation { from: 7; to: 23; duration: 320 + voiceBar.index * 55; easing.type: Easing.InOutSine }
                                                                NumberAnimation { from: 23; to: 7; duration: 320 + voiceBar.index * 55; easing.type: Easing.InOutSine }
                                                            }
                                                        }
                                                    }
                                                }
                                                Label { text: root.voiceRecordingRequested ? "Stop & send voice chat" : "Start voice chat"; color: root.ink; font.weight: Font.DemiBold }
                                            }
                                            MouseArea {
                                                id: voiceMouse
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                enabled: therapaiController.age_confirmed && !therapaiController.is_thinking
                                                onClicked: {
                                                    if (!root.voiceRecordingRequested) {
                                                        root.pendingVoicePath = StandardPaths.writableLocation(StandardPaths.TempLocation) + "/therapai-voice-" + Date.now() + ".wav"
                                                        voiceRecorder.outputLocation = root.pendingVoicePath
                                                        root.voiceRecordingRequested = true
                                                        // Stop assistant speech before the microphone begins capturing.
                                                        therapaiController.set_voice_active(true)
                                                        voiceRecorder.record()
                                                    } else {
                                                        root.voiceRecordingRequested = false
                                                        voiceRecorder.stop()
                                                        therapaiController.set_voice_active(false)
                                                    }
                                                }
                                            }
                                        }
                                        Label { text: "Mic: " + (microphone.device.description || "system default"); color: root.muted; font.pixelSize: 12; elide: Text.ElideRight; Layout.fillWidth: true }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 8
                                            Label {
                                                Layout.fillWidth: true
                                                text: therapaiController.camera_status
                                                color: therapaiController.camera_live ? root.mint : root.muted
                                                font.pixelSize: 11
                                                elide: Text.ElideRight
                                            }
                                            Button {
                                                id: cameraRetryButton
                                                text: "Retry"
                                                padding: 5
                                                onClicked: therapaiController.retry_camera()
                                                contentItem: Text { text: cameraRetryButton.text; color: root.blue; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                                background: Rectangle { color: "transparent"; border.color: root.stroke; border.width: 1; radius: 8 }
                                            }
                                        }
                                        Rectangle {
                                            Layout.fillWidth: true
                                            implicitHeight: therapaiController.emotion_can_correct
                                                            ? 176
                                                            : ((therapaiController.emotion_dimensions_summary.length > 0 ? 110 : 92)
                                                               + (therapaiController.emotion_feedback_status.length > 0 ? 24 : 0))
                                            radius: 12
                                            color: root.raised
                                            border.color: root.stroke
                                            border.width: 1
                                            ColumnLayout {
                                                anchors.fill: parent
                                                anchors.margins: 12
                                                spacing: 3
                                                Label { text: "CURRENT EXPRESSION"; color: root.mint; font.pixelSize: 10; font.weight: Font.DemiBold; font.letterSpacing: 1.1 }
                                                RowLayout {
                                                    Layout.fillWidth: true
                                                    Label { text: therapaiController.emotion_label; color: root.ink; font.pixelSize: 16; font.weight: Font.DemiBold }
                                                    Item { Layout.fillWidth: true }
                                                    Label { visible: therapaiController.emotion_confidence > 0; text: Math.round(therapaiController.emotion_confidence * 100) + "%"; color: root.blue; font.pixelSize: 12; font.weight: Font.DemiBold }
                                                }
                                                Rectangle {
                                                    Layout.fillWidth: true; Layout.preferredHeight: 3; radius: 2; color: root.stroke
                                                    Rectangle {
                                                        width: parent.width * Math.max(0, Math.min(1, therapaiController.emotion_confidence)); height: parent.height; radius: 2; color: root.mint
                                                        Behavior on width { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
                                                    }
                                                }
                                                Label {
                                                    visible: therapaiController.emotion_dimensions_summary.length > 0
                                                    text: therapaiController.emotion_dimensions_summary
                                                    color: root.blue
                                                    font.pixelSize: 11
                                                    font.weight: Font.Medium
                                                    Layout.fillWidth: true
                                                }
                                                Label { text: therapaiController.emotion_status; color: root.muted; font.pixelSize: 11; elide: Text.ElideRight; Layout.fillWidth: true }
                                                RowLayout {
                                                    visible: therapaiController.emotion_can_correct
                                                    Layout.fillWidth: true
                                                    spacing: 6
                                                    ComboBox {
                                                        id: correctionPicker
                                                        Layout.fillWidth: true
                                                        Layout.minimumWidth: 112
                                                        Layout.preferredHeight: 30
                                                        model: therapaiController.expression_correction_labels
                                                        onVisibleChanged: {
                                                            if (visible) {
                                                                var match = find(therapaiController.emotion_label, Qt.MatchFixedString)
                                                                currentIndex = match >= 0 ? match : 5
                                                            }
                                                        }
                                                        contentItem: Text {
                                                            leftPadding: 9
                                                            rightPadding: 24
                                                            text: correctionPicker.displayText
                                                            color: root.ink
                                                            font.pixelSize: 10
                                                            verticalAlignment: Text.AlignVCenter
                                                            elide: Text.ElideRight
                                                        }
                                                        background: Rectangle {
                                                            radius: 8
                                                            color: root.card
                                                            border.color: correctionPicker.activeFocus ? root.mint : root.stroke
                                                            border.width: correctionPicker.activeFocus ? 2 : 1
                                                        }
                                                    }
                                                    PrimaryButton {
                                                        text: "Correct"
                                                        padding: 7
                                                        onClicked: therapaiController.correct_expression(correctionPicker.currentText)
                                                    }
                                                    GhostButton {
                                                        text: "Dismiss"
                                                        padding: 7
                                                        onClicked: therapaiController.dismiss_expression()
                                                    }
                                                }
                                                Label {
                                                    visible: therapaiController.emotion_feedback_status.length > 0
                                                    text: therapaiController.emotion_feedback_status
                                                    color: root.mint
                                                    font.pixelSize: 10
                                                    elide: Text.ElideRight
                                                    Layout.fillWidth: true
                                                }
                                            }
                                        }
                                        Item { Layout.fillHeight: true }
                                        Label { text: "Click once to record, click again to send. Camera frames and recordings are processed locally and deleted immediately."; color: root.muted; font.pixelSize: 11; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                    }
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                spacing: 12
                                RowLayout {
                                    Layout.fillWidth: true
                                    ColumnLayout {
                                        spacing: 2
                                        TitleText { text: "Talk it through" }
                                        BodyText { text: "A private space for the moment you are in." }
                                    }
                                    Item { Layout.fillWidth: true }
                                    Rectangle {
                                        radius: 12
                                        color: root.raised
                                        border.color: root.stroke
                                        border.width: 1
                                        implicitHeight: 48
                                        implicitWidth: 250
                                        Column {
                                            anchors.centerIn: parent
                                            width: parent.width - 18
                                            spacing: 2
                                            Label { text: therapaiController.provider_label; color: root.muted; font.pixelSize: 11; elide: Text.ElideRight; width: parent.width; horizontalAlignment: Text.AlignHCenter }
                                            Label { text: "Last response: " + therapaiController.last_response_source; color: root.blue; font.pixelSize: 9; elide: Text.ElideRight; width: parent.width; horizontalAlignment: Text.AlignHCenter }
                                        }
                                    }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    radius: 20
                                    color: root.card
                                    border.color: root.stroke
                                    border.width: 1
                                    clip: true
                                    ListView {
                                        id: messagesView
                                        anchors.fill: parent
                                        anchors.margins: 22
                                        spacing: 12
                                        model: therapaiController.conversation_messages
                                        onCountChanged: positionViewAtEnd()
                                        onContentHeightChanged: if (atYEnd || therapaiController.is_thinking) positionViewAtEnd()
                                        boundsBehavior: Flickable.StopAtBounds
                                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                                        delegate: Item {
                                            required property var modelData
                                            width: ListView.view.width
                                            height: bubble.height
                                            property bool isUser: modelData.role === "user"
                                            Rectangle {
                                                id: bubble
                                                property bool ownMessage: parent.isUser
                                                property string messageText: parent.modelData.content
                                                width: parent.width * 0.76
                                                height: messageColumn.implicitHeight + 28
                                                anchors.right: ownMessage ? parent.right : undefined
                                                radius: 18
                                                color: ownMessage ? (bubbleHover.hovered ? "#245f6c" : "#1d5360") : (bubbleHover.hovered ? "#182d41" : root.raised)
                                                border.color: ownMessage ? "#3b99a0" : (bubbleHover.hovered ? "#365872" : root.stroke)
                                                border.width: 1
                                                opacity: 0
                                                scale: 0.985
                                                transformOrigin: ownMessage ? Item.Right : Item.Left
                                                Behavior on color { ColorAnimation { duration: 140 } }
                                                Behavior on border.color { ColorAnimation { duration: 140 } }
                                                HoverHandler { id: bubbleHover }
                                                Component.onCompleted: bubbleEnter.start()
                                                ParallelAnimation {
                                                    id: bubbleEnter
                                                    NumberAnimation { target: bubble; property: "opacity"; from: 0; to: 1; duration: 220; easing.type: Easing.OutCubic }
                                                    NumberAnimation { target: bubble; property: "scale"; from: 0.985; to: 1; duration: 220; easing.type: Easing.OutCubic }
                                                }
                                                Column {
                                                    id: messageColumn
                                                    x: 14; y: 14
                                                    width: parent.width - 28
                                                    spacing: 5
                                                    Label { text: bubble.ownMessage ? "YOU" : "THERAPAI"; color: bubble.ownMessage ? root.mint : root.blue; font.pixelSize: 10; font.weight: Font.Bold; font.letterSpacing: 1.1 }
                                                    Text {
                                                        id: messageBody
                                                        width: parent.width
                                                        text: bubble.messageText
                                                        textFormat: Text.PlainText
                                                        color: root.ink
                                                        wrapMode: Text.WordWrap
                                                        font.pixelSize: 15
                                                        lineHeight: 1.2
                                                        opacity: therapaiController.is_thinking && !bubble.ownMessage && bubble.messageText.indexOf("Thinking") === 0 ? 0.55 : 1
                                                        SequentialAnimation on opacity {
                                                            running: therapaiController.is_thinking && !bubble.ownMessage && bubble.messageText.indexOf("Thinking") === 0
                                                            loops: Animation.Infinite
                                                            NumberAnimation { to: 0.35; duration: 650 }
                                                            NumberAnimation { to: 1; duration: 650 }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                        Label {
                                            anchors.centerIn: parent
                                            visible: messagesView.count === 0
                                            text: "What feels most important right now?"
                                            color: root.muted
                                            font.pixelSize: 16
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 10
                                    TextField {
                                        id: chatInput
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 52
                                        placeholderText: therapaiController.is_thinking ? "TherapAI is thinking…" : "Share what is present for you"
                                        enabled: !therapaiController.is_thinking
                                        color: root.ink
                                        placeholderTextColor: root.muted
                                        font.pixelSize: 15
                                        onAccepted: { therapaiController.send_message(text); text = "" }
                                        background: Rectangle {
                                            radius: 13; color: chatInput.activeFocus ? "#132435" : root.card
                                            border.color: chatInput.activeFocus ? root.mint : root.stroke; border.width: 1
                                            Behavior on color { ColorAnimation { duration: 140 } }
                                            Behavior on border.color { ColorAnimation { duration: 140 } }
                                        }
                                    }
                                    PrimaryButton {
                                        text: therapaiController.is_thinking ? "Thinking" : "Send"
                                        enabled: !therapaiController.is_thinking
                                        onClicked: { therapaiController.send_message(chatInput.text); chatInput.text = "" }
                                    }
                                }
                            }
                        }
                    }

                    Item {
                        ColumnLayout {
                            anchors.fill: parent
                            spacing: 16
                            TitleText { text: "Daily check-in" }
                            BodyText { text: "Self-report leads every suggestion. This stays encrypted on this PC." }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 390
                                radius: 16
                                color: root.card
                                border.color: root.stroke
                                border.width: 1
                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.margins: 24
                                    spacing: 14
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 22
                                        MetricSlider { id: mood; label: "Mood"; accent: root.mint; Layout.fillWidth: true }
                                        MetricSlider { id: energy; label: "Energy"; accent: root.blue; Layout.fillWidth: true }
                                        MetricSlider { id: stress; label: "Stress"; accent: root.danger; Layout.fillWidth: true }
                                    }
                                    TextArea { id: note; Layout.fillWidth: true; Layout.fillHeight: true; placeholderText: "An optional reflection"; color: root.ink; placeholderTextColor: root.muted; background: Rectangle { radius: 10; color: root.raised; border.color: root.stroke; border.width: 1 } }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Label { text: "A small snapshot, not a score."; color: root.muted; font.pixelSize: 11 }
                                        Item { Layout.fillWidth: true }
                                        PrimaryButton { text: "Save check-in"; onClicked: therapaiController.save_check_in(mood.value, energy.value, stress.value, note.text) }
                                    }
                                }
                            }
                            Item { Layout.fillHeight: true }
                        }
                    }

                    Item {
                        ColumnLayout {
                            anchors.fill: parent
                            spacing: 16
                            TitleText { text: "Your recent pattern" }
                            BodyText { text: "Descriptive only — no diagnoses or causal claims." }
                            RowLayout {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                spacing: 16
                                Rectangle {
                                    Layout.fillWidth: true; Layout.fillHeight: true; radius: 16
                                    color: root.card; border.color: root.stroke; border.width: 1
                                    ColumnLayout {
                                        anchors.fill: parent; anchors.margins: 22; spacing: 14
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Label { text: "CHECK-INS"; color: root.mint; font.pixelSize: 10; font.weight: Font.Bold; font.letterSpacing: 1.2 }
                                            Item { Layout.fillWidth: true }
                                            Rectangle { Layout.preferredWidth: 8; Layout.preferredHeight: 8; radius: 4; color: root.mint; SequentialAnimation on opacity { loops: Animation.Infinite; NumberAnimation { to: 0.3; duration: 900 } NumberAnimation { to: 1; duration: 900 } } }
                                        }
                                        ScrollView {
                                            Layout.fillWidth: true; Layout.fillHeight: true
                                            Text { width: parent.width; text: therapaiController.check_in_summary; color: root.ink; wrapMode: Text.Wrap; lineHeight: 1.7; font.pixelSize: 14 }
                                        }
                                    }
                                }
                                Rectangle {
                                    Layout.fillWidth: true; Layout.fillHeight: true; radius: 16
                                    color: root.card; border.color: root.stroke; border.width: 1
                                    ColumnLayout {
                                        anchors.fill: parent; anchors.margins: 22; spacing: 14
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Label { text: "EXPRESSION SIGNALS"; color: root.blue; font.pixelSize: 10; font.weight: Font.Bold; font.letterSpacing: 1.2 }
                                            Item { Layout.fillWidth: true }
                                            Label { text: therapaiController.emotion_label; color: root.ink; font.pixelSize: 12 }
                                        }
                                        Rectangle {
                                            Layout.fillWidth: true; Layout.preferredHeight: 4; radius: 2; color: root.stroke
                                            Rectangle { width: parent.width * Math.max(0, Math.min(1, therapaiController.emotion_confidence)); height: parent.height; radius: 2; color: root.blue; Behavior on width { NumberAnimation { duration: 420 } } }
                                        }
                                        ScrollView {
                                            Layout.fillWidth: true; Layout.fillHeight: true
                                            Text { width: parent.width; text: therapaiController.emotion_history_summary; color: root.ink; wrapMode: Text.Wrap; lineHeight: 1.7; font.pixelSize: 14 }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Item {
                        ColumnLayout {
                            anchors.fill: parent
                            spacing: 16
                            TitleText { text: "Environment preview" }
                            BodyText { text: "Preview gentle room scenes. Nothing controls your home in this build." }
                            GridLayout {
                                columns: 3
                                Layout.fillWidth: true
                                columnSpacing: 14
                                rowSpacing: 14
                                GhostButton { text: "Quiet focus"; onClicked: root.chooseScene("Quiet focus") }
                                GhostButton { text: "Soft evening"; onClicked: root.chooseScene("Soft evening") }
                                GhostButton { text: "Gentle reset"; onClicked: root.chooseScene("Gentle reset") }
                            }
                            Rectangle {
                                Layout.fillWidth: true; Layout.preferredHeight: 260; radius: 20
                                color: root.card; border.color: root.sceneAccent; border.width: 1; clip: true
                                Behavior on border.color { ColorAnimation { duration: 420 } }
                                Rectangle {
                                    anchors.centerIn: parent; width: 190; height: 190; radius: 95
                                    color: root.sceneAccent; opacity: 0.08
                                    Behavior on color { ColorAnimation { duration: 500 } }
                                    SequentialAnimation on scale { loops: Animation.Infinite; NumberAnimation { to: 1.12; duration: 2600; easing.type: Easing.InOutSine } NumberAnimation { to: 0.94; duration: 2600; easing.type: Easing.InOutSine } }
                                }
                                Rectangle {
                                    anchors.centerIn: parent; width: 108; height: 108; radius: 54
                                    color: root.sceneAccent; opacity: root.selectedScene === "None" ? 0.12 : 0.28
                                    Behavior on color { ColorAnimation { duration: 500 } }
                                    SequentialAnimation on opacity { loops: Animation.Infinite; NumberAnimation { to: 0.16; duration: 1800 } NumberAnimation { to: 0.34; duration: 1800 } }
                                }
                                Column {
                                    anchors.centerIn: parent; spacing: 8
                                    Label { anchors.horizontalCenter: parent.horizontalCenter; text: root.selectedScene === "None" ? "Choose a room atmosphere" : root.selectedScene; color: root.ink; font.pixelSize: 19; font.weight: Font.DemiBold }
                                    Label { anchors.horizontalCenter: parent.horizontalCenter; text: therapaiController.room_scene; width: 520; horizontalAlignment: Text.AlignHCenter; color: root.muted; wrapMode: Text.Wrap; font.pixelSize: 12 }
                                }
                            }
                            Item { Layout.fillHeight: true }
                        }
                    }

                    Item {
                        ColumnLayout {
                            anchors.fill: parent
                            spacing: 16
                            TitleText { text: "Chat model & privacy" }
                            BodyText { text: "Face and voice analysis stays on this PC. Each Gemini turn receives the message or voice transcript and only the latest fresh expression snapshot captured immediately before send—never raw camera frames, audio, or a continuous emotion feed." }
                            Rectangle {
                                Layout.fillWidth: true
                                radius: 16
                                color: root.card
                                border.color: root.stroke
                                border.width: 1
                                implicitHeight: 180
                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.margins: 24
                                    spacing: 10
                                    Label { text: "User-only secrets file"; color: root.muted; font.pixelSize: 12 }
                                    TextEdit {
                                        Layout.fillWidth: true
                                        text: therapaiController.secrets_file_location
                                        color: root.ink
                                        readOnly: true
                                        selectByMouse: true
                                        wrapMode: TextEdit.WrapAnywhere
                                        font.pixelSize: 13
                                    }
                                    Label { Layout.fillWidth: true; text: "Keys are loaded from this ACL-restricted file outside the repository. TherapAI never displays its contents."; color: root.muted; font.pixelSize: 11; wrapMode: Text.Wrap }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        PrimaryButton { text: "Reload secrets"; Layout.fillWidth: true; onClicked: therapaiController.reload_chat_secrets() }
                                        GhostButton {
                                            text: therapaiController.connection_test_running ? "Testing…" : "Test Gemini connection"
                                            enabled: !therapaiController.connection_test_running
                                            Layout.fillWidth: true
                                            onClicked: therapaiController.test_chat_connection()
                                        }
                                    }
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                radius: 16
                                color: root.card
                                border.color: root.stroke
                                border.width: 1
                                implicitHeight: 130
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.margins: 24
                                    spacing: 18
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        Label { text: "Current chat engine"; color: root.muted; font.pixelSize: 12 }
                                        Label { text: therapaiController.provider_label; color: root.ink; font.pixelSize: 18; font.weight: Font.DemiBold }
                                        Label { text: "Use this when Gemini is unavailable or you want fully offline chat."; color: root.muted; font.pixelSize: 12 }
                                    }
                                    PrimaryButton { text: "Reconnect local AI"; onClicked: therapaiController.use_local_mode() }
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                radius: 16
                                color: root.card
                                border.color: root.stroke
                                border.width: 1
                                implicitHeight: 150
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.margins: 24
                                    spacing: 18
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        Label { text: "Personal expression calibration"; color: root.ink; font.pixelSize: 17; font.weight: Font.DemiBold }
                                        Label {
                                            Layout.fillWidth: true
                                            text: "Optional and local. After three corrections for the same raw class, TherapAI can gently calibrate future visible-expression scores. Model weights never change."
                                            color: root.muted
                                            font.pixelSize: 11
                                            wrapMode: Text.WordWrap
                                        }
                                        Label { text: therapaiController.personal_calibration_summary; color: root.blue; font.pixelSize: 11; Layout.fillWidth: true; elide: Text.ElideRight }
                                    }
                                    CheckBox {
                                        id: calibrationToggle
                                        text: checked ? "Enabled" : "Disabled"
                                        checked: therapaiController.personal_calibration_enabled
                                        onClicked: therapaiController.set_personal_calibration_enabled(checked)
                                        contentItem: Text {
                                            text: calibrationToggle.text
                                            color: calibrationToggle.checked ? root.mint : root.muted
                                            font.weight: Font.DemiBold
                                            leftPadding: calibrationToggle.indicator.width + calibrationToggle.spacing
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                    }
                                }
                            }
                            RowLayout {
                                GhostButton { text: "Use local mode"; onClicked: therapaiController.use_local_mode() }
                                GhostButton { text: "Reload secrets"; onClicked: therapaiController.reload_chat_secrets() }
                                Item { Layout.fillWidth: true }
                                GhostButton { text: "Purge transcripts"; onClicked: therapaiController.purge_transcripts() }
                                Button {
                                    id: deleteDataButton
                                    text: "Delete all local data"
                                    onClicked: deleteDialog.open()
                                    contentItem: Text { text: deleteDataButton.text; color: root.danger; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                    background: Rectangle { color: "transparent"; border.color: "#733a49"; border.width: 1; radius: 10 }
                                }
                            }
                            Item { Layout.fillHeight: true }
                        }
                    }
                }
            }
        }
    }
}
