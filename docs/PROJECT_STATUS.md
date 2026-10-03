# TherapAI project status

Last code audit: 28 September 2026.

## Working and covered by automated tests

- Encrypted local check-ins, conversations, observations, and user corrections.
- One local profile per Windows account/database with export and delete-all behavior.
- Deterministic self-harm routing and provider-output boundary checks.
- Gemini direct chat from the owner-only secrets file, model failover, streamed text,
  bounded continuations, conversation history, and one-time session initialization.
- Explicit local mode with Ollama discovery and bounded development fallback.
- Local voice transcription boundary, temporary-file deletion, TTS interruption when
  recording starts, and transcript-to-chat dispatch.
- MediaPipe geometry and quality measurements, EmotiEff ONNX expression inference,
  valence/arousal, temporal smoothing, hysteresis, unknown state, persistence,
  correction, and personal calibration.
- Live camera analysis converts Qt frames directly in memory; it does not encode a PNG
  or write a temporary image for each inference.
- The normal single-app camera route uses Qt capture and renders directly to QML's
  `VideoOutput`; local visible-expression analysis receives the same in-memory frames.
- Shared WinRT capture is used only after Qt reports a camera error or stops delivering
  frames. It uses the native `QVideoSink`/`VideoOutput` renderer by default and safely
  switches to the painted compatibility renderer if QML destroys that sink mid-session.
- Direct Gemini requests use `gemini-3.8-flash` first, retry one transient network,
  rate-limit, or 5xx failure with bounded backoff, then use the configured Flash-Lite
  fallback rather than leaving the conversation waiting.
- Live expression analysis bounds the input frame's long edge to 640px, samples at
  roughly 1.5 FPS, and refreshes hand landmarks every second analysis frame. Face mesh,
  local ONNX inference, and visible overlays remain on-device.
- A non-interactive synthetic media benchmark measures native-sink delivery, frame
  conversion latency, rendered-pixel visibility, CPU, and Windows working-set change
  without webcam access. Its offscreen pixel probe currently captures background only,
  despite receiving every sink event.
- The live shared-camera view performs a bounded, reduced-resolution, in-memory pixel
  integrity check and reports whether rendered video variation is actually visible.
- Consent-aware evaluation manifests, coverage checks, confusion/stability/unknown
  metrics, latency/CPU measurement, and fine-tuning readiness.
- Stateless authenticated Vercel chat API boundary with a safety-buffered SSE status
  and validated-final response protocol.

## Known issue

The recovery paths are covered by automated tests, but simultaneous Teams/Meet preview
still requires a manual Windows-device verification. Do not claim simultaneous-camera
support is complete until raw video pixels, not only landmarks or expression output, are
visible repeatedly while the meeting client owns the same device.

## Intentionally absent

- No Streamlit UI, Keras landmark classifier, repository model weights, or legacy
  fallback.
- No automatic claim that facial expression equals internal emotion.
- No multi-user sign-in, cloud history, or mobile client.
- No real smart-light or speaker integration.
- No automatic custom-model training.
- No API-key entry field in the desktop UI.

## Next sensible work

1. Manually verify raw Qt-camera pixels when TherapAI is the only camera client, then
   raw shared-camera pixels while Teams owns the same supported camera. Retain diagnostics
   from both runs.
2. Complete the consented evaluation set across people and conditions.
3. Use the report to tune gates/calibration before considering model fine-tuning.
4. Perform accessibility, privacy, clinical-safety, and legal review before any pilot.
