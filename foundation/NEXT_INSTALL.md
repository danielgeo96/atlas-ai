# Atlas development checkpoint — setup when the owner is available

The default simulation runs without secret keys, real device access or payments.
New features in the extended branch:
- Independent credentials and private SQLite databases for owner and up to 8 extra
  profiles; only the owner can inspect overall usage; home access is explicit.
  A shared speaker must use a separate restricted profile. No voice biometrics.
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
- Foreground browser half-duplex continuous conversation: button starts local energy
  VAD, detected turns are transcribed and sent automatically, playback stops listening,
  then next turn. 5-minute session limit, visibility stop, manual stop/interrupt.
  No always-listening background microphone, acoustic echo validation or true
  full-duplex barge-in. VAD first syllables may be clipped; tune with actual mic.
- Candidate Home Assistant custom conversation integration under home_assistant/.
  Syntax checked only; requires actual installed HA version + pipeline STT/TTS.
  Native local intents are separate; no bypass of Atlas device confirmations.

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
   successful read verification; every live write requires explicit confirmation.
6. Install the optional Atlas Agent after confirming HA compatibility, configure a
   restricted shared speaker profile and native Hebrew STT/TTS pipeline. Try the
   HA Voice satellite, select wake word, and verify room range and false activations.
7. Test actual reminder announcements and outages, review personal-data controls,
   timezone, backups, autostart, power and observed metrics before household rollout.

## Smoke tests
Python tests mock external services; browser smoke test on mobile viewport uses
simulation; CI builds and starts Docker. These do not replace actual iPhone,
Home Assistant OS, satellite or provider tests. No real deployment has been done.

## Ready for staged setup
- Use the existing Pi/HA OS candidate first; see DOCS.md and the read-only preflight.
- Test timers and recurring reminders in a local profile before enabling HA notices.
- Optional Apple Calendar (iCloud/CalDAV) is read-only initially, separately allow creation only
  after real agenda verification. Do not authorize any calendar in the public lab.
- Optional generic search needs a configured and trusted SearXNG instance.
- The mobile lab wake demo is a transcript-only logic test; a real local wake
  recognizer and microphone must still be evaluated on-device.

### Private household quick setup (0.4.3)
Use the existing Atlas access password as `setup_token` (never commit it). The
private household preset is retrieved from the existing authenticated Worker,
stored in the local database, and used for owner-only name answers. The
assistant uses the preset for personalized owner conversations; the owner
profile is not voice-biometric identity verification. An existing valid
32+ character `atlas_token` still authenticates the local dashboard. If the
cloud access password is unavailable, the locally cached profile still works.

If no direct model providers are configured, this same setup code reuses the
existing gateway: Gemini Live first (temporary access token), then the existing
free-only Groq/OpenRouter routing. Browser speech recognition uses bounded
16 kHz PCM through the existing gateway; no new model keys are needed.
Provider limits still apply and real-device validation is required.

Weather uses the preset city by default; explicitly named cities are sent
alone to the existing weather endpoint. Examples: "מה מזג האוויר מחר בהנובר",
"מה מזג האוויר היום". Local timers and lists work without a model. An enabled HomePod speaker
receives a short local alarm sound for newly due owner timers; the persistent
inbox remains the fallback if playback fails.

For calendar creation, configure the CalDAV integration for Apple iCloud in
Home Assistant, the approved `calendar_entity`, and calendar write permission.
Example: "תוסיף ליומן מחר ב-15:00 פגישה" prepares a one-hour event. "אשר אירוע"
confirms in that same authenticated conversation; "בטל אירוע" cancels.
No calendar writes happen without confirmation.

For music, install/connect Music Assistant with the existing Spotify Premium account and AirPlay player support. Configure Spotify as the music provider,
then set `music_player` to its actual Home Assistant media_player entity.
Once the live Home Assistant connection is configured, say "תנגן שיר [name]",
"שים פלייליסט [name]", "תשמיע לי שירים של [artist]", or "תפסיק את המוזיקה". Optional `music_entry_id` enables strict Spotify URI search; when only Spotify is configured in Music Assistant, the simpler name-based playback works without it. The service submits play requests
rather than claiming playback has been verified. Spotify Premium must already be available; Atlas and Music Assistant do not add a paid AI or music subscription. Actual device paths, connectivity, HomePod volume
and alarm audibility must be checked on the home network.

### Household accounts and routines (0.4.4)

The existing private household preset creates the second household profile on first boot and keeps its
random credential locally. The administrator can reveal the pairing credential using the household
pairing button; hand it directly to the second household member, not via a public page or chat.
Each person's authenticated device uses their own Atlas token. **A shared microphone still cannot
authenticate people from their speech.** Do not treat name recognition as authentication; on shared
hardware, personal actions must be disabled until a separate verified identity mechanism is available.

On the existing HA installation, connect each person's iCloud calendar (CalDAV) and map distinct
calendar entities. For reminders, map distinct `todo.*` lists using Home Assistant's Apple iCloud
integration or iOS Companion Reminders Sync where supported. No Apple passwords go into Atlas.
Configure the administrator's `calendar_entity`, `calendar_writes_confirmed`, `todo_entity`,
`music_player`, `music_entry_id`, `music_username`, and optionally `music_playlist`.
The member mapping is a private `profiles_json` entry (example values only; replace with actual
entities). When the member id is `partner`, the existing household preset supplies label and
a persisted random token without entering a token manually:

```json
[{"id":"partner","home_access":true,"calendar_entity":"calendar.second_person","calendar_writes":true,"todo_entity":"todo.second_person","music_player":"media_player.shared_speaker","music_entry_id":"actual_ma_entry","music_username":"second_user","music_playlist":"spotify://playlist/ExampleId"}]
```

Music Assistant must have a separate account per person, with provider filtering configured to
that person's authorized Spotify provider. Verify the installed HA/MA version supports Username
on **both** Search and Play media (older versions may need an update). Each Spotify provider
must be authorized by its account holder and may require an existing Premium subscription.
A shared speaker is a shared physical queue. Both profiles' searches and playback requests
carry their respective configured MA username; no automatic fallback to the other profile.
The optional playlist URI is taken from each user's authorized playlist. "תנגן שירים שלי"
uses this specific playlist; it is not an automatic import of all listening history.

Examples: "מה יש לי ביומן היום", "תוסיף לתזכורות באפל לקנות חלב", "תדריך בוקר",
"מה מצב הכלב", "האכלתי [dog]", "טיילתי עם [dog]". The dog log is shared among
home-authorized profiles; private lists and calendar confirmation are separate. The daily
briefing reads the assigned calendar, local tasks and current configured weather on request.
It does not yet include traffic, news, or unattended audio broadcasting.

Optional alert rules (`home_alerts_json`) refer **only** to the reviewed HA allowlist:
```json
[{"entity":"sensor.example_plant","mode":"below","value":20},{"entity":"binary_sensor.example_leak","mode":"equals","value":"on"},{"entity":"sensor.example_plant","mode":"unavailable"}]
```
Alerts poll every minute and create an owner-local reminder once per observed transition.
Confirm actual sensor units, states, thresholds, and availability at installation. Not a
replacement for dedicated leak, security or other safety equipment. No automatic device action.


0.4.5 voice commands: "קבע לי תדריך בוקר כל יום ב-08:00" sets/replaces a
private recurring reminder to request the briefing, "מצב שקט" changes the
profile's answer style to shorter (not speaker volume or alarms), "מצב רגיל"
restores the warm style, and "מה מצב הבית" checks the connectivity of configured
devices for a home-authorized profile. For truly personalized speech on shared
hardware, voice identification, account authorization, and privacy tests remain
required. Do not configure the shared microphone with either personal token.
