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
