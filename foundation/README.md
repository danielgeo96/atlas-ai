# Atlas Core — foundation (2026-12-26)

This additive prototype is independent of the existing browser/Live API experiment.
It implements a local FastAPI endpoint, simulated provider fallback, atomic local
daily request caps, persisted usage summaries and token-gated chat/usage.
It intentionally cannot call real AI services or control real devices.
No chat text, audio, secrets or personal household details are stored in the usage DB.

## Run locally (Python 3.12)
From the repository root:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r foundation/requirements.txt
export ATLAS_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ATLAS_DB=/tmp/atlas-local.sqlite3
python -m uvicorn foundation.api:create_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal using the same token, try GET /health (public, only demo status),
POST /v1/chat with JSON {"text":"שלום"} and Authorization: Bearer TOKEN,
and GET /v1/usage with the same header.
Do not expose the prototype to the LAN or internet.
Run tests: `python -m unittest discover -s foundation/tests -v`.

## Architecture decision
- Existing Home Assistant remains unchanged and is responsible for device execution.
- A separate lightweight Python process handles policy, orchestration, tools, usage and memory.
- Use explicit per-provider configuration and independently check official account quotas.
  Local UTC counters are NOT official provider quotas or proof of zero billing.
  Live connections stay off until the account is confirmed free-only; no auto-upgrade.
- Prefer local deterministic intents, then selected cloud text providers. The models
  will propose typed actions, but Atlas validates permission, scope and confirmation.
  Never execute arbitrary model-generated service names or URLs.
- STT/TTS and voice hardware are separate adapters. Test Hebrew quality and latency
  before choosing providers or buying hardware. Treat audio as private by default.
- SQLite for durable reminders and explicitly approved memories (future migrations).
  No persistent transcripts by default; redact logs. Multi-user isolation is future work.
- Deployment on the existing Pi is preferred if profiling passes; otherwise separate
  lightweight Pi is optional. HA OS installation packaging requires a hardware check.
- No secrets or personal household details in this public repository.

## Backlog and acceptance
| ID | Task | Status | Acceptance |
|---|---|---|---|
| T01 | Existing experiment audit and architecture | Started | Preserve browser prototype; document constraints and migration |
| T02 | Local core API and demo routing | Prototype tested | Auth, fallback, cap, persistence, no network |
| T03 | Live LLM adapters and safe cost policy | Pending | Validated free-only accounts, explicit model allowlist, timeouts, 429/5xx fallback, no paid calls |
| T04 | Provider usage and diagnostics | Partial | Local vs official counters separated, model/token/audio metrics when supplied, export, daily/monthly |
| T05 | Hebrew quality evaluation | Pending | 30+ representative prompts; record accuracy and response latency |
| T06 | Voice pipe | Pending | Hebrew STT/TTS; VAD, interruption, follow-up, privacy controls |
| T07 | HA adapter + simulated home | Pending | Explicit allowlist, device names, read/write distinction, verification, confirmations |
| T08 | Durable personal memory | Pending | Inspect/update/delete; no cross-user leakage; explicit consent |
| T09 | Reminder and timer engine | Pending | Survive restart, correct timezone, cancel and retry, no duplicate execution |
| T10 | Current-information tools | Pending | Weather, date/time, later web and calendar; source provenance, no fabricated results |
| T11 | Mobile management interface | Pending | Usage, providers, permissions, memory, voice test, error status |
| T12 | Voice satellite evaluation | Pending | Phone first; room audio, custom activation feasibility, measured latency |
| T13 | Deployment & hardening | Pending | HA/Pi resource profiling, safe LAN auth/TLS, rate limits, backup, unattended restart |
| T14 | Household acceptance | Pending | Hebrew command target 95%, timing targets measured, 20–30 daily conversations within allowed quotas |

## Test gate before purchasing hardware
Use phone or existing audio source; compare Hebrew speakers and everyday phrases.
Include room names, device names, code-switching, background TV, follow-up questions,
cancelled actions, false activation, quota exhaustion and internet outage.
Record end-to-end voice response (not just model time), transcript quality and tool
success separately. No promise of Alexa-quality latency before measuring.

## Needed later from the owner
Pi model/RAM, deployment preference, chosen free accounts/API keys (set privately in
environment/secret storage), HA test credentials and allowed entities, consent and
voice preference. Never put keys in a message, repository, or frontend bundle.
No household installation or provider account configuration has been performed.
