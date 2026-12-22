"""Config flow for SolarEdge Web."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import SolarEdgeWebClient
from .const import CONF_PASSWORD, CONF_SITE_ID, CONF_USERNAME, DOMAIN, NAME
from .exceptions import SolarEdgeWebAuthException, SolarEdgeWebException

_LOGGER = logging.getLogger(__name__)


class SolarEdgeWebConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for SolarEdge Web."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Handle the initial step."""
        errors: dict = {}

        if user_input is not None:
            try:
                session = async_get_clientsession(self.hass)
                client = SolarEdgeWebClient(
                    username=user_input[CONF_USERNAME],
                    password=user_input[CONF_PASSWORD],
                    session=session,
                )
                await client.async_login()
                details = await client.async_get_site_details(str(user_input[CONF_SITE_ID]))
                site_name = details.get("siteName", user_input[CONF_SITE_ID])
            except SolarEdgeWebAuthException:
                errors["base"] = "invalid_auth"
            except SolarEdgeWebException:
                errors["base"] = "cannot_connect"
            except Exception as exc:
                _LOGGER.exception("Unexpected error: %s", exc)
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(str(user_input[CONF_SITE_ID]))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=site_name,
                    data={
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_SITE_ID: str(user_input[CONF_SITE_ID]),
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_USERNAME): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.EMAIL)
                ),
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_SITE_ID): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
            }),
            errors=errors,
        )
