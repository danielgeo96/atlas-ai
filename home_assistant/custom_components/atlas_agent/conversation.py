"""HA conversation agent; no arbitrary tool execution or direct HA control."""
import aiohttp
from homeassistant.components import conversation
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .client import AtlasClient

async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([AtlasConversation(entry,async_get_clientsession(hass))])

class AtlasConversation(conversation.ConversationEntity):
    _attr_name="Atlas"
    _attr_has_entity_name=True
    _attr_supports_streaming=False

    def __init__(self,entry,session):
        self._attr_unique_id=entry.entry_id
        self.client=AtlasClient(session,entry.data["url"],entry.data["token"],entry.data.get("allow_http",False))

    @property
    def supported_languages(self):return ["he","en"]

    async def _async_handle_message(self,user_input,chat_log):
        try:
            # Recheck profile restrictions after config changes; never forward private memories.
            await self.client.status()
            text=await self.client.ask(user_input.text,user_input.conversation_id,user_input.device_id)
        except (ValueError,aiohttp.ClientError,TimeoutError):
            text="לא הצלחתי להתחבר לאטלס כרגע."
        chat_log.async_add_assistant_content_without_tools(conversation.AssistantContent(agent_id=self.entity_id,content=text))
        return conversation.async_get_result_from_chat_log(user_input,chat_log)
