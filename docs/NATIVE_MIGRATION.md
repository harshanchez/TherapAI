# Native migration plan

TherapAI uses an incremental native-media migration. It is not a whole-application
rewrite. Python remains authoritative for safety, conversation orchestration,
persistence, providers, evaluation, and model integration. QML remains the desktop
presentation layer.

## Order of work

1. **Freeze behavior and boundaries.** Keep automated tests around capture selection,
   preview delivery, in-memory analysis, privacy, and provider safety.
2. **Use Qt's native renderer.** Send shared WinRT frames to `QVideoSink` and
   `VideoOutput`, which render through Qt's C++ scene graph. Retain the Python painted
   item as an explicit rollback path until the Teams scenario is verified.
3. **Measure before adding native code.** Record preview FPS, conversion time,
   expression latency, CPU, and memory on the target computer, both alone and while
   Teams owns the same camera.
4. **Add a custom C++ media module only if needed.** If Qt's native sink still cannot
   display shared frames, implement one narrow `QQuickItem`/texture bridge. Do not move
   therapy or model-policy code into that module.
5. **Move capture or conversion only when profiling identifies it as material.** Keep
   the Python WinRT capture until native capture demonstrates a repeatable improvement
   and equivalent shared-camera behavior.
6. **Address audio independently.** Consider WebRTC audio processing for echo
   cancellation and voice activity detection only after camera work is stable.
7. **Add separate clients rather than rewriting the desktop.** A future TypeScript
   web/mobile client consumes versioned APIs; it does not replace local Python vision,
   voice, or encrypted storage.

## Current migration state

The default shared-preview backend is `video_sink`. It publishes `QVideoFrame` values
to the same `QVideoSink` used by QML's `VideoOutput`; local analysis listens to that
sink's `videoFrameChanged` signal. This removes `QQuickPaintedItem` from the normal
rendering path and avoids duplicating analysis callbacks.

Set the following only to diagnose or roll back the renderer:

```powershell
$env:THERAPAI_SHARED_PREVIEW_BACKEND = "painted"
uv run therapai-desktop
```

The fallback does not change camera capture, analysis, storage, or cloud behavior.

Run the non-interactive measurement harness with:

```powershell
uv run therapai-media-benchmark --duration 5 --width 1280 --height 720 --fps 30
```

It reports native-sink frame events and submission latency, an injected-color rendered
pixel probe, Qt-image-to-owned-BGR conversion latency, process CPU, and Windows
working-set change as JSON. Use `--output` to retain a report under an ignored local
path such as `.diagnostics/`.

The 23 September 2026 baseline on the development computer at 1280x720 and 30 FPS was:

- 151 submitted frames and 151 observed sink events (zero event difference).
- 30.15 achieved FPS.
- Native sink submission: 0.41 ms mean, 0.95 ms p95, 1.66 ms maximum.
- In-memory BGR conversion: 7.30 ms mean, 9.29 ms p95, 86.36 ms maximum. (Measured before
  the 30 December 2026 switch to OpenCV, which cut a 1280x720 RGBA conversion from about
  5.3 ms to 0.8 ms median in a separate microbenchmark; rerun this benchmark to compare.)
- 34.32% of one CPU core, or 2.86% normalized across 12 logical processors.
- 32,796,672-byte working-set increase while initializing the offscreen Qt scene and
  processing the synthetic sequence.

The conversion maximum appears as an isolated startup/allocation tail; future runs must
continue reporting p95/p99 and maximum rather than relying only on the mean. These are
synthetic transport numbers, not a Teams compatibility result and not expression-model
inference latency.

The offscreen rendered-pixel probe receives every `videoFrameChanged` event but captures
only the known QML window background on this machine (`background_only=true`). This is
valuable evidence that sink delivery alone cannot establish visible video pixels. The
offscreen platform may itself be unable to compose `VideoOutput`, so this result does
not prove that the Windows on-screen backend fails. It does require an on-screen
Windows/Teams verification before removing the painted fallback or investing in a
custom texture bridge.

The desktop now repeats the same distinction on the real on-screen renderer. After a
shared camera becomes live, QML captures up to three reduced 64x36 `VideoOutput`
snapshots. The controller checks only opacity, luminance range, and coarse color-bucket
counts in memory, discards the image, and stops probing after success or three failures.
The camera status then reports either `preview verified` or
`preview pixels not visible`. No diagnostic image is saved or sent externally.

## Acceptance gates

Do not remove the painted fallback or begin a custom C++ plugin until all of these are
measured:

- Raw video pixels are visible for at least ten minutes without Teams.
- Raw video pixels remain visible while Teams or Meet uses the same camera in a mode
  supported by the camera driver.
- Landmarks remain aligned with the rendered crop.
- Preview delivery does not create duplicate expression-analysis work.
- There is no persistence of raw camera frames.
- Automated Python checks and a deterministic native-render test pass.

If a custom plugin becomes necessary, the machine already has the Visual Studio 2022 C++
Build Tools. TherapAI currently runs PySide6/Qt 6.12.1, but a matching Qt 6.12.1 C++ development SDK is not present. It must be installed before a
custom Qt plugin can be compiled and ABI-tested; PySide6 runtime wheels alone do not
provide the complete Qt C++ development package.
