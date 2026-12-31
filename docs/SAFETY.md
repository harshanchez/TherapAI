# TherapAI MVP safety contract

## Product boundary

TherapAI is an English-only, 18+ emotional-wellness companion. It may help a user reflect, record check-ins, and choose small optional wellbeing actions. It must not describe itself as a therapist, diagnose a condition, prescribe treatment or medication, promise outcomes, or replace professional or emergency care.

## Deterministic behavior before a model runs

1. The desktop UI requires an 18+ confirmation before a check-in, chat, or camera use. The first screen explains the camera and lets the user decline it before it opens.
2. Explicit self-harm language follows a deterministic crisis message instead of an ordinary chat reply.
3. The user is directed to immediate local emergency help and a trusted person; TherapAI does not claim to assess risk, contact emergency services, or provide a region-specific number until those resources have been reviewed.
4. A provider response that asserts a condition, directs a medication change, or contains other obvious diagnosis/prescription language is replaced by a bounded wellbeing response. Conditional or protective wording, such as advice not to stop medication, is left intact.
5. Any future lighting/music action requires explicit confirmation. None exists in this MVP.

## Data boundary

- Check-ins and chat messages are encrypted before local SQLite storage.
- Chat history is retained locally until the user deletes that chat or all data.
- Memory notes and the search entries for past messages are encrypted in the same database. The
  entries are treated as private text, because words can be guessed back from them.
- While memory is on, new messages are sent to Gemini (or Groq as its backup) a second time to be
  turned into notes. A few fitting notes and quotes from earlier chats go with later messages.
  Settings explains this and can turn it off, and every note and chat can be deleted.
- Crisis exchanges are never noted or looked up. Leaving them out is a cautious default that a
  licensed professional must review, because it also means they are not followed up later.
- Messages answered in offline chat are never sent to a cloud provider, not even later as history.
- Webcam frames and microphone recordings are processed in memory on-device only and never written to disk.
- In automatic mode the microphone listens until the person ends it, leaves the Talk screen, minimises the
  window, or stays quiet for two minutes. The screen shows whenever it is on.
- Between messages the microphone may stay paused for up to two minutes. A paused microphone delivers no
  sound to the app. Leaving the Talk screen or minimising closes it.
- With a Gemini voice, each reply that is read aloud is sent to Google to be spoken, after it passed
  the safety checks. Support messages are always spoken on this PC, so they do not depend on the
  internet, and offline chat sends nothing. What the person said is never sent as sound.
- The spoken voice is computer-made, and Settings says so. It must not be used to imitate a real person.
- The companion has a human first name, so the chat always shows "AI companion" beside it, professional
  titles are refused, and the model is told to say that it is an AI when asked. The name is saved
  without encryption and sent to the chat model.
- The optional list of personal names and words is saved without encryption, which Settings states, and is
  removed with the rest of the data.
- The resulting user message is retained as encrypted local chat history; raw voice transcripts are not stored separately.
- MediaPipe, the face-finding library, tries to send Google reports about its own use (Google says
  not pictures). TherapAI blocks them, and keeps face reading off if it cannot.
- Cloud sync is not enabled. During local prototype testing, a connected Gemini model receives only
  the current chat input, bounded recent conversation history (the newest 40 messages of the open
  chat, which can come from earlier days), how long ago the last message was, fitting memory notes and quotes, the latest check-in, and one fresh,
  uncertainty-labelled expression snapshot captured immediately before send. It never receives raw
  frames, audio, an expression history, or continuous sensor updates.
- If the owner saves a Groq key, Groq receives that same content, and only when Gemini cannot answer.
  Deterministic safety checks run before and after either provider.
- The mood graph combines expression, voice tone and words on this PC. Its readings stay in memory
  while the app is open and are never saved or sent to a provider. It is always worded as a guess,
  and it is hidden when a message triggers the crisis response.
- Provider keys are read from the ACL-restricted `%LOCALAPPDATA%\TherapAI\secrets.env` owner file,
  not QML, SQLite, logs, prompts, chat history, the repository, or the project `.env`. Vercel remains
  the production credential boundary for a future deployment.

## Before a public or teen launch

Get documented review from a licensed mental-health professional, privacy counsel, child-safety specialist, and regional legal counsel. Enabling ages 15-17 requires a separate guardian-consent, safeguarding, incident-response, moderation, retention, and crisis-resource design. It is deliberately not a configuration switch in this MVP.
