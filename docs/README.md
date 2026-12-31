# TherapAI

TherapAI is a native Windows emotional-wellness companion built with Python,
PySide6, and QML. It combines encrypted local check-ins and conversation history,
Gemini or opt-in local chat, on-device speech transcription, and quality-gated
visible-expression observations. It is not a therapist, diagnostic system, medical
device, or crisis service.

The current prototype is English-only, 18+, and one private profile per Windows
account. See [project status](PROJECT_STATUS.md) for verified behavior and known
limitations, and [architecture](ARCHITECTURE.md) before changing a subsystem.
For transfer to another developer or AI editor, use the
[engineering handover](HANDOVER.md) and the
[implemented product requirements](PRODUCT_REQUIREMENTS.md).

## Run locally

Requirements: Windows, Python 3.13, [uv](https://docs.astral.sh/uv/), a webcam, and a
microphone.

```powershell
uv sync --extra desktop --extra vision --extra voice --extra dev
uv run therapai-desktop
```

Run the complete verification suite:

```powershell
uv run ruff check src tests api scripts
uv run pyright
uv run pytest
```

The first vision run downloads MediaPipe landmark tasks to the TherapAI user cache
and the EmotiEff ONNX expression model to the EmotiEff user cache. The first voice
run downloads the speech and voice models, about 1 GB. These model weights are not kept
in this repository. Their licences are listed in [third-party material](THIRD_PARTY.md).

## Configure Gemini securely

TherapAI never asks for an API key in the application. Run the masked setup script:

```powershell
.\scripts\configure-local-secrets.ps1
```

It writes `GEMINI_API_KEY` to `%LOCALAPPDATA%\TherapAI\secrets.env`, applies an
owner-only Windows ACL, and never copies the key into this repository. Restart the
app or use **Reload secrets** after changing it.

Groq is an optional backup for when Gemini is overloaded or out of quota. Create a free key
at console.groq.com and save it the same way:

```powershell
.\scripts\configure-local-secrets.ps1 -Name GROQ_API_KEY
```

Without a Gemini key, cloud chat reports that Gemini is not configured. **Use local mode**
explicitly selects an installed Ollama model when available, otherwise the bounded
built-in development responder. TherapAI never downloads an Ollama model itself.

Each cloud chat turn receives the user text, recent chat history, fitting memories, the latest check-in,
and at most one fresh uncertainty-labelled expression snapshot captured just before
send. Raw frames, recordings, and continuous sensor updates are never sent to Gemini or Groq.

## Data and privacy

- Chat, memories, check-ins, expression observations, and corrections are encrypted before
  local SQLite storage.
- The encryption key is stored through Windows Credential Manager.
- Voice recordings stay in memory and are never written to a file.
- The personal word list for speech recognition and the companion's name are saved without encryption.
- Camera frames are temporary and processed on-device.
- `evaluation-data/` is ignored because it may contain consented face images.
- Secrets, local databases, model caches, and user media must never be committed.

## Repository map

- `src/therapai/domain/`: framework-independent entities and deterministic safety rules.
- `src/therapai/application/`: use cases coordinating safety, providers, and persistence.
- `src/therapai/persistence/`: encrypted single-profile SQLite repository.
- `src/therapai/providers/`: Gemini, Groq, Ollama, Vercel gateway, prompts, and fallback adapters.
- `src/therapai/desktop/`: PySide6 controller, QML UI, camera, voice, expression analysis,
  and personal calibration.
- `src/therapai/api/`: local API and stateless Vercel cloud-chat boundary.
- `src/therapai/evaluation/`: consent-aware offline expression evaluation and
  fine-tuning readiness gate.
- `api/index.py`: minimal Vercel Python Function entry point.
- `scripts/render_world.py`, `scripts/build_icons.py`, `scripts/compile_shaders.py`: redraw the
  background, the icon font, and the glass and talk-button shaders.
- `tests/`: behavior, safety, persistence, provider, desktop, camera, and model tests.
- `scripts/configure-local-secrets.ps1`: owner-only Gemini and Groq secret setup.
- `scripts/inspect_local_profile.py`: prints non-sensitive local database row counts.
- `docs/`: all human-facing project documentation.
- `docs/NATIVE_MIGRATION.md`: ordered Python/QML-to-native media migration and gates.
- `docs/artifacts/`: retained PRD PDF and presentation prompt; not imported by the app.

## Expression-analysis boundary

MediaPipe locates and aligns the face, produces the visible mesh, and measures input
quality. EmotiEffLib supplies the current pixel-based ONNX classifier
(`enet_b2_8`, about 31 MB). Temporal smoothing, hysteresis, quality gates, and `Unknown`
reduce unstable claims. User corrections can calibrate scores locally without changing
model weights.

The output describes visible expression patterns only. Do not rename it to “true
emotion,” use it for diagnosis, or treat it as proof of a person's internal state.
The old Streamlit/Keras landmark prototype and its `.h5`/`.npy` assets were removed;
there is no legacy runtime fallback.

## Evaluation

```powershell
uv run therapai-emotion-eval validate evaluation-data/emotion-v1/manifest.csv
uv run therapai-emotion-eval run evaluation-data/emotion-v1/manifest.csv
```

The report includes confusion data, stability, unknown rate, condition slices, CPU,
latency, and a human-review-only fine-tuning gate. See
[emotion evaluation](emotion-evaluation.md).

Benchmark the native desktop frame boundary without opening an interactive window:

```powershell
uv run therapai-media-benchmark --duration 5 --width 1280 --height 720 --fps 30
```

This measures synthetic QML `VideoOutput` delivery, attempts a rendered-pixel color
probe, and measures in-memory BGR conversion. It does not access the webcam, persist
frames, run expression inference, or prove simultaneous Teams/Meet camera behavior.

## Deployment boundary

The native desktop, SQLite database, webcam/microphone processing, and local model
weights do not run on Vercel. Vercel can host only the stateless text chat proxy in
`api/index.py`. See [deployment](DEPLOYMENT.md) before creating a cloud project.

## AI/editor handoff

All coding agents should read [AGENTS.md](../AGENTS.md),
[handover](HANDOVER.md), [architecture](ARCHITECTURE.md),
[product requirements](PRODUCT_REQUIREMENTS.md), and
[project status](PROJECT_STATUS.md)
before editing. Product intent remains in
[the execution plan](.cursor/plans/therapai_prototype_execution_plan.plan.md); current
code and the status document take precedence when that historical plan describes a
superseded implementation.
