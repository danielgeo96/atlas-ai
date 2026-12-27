# Atlas AI experimental Home Assistant app

This app is intended to run on a single existing Home Assistant OS host.
It does not run a large language model locally and does not replace Home Assistant.
The Raspberry Pi model and available resources still need a real device test.

## Private quick installation (0.4.3)

For an existing Atlas cloud account, the private setup password is enough to
import the prepared household facts and reuse the configured Gemini Live and
Groq/OpenRouter providers. No need to re-enter family names, weather city, or
copy individual API keys. The local dashboard still needs a separate private
Atlas token. Keep the two credentials out of GitHub and logs.

1. Back up Home Assistant, then add the repository below and install Atlas AI.
2. Set `atlas_token` (new private 32+ character token) and `setup_token` (the
   existing mobile Atlas access password), leaving `providers` empty.
3. Start the app, open its Ingress UI, and authenticate with the local token.
   Test the named household, city weather, timers, and spoken question. The
   imported private profile stays in local SQLite; cloud model calls continue
   to use the existing gateway and its configured limits.
4. Connect the real HA devices, Apple Calendar (iCloud), and Spotify via Music Assistant (only
   the intended calendar and player). Follow the safe integration steps below.
   No live calendar or playback is claimed until it has been tested.

The home and microphone must still be physically tested. The gateway uses
short PCM clips (at most 12 seconds), Gemini native audio, and local-device
speech if available for text-only fallbacks. It does not enable always-listening
wake-word hardware from the browser. Shared rooms need a reviewed restricted
profile, not an assumption that whoever speaks is the owner.

## Safe manual installation / advanced configuration

1. Make a full Home Assistant backup and keep it private.
2. In Settings → Apps (Add-ons on older versions) → App store → Repositories,
   add `https://github.com/danielgeo96/atlas-ai#atlas-core-foundation`.
   The app is experimental; it builds locally for 64-bit ARM or AMD64.
3. Install Atlas AI. Set `atlas_token` to a new private random token of at least
   32 characters. Leave every provider and home control option disabled for the
   first start. Do not enable start on boot until testing is complete.
4. Start it, open the web UI inside Home Assistant, enter the private Atlas token.
   The built-in UI is reached through Home Assistant Ingress, with a second Atlas
   token, no exposed host port. Use HTTPS for browser microphone access.
5. Test local tasks, reminders, simulation, backups and the device resource
   usage before enabling models. No home control or cloud calls are made by the
   default simulation.
6. Enable only provider accounts that have been verified to be incapable of
   incurring charges. The options form supports Gemini, Groq, OpenRouter and
   Cloudflare; list only the enabled names in `providers`, e.g. `gemini,groq`.
   Atlas sorts this list into Gemini → Groq → OpenRouter → Cloudflare. The
   keys are private Supervisor options, not GitHub source. Do not paste them in
   chat or publish backups. Azure speech is optional and must be actual F0.
7. Confirm Home Assistant URL, authentication and explicit device list before
   enabling read-only access. Home actions remain off until separately confirmed.
   Do not expose the Atlas service on the internet or bypass Home Assistant auth.

## HomePod playback trial (off by default)

Use Home Assistant's existing media player / AirPlay integration after the actual
HomePod entity has been identified. Only configure this after confirming the
target speaker, internal app hostname/address and the HA Core source IP.
Example shape (placeholder values, not the owner's devices):
- `speaker_confirmed: true`
- `speaker_entity: media_player.example_homepod`
- `speaker_media_base: http://example-atlas-ai:8000`
- `speaker_fetch_ip: 172.30.32.1` (replace with observed HA Core peer; do not guess)

HomePod playback is a separate explicit permission from home device writes.
Only the owner can press **Play last answer on HomePod** and **Stop HomePod**.
A configured speaker also receives a short local alarm when a new owner timer
becomes due, with a durable inbox fallback. It may interrupt existing playback.
The app passes a short-lived random URL to the single allowlisted media player.
The WAV resides in memory, expires after 90 seconds, is limited to three reads
from the configured HA peer, and is revoked on replacement or stop. The URL is
not a general unauthenticated media endpoint. Note that this intentionally allows
the specified HA peer access to that one clip; do not enable it until the internal
route and IP are verified. No public port is required or should be opened.

A successful service request is not proof that audio was heard. AirPlay buffering,
speaker selection, WAV decoding and stop latency must be tested on the actual
HomePod. Currently HomePod replay uses the complete native Gemini WAV rather
than low-latency streaming. Browser audio remains the primary conversational
output until that behavior is verified. Local/text-only model replies do not
produce a native WAV for this replay button.

## Personal data and limits
- Explicit local task, reminder and memory commands are handled without a model.
- Local home states, tasks, reminders and memory lookup replies are not inserted
  into cloud conversation history. A memory-enabled cloud turn is excluded from
  later memory-disabled prompts.
- The app stores private SQLite data in the app-specific /data/atlas folder.
  Home Assistant backups may include private data and option secrets; protect them.
- The app uses no Supervisor API grant or host filesystem mount except its private
  data. The startup wrapper drops to an unprivileged account before launching
  the server. Ingress accepts only the expected Supervisor peer, plus loopback
  health checks, the optional strictly scoped HA media fetch route and the
  configured internal Assist peer restricted to shared-profile status/chat.
- The optional standalone Assist agent is not automatically installed. Its
  internal connection path is explicitly configured and must be tested on-device; do not open
  a public API port to make it work.

## Examples
- תוסיף משימה לקנות חלב
- סיימתי את המשימה לקנות חלב
- פתח מחדש משימה לקנות חלב
- תזכיר לי בעוד חצי שעה לשתות מים
- תזכיר לי מחר ב-08:30 להוציא את הכלב
- מה התזכורות שלי
- תזכור שאני אוהב קפה
- מחק זיכרון אני אוהב קפה

These are controlled local patterns, not arbitrary model-generated execution.
Exact time input uses 24-hour format, and ambiguous daylight-saving times are
rejected. Task or memory deletion requires an unambiguous exact match.

## Voice-controlled lights (off by default)

After successful read-only verification, the owner may separately enable
`home_writes_confirmed` and `home_voice_writes_confirmed`. Set
`voice_commands` only for an actual, reviewed **light** entity, e.g.
`{"id":"light.example","label":"אור בסלון","commands":["on","off"],"voice_commands":["on","off"]}`.
Exact local Hebrew commands can then turn that one light on/off, with a
verified state read-back. All general UI writes still require one-use confirmation.
Covers, switch-controlled heaters, doors, locks and other domains cannot opt
into this exception. An unauthenticated voice or restricted profile without
home access cannot execute the action. No physical device is enabled yet.

## Current weather (optional)

Set `weather_lat`, `weather_lon` and `weather_label` together for a location
you choose. Leave all three blank to disable. The forecast request sends only
the configured coordinates and forecast parameters to Open-Meteo, never the
conversation or private tasks. The personal noncommercial forecast API does not
require a key; terms and limits can change (https://open-meteo.com/en/docs).
Try "מה מזג האוויר היום", "מה התחזית מחר" or "האם יהיה גשם מחר".
Queries for other locations are rejected explicitly rather than guessed.
Forecasts are not observations from a physical local sensor.

## Conversation regressions

The newest complete cloud exchanges are preserved within a bounded context
instead of dropping all exchanges when the budget fills. Explicit memory opt-in
retains its own bounded allowance. Local-only tasks and home data remain out of
cloud history. The provider cascade and recovery are covered by deterministic
tests with simulated quota errors; actual upstream quota resets remain governed
by each service. Wake detection preserves original punctuation in the utterance
after the wake phrase (including reminder times).

## Timer, recurrence and private context

Try "שים טיימר ל-5 דקות בשם פסטה", "מה הטיימרים שלי",
"בטל טיימר פסטה", or "תזכיר לי כל יום ב-08:30 לשתות מים".
Timers and reminders are local, durable, and independent of model quotas.
The notification worker checks approximately every five seconds; the private
dashboard polls every three seconds. When closed, an audible device alarm
is not guaranteed. A generic Home Assistant notification (if enabled) contains
no reminder text. Recurring reminders keep the configured household wall time
across daylight saving changes. Nonexistent recurrence times are skipped;
ambiguous recurrence times use the first occurrence. Older records keep UTC.

The conversation clear button discards the local session context and transcript.
It does not erase provider-side logs, stored memories, tasks, or the calendar.
A new context includes the configured local date/time. Explicitly opted-in memory
is relevance-ranked, bounded, and never included when the memory toggle is off.

## General internet search (optional, disabled)

Configure a trusted SearXNG endpoint with JSON output using `searxng_url`
(or `ATLAS_SEARXNG_URL`). HTTPS is default; set the local HTTP confirmation
only for a reviewed trusted LAN deployment. No public instance is assumed.
Ask "חפש באינטרנט מידע על ...". Results include up to three HTTPS source
links and source snippets. Results are not independently verified or
automatically fed into a model. The search term goes to the configured service.
This does not require a paid AI subscription, but the search instance itself
must be available and its upstream usage policies respected.

## Apple Calendar (iCloud / CalDAV; owner only, disabled until connected)

1. Verify the desired iPhone calendar is stored in iCloud (not solely on the
   phone). For a shared family calendar, accept the share under the intended
   Apple Account and check its edit permissions.
2. In https://account.apple.com → Sign-In and Security → App-Specific Passwords,
   generate a dedicated password (two-factor authentication required).
   Enter it only in Home Assistant, not in GitHub or Atlas.
3. In HA Settings → Devices & services → Add integration → CalDAV, enter
   `https://caldav.icloud.com/`, the Apple Account email and that app password.
   Keep TLS certificate verification enabled.
   Official documentation: https://www.home-assistant.io/integrations/caldav/
4. Select exactly one authorized `calendar.*` entity in Atlas
   (`calendar_entity`), initially with `calendar_writes_confirmed: false`.
   Confirm Today, Tomorrow, and the remaining days of this week. Atlas reads
   event titles and times only on explicit owner request.
5. After verifying read access, enable `calendar_writes_confirmed` for the
   chosen editable calendar. Test one disposable event. Atlas uses the standard
   `calendar.create_event` action; other writable HA calendar integrations
   remain compatible. Voice and dashboard creation require a one-use
   confirmation; no event is automatically retried after uncertain submission.

Examples: "מה יש לי מחר ביומן", "מה יש לנו השבוע ביומן המשפחתי",
"מה יש לי ביומן ביום חמישי", "תבדוק אם אני פנוי ביום חמישי",
"תקבע לי תור לספר ביום ראשון בשעה 16:00", then "אשר אירוע".
A named weekday means its next occurrence, not today. Atlas reads the
configured calendar only, not every calendar; no events is not proof of
availability elsewhere. A time without a clear 24-hour hour/minute is not
accepted for voice writes. Voice events default to one hour and disclose the
date/time and duration before confirmation. There are no invites, edits,
deletions or automatic recurring Apple events.
No Apple credentials or calendar tokens are stored in Atlas or the cloud
gateway. Actual iCloud sync has not yet been tested.

## Spotify and HomePod (Music Assistant)

1. Install the Music Assistant server on Home Assistant and add the Music
   Assistant integration. In Music Assistant add Spotify as a music provider.
   Follow its account pairing/API-key setup, using your existing Spotify Premium
   subscription; free Spotify accounts are unsupported by this provider.
   https://www.music-assistant.io/music-providers/spotify/
2. Enable AirPlay player support if not already present, and verify that the
   intended HomePod appears as a Music Assistant player.
   https://www.music-assistant.io/player-support/airplay/
3. Set Atlas `music_player` to that player's actual Music Assistant
   `media_player.*` entity, not an arbitrary media player. Keep HA and MA
   credentials local. For the simplest setup connect Spotify as the only
   music provider; Atlas can dispatch by media name without extra fields.
4. If multiple music providers are present and strict Spotify-only results are
   desired, optionally set `music_entry_id` to the MA integration config entry
   ID (select the instance in the HA Search Music Assistant action and view
   YAML). Atlas searches the authorized MA instance and accepts only a matching
   Spotify URI, refusing other providers. A library-only URI may not be
   identifiable as Spotify; the strict mode refuses it instead of guessing.
5. Test artist, track and playlist playback, pause/resume, next/previous,
   volume and stop. Submitted service requests are not proof of audible
   playback. The music sleep timer runs locally only while Atlas is running;
   it can be canceled and is not restored after an app restart.

Examples: "תשמיע לי שירים של [artist]", "תנגן שיר [title] בספוטיפיי",
"תפעיל את הפלייליסט [name]", "תעביר לשיר הבא", "שים ווליום ל-30 אחוז",
"תעצור את המוזיקה בעוד חצי שעה", "בטל טיימר מוזיקה".
No Spotify keys are needed in Atlas. No protected audio is downloaded or
stored by Atlas. Actual subscription, Spotify pairing and HomePod playback
remain owner-side checks.

## Diagnostics, installation and test readiness

Run `python -m foundation.checks.preflight` on a standalone host, optionally
with `--data-dir /data` and `--options /path/to/private/options.json` to validate
the setup without printing secrets. Never publish this file. It reports arch,
available RAM, disk space and whether the directory is writable; this is not
a hardware benchmark. Do not purchase a second Pi before measuring the current
Home Assistant host with Atlas in simulation.

Run `python -m foundation.checks.load_smoke` for 160 synthetic concurrent
requests (12 workers, two simulated providers capped at 30 each). It validates
that 60 succeed and 100 are blocked by local caps, including after restarting.
Latency results refer to local mock processing, not real provider or Pi latency.
