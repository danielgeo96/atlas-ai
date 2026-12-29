# Atlas Agent — Home Assistant Voice / Assist integration candidate

This is a custom Home Assistant conversation platform following the current
ConversationEntity API. It bridges text from HA Assist to Atlas and returns text
for Assist's configured speech engine. It intentionally does not advertise direct
Home Assistant control: configure Assist's local intent handling separately.
It is syntax checked but has not been installed or run on a real HA instance.

## Once Atlas Core is running on a trusted reachable host
1. Use the automatically provisioned dedicated shared profile in Atlas 0.4.7
   (administrator dashboard pairing button); no personal account mappings.
   Never enter an owner or partner credential. For the add-on route configure
   the verified exact private HA Core source IP as assist_peer_ip; only the
   authenticated shared status/chat routes become reachable from that peer.
   Review shared device permissions before enabling home voice writes.
2. Copy the atlas_agent directory under HA's /config/custom_components/.
3. Restart HA, add Atlas Agent under Settings > Devices & services, enter private
   Atlas URL and shared profile token. HTTPS recommended; opt in for trusted HTTP.
4. Under Settings > Voice assistants, choose Atlas conversation agent, configure
   Hebrew STT/TTS already available in HA and select the satellite pipeline.
   Wake word and listening are provided by HA hardware/pipeline, not this adapter.
5. Test read-only text first, then voice, then native intents with safe exposed
   device subset. Confirm that shared speaker cannot access personal data.

HA uses its own STT/TTS engines for this adapter; the Atlas web voice pipeline is
separate. For Groq/Azure to serve HA directly, a separate Wyoming speech bridge or
HA STT/TTS entities can be implemented and verified after checking the actual HA
version and hardware capabilities. No existing HA setup has been changed.
Reference: https://developers.home-assistant.io/docs/core/entity/conversation/

## Voice Preview Edition purchase readiness (candidate, 2026-12-30)

Voice PE is a Home Assistant Assist satellite, not a USB microphone for the
Atlas web page. The existing `atlas_agent` is a text conversation bridge.
Use the Assist UI on a phone to validate it **before buying hardware**:
- Pair a restricted shared profile with a private HA Core peer address; the
  adapter checks that it is not an admin/personal profile on each turn.
- Select Atlas as the conversation agent in a separate pipeline, with
  working Hebrew STT and TTS. Test typed Hebrew first while signed in to HA,
  then a recorded spoken question; verify responses reach Atlas and not
  the default conversation agent. Verify a missing conversation/device ID
  does not reuse another caller's context.
- [Home Assistant's local voice guide](https://www.home-assistant.io/voice_control/voice_remote_local_assistant/)
  describes open-ended Whisper and Piper. A Raspberry Pi 4 may take roughly
  eight seconds for Whisper transcription alone; verify performance and actual
  Hebrew TTS availability on the installed hardware. Speech-to-Phrase is not
  suitable for unrestricted questions. Using Atlas's existing Groq
  transcription requires a separate supported Assist STT bridge; it is not
  automatically supplied by this conversation integration.
- [Voice PE](https://www.home-assistant.io/voice-pe/) can use this pipeline after
  it is validated. Keep the wake-word selection and free-only provider constraints;
  do not promise always-on processing or a custom Hebrew wake word without
  testing the device. Do not expose a public HTTP endpoint just to enable a
  browser microphone; use an explicitly configured private trusted HTTPS path.
- An entrance light requires its actual HA entity ID, explicit allowlist and
  exact aliases (e.g. "אור בכניסה", "אור הכניסה"); voice writes are separately
  opt-in and restricted to lights. Never guess a switch ID or broaden access
  to other household devices.

This candidate changes the GitHub 0.4.8 foundation only. The reported installed
1.2.0 and packaged 1.2.1 were not available in this repository. Port and verify
against that source before producing an installable upgrade. No live provider
queries, HomePod audio, smart-home writes or account secrets were used.
