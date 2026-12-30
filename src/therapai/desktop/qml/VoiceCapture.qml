import QtQuick
import QtMultimedia
import QtCore

// Records one voice message at a time and hands the file over, or makes sure it is deleted.
Item {
    id: voice

    property bool recording: false
    property string pendingPath: ""

    objectName: "voiceCapture"
    visible: false

    function toggle() {
        if (recording) {
            recording = false
            recorder.stop()
            therapaiController.set_voice_active(false)
            return
        }
        pendingPath = StandardPaths.writableLocation(StandardPaths.TempLocation) + "/therapai-voice-" + Date.now() + ".wav"
        recorder.outputLocation = pendingPath
        recording = true
        therapaiController.recording_started(pendingPath)
        // Stop assistant speech before the microphone begins capturing.
        therapaiController.set_voice_active(true)
        recorder.record()
    }

    function abandon() {
        const path = pendingPath
        pendingPath = ""
        if (recording) {
            recording = false
            recorder.stop()
            therapaiController.set_voice_active(false)
        }
        if (path !== "")
            therapaiController.discard_recording(path)
    }

    MediaDevices { id: devices }

    MediaRecorder {
        id: recorder
        outputLocation: ""
        mediaFormat.fileFormat: MediaFormat.Wave
        onRecorderStateChanged: {
            if (recorderState === MediaRecorder.StoppedState && !voice.recording && voice.pendingPath !== "")
                finalize.start()
        }
        onErrorOccurred: {
            if (errorString.length > 0) {
                voice.abandon()
                therapaiController.voice_recording_error(errorString)
            }
        }
    }

    Timer {
        id: finalize
        interval: 180
        onTriggered: {
            // actualLocation is a string on some Qt multimedia backends, not a QUrl.
            // The requested output path is stable and is the path the transcriber needs.
            const finished = voice.pendingPath || String(recorder.actualLocation)
            voice.pendingPath = ""
            therapaiController.finish_voice_recording(finished)
        }
    }

    // Keep the recorder audio-only. Sharing the camera session makes Qt select
    // an MP4 video encoder and can prevent a .m4a voice file from finalizing.
    CaptureSession {
        objectName: "audioSession"
        audioInput: AudioInput { device: devices.defaultAudioInput }
        recorder: recorder
    }
}
