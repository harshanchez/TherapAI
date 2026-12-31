# TherapAI engineering handover

Handover date: 20 September 2026.

This is the operational starting point for the next maintainer or coding agent. Read
`../AGENTS.md`, `README.md`, `ARCHITECTURE.md`, and `PROJECT_STATUS.md` before editing.
The historical execution plan explains product intent but is not the source of truth
for current implementation details.

## Current product snapshot

TherapAI is a Python 3.13 native Windows application. PySide6/QML owns presentation,
local SQLite owns retained history, Gemini is the default configured chat model,
Parakeet transcribes and Supertonic speaks locally through sherpa-onnx, MediaPipe supplies face geometry, and EmotiEff ONNX
supplies visible-expression estimates. The Vercel function is a separate stateless text
proxy; it never hosts the desktop, models, camera, audio, or local database.

The old Streamlit/Keras prototype, `.h5` model, `.npy` training data, legacy fallback,
and TensorFlow dependency have been removed. Do not restore them as a shortcut.

## Start and verify

From the repository root:

```powershell
uv sync --extra desktop --extra vision --extra voice --extra dev
uv run ruff check src tests api scripts
uv run pyright
uv run pytest
uv run therapai-desktop
```

Do not launch the GUI in unattended work. The test suite must remain non-interactive.

CI also audits the locked dependencies with `pip-audit`. One Pillow advisory
(CVE-2026-137940) is ignored there because no fixed release exists and TherapAI does not
import Pillow; remove the exception once a fix ships. MediaPipe stays on 0.10 until its
1.x release is verified with a real camera.

## Owner-only setup

Run `.\scripts\configure-local-secrets.ps1` and enter a Gemini key at the masked
PowerShell prompt. The script writes `%LOCALAPPDATA%\TherapAI\secrets.env` with a
current-user-only ACL. Never put the key in chat, source, `.env`, tests, screenshots,
or logs. To add the optional Groq backup, run the script again with `-Name GROQ_API_KEY`.

Important local locations:

- Database: platform user-data directory, normally under `%LOCALAPPDATA%\TherapAI`.
- Gemini and optional Groq secrets: `%LOCALAPPDATA%\TherapAI\secrets.env`.
- Encryption key: Windows Credential Manager through `keyring`.
- MediaPipe tasks: TherapAI user cache under `mediapipe/`.
- EmotiEff model: `%USERPROFILE%\.emotiefflib\`.
- Speech and voice models: the Hugging Face user cache.

None of these locations belongs in Git or OneDrive project source.

## Runtime ownership

- `desktop/main.py` composes and shuts down the desktop process.
- `desktop/controller.py` is the only QML-facing application state machine.
- `application/service.py` owns use-case ordering, safety, and atomic chat persistence.
- `persistence/sqlite.py` owns migrations and encrypted records.
- `application/memory.py` owns what is remembered and recalled; `providers/notes.py` the note request.
- `providers/chat.py` owns network/provider behavior and provider failover.
- `desktop/emotion.py` owns model inference, geometry, quality, and temporal decisions.
- `desktop/camera.py` owns Windows shared capture and shared preview painting.
- `desktop/conversation.py` owns the spoken conversation; `listening.py` the microphone,
  `voice.py` transcription, `speaking.py` playback and this PC's voice, and `providers/speech.py`
  Gemini's voice. QML only presses and releases.
- `api/cloud.py` owns the deployable stateless chat proxy.

Keep these ownership lines intact. In particular, do not place database, provider, or
model logic in QML.

## Critical invariants

- Deterministic safety runs before a provider and screens its final response.
- User and assistant messages are stored as one pair only after a valid final response.
- Raw camera frames and audio recordings stay in memory and are never retained.
- The microphone is paused while the assistant speaks, so it does not transcribe itself. It stays
  paused, not closed, between messages because reopening it loses the first word.
- `TherapAIService.last_conversation` restores the last chat at start; `recent_history` in
  `providers/chat.py` bounds what a model receives.
- Gemini, or Groq as its backup, receives only text/history, fitting memory notes and quotes, and one fresh uncertainty-labelled expression
  snapshot captured immediately before send.
- Anything that deletes messages outside `TherapAIService` must also call `Memory.forget_moments`.
- Expression output is a visible-expression estimate, not an internal-state claim.
- Vercel is stateless and requires authentication when `VERCEL` is set.
- One Windows account/database equals one prototype profile.

## Known unresolved issue

The Windows shared camera can deliver frames to the analyzer during a Teams meeting,
while the custom QML shared preview may stay blank (the optional face outline can still draw).
Do not change camera acquisition until a deterministic test proves whether the fault is
in `SharedCameraView` registration, object lifetime, update dispatch, or Qt scene-graph
painting. Preserve the working analysis path while isolating preview rendering.

The current code honestly reports this in `PROJECT_STATUS.md`; simultaneous visible
Teams preview must not be claimed complete.

## Expression model work

Use `therapai-emotion-eval` and consented data under ignored `evaluation-data/`. Do not
train from application history. Fine-tuning remains prohibited until the readiness
report passes and a human completes the consent, licensing, privacy, and untouched-test
review in `fine-tuning-readiness.md`.

## Deployment handoff

`api/index.py` exports `therapai.api.cloud:app`. Deployment variables and limitations
are documented in `DEPLOYMENT.md`. The shared development bearer token is not a
commercial authentication design. Multi-user sync requires explicit accounts,
authorization, per-user records, rate limits, export/deletion, and short-lived tokens.

## Cleanup record

Removed from the active project:

- root Streamlit `main.py` and `liveEmoji-main/` prototype source/assets;
- duplicate `.h5` and `.npy` model/training files;
- TensorFlow/Keras dependency and legacy evaluation comparison path;
- unreachable saved-Vercel-connection controller/keyring code;
- compiled QML, built wheel, root logs, IDE state, diagnostics, render intermediates,
  stale test directories, and unrelated daisyUI skill bundle;
- one-off PRD generation/render scripts after retaining the finished deliverables.

The retained PRD PDF and presentation prompt are under `docs/artifacts/`.

Generated/editor directories were moved to the recoverable quarantine
`C:\tmp\TherapAI-cleanup-quarantine-20260919`. It is not required by TherapAI and can
be deleted after the owner is satisfied with this cleanup.

## Recommended next sequence

1. Keep the full suite green after this audit.
2. Build a non-interactive shared-preview harness and resolve the blank shared video.
3. Complete the consented expression evaluation set and inspect condition slices.
4. Tune quality/smoothing/calibration only from measured failures.
5. Review accessibility and safety with qualified people before any external pilot.
6. Add account/auth architecture before cloud persistence or multiple users.

## Definition of a clean handoff

A change is ready to hand over only when documentation matches behavior, no secret or
user media is in the repository, Ruff/Pyright/Pytest pass, the status document records
new limitations, and another maintainer can trace the change through the package
ownership map without relying on chat history.
