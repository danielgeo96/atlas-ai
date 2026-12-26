# Atlas development checkpoint — setup when the owner is available

The default simulation runs without secret keys, real device access or payments.
New features in the extended branch:
- Independent credentials and private SQLite databases for owner and up to 8 extra
  profiles; only the owner can inspect overall usage; home access is explicit.
  A shared speaker must use a separate restricted profile. No voice biometrics. Wake name defaults to אטלס and is configurable.
- Per-profile response tone and opt-in preference suggestions. Memories are still
  only saved after explicit confirmation; no silent learning and no shared access.
- Background durable reminders inbox and optional generic HA persistent notification,
  with bounded retry and stable notification ID. Shared notification never contains
  reminder text; the private profile dashboard shows that text. Mobile push/speaker
  announcements require actual HA notification target setup. Runs while server is on.
- Four optional LLM providers (Groq/OpenRouter/Gemini/Cloudflare) with explicit
  confirmed free-only account, model allowlists and local caps. Provider billing
  terms/quotas may change; only a verified free-only account provides cost protection.
- Explicit Wikipedia or configured SearXNG search. Returns source links/excerpts,
  not verified or synthesized facts. Off by default. SearXNG service must be set up
  separately; do not assume public instance availability or free upstream API access.
- Foreground browser voice prototype: explicit button starts local VAD, detected turns are transcribed, and speech may interrupt playback. Native Gemini Live WAV output is available if the account supports it; fallback speech requires configured TTS. No background wake recognition or validated echo rejection. See [voice architecture](VOICE_ARCHITECTURE.md).
- Candidate Home Assistant custom conversation integration under home_assistant/.
  Syntax checked only; requires actual installed HA version + pipeline STT/TTS.
  Native local intents are separate; only the explicitly preapproved voice-light path permits on/off without a per-command confirmation.

## Owner steps
1. Confirm Raspberry Pi model, RAM and current HA OS installation. Decide whether
   to deploy Atlas on spare Pi / existing supported server, or prepare HA OS app
   packaging. Do not modify the existing HA host before backup.
2. Generate distinct private profile tokens, configure .env on the server. Keep
   token/keys out of GitHub (public repository). Use HTTPS for mobile voice access.
3. Open and verify free-only accounts, then enable only selected providers one at
   a time and measure latency/cost and Hebrew quality. Validate Azure F0 and STT
   limits with real accounts. No paid plan permitted without new consent.
4. Test text, then push-to-talk, then continuous mode. Review the Hebrew evaluation
   suite. Check microphone permissions, VAD and playback interruptions on iOS.
5. Connect HA in read-only mode with allowlisted devices. Add writes only after
   successful read verification; live writes require explicit confirmation by default, except separately preapproved exact allowlisted voice-light on/off commands.
6. Install the optional Atlas Agent after confirming HA compatibility, configure a
   restricted shared speaker profile and native Hebrew STT/TTS pipeline. Try the
   HA Voice satellite, select wake word, and verify room range and false activations.
7. Test actual reminder announcements and outages, review personal-data controls,
   timezone, backups, autostart, power and observed metrics before household rollout.

## Smoke tests
Python tests mock external services; browser smoke test on mobile viewport uses
simulation; CI builds and starts Docker. These do not replace actual iPhone,
Home Assistant OS, satellite or provider tests. No real deployment has been done.


## New installation checkpoint

The experimental HA OS app package is prepared, see [DOCS.md](DOCS.md). It includes configuration, an Ingress-only launch mode, provider options and optional HomePod replay. UI access and HA device control remain off until installation and explicit configuration. The cloud browser lab is separate; it still uses Gemini alone. Do not install a second Pi or expose any public port before testing the existing HA host.
