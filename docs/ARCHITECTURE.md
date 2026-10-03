# TherapAI architecture

This document is the implementation map for maintainers and coding agents. It explains
ownership and data flow; product status belongs in `PROJECT_STATUS.md`.

## Runtime composition

`therapai.desktop.main` creates the encrypted repository and selected chat provider,
constructs `TherapAIService`, exposes one `DesktopController` to QML, and owns shutdown.

The dependency direction is:

`QML -> DesktopController -> TherapAIService -> domain + repository + chat provider`

Lower layers never import the desktop UI. The Vercel entry point imports only the
stateless cloud API, domain safety, and provider code.

## Package ownership

- `domain/models.py`: validated entities and shared expression taxonomy.
- `domain/safety.py`: deterministic input and output safety routing.
- `application/service.py`: conversation, check-in, observation, correction, export,
  and deletion use cases.
- `persistence/sqlite.py`: schema migration and encrypted single-profile records.
- `providers/prompts.py`: versioned TherapAI persona.
- `providers/chat.py`: provider protocols and Gemini, Ollama, Vercel, failover, and
  deterministic development adapters.
- `desktop/controller.py`: the UI-facing state machine and worker scheduling.
- `desktop/camera.py`: optional Windows shared capture plus the QML preview item.
- `desktop/emotion.py`: MediaPipe geometry, EmotiEff ONNX inference, quality gates,
  smoothing, hysteresis, unknown state, and valence/arousal.
- `desktop/calibration.py`: bounded opt-in score calibration from user corrections.
- `desktop/voice.py`: lazy local faster-whisper transcription.
- `desktop/qml/Main.qml`: all desktop presentation and Qt media capture declarations.
- `api/app.py`: local stateful API used for development contracts.
- `api/cloud.py`: stateless authenticated cloud-chat proxy used by Vercel.
- `evaluation/emotion_set.py`: local dataset scaffolding, validation, metrics,
  performance measurement, and fine-tuning readiness.

## Message flow

1. QML calls `DesktopController.send_message` or finishes a voice recording.
2. Voice is transcribed locally; the temporary recording is deleted.
3. The controller captures only the most recent fresh expression observation and the
   latest check-in as an uncertainty-labelled context summary.
4. `TherapAIService` runs deterministic input safety, calls the selected chat provider,
   screens the output, and atomically stores the user/assistant pair.
5. Streaming text updates the UI, but only the validated final response is persisted.
6. Text-to-speech reads the final response; starting a recording interrupts speech to
   avoid recording TherapAI's own output.

## Vision flow

1. Qt camera capture is the normal single-application path. Windows shared capture is
   used only after Qt reports a device error or produces no frames, such as when another
   application already owns the camera.
2. The same in-memory frame supplies preview and analysis—there is no temporary image
   file and no second analyzer camera handle.
3. Shared frames publish to QML's native `QVideoSink`/`VideoOutput` renderer. If the
   QML-owned sink is destroyed while shared capture remains active, the controller
   automatically uses the Python painted item for that session rather than stopping
   preview or local analysis.
4. On shared-camera startup, QML captures at most three reduced 64x36 render snapshots.
   The controller measures pixel variation in memory to distinguish visible video from
   a background-only item, then immediately discards each snapshot.
5. MediaPipe provides contours, hands, crop geometry, pose, and quality measurements.
6. EmotiEff ONNX classifies the aligned RGB face crop.
7. Calibration, temporal smoothing, hysteresis, and quality gates produce a stable
   class or `Unknown`.
8. Encrypted observations are local; one fresh expression snapshot may be included in
   a chat turn. Preview-integrity snapshots are never retained or sent to a provider.

## Cloud streaming boundary

The Vercel SSE endpoint opens with a non-content `generating` status event, consumes the
provider stream server-side, applies deterministic output screening to the assembled reply,
and sends one `final` event. This deliberately does not expose unchecked provider tokens.
The desktop gateway implements the streaming provider protocol so the UI can use the same
application-service path for direct and Vercel-hosted chat.

## Persistence and profiles

The MVP has one stable profile UUID per SQLite database and one database per Windows
account/data directory. Text and expression payloads are encrypted with Fernet; the key
is stored by `keyring`. Multi-user cloud sync is intentionally absent. A commercial
multi-user build needs authentication, authorization, per-user records, export/deletion,
and short-lived desktop tokens before cloud persistence is introduced.

## Model assets

No model weights belong in the repository. MediaPipe and EmotiEff assets live in user
caches, and faster-whisper manages its own cache. `allow_asset_downloads=False` makes
offline evaluation fail explicitly when a cache is incomplete.

## Extension points

- Add providers behind `ChatModel`/`StreamingChatModel`.
- Add storage behind the application service rather than from QML.
- Add hardware/environment controls behind a dedicated adapter; the current room scene
  is simulation only.
- Fine-tune only after the evaluation gate and human review described in
  `fine-tuning-readiness.md`.
