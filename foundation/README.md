# Atlas Core — functional development prototype

A standalone Hebrew-first assistant core added under `foundation/`. The original
browser/Live API experiment remains unchanged. Default mode is completely simulated:
no real household access, cloud calls, audio uploads, or billing.

## Local quick start (Python 3.12)
From the repository root:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r foundation/requirements.txt
export ATLAS_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ATLAS_DB=/tmp/atlas-local.sqlite3
umask 077
python -m uvicorn foundation.api:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Open http://127.0.0.1:8000 and use the token generated above. Only a public health
check and static UI are unauthenticated. Every data/action endpoint requires the token.
The dashboard includes chat, explicit memory management, tasks, reminders, simulated
devices, usage and speech controls. No token is saved in browser storage.
This is a private household prototype with optional separate profiles, not an Internet-facing service. See NEXT_INSTALL.md for extended capabilities and setup.

Tests: `python -m unittest discover -s foundation/tests -v` and
`node --check foundation/web/app.js`. Tests use real SQLite and mocked HTTP; they do
not contact any paid service or real devices.

## Deployment preparation
Docker Engine/Compose is required on a separate Linux host, or on a Pi with a supported
Linux install. Home Assistant OS needs supported app packaging rather than arbitrary
host Docker access; verify the existing installation before deciding.
Copy `foundation/.env.example` to `foundation/.env`, set a generated strong token,
and protect the file (chmod 600). Run `docker compose -f foundation/compose.yaml up -d --build`.
The Compose port is bound to loopback by design, runs non-root and persists a named
volume. For phone access, set up a private trusted HTTPS proxy or VPN deliberately.
Do not expose the port publicly. Container build and actual Pi resources are unverified.

Private backup on a local Python install:
`python -m foundation.backup /path/to/atlas.sqlite3 /private/path/backup.sqlite3`.
The backup must not exist; the tool validates integrity. To restore stop the service,
preserve the current DB and replace with the validated backup; restart and verify.
Contains personal data, so keep it private and encrypted at rest if appropriate.

## Real provider configuration (OFF by default)
After checking account billing settings and official quotas, optionally set
`ATLAS_LIVE_PROVIDERS=gemini,groq,openrouter,cloudflare` (omit unavailable providers), configure keys
and explicitly confirm free-only plan for each. Groq allowlists two models;
OpenRouter requires an explicit model ID ending in :free. No paid fallback models.
A failed attempt counts against local caps; fallback is performed in Atlas. Gemini Live is the recommended primary with native audio output and no artificial daily limit (`GEMINI_DAILY_LIMIT=0`); provider quotas still apply. The router rechecks recovering providers on the next user request after a persistent cooldown, respecting Retry-After when supplied.
Local counters are NOT official provider quota/billing information. Groq's API key
does not by itself prove a free plan. Azure must be an actual F0 resource.
Disable billing/automatic replenishment and check caps in the provider dashboards.
The application cannot guarantee future third-party pricing or detect all usage
from other applications on the same account. Do not enable a paid account.

### Live Groq checkpoint (owner-confirmed free account)
The one-shot GitHub Actions smoke checks used synthetic text and a repository secret.
GPT-OSS 20B returned a real response but did not satisfy the combined Hebrew/arithmetic
assertion. GPT-OSS 120B passed: Hebrew response, expected arithmetic answer, usage
tracking and rejection of a second request at the local one-request cap. Observed
latency for that one successful call was 479 ms; 208 input and 55 output tokens.
This does not establish broader answer quality, production latency or official quota.
Routine CI still runs without provider secrets; the live workflow is gated to an
explicitly named, one-time push. No live home or speech check has been performed.

Groq Whisper STT and Azure Hebrew TTS are opt-in. The browser records only after
a user presses the microphone, stops after 30 seconds, sends a bounded clip to Atlas,
and shows its transcription for review. Speech synthesis sends text to Azure.
Audio is not written to disk by Atlas. Provider retention policies still apply.
Local cap: 40 STT requests/day, 200,000 UTF-16 text units/month for TTS; official
audio duration quotas are separate. Browser secure context and microphone permission
are required. The foreground browser prototype also supports continuous turns and experimental speech-triggered playback interruption. It is not an always-listening wake-word service; see [voice architecture](VOICE_ARCHITECTURE.md).
Voice quality and iPhone compatibility must be tested with actual credentials. Browser and Docker runtime validation were blocked by missing working Chromium/Docker in the test environment.

## Home Assistant (OFF by default)
Set `ATLAS_HA_ENABLED=yes` and supply private URL/token and an explicit device
allowlist only after reviewing the deployment. Set `ATLAS_HA_WRITES_CONFIRMED=yes`
only after read-only tests. Live writes require a one-use, expiring confirmation by default. A separately enabled voice-light permission (`ATLAS_HA_VOICE_WRITES_CONFIRMED=yes`) permits exact allowlisted light on/off commands only, with state verification.
Example (generic demo entity):
```json
[{"id":"light.example","label":"אור לדוגמה","commands":["on","off"]}]
```
Only light/switch/cover services are implemented; no arbitrary services or locks.
The returned state is checked after executing. If the device is still transitioning,
the response is unverified, not success. No retries on uncertain writes.
Prefer HTTPS; trusted LAN HTTP requires explicit configuration and is not encrypted.

## Privacy and context
Memory is stored only on explicit request via dashboard or a recognized Hebrew memory command. Browser session context is
limited to six short turns, in process, per session, and expires after 30 minutes.
Sending stored memories to a cloud model requires the explicit chat checkbox.
Cloud messages which use memory can remain in the temporary conversation history;
refresh the browser to start a new session. No persistent transcript by default.
Usage records provider, model, status, latency and available token counts, not content.
CSV export is available from the dashboard. No secrets in this public repository.
Separate local profile credentials and databases are supported; no voice identification, end-to-end TLS or encryption at rest
implemented by this prototype. Keep it private; do not share access token.

## Backlog
| ID | Task | Current status |
|---|---|---|
| T01 | Architecture | Documented |
| T02 | Core API and simulator | Implemented, tested |
| T03 | Live LLM | Groq 120B live text smoke passed; 20B quality check failed; other accounts pending |
| T04 | Usage | Local daily/monthly metrics, model/token info when supplied, export; official quotas pending |
| T05 | Hebrew quality | One real Hebrew/arithmetic check passed with 120B; broader evaluation pending |
| T06 | Voice | STT/TTS adapters, push-to-talk and local energy VAD foreground conversation; full duplex, wake word and live audio validation pending |
| T07 | Smart home | Mock and guarded REST adapter tested; actual home/entity verification pending |
| T08 | Memory | Explicit CRUD, isolated profiles, session context, opt-in preference suggestions, response tone; no silent learning |
| T09 | Tasks/reminders | Persistent CRUD, simple Hebrew relative reminder, fixed UTC interval recurrence (24h/7d) and due inbox; server-side due inbox + optional generic HA notification; live push/audio delivery and DST-aware calendar recurrence pending |
| T10 | Current information | Local date/time, opt-in weather and explicit Wikipedia/SearXNG research; calendar pending |
| T11 | Mobile UI | Implemented, API and JS syntax checks passed; real browser/phone visual validation pending |
| T12 | Hardware | Decision after voice validation; candidate HA Assist conversation integration prepared; actual satellite validation pending |
| T13 | Deployment | Docker/Compose and backup prepared; actual build/HA OS packaging and security review pending |
| T14 | Household acceptance | Pending |

## Reference documentation
- Groq https://console.groq.com/docs/api-reference and https://console.groq.com/docs/speech-to-text
- OpenRouter https://openrouter.ai/collections/free-models and https://openrouter.ai/docs/guides/routing/model-fallbacks
- Azure https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-text-to-speech
- Home Assistant https://developers.home-assistant.io/docs/api/rest/
- Open-Meteo https://open-meteo.com/en/docs (non-commercial use and explicitly configured coordinates)

## Needed later from owner
Pi model/RAM and OS, private provider accounts and keys, approved entities, microphone
and voice preference, real audio samples, local network/TLS deployment choice.
No hardware purchase or household deployment. Two bounded Groq smoke calls made; no other providers or devices contacted.

Extended configuration and profile privacy: see NEXT_INSTALL.md and .env.example. Back up each profile database separately.


## Home Assistant OS installation candidate

Atlas is now packaged as an experimental Home Assistant app; see [DOCS.md](DOCS.md). Default simulation is safe, with no host port or model calls. HomePod replay/stop is separately opt-in and requires real hardware validation. The regular Docker Compose recipe still builds the non-root core target.
