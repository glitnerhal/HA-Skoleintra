"""Fejlsøgning uden navne, tekster eller login."""

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import SkoleintraEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SkoleintraEntry
) -> dict[str, Any]:
    """Vis kun antal, feltnavne og fejl."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "antal_boern": len(coordinator.children),
        "antal_beskeder": len(data.messages),
        "beskeder_uden_dato": sum(m.message.sent is None for m in data.messages),
        "beskeder_uden_tekst": sum(not m.message.text for m in data.messages),
        "beskeder_uden_afsender": sum(not m.message.sender for m in data.messages),
        "egne_beskeder": sum(m.message.own for m in data.messages),
        "med_vedhaeftning": sum(bool(m.message.attachments) for m in data.messages),
        "antal_opslag": len(data.notices),
        "opslag_uden_dato": sum(n.notice.sent is None for n in data.notices),
        "opslag_uden_afsender": sum(not n.notice.author for n in data.notices),
        "opslag_med_vedhaeftning": sum(
            bool(n.notice.attachments) for n in data.notices
        ),
        "antal_lektier": [len(items) for items in data.homework.values()],
        "antal_ugeplaner": [len(plans) for plans in data.plans.values()],
        "fejl": data.errors,
        "sidst_hentet": data.last_success.isoformat() if data.last_success else None,
        "feltnavne": coordinator.client.seen_fields,
    }
