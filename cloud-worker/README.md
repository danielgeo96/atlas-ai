# Atlas lab fallback — staged, disabled until approved

This is a compatible replacement for the existing `atlas-token-serivce` Worker
(root GET health and authenticated POST ephemeral Gemini token). The new
authenticated routes are `GET /v1/fallback/status` and `POST /v1/fallback`.
Do not deploy this over production without reviewing the existing Worker
version and preserving its two secrets. No API secret values belong in Git.

## Deployment checklist

1. Verify Cloudflare account is on the intended free plan and can create a
   dedicated D1 database without upgrading the plan. Do not reuse another
   project's database. Apply `schema.sql` and bind it as `ATLAS_QUOTA_DB`.
2. Preserve existing `ATLAS_ACCESS_TOKEN` and `GEMINI_API_KEY`. Add
   `GROQ_API_KEY` and `OPENROUTER_API_KEY` directly as Worker secrets. GitHub
   secrets are write-only; never copy or print their values in workflow logs.
3. Only after confirming free-only provider accounts, set
   `GROQ_FREE_ONLY_CONFIRMED=yes`, `OPENROUTER_FREE_ONLY_CONFIRMED=yes`.
   Finally set `ATLAS_FALLBACK_ENABLED=yes`. Prefer an isolated test deployment
   or an unpublished version first. Preserve current token-service behavior.
4. Verify root token creation, unauthenticated denial, authenticated status,
   provider enablement, and a single bounded text request. Verify live provider
   quotas and billing settings with the account owner. Roll back if necessary.
5. Enable the browser test opt-in. Gemini remains primary; a quota/transient
   failure can open backup text mode, without resending a prior utterance.
   A newly started session tries Gemini after a brief cooldown. The backend
   selects Groq before OpenRouter on each backup turn, with server-side
   persisted daily attempts and cooldown. No automatic paid models.
   The lab backup currently has no STT/TTS, no wake detection, no home control,
   and no automatic mid-session migration back to native voice.

The D1 database stores only aggregate counters, lease identifiers and cooldowns,
not prompts or tokens. Each provider has a hard 30-attempt UTC daily cap; this
does not replace verified upstream free-only account settings. Provider URLs and
models are allowlisted, and auth, body size, bounded response size, timeouts,
one in-flight attempt per provider, fixed CORS origin, and failure-closed quota
storage are enforced. The previous root token flow has not gained a server-side
cap in this change; it still uses the pre-existing auth and provider quota.
No D1/Worker production resources or keys are changed by the tests.

Run `node --test cloud-worker/worker.test.mjs` (Node 24, real local SQLite
simulating the D1 binding) and the mobile lab browser smoke check in GitHub Actions.
Tests do not make external inference requests. D1 runtime compatibility and real
providers still need a scoped deployment smoke test.

Weather: explicit today/tomorrow questions about a named city use Open-Meteo
public noncommercial geocoding and forecast data. Petah Tikva uses fixed public
city coordinates; other cities use exact geocoder matches and clarification for
ambiguous results. Only the explicitly named city is sent; no device location,
address, conversation or model inference. Authenticated POST /v1/weather accepts
a day and optional city (old clients default to Petah Tikva). The experimental
Gemini Live tool requires a city. Independent D1 quota (30 attempts per UTC day,
one in-flight, cooldown on failures); each lookup uses at most two upstream calls. The tests
mock upstream forecast and Gemini, not a live account. See open-meteo.com for
source attribution and service terms.

Backup playback in the mobile lab is explicitly started by the user and requires
a device-reported local Hebrew speech synthesis voice. No remote voices or new
provider keys; microphone input in backup is not implemented. Device support
and Hebrew voice quality require physical verification.

Experimental backup microphone: separate affirmative browser consent and
user-triggered capture, at most 12 seconds of 16-kHz mono PCM WAV per request.
POST /v1/transcribe requires the existing bearer secret, confirmed Groq free
account and enabled fallback. Strict bounded WAV validation, 20 attempts per
UTC day, one in-flight lease and cooldown. Sends audio to Groq
whisper-large-v3-turbo, returns only the Hebrew transcript. Recorded audio and
transcripts are not persisted by Atlas; Groq's own data handling applies.
A cancelled capture before upload is discarded; once uploaded it cannot be
retracted. The user reviews the transcript before submitting the text turn.
No background listening, automatic speech recognition retry or automatic
cloud TTS. Local device playback remains optional. Browser tests simulate audio
frames and provider responses; real iPhone microphone and voice quality still
require validation.

Mobile lab conversation continuity: automatic backup (not manual backup tests)
may attempt the primary Gemini connection on the next user-submitted question
after cooldown (60 seconds for quota, 10 seconds for other transient failures).
At most four completed, non-weather text pairs are transferred in memory
through initial Live clientContent or the bounded backup history field.
Interrupted or partial replies are excluded; a request already dispatched
to Gemini is not replayed automatically. A retry failing before dispatch
returns to backup and sends that pending question once. The original five-
minute session deadline and daily connection limit remain in force across
transitions. Native recovery is text input with audio output; microphone
capture must not reopen automatically. No idle provider probes. Optional
flowing backup sends a user-initiated recording after 900ms of trailing
silence (or explicit stop/12-second cap), and attempts local device speech
without requiring another click. No continuous mic, no remote voice, and
speech-only barge-in is not yet implemented in backup. This mode is opt-in,
and actual Gemini history seeding, iOS autoplay and recognition quality
still require live device verification.

Encyclopedia lookup: explicit Hebrew "חפש בוויקיפדיה על ..." questions in
backup mode and optional Gemini Live search_wikipedia tool. POST /v1/research
is authenticated and accepts a single short query, rejects URLs and email
addresses, and sends only that query to the Hebrew or English Wikipedia
MediaWiki REST page search endpoint with an identifying User-Agent. At most
three attributed result titles/descriptions with links; independent 20-attempt
UTC daily cap, one in-flight lease, bounded response, no LLM call in backup.
Search snippets are untrusted reference data, not an authoritative answer,
general web search, or current-news retrieval. Wikipedia content is subject
to its source page's licensing; links are included. Real API availability
and voice tool behavior still require validation.
