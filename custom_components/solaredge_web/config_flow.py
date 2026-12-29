"""Config flow for SolarEdge Web."""
from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import SolarEdgeWebClient
from .const import (
    CONF_PASSWORD,
    CONF_PVOUTPUT_API_KEY,
    CONF_PVOUTPUT_SYSTEM_ID,
    CONF_SITE_ID,
    CONF_USERNAME,
    DOMAIN,
)
from .exceptions import SolarEdgeWebAuthException, SolarEdgeWebException

_LOGGER = logging.getLogger(__name__)


class SolarEdgeWebConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for SolarEdge Web."""

    VERSION = 1

    _reauth_entry: ConfigEntry | None = None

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
                self._site_name = site_name
                self._data = {
                    CONF_USERNAME: user_input[CONF_USERNAME],
                    CONF_PASSWORD: user_input[CONF_PASSWORD],
                    CONF_SITE_ID: str(user_input[CONF_SITE_ID]),
                }
                return await self.async_step_pvoutput()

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

    async def async_step_pvoutput(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Handle optional PVOutput configuration."""
        if user_input is not None:
            self._data[CONF_PVOUTPUT_API_KEY] = user_input.get(CONF_PVOUTPUT_API_KEY, "")
            self._data[CONF_PVOUTPUT_SYSTEM_ID] = user_input.get(CONF_PVOUTPUT_SYSTEM_ID, "")
            return self.async_create_entry(title=self._site_name, data=self._data)

        return self.async_show_form(
            step_id="pvoutput",
            data_schema=vol.Schema({
                vol.Optional(CONF_PVOUTPUT_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_PVOUTPUT_SYSTEM_ID): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
            }),
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> FlowResult:
        """Handle reauthentication initiated by Home Assistant."""
        if hasattr(self, "_get_reauth_entry"):
            self._reauth_entry = self._get_reauth_entry()
        else:
            entry_id = self.context.get("entry_id")
            if entry_id:
                self._reauth_entry = self.hass.config_entries.async_get_entry(entry_id)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Confirm reauthentication with a new password."""
        errors: dict[str, str] = {}
        entry = self._reauth_entry
        if entry is None:
            return self.async_abort(reason="reauth_failed")

        username = entry.data[CONF_USERNAME]
        site_id = str(entry.data[CONF_SITE_ID])

        if user_input is not None:
            new_password = user_input[CONF_PASSWORD]
            try:
                session = async_get_clientsession(self.hass)
                client = SolarEdgeWebClient(
                    username=username,
                    password=new_password,
                    session=session,
                )
                await client.async_login()
                await client.async_get_site_details(site_id)
            except SolarEdgeWebAuthException:
                errors["base"] = "invalid_auth"
            except SolarEdgeWebException:
                errors["base"] = "cannot_connect"
            except Exception as exc:
                _LOGGER.exception("Unexpected error during reauth: %s", exc)
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    data={**entry.data, CONF_PASSWORD: new_password},
                    reason="reauth_successful",
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }),
            description_placeholders={CONF_USERNAME: username},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return SolarEdgeWebOptionsFlow(config_entry)


class SolarEdgeWebOptionsFlow(OptionsFlow):
    """Handle options flow for PVOutput settings."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        """Initialize options flow."""
        self._config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Manage PVOutput options."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_PVOUTPUT_API_KEY: user_input.get(CONF_PVOUTPUT_API_KEY, ""),
                    CONF_PVOUTPUT_SYSTEM_ID: user_input.get(CONF_PVOUTPUT_SYSTEM_ID, ""),
                },
            )

        schema = vol.Schema({
            vol.Optional(CONF_PVOUTPUT_API_KEY): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
            vol.Optional(CONF_PVOUTPUT_SYSTEM_ID): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            ),
        })

        suggested_values = {
            CONF_PVOUTPUT_API_KEY: (
                self._config_entry.options[CONF_PVOUTPUT_API_KEY]
                if CONF_PVOUTPUT_API_KEY in self._config_entry.options
                else self._config_entry.data.get(CONF_PVOUTPUT_API_KEY, "")
            ),
            CONF_PVOUTPUT_SYSTEM_ID: (
                self._config_entry.options[CONF_PVOUTPUT_SYSTEM_ID]
                if CONF_PVOUTPUT_SYSTEM_ID in self._config_entry.options
                else self._config_entry.data.get(CONF_PVOUTPUT_SYSTEM_ID, "")
            ),
        }

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, suggested_values),
        )
