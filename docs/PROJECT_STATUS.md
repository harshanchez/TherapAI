# TherapAI project status

Last code audit: 31 December 2026.

## Working and covered by automated tests

- Encrypted local check-ins, conversations, observations, and user corrections.
- One local profile per Windows account/database with export and delete-all behavior.
- Deterministic self-harm routing (including inflected, hyphenated, and passive wording)
  and provider-output checks for asserted conditions and directed medication changes.
- Gemini direct chat from the owner-only secrets file, model failover, streamed
  provider responses held until output screening passes,
  and bounded continuations.
- No greeting. Starting the app shows the last chat and carries on with it; "New chat" starts an
  empty one and keeps the old one saved. The model receives the newest 40 messages (at most 16,000
  characters) and is told when an hour or more has passed. Messages
  answered in offline chat are left out of what a cloud model receives.
- The companion is called Clara, and the person can change the name in Settings. The chat model is
  told the name with every message. Professional titles such as "Dr" are refused, and the chat
  always shows "AI companion" beside the name.
- Long-term memory, on by default, with a switch in Settings:
  - Notes: every six messages, and when a new chat starts, the lighter Gemini model turns new
    messages into short notes (person, worry, goal, plan, what helps, about you).
  - Search: a small local model (`gte-small`) finds the notes and past messages that fit what is
    being said. At most five notes and three quotes go with a message, or twelve notes when the
    person asks what is remembered.
  - Control: "See what it remembers" lists every note and past chat. A note can be corrected, which
    fixes it against later changes, or deleted. Deleting a chat deletes its notes.
  - Left out: offline chat, crisis messages, notes that name a condition, and anything said while
    memory was off. Chats from before this feature can be searched but are not sent for note-taking.
- Explicit local mode with Ollama discovery and bounded development fallback.
- Two ways of talking, chosen on the Talk screen or in Settings. **Hold to talk**: hold the
  button and let go to send; a quick press keeps listening until the next press. **Automatic**:
  press once, then a message is sent after a 1.5-second pause and listening resumes after each
  reply. Automatic listening ends with End, on leaving the Talk screen, on minimising, or after
  two quiet minutes. The microphone is paused, and hears nothing, while TherapAI thinks and speaks.
- The microphone stays paused for up to two minutes between messages, because opening it takes
  0.4 to 0.7 seconds and resuming takes 0.01. In a test on public recordings, losing only the first
  0.1 seconds of speech raised wrong words from 11.0% to 18.4%. It is closed completely on End, on
  leaving the Talk screen, and on minimising.
- Speech is turned into words on this PC by NVIDIA Parakeet v2. On public recordings it got
  11.0% of words wrong in Indian English and 16.1% in other accents; the previous Whisper
  `tiny.en` got 22.9% and 30.1%. A personal list of names and words, set in Settings, guides it.
- Spoken replies use a Gemini voice (`gemini-3.8-flash-tts`: Warm, Soft or Gentle) when a key is
  saved, one request per reply, after the reply passed output screening. In a test on 31 December
  2026 sound began 1.0 to 1.4 seconds after the reply (3.6 for the first), without gaps.
- This PC's voice speaks in offline chat, for support messages, when chosen in Settings, and when
  Gemini's voice fails or reaches a limit. The app then says so, and tries Gemini again later. If
  Gemini's voice stops partway, the reply stays on screen and is not started again.
- This PC's voice is a local neural voice, Supertonic 3, with five female voices to choose
  from. Phone and emergency numbers are read digit by digit.
- Voice recordings exist only in memory. The voice models are unloaded after five idle minutes.
- MediaPipe geometry and quality measurements, EmotiEff EfficientNet-B2 ONNX expression
  inference (labels only, no valence/arousal), temporal smoothing, hysteresis, unknown state, persistence,
  correction, and personal calibration.
- Live camera analysis converts Qt frames directly in memory; it does not encode a PNG
  or write a temporary image for each inference.
- The normal single-app camera route uses Qt capture and renders directly to QML's
  `VideoOutput`; local visible-expression analysis receives the same in-memory frames.
- Shared WinRT capture is used only after Qt reports a camera error or stops delivering
  frames. It uses the native `QVideoSink`/`VideoOutput` renderer by default and safely
  switches to the painted compatibility renderer if QML destroys that sink mid-session.
- Direct chat uses `gemini-helium` first, then Groq's `openai/gpt-oss-120b` when
  `GROQ_API_KEY` is saved, then `gemini-3.5-flash-lite`. A quick network or 5xx failure
  is retried once. A rate limit or timeout (8 seconds for the first model, 12 for a backup)
  is not retried; the next model answers. A model that timed out is skipped for ten minutes, unless
  no other model can answer. The interface names the model that answered.
- The Talk screen gives most of the window to the camera, with a smaller chat on its right
  and one large talk button, an orb that moves with the person's voice and with its own. It
  floats in front of a dusk valley drawn in depth layers that shift with the pointer. The camera
  view itself stays flat and still, and nothing moves while nothing is happening. Without a
  graphics card, plain versions of the orb and the frosted panels are drawn instead.
- MediaPipe's usage reports to Google are blocked inside the app. In a 200-second run on
  31 December 2026 every report failed, face reading worked, and the process opened no connection.
  If the block cannot be applied, face reading does not start. Versions before this sent them.
- The camera picture is shown as in a mirror. Expression analysis still gets the unturned picture.
- Prototype mood graph at the top of the Talk screen: two lines (low to good, quiet to
  lively) with a moving dot. It combines the expression, the tone of a voice message
  (a local four-label model plus loudness, pitch and pauses against the person's own earlier
  recordings) and the words of a message (a local 28-label model). It says when they point
  different ways. Every reading goes into an in-memory table of up to 1,800 moments that is
  never saved or sent. A crisis message hides the guess. It can be switched off in Settings.
  Positions and weights are hand-set and have not been evaluated on people.
- "How this works" on the expression note, and a link in Settings, explain in plain words
  how an estimate is made, what it cannot know, and what is shared.
- The camera starts on and stays on across pages and launches. It opens only after the first
  screen, which explains it and lets the user decline. Turning it off
  stops capture, discards the current reading, and is remembered. So is the 18+ answer.
- Check-ins use five worded answers for mood, energy, and stress. An unfinished check-in is
  not saved. The face outline over the camera picture is optional and off by default.
- A message that cannot be sent, or whose reply fails, returns to the message box.
- Leaving a conversation closes the microphone and forgets the unfinished message. Recording
  files left by an older version are deleted at the next start.
- A reply that is still on its way when all local data is deleted is discarded.
- Live expression analysis bounds the input frame's long edge to 640px, samples at
  roughly 1.5 FPS, and refreshes hand landmarks every second analysis frame. Face mesh,
  local ONNX inference, and visible overlays remain on-device.
- A non-interactive synthetic media benchmark measures native-sink delivery, frame
  conversion latency, rendered-pixel visibility, CPU, and Windows working-set change
  without webcam access. Its offscreen pixel probe currently captures background only,
  despite receiving every sink event.
- The live shared-camera view performs a bounded, reduced-resolution, in-memory pixel
  integrity check and reports whether rendered video variation is actually visible.
- The chat list adds or updates only the messages that changed, the speech model
  loads while the user is still talking, and MediaPipe loads without importing Matplotlib.
- Offscreen checks of the real QML interface: every control is reachable at the minimum
  window size, works from the keyboard with visible focus, and has a screen-reader name;
  text is at least 12px; control outlines meet 3:1 contrast; and endless animations stop
  when Windows "Animation effects" is off or "Reduce motion" is selected.
- Consent-aware evaluation manifests, coverage checks, confusion/stability/unknown
  metrics, latency/CPU measurement, and fine-tuning readiness.
- Stateless authenticated Vercel chat API boundary with a safety-buffered SSE status,
  validated-final, and error event protocol.

## Known issues

- On the free tier, Gemini's voice allows 3 replies a minute and 10 a day (31 December 2026), so
  the voice changes during a normal conversation. A key with billing is needed. Its limits with
  billing have not been measured.
- This PC's voice sometimes misreads a word. In 50 test sentences with "bombed", two came out wrong,
  and different ones each time, so respelling the word does not help.

- Memory was tested on one invented person and 30 invented messages, not on real use. The search
  found the right note for 25 of 30 messages and the right quote for 24. Of 14 lines of small talk,
  one brought up a note and seven brought up a quote, so an unneeded quote can be sent.
- `gemini-helium` was overloaded on 31 December 2026: bare test requests took 30 seconds or failed
  after 40. The first reply then waits 8 seconds, and later ones go straight to the backup model.

Safety checks are fixed English patterns, not a risk assessment. They can miss indirect or
misspelled language, do not route threats toward other people, and deliberately route some
non-crisis mentions such as "I'm not suicidal". The phrase list still needs professional
review.

Google's free tier allows 20 `gemini-helium` requests per day per project (read from its
quota error on 30 December 2026). After that, every message is answered by a backup.

Free-tier Gemini was overloaded when tested on 30 December 2026: requests to Helium, 3.8
Flash, and 3.5 Flash-Lite variously took 2 to 40 seconds or returned HTTP 503. With only a
Gemini key, a message can still fail because both models share one service. The Groq path has
automated tests but has not been run with a real key.

The service's transcript purge has nothing to purge, because transcripts are stored only as
chat messages. The desktop no longer offers it.

The new Talk screen was checked in rendered pictures, with a drawn stand-in for the camera.
A real webcam delivered live 1280x720 pictures through the start-up code on 31 December
2026, at about 10 a second. The picture on screen and the frame rate while the pointer moves
have not been checked.

The voice path was run with the real models, recorded speech, and silent playback. The real
microphone was opened twice and delivered sound, which was discarded unread. Nobody has yet
spoken to the app through a microphone, and no person has judged the voices. Automatic mode's
pause length and its behaviour in a noisy room or with loud speakers are therefore untested.
The first reply after a quiet spell starts about 2 seconds later than the text, and later ones
about half a second, mostly while Windows wakes the speakers.

The first message after a quiet spell still waits for the microphone to open. The button says
"One moment" until then, and words spoken before it changes are lost.

Cleaning up noise before recognition (GTCRN and DPDFNet) was tested and made recognition worse, so
it is not used. Google's `gemini-transcribe-1` got 10.3% and 14.8% of words wrong on the same 64
public recordings, against 11.0% and 16.1% for the local model. Leaving out recordings with numbers,
which the two write differently, it was 8.6% and 13.5% against 10.2% and 16.2%. It is not used, because it would
send voice recordings off this PC.

The personal word list is saved in the Windows preferences without encryption. Settings says so,
and deleting all data clears it. The companion's name is saved there too, and is also cleared. The list guides the speech model; it does not train it. Real
training would need recordings of the person, which the app does not keep.

Voice adds about 1 GB of memory while in use, on top of the camera models.

The accessibility checks inspect names, focus, and layout automatically. The interface has
not been used with Narrator or another real screen reader.

`mediapipe` and `emotiefflib` require different OpenCV packages that install into the same
`cv2` folder, so the version in use (4.14 or 5.1) can depend on installation order. Tests
pass with both.

Python 3.15 is blocked until `onnxruntime` publishes a Windows build for it. The test suite
passes on Python 3.14, which showed no startup improvement over 3.13.

The recovery paths are covered by automated tests, but simultaneous Teams/Meet preview
still requires a manual Windows-device verification. Do not claim simultaneous-camera
support is complete until raw video pixels, not only landmarks or expression output, are
visible repeatedly while the meeting client owns the same device.

## Intentionally absent

- No Streamlit UI, Keras landmark classifier, repository model weights, or legacy
  fallback.
- No automatic claim that facial expression equals internal emotion.
- No multi-user sign-in, cloud history, or mobile client.
- No smart-light or speaker integration. The simulated room-scene page was removed.
- No automatic custom-model training.
- No API-key entry field in the desktop UI.

## Next sensible work

1. Manually verify raw Qt-camera pixels when TherapAI is the only camera client, then
   raw shared-camera pixels while Teams owns the same supported camera. Retain diagnostics
   from both runs.
2. Complete the consented evaluation set across people and conditions.
3. Use the report to tune gates/calibration before considering model fine-tuning.
4. Perform accessibility, privacy, clinical-safety, and legal review before any pilot.
