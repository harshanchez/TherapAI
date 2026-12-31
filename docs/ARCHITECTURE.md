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
- `domain/companion.py`: the companion's name, which names are allowed, and what the model is told.
- `domain/safety.py`: deterministic input and output safety routing.
- `application/service.py`: conversation, check-in, observation, correction, export,
  and deletion use cases.
- `application/memory.py`: long-term memory: which notes and past messages fit a message, and which
  messages notes are taken from. The search runs over vectors held in memory. No vector database is
  used, because one person's history is small and a separate store would not be encrypted.
- `persistence/sqlite.py`: schema migration and encrypted single-profile records.
- `providers/prompts.py`: versioned TherapAI persona.
- `providers/chat.py`: provider protocols and Gemini, Groq, Ollama, Vercel, failover, and
  deterministic development adapters.
- `providers/notes.py`: the request that turns part of a chat into notes, and its strict reader.
- `desktop/meaning.py`: the local model (`gte-small`) that turns texts into vectors.
- `desktop/memory.py`: `MemoryKeeper`, which runs memory on its own worker and feeds QML.
- `desktop/controller.py`: the UI-facing state machine and worker scheduling.
- `desktop/camera.py`: optional Windows shared capture plus the QML preview item.
- `desktop/emotion.py`: MediaPipe geometry, EmotiEff ONNX inference, quality gates,
  smoothing, hysteresis, and unknown state. Valence/arousal are decoded only for a model
  that declares them; the current one does not.
- `domain/mood.py`: rules that combine face, voice and words into one guess, and the in-memory
  table of readings. No Qt.
- `desktop/tone.py`: local voice tone and words models, and loudness, pitch and pause measures.
- `desktop/mood.py`: `MoodTracker`, which runs those models on its own worker and feeds QML.
- `desktop/no_uploads.py`: stops the MediaPipe library from sending usage reports.
- `desktop/calibration.py`: bounded opt-in score calibration from user corrections.
- `desktop/conversation.py`: `VoiceConversation`, the state machine for both ways of talking. It
  owns the three parts below and is what the talk button and the voice settings use.
- `desktop/listening.py`: the microphone, on its own thread, and the detector that notices when
  someone starts and stops talking (Silero).
- `desktop/voice.py`: speech to words (Parakeet v2 through sherpa-onnx), with personal words.
- `providers/speech.py`: Gemini's spoken voices, streamed, with rests after limits and failures.
- `desktop/speaking.py`: replies to speech (Gemini's, or Supertonic 3 through sherpa-onnx), and the speakers,
  on their own thread.
- `desktop/models.py`: finds a pinned model file in the local cache or downloads it once.
- `desktop/messages.py`: chat list model that reports only the rows that changed.
- `desktop/system.py`: Windows display preferences that Qt does not report to QML.
- `desktop/qml/Main.qml`: the window, page switching, and saved interface preferences.
- `desktop/qml/*Page.qml`: one file per screen. `CameraStage.qml` owns camera capture and
  preview, `TalkButton.qml` draws the orb, `GlassPanel.qml` the frosted panels, and `Theme.qml`
  holds every colour and size.
- `desktop/qml/fonts/`: the Figtree typeface, and a small icon font built by
  `scripts/build_icons.py`.
- `desktop/qml/shaders/`: sources and compiled shaders. Run `scripts/compile_shaders.py` after a
  change.
- `desktop/qml/world/`: finished images of the valley, talk button, and shadow, drawn by
  `scripts/render_world.py`. The app only loads them.
- `api/app.py`: local stateful API used for development contracts.
- `api/cloud.py`: stateless authenticated cloud-chat proxy used by Vercel.
- `evaluation/emotion_set.py`: local dataset scaffolding, validation, metrics,
  performance measurement, and fine-tuning readiness.

## Message flow

1. QML calls `DesktopController.send_message` or finishes a voice recording.
2. Voice is transcribed locally from memory; no recording file exists.
3. The controller captures only the most recent fresh expression observation and the
   latest check-in as an uncertainty-labelled context summary.
4. `TherapAIService` runs deterministic input safety, adds what memory finds, calls the selected chat provider,
   screens the output, and atomically stores the user/assistant pair.
5. Provider streams are assembled in the service. The UI shows a thinking state until the
   complete reply passes output screening, then shows and persists only that reply.
6. If the message was spoken, the final response is read aloud, by Gemini or on this PC. The microphone is paused while
   TherapAI speaks, so it never hears itself. Pressing the button interrupts it.

7. In the background, the message is made searchable, and notes are taken when enough was said.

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
and sends one `final` event, or one `error` event if generation fails. This deliberately does not expose unchecked provider tokens.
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
caches. The speech (Parakeet v2, CC-BY-4.0), pause detector (Silero, MIT), voice (Supertonic 3,
OpenRAIL-M), voice tone (about 90 MB, Apache-2.0) and
words (about 125 MB, MIT) models are pinned to a revision and download to the Hugging Face cache
the first time they are needed. `allow_asset_downloads=False` makes
offline evaluation fail explicitly when a cache is incomplete.

## Extension points

- Add providers behind `ChatModel`/`StreamingChatModel`.
- Add storage behind the application service rather than from QML.
- Add hardware/environment controls behind a dedicated adapter; none exist today.
- Fine-tune only after the evaluation gate and human review described in
  `fine-tuning-readiness.md`.
