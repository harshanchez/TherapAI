# Third-party material

Models are downloaded to the user's cache at a pinned revision and are not in this repository.

| What | Used for | Licence |
| --- | --- | --- |
| [NVIDIA Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2), int8 conversion by the sherpa-onnx project | Speech to words | CC-BY-4.0, which requires this credit |
| [Silero VAD](https://github.com/snakers4/silero-vad) | Noticing speech and pauses | MIT |
| [Supertonic 3](https://huggingface.co/Supertone/supertonic-3), int8 conversion by the sherpa-onnx project | Spoken replies | OpenRAIL-M: use restrictions apply, including no impersonation and saying that the voice is machine-made |
| [gte-small](https://huggingface.co/thenlper/gte-small), int8 conversion by Xenova | Finding fitting memories | MIT |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Running the three models above | Apache-2.0 |
| [Figtree](https://github.com/erikdkennedy/figtree) | Typeface, included in `src/therapai/desktop/qml/fonts` | SIL OFL 1.1 |

The licences of the expression, voice-tone and words models are noted in
[emotion evaluation](emotion-evaluation.md) and [architecture](ARCHITECTURE.md). A lawyer should
review all of these before the app is sold or given to the public.
