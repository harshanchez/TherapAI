# TherapAI offline expression evaluation

This harness measures classification of **posed visible expressions**. It does not
measure internal emotional state. Valence and arousal are recorded for inspection but
are not scored without independently validated dimensional labels.

## What is measured

- Consent and manifest validity with pseudonymous participant/sequence IDs.
- Accuracy, macro F1, decision coverage, selective/effective accuracy, and abstention.
- Stability rate, unknown rate, quality rejection, and end-of-sequence results.
- Confusion matrix and slices for lighting, eyewear, angle, distance, and expression.
- Model-load time, mean/p50/p95/p99/max inference latency, process CPU time, normalized
  CPU capacity, CPU seconds per frame, and throughput.
- Fine-tuning readiness from remaining repeatable errors.
- No image paths in generated reports.

The labels match the current EmotiEff model: `anger`, `contempt`, `disgust`, `fear`,
`happiness`, `neutral`, `sadness`, and `surprise`.

## Create and validate a local set

```powershell
uv run therapai-emotion-eval scaffold evaluation-data/emotion-v1 --profile core
uv run therapai-emotion-eval validate evaluation-data/emotion-v1/manifest.csv
uv run therapai-emotion-eval validate evaluation-data/emotion-v1/manifest.csv --require-images
```

`evaluation-data/` is intentionally ignored by Git. For each sequence, ask the
participant to deliberately pose the listed expression, reproduce the listed condition,
capture the requested consecutive frames, and mark rows `consent=yes,status=ready` only
after explicit consent. Use `excluded` for withdrawn or unusable samples. Keep consent
records outside the image directory and never use names/emails as IDs.

Profiles:

- `smoke`: 19 sequences for wiring checks.
- `core`: 96 one-factor-at-a-time sequences (480 frames at five per sequence).
- `full`: 1,200 condition combinations; use only after collection is reliable.

Create separate pseudonymous participant manifests and combine validated rows only when
sample and sequence IDs remain unique.

## Run the current model

Start camera analysis once while online to populate the MediaPipe and EmotiEff caches.
The evaluator itself uses `allow_asset_downloads=False` and fails if assets are missing.

```powershell
uv run therapai-emotion-eval run evaluation-data/emotion-v1/manifest.csv
```

This writes `report.json` beside the manifest. The runtime has one supported expression
pipeline; the removed Keras landmark model is not a fallback or comparison target.

## Interpret the report

- `decision_coverage`: frames with a stable class.
- `selective_accuracy`: accuracy only on stable decisions.
- `effective_accuracy`: correct stable decisions divided by every frame.
- `unknown_rate`: frames where the pipeline abstained.
- `quality_rejection_rate`: frames rejected before classification.
- `end_sequence_selective_accuracy`: final stable decision per sequence.

Always inspect condition slices. A high aggregate score can hide failures under
backlighting, glasses, non-frontal poses, or distance. One-person data is suitable only
for regression tests on that device; it cannot support population/fairness claims.

CPU utilization is derived from process CPU time rather than sampled whole-system
telemetry. It is reproducible and dependency-free, but it is not an OS profiler.

The prebuilt MediaPipe wheel may attempt diagnostic telemetry during task initialization
even though TherapAI never uploads a frame. Use an OS firewall or disconnected machine
when a test must guarantee no outbound attempt.

See [fine-tuning readiness](fine-tuning-readiness.md) before proposing custom training.
