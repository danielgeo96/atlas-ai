"""Local config flow. Secrets are not included in logs."""
import voluptuous as vol
import aiohttp
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .client import AtlasClient

class AtlasConfigFlow(config_entries.ConfigFlow,domain="atlas_agent"):
    VERSION=1
    async def async_step_user(self,user_input=None):
        errors={}
        if user_input is not None:
            try:
                client=AtlasClient(async_get_clientsession(self.hass),user_input["url"],user_input["token"],user_input["allow_http"])
                await client.status()
            except (ValueError,aiohttp.ClientError,TimeoutError):
                errors["base"]="cannot_connect"
            else:
                return self.async_create_entry(title="Atlas",data=user_input)
        schema=vol.Schema({vol.Required("url"):str,vol.Required("token"):str,vol.Optional("allow_http",default=False):bool})
        return self.async_show_form(step_id="user",data_schema=schema,errors=errors)
