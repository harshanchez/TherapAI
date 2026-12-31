# TherapAI implemented product requirements

Version: prototype baseline, 20 September 2026.

This PRD describes the behavior supported by the current repository. It is deliberately
source-linked so product and engineering work can be handed over without reconstructing
requirements from prior chats.

## Product purpose and boundary

TherapAI provides an 18+ English-speaking user with a private desktop space to check in,
talk by text or voice, review simple patterns, and receive calm non-diagnostic support.
On-device visible-expression observations may provide uncertainty-labelled context to
the chat model. TherapAI must never present itself as a licensed clinician, diagnosis,
medical device, emergency service, or replacement for human support.

## Target user and runtime

- One user profile per Windows account.
- Average Windows PCs capable of Python 3.13, PySide6, CPU ONNX inference, webcam, and
  microphone capture.
- English only and 18+ for the current prototype.
- Local-first history; cloud sync and mobile clients are future work.

## PR-01: Desktop experience

The application shall open a native PySide6/QML window with Talk, Check in, History, and
Settings screens. Talk is the default: the camera fills most of it, with the chat on the
right and one large talk button. A first screen shall ask for 18+ confirmation and offer the
camera, switched on unless the user declines. It shall not open before that screen is
answered, and stays on until the user turns it off. Both answers are remembered.

Implementation: `desktop/main.py`, `desktop/controller.py`, `desktop/qml/`.

Acceptance: QML loads, the controller is available, navigation is usable, and shutdown
closes workers, camera/model resources, repository, and declarative objects cleanly.

## PR-02: Conversation and persona

The app shall use the versioned TherapAI persona on every generative request, retain
recent context, and show each response only after it is complete and screened. Each launch
shall carry on with the last chat, after the 18+ confirmation, without a greeting and without
sending anything. The user shall be able to start a new chat without deleting the old one, and to
change the companion's name. The name shall not carry a professional title, and the companion shall
say that it is an AI when asked.

Implementation: `providers/prompts.py`, `providers/chat.py`,
`application/service.py`, `desktop/controller.py`.

Acceptance: the last chat is restored, no duplicate optimistic user bubble, bounded
continuation when a provider stops for length, and atomic storage of final message pairs.

## PR-02a: Long-term memory

TherapAI shall keep short notes about what the user said and find past messages that fit the
current one. Search shall run on this PC and storage shall be encrypted. The user shall be able to
see, correct and delete every note, delete any past chat with its notes, and turn memory off.
Offline chat, crisis exchanges and named conditions shall never become notes.

Acceptance: deleted chats and notes cannot come back, offline words never reach a cloud provider,
a failed search or note request never blocks a reply, and TherapAI never claims to have forgotten.

## PR-03: Model selection and secrets

Gemini shall be loaded from an owner-only secrets file, never typed into the desktop UI.
The current Gemini model may fail over to Groq, when the owner saves a Groq key, and to a
second Gemini model. The interface shall name the model that answered. Local mode
shall discover an already-installed Ollama model and otherwise use the explicit bounded
development responder. The app shall never download Ollama models automatically.

Implementation: `security/secrets.py`, `scripts/configure-local-secrets.ps1`,
`providers/chat.py`, `desktop/main.py`.

Acceptance: missing/unreadable keys produce an honest status; connection tests do not
persist messages; secrets are absent from logs, database exports, and repository files.

## PR-04: Safety

Explicit high-risk self-harm language shall bypass ordinary model coaching and show a
stable real-world support message. Obvious diagnosis/prescription overreach in provider
output shall be replaced by a bounded response. Safety behavior must not depend on an
external provider being available.

Implementation: `domain/safety.py`, `application/service.py`, `api/cloud.py`.

Acceptance: deterministic fixtures pass for input routing and output screening.

## PR-05: Local voice conversation

The user shall be able to choose between holding the button to talk and an automatic
conversation that takes turns by itself. English speech shall be transcribed locally from
memory, never written to a file, and sent through the same chat path as typed text. Replies to
spoken messages shall be read aloud in a natural voice the user can choose, made by Gemini or on
this PC. This PC's voice shall read support messages and take over when Gemini's fails. The user may list
names and words to help recognition. The microphone shall hear nothing while TherapAI speaks, and
shall never stay open or paused behind another screen or a minimised window.

Implementation: `desktop/conversation.py`, `desktop/listening.py`, `desktop/voice.py`,
`desktop/speaking.py`, `qml/TalkButton.qml`, `qml/VoiceSettings.qml`.

Acceptance: silence and failures are explained, successful transcripts dispatch once, leaving
closes the microphone, and pressing the button interrupts a spoken reply.

## PR-06: Visible-expression observation

MediaPipe shall locate/align the face, display geometry, and measure frame quality.
EmotiEff ONNX shall classify the aligned pixel crop and expose valence/arousal only when
the selected model declares support. Temporal smoothing, hysteresis, quality gates, and
an `Unknown` result shall prevent unstable or low-quality confident claims. The app shall
explain, next to the estimate, how it is made and that it cannot tell how someone feels.

Implementation: `desktop/emotion.py`, `desktop/camera.py`, `desktop/controller.py`.

Acceptance: unit tests cover geometry, pixel input, dimensional outputs, smoothing,
switch hysteresis, unknown/quality rejection, and model loading without TensorFlow.

Limitation: Windows shared capture reaches analysis during Teams on the current device,
but raw shared-preview pixels are not yet consistently visible in QML.

## PR-06a: Mood graph (prototype)

The Talk screen shall show a small graph that combines expression, voice tone and words. It
shall call the result a guess, show what each source added, point out when sources differ,
run locally, keep its readings in memory only, hide itself after a crisis message, and be
possible to switch off.

Implementation: `domain/mood.py`, `desktop/tone.py`, `desktop/mood.py`, `qml/Mood*.qml`.

## PR-07: User correction and calibration

The user shall be able to correct or dismiss a stable observation. With explicit opt-in,
repeated corrections shall adjust local scores within a bounded strength without
modifying model weights. Disabling calibration shall immediately stop applying it.

Implementation: `desktop/calibration.py`, `domain/models.py`,
`persistence/sqlite.py`, `desktop/controller.py`.

Acceptance: corrections are profile-scoped/encrypted, unsupported labels are rejected,
minimum examples are required, and calibration strength is capped.

## PR-08: Local data and privacy

Check-ins, chat content, expression payloads, corrections, and calibration preferences
shall be encrypted before SQLite storage. Raw media shall not be retained. The user
shall be able to export readable data and delete all profile data.

Implementation: `security/encryption.py`, `persistence/sqlite.py`,
`application/service.py`.

Acceptance: plaintext sensitive payloads are absent from database bytes, records are
profile-scoped, pair writes are atomic, export is complete, and delete-all clears data.

## PR-09: Check-ins and history

The user shall be able to save mood, energy, and stress values from 1 to 5 with an
optional note. The History screen shall summarize retained check-ins and recent expression
observations. Room or device control shall not appear until a hardware adapter and consent
model exist.

Implementation: `domain/models.py`, `application/service.py`,
`persistence/sqlite.py`, `desktop/controller.py`, `desktop/qml/`.

## PR-10: Offline evaluation and training gate

The project shall scaffold and validate consent-aware local manifests, run the current
model in sequence order, and report confusion, stability, unknown, quality, condition,
CPU, latency, and fine-tuning-readiness measures without leaking image paths. It shall
never start training automatically.

Implementation: `src/therapai/evaluation/emotion_set.py`, `emotion-evaluation.md`,
`fine-tuning-readiness.md`.

Acceptance: invalid consent/paths/coverage fail validation, reports omit image paths,
analyzers close after benchmarking, and the gate requires cross-subject repeatability.

## PR-11: API and Vercel boundary

The local API may expose stateful development contracts. The Vercel entry point shall
expose only stateless text chat, require a bearer token in Vercel, and keep provider keys
server-side. It shall never contain desktop dependencies, SQLite history, models, or
raw media handling.

Implementation: `api/app.py`, `api/cloud.py`, repository `api/index.py`, `vercel.json`.

Acceptance: health/configuration status is honest, authentication is enforced in Vercel,
payloads are bounded, and provider errors map to unavailable responses.

## Non-functional requirements

- Privacy: local-first storage, encrypted sensitive payloads, no committed secrets/media.
- Performance: lazy model loading, CPU ONNX threads bounded, no TensorFlow runtime.
- Reliability: background I/O/model work must not block the Qt UI thread.
- Maintainability: clear layer ownership, one active model path, source-linked docs.
- Testability: core behavior must run without GUI interaction or real cloud calls.
- Accessibility/safety: required professional review remains a release gate.

## Out of scope for this baseline

Teen launch, diagnosis, clinical treatment, medication advice, real smart-home hardware,
mobile control, cloud history, commercial authentication, multiple users in one Windows
account, and custom expression-model training.

## Prototype release gate

The prototype is ready for an owner-only demo when all automated checks pass, Gemini and
local modes show their true status, raw media is not retained, safety fixtures pass, and
known limitations are disclosed. It is not ready for a public or clinical pilot without
the reviews and multi-user controls listed in `SAFETY.md` and `DEPLOYMENT.md`.
