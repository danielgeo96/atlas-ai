# Voice conversation requirements and implementation boundary

- Configurable assistant name (default אטלס). Example wake aliases: אטלס, היי אטלס, שלום אטלס. The name is not a permanent brand or identity.
- Standby: a local wake detector/recognizer on the home device alone processes microphone frames. No standby sound or transcripts to any cloud service. Wake phrase detection is not voice biometric authentication; voice alone is never authorization for sensitive home actions.
- Active conversation: natural follow-ups without repeating the wake phrase; close on explicit stop, microphone mute, inactivity (initial target 25 seconds), or loss of the audio connection. Start a fresh session after sleep.
- Barge-in: keep echo-cancelled microphone capture active during playback, stop playback immediately at detected user speech, discard obsolete output, and send the new turn. A cancelled reply does not undo a completed home action. Test against the assistant's own speaker and background TV before enabling unattended listening.
- Prefer Gemini Live audio when available. Groq, OpenRouter and Cloudflare are optional ordered fallbacks, only confirmed free-only accounts. Existing local commands stay local. Keep text/turn history independent of provider. Streaming native output is implemented; direct cloud-native microphone streaming and production-quality full-duplex audio cancellation remain future integration work.
- Retry on next request after cooldown, never spend quota on background probes. HTTP Retry-After is respected when present. Local daily caps roll over UTC; upstream resets vary. Gemini Live has no artificial daily request limit unless configured, not a promise of unlimited provider capacity or free access in all accounts.
- `ATLAS_ASSISTANT_NAME` configures the display/system persona. `WakeConfig(name=...)` supplies the same name to the local wake/session policy. An experimental local recognizer adapter and microphone client are implemented, pending real hardware validation. Changing wake name must update its local recognition vocabulary or model.
- Browser prototype: explicit foreground microphone permission, local energy VAD during a conversation and speech-triggered playback and HTTP request interruption; not an always-listening wake-word service. Current voice input is still STT then text to the provider. No production guarantee on echo rejection, speech identity or interruption latency.
- Hardware acceptance: real Hebrew speech, 3 activation variants, renamed assistant, no false wake from its own voice, TV/background speech, wake+request in one breath, interruptions while speaking, follow-up, silence timeout, microphone mute, and no standby outbound network audio. Verify on the selected Raspberry Pi and microphones.

## Streaming and local satellite checkpoint

- `POST /v1/chat/stream` returns bounded NDJSON events: raw PCM chunks at
  24 kHz, followed by one final text result. Credentials remain server-side.
  The browser queues audio as chunks arrive and aborts the request/queued audio
  on new speech. After a partial audio failure no second provider is appended;
  before any audio the normal fallback chain still applies. Cancelling a turn
  does not roll back a completed local device action.
- `foundation.local_voice` consumes 30-ms 16-kHz mono frames, retains a
  300-ms pre-roll and invokes a locally installed multilingual whisper.cpp model.
  Only a request accepted by the wake policy can leave this local gate.
- `python -m foundation.satellite` is an experimental microphone/speaker client
  for a trusted Pi with Python sounddevice/PortAudio, a locally installed
  whisper-cli and multilingual GGML weights. Set ATLAS_WHISPER_CLI,
  ATLAS_WHISPER_MODEL, ATLAS_SATELLITE_URL (HTTPS or loopback HTTP),
  ATLAS_SATELLITE_TOKEN (restricted profile), and optional ATLAS_AUDIO_INPUT/
  ATLAS_AUDIO_OUTPUT. Model choices and echo-cancelled device must be tested
  physically. No cloud speech recognition is used by the satellite. Native
  Gemini audio playback is implemented; the satellite can optionally use local eSpeak NG via ATLAS_ESPEAK_CLI for
  wake acknowledgments and text-only replies (including local home commands).
  This voice is less natural than Gemini and requires testing in Hebrew.
  Browser fallback can use configured Azure F0 speech.
- Local recognizer test uses a fake executable runner; actual Hebrew transcription,
  wake latency, echo cancellation and room false-wake rate are unverified.

### Night routing candidate (2026-12-30)
For text-only/Assist requests, prefer the configured text providers over native
audio; for voice with configured TTS, text may also be used first. Keep native
audio first when needed for speech output. Start browser playback before the
unrelated dashboard refresh. Bound the initial Gemini Live audio wait to seven
seconds and keep the overall generation limit; never splice backup speech after
partial audio already played. The gateway's ephemeral token request is capped
at four seconds, while the fallback has its own bounded timeout.
Google now documents [Gemini Live 1](https://aistudio.google.com/docs/models/gemini-live-1)
as a production upgrade with a [free tier](https://aistudio.google.com/docs/pricing#gemini-live-1).
The direct provider accepts `gemini-live-1` only as an opt-in, retaining the old
default and the existing gateway's model/token contract; true account-specific
availability and latency remain unverified. No paid service is enabled.
