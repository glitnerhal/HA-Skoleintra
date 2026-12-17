"""Opsætning af Skoleintra."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    AuthError,
    ContactsError,
    SkoleintraClient,
    SkoleintraError,
    normalize_host,
)
from .const import CONF_CHILDREN, CONF_HOST, DOMAIN

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class SkoleintraConfigFlow(ConfigFlow, domain=DOMAIN):
    """Spørg om skole og login."""

    VERSION = 1

    async def _login(
        self, host: str, username: str, password: str
    ) -> tuple[list[dict[str, str]], str | None]:
        client = SkoleintraClient(
            async_create_clientsession(self.hass), host, username, password
        )
        try:
            children = await client.login()
        except AuthError:
            return [], "invalid_auth"
        except ContactsError:
            return [], "confirm_contacts"
        except SkoleintraError:
            return [], "cannot_connect"
        return [{"id": c.id, "slug": c.slug, "name": c.name} for c in children], None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Første opsætning."""
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            try:
                host = normalize_host(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                await self.async_set_unique_id(f"{host}:{username.lower()}")
                self._abort_if_unique_id_configured()
                children, error = await self._login(
                    host, username, user_input[CONF_PASSWORD]
                )
                if error is None:
                    return self.async_create_entry(
                        title=f"Skoleintra ({host.split('.')[0]})",
                        data={
                            CONF_HOST: host,
                            CONF_USERNAME: username,
                            CONF_PASSWORD: user_input[CONF_PASSWORD],
                            CONF_CHILDREN: children,
                        },
                    )
                errors["base"] = error
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): PASSWORD,
            }
        )
        suggested = {k: v for k, v in (user_input or {}).items() if k != CONF_PASSWORD}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Adgangskoden virker ikke længere."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Bed om ny adgangskode."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            children, error = await self._login(
                entry.data[CONF_HOST],
                entry.data[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            if error is None:
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                        CONF_CHILDREN: children,
                    },
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD}),
            errors=errors,
        )
