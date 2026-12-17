"""Sensorer for beskeder, opslag, ugeplaner og status."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import RECENT_DAYS
from .coordinator import SkoleintraCoordinator, SkoleintraEntry
from .entity import SkoleintraEntity
from .models import BoardNotice, Child, InboxMessage, WeekPlan


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkoleintraEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Opret sensorer."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            MessagesSensor(coordinator),
            NoticesSensor(coordinator),
            HomeworkSensor(coordinator),
            StatusSensor(coordinator),
            *(MessagesSensor(coordinator, child) for child in coordinator.children),
            *(NoticesSensor(coordinator, child) for child in coordinator.children),
            *(PlanSensor(coordinator, child) for child in coordinator.children),
        ]
    )


class MessagesSensor(SkoleintraEntity, SensorEntity):
    """Antal beskeder den seneste uge, med fuld tekst som attribut.

    Findes både samlet og for hvert barn.
    """

    _attr_name = "Beskeder"
    _attr_icon = "mdi:email-outline"
    _unrecorded_attributes = frozenset({"beskeder"})

    def __init__(
        self, coordinator: SkoleintraCoordinator, child: Child | None = None
    ) -> None:
        """Opret sensoren."""
        super().__init__(coordinator, "sensor", "beskeder", child)
        self._child = child

    @property
    def _messages(self) -> list[InboxMessage]:
        return [
            item
            for item in self.coordinator.data.messages
            if self._child is None or self._child.name in item.children
        ]

    @property
    def native_value(self) -> int:
        """Antal beskeder den seneste uge."""
        limit = dt_util.now().replace(tzinfo=None) - timedelta(days=RECENT_DAYS)
        return sum(
            item.message.sent is None or item.message.sent >= limit
            for item in self._messages
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Alle beskeder fra den seneste måned, nyeste først."""
        return {
            "beskeder": [
                {
                    "id": item.message.id,
                    "emne": item.message.subject,
                    "tekst": item.message.text,
                    "afsender": item.message.sender,
                    "dato": item.message.sent.isoformat()
                    if item.message.sent
                    else None,
                    "boern": list(item.children),
                    "ulaest": item.unread,
                    "egen": item.message.own,
                    "vedhaeftninger": list(item.message.attachments),
                }
                for item in self._messages
            ]
        }


class NoticesSensor(SkoleintraEntity, SensorEntity):
    """Antal opslag den seneste uge, med fuld tekst som attribut.

    Findes både samlet og for hvert barn.
    """

    _attr_name = "Opslag"
    _attr_icon = "mdi:bulletin-board"
    _unrecorded_attributes = frozenset({"opslag"})

    def __init__(
        self, coordinator: SkoleintraCoordinator, child: Child | None = None
    ) -> None:
        """Opret sensoren."""
        super().__init__(coordinator, "sensor", "opslag", child)
        self._child = child

    @property
    def _notices(self) -> list[BoardNotice]:
        return [
            item
            for item in self.coordinator.data.notices
            if self._child is None or self._child.name in item.children
        ]

    @property
    def native_value(self) -> int:
        """Antal opslag den seneste uge."""
        limit = dt_util.now().replace(tzinfo=None) - timedelta(days=RECENT_DAYS)
        return sum(
            item.notice.sent is None or item.notice.sent >= limit
            for item in self._notices
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Alle opslag, der stadig hænger på tavlen, nyeste først."""
        return {
            "opslag": [
                {
                    "id": item.notice.id,
                    "titel": item.notice.title,
                    "tekst": item.notice.text,
                    "afsender": item.notice.author,
                    "modtagere": item.notice.recipients,
                    "dato": _iso(item.notice.sent),
                    "opdateret": _iso(item.notice.updated),
                    "udloeber": _iso(item.notice.expires),
                    "boern": list(item.children),
                    "vedhaeftninger": list(item.notice.attachments),
                }
                for item in self._notices
            ]
        }


class HomeworkSensor(SkoleintraEntity, SensorEntity):
    """Antal lektier, der ikke er krydset af, med teksten som attribut."""

    _attr_name = "Lektier"
    _attr_icon = "mdi:book-open-variant"
    _unrecorded_attributes = frozenset({"lektier"})

    def __init__(self, coordinator: SkoleintraCoordinator) -> None:
        """Opret sensoren."""
        super().__init__(coordinator, "sensor", "lektier")

    @property
    def _items(self) -> list[dict[str, Any]]:
        items = [
            {
                "barn": child.name,
                "fag": homework.subject,
                "tekst": homework.text,
                "dato": homework.due.isoformat() if homework.due else None,
                "faerdig": self.coordinator.is_done(homework.uid),
            }
            for child in self.coordinator.children
            for homework in self.coordinator.data.homework.get(child.id, [])
        ]
        return sorted(items, key=lambda item: item["dato"] or "9999")

    @property
    def native_value(self) -> int:
        """Antal, der mangler."""
        return sum(not item["faerdig"] for item in self._items)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Alle lektier for alle børn, ældste frist først."""
        return {"lektier": self._items}


class PlanSensor(SkoleintraEntity, SensorEntity):
    """Ugeplan for ét barn."""

    _attr_name = "Ugeplan"
    _attr_icon = "mdi:calendar-text-outline"
    _unrecorded_attributes = frozenset({"planer"})

    def __init__(self, coordinator: SkoleintraCoordinator, child: Child) -> None:
        """Opret sensoren."""
        super().__init__(coordinator, "sensor", "ugeplan", child)
        self._child = child

    @property
    def _plans(self) -> list[WeekPlan]:
        return self.coordinator.data.plans.get(self._child.id, [])

    @property
    def native_value(self) -> str:
        """Om der er en plan for denne uge."""
        year, week, _ = dt_util.now().date().isocalendar()
        current = any((p.year, p.week) == (year, week) for p in self._plans)
        return f"Uge {week}" if current else "Ingen"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Planerne for denne og næste uge."""
        return {
            "planer": [
                {
                    "type": "SFO" if plan.kind == "sfo" else "Klasse",
                    "titel": plan.title,
                    "uge": plan.week,
                    "generelt": plan.general,
                    "dage": list(plan.days),
                    "url": plan.url,
                }
                for plan in self._plans
            ]
        }


class StatusSensor(SkoleintraEntity, SensorEntity):
    """Hvornår alt sidst blev hentet."""

    _attr_name = "Sidst hentet"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SkoleintraCoordinator) -> None:
        """Opret sensoren."""
        super().__init__(coordinator, "sensor", "sidst_hentet")

    @property
    def available(self) -> bool:
        """Vis tidspunktet, også når seneste forsøg fejlede."""
        return self.coordinator.data is not None

    @property
    def native_value(self) -> datetime | None:
        """Seneste gang alt lykkedes."""
        return self.coordinator.data.last_success

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Fejl fra seneste forsøg."""
        return {"fejl": self.coordinator.data.errors}
