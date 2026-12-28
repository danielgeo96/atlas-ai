## 0.4.8 (experimental)

- Translation sessions explicitly request automatic speech language detection; default Hebrew recognition is unchanged. The gateway must acknowledge the mode or the request fails closed.
- The CI container smoke test also checks that packaged local Hebrew speech produces a valid speaker WAV.
- Actual two-language microphone recognition, voice quality and latency still require physical tests.

## 0.4.7 (experimental)

- Separate read-only Gmail/iCloud IMAP header overview and bounded plaintext previews; no SMTP, attachments or model transmission.
- Profile-scoped, generic opt-in HA Companion phone push, and owner-opt-in scheduled public greeting/weather audio (local speech, skips occupied speaker).
- Dedicated provisioned shared profile with no private account mapping; restricted shared Assist peer path and satellite role check.
- Administrator setup inventory of configured integrations, not proof of connectivity.
- Tests use mocks; actual accounts, audio quality, hardware, internal HA network and recognition enrolment still require user-side verification.

## 0.4.6 (experimental)

- Private, confirmed observed-event reminders (arrival/departure and assigned sensor states), persistent rules with safe baseline on restart, cooldown and deletion.
- Owner-only explicitly enabled light automations through the existing allowlist; no model-generated actions, arbitrary HA service calls or sensitive device automations.
- Separate private travel duration entity per profile, time-filtered news search, optional briefing news.
- Temporary bidirectional translation mode that suppresses tool dispatch, plus dashboard rule management.
- Mock tests exercise cross-profile isolation, missing/expired confirmation, reconnect, baseline, uncertain action and traffic freshness. Physical HA and SearXNG still require setup.

## 0.4.5 (experimental)

- Per-profile daily briefing reminder scheduling, shorter-response mode, and authorized device connectivity diagnostics.
- New music requests cancel prior Atlas sleep timers on the same player.
- The daily reminder is an invitation to request a briefing, not automatic spoken delivery.

## 0.4.4 (experimental)

- Separate authenticated household profiles, per-person calendar, Music Assistant user and playlist, and Apple-compatible to-do entity; reject duplicate private mappings.
- Private preset provisions persistent partner pairing credentials on first boot. No biometric identification or identity guessing.
- Daily briefing on request, shared dog feeding/walk log, owner-local opt-in sensor alerts.
- Personal account routing and HA service calls are boundary-tested with mocks; real permissions, Spotify provider filtering, Apple sync, and HomePod remain installation checks.

## 0.4.3 (experimental)

- Apple Calendar via iCloud CalDAV through HA's generic calendar create action; named weekdays, current-week agenda and reviewed voice events.
- Music Assistant Spotify setup, optional strict authorized Spotify URI search, playback controls, named artists/playlists, volume and cancelable in-process music sleep timer.
- No new credentials in Atlas; live iCloud sync, Spotify Premium pairing, HomePod playback and physical installation still require owner-side verification.

## 0.3.0 (experimental)

- Local Hebrew timers, named cancellation, daily/weekly reminders with timezone-aware recurrence.
- Shopping lists and configurable exact home-device aliases; honest status verification.
- Owner-only Google Calendar candidate via one approved Home Assistant calendar; explicit two-step event creation, disabled by default.
- Relevance-ranked opted-in memory, date/time anchor, context reset, safer source links.
- Extended usage view, optional configured SearXNG search, local load and installation preflight checks.
- Configurable wake-session policy; iPhone text-only demo, no automatic background microphone.
- Real Raspberry Pi, device control, provider billing, search endpoint, Google OAuth, speaker and wake audio validation remain pending.

## 0.2.0 (experimental)

- Home Assistant OS app packaging with private Ingress, no exposed port, and safe simulation default.
- Optional explicitly confirmed HomePod replay and stop via an allowlisted media player.
- Hebrew task completion, cancellation, memory deletion and additional reminder time patterns.
- Exclude local-only outputs and previously memory-enabled cloud turns from memory-disabled model history.
- Expanded automated privacy, ingress and playback tests; physical hardware validation remains pending.
