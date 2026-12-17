"""Henter og samler data for én konto."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import random

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import AuthError, ContactsError, SkoleintraClient, SkoleintraError
from .const import (
    DAY_END_HOUR,
    DAY_START_HOUR,
    DOMAIN,
    EVENT_NEW_MESSAGE,
    HOMEWORK_PAST_DAYS,
    ISSUE_CONTACTS,
    MAX_CONVERSATIONS,
    MAX_MESSAGES,
    MESSAGE_DAYS,
    UPDATE_INTERVAL,
)
from .models import Child, Homework, InboxMessage, Message, SchoolData
from .parser import PageFormatError

_LOGGER = logging.getLogger(__name__)

type SkoleintraEntry = ConfigEntry[SkoleintraCoordinator]


def next_interval(now: datetime) -> timedelta:
    """Hver halve time om dagen, ellers først næste morgen."""
    planned = now + UPDATE_INTERVAL
    if DAY_START_HOUR <= planned.hour < DAY_END_HOUR:
        return UPDATE_INTERVAL
    morning = planned.replace(hour=DAY_START_HOUR, minute=0, second=0, microsecond=0)
    if planned.hour >= DAY_END_HOUR:
        morning += timedelta(days=1)
    return morning - now + timedelta(seconds=random.randint(0, 600))


class SkoleintraCoordinator(DataUpdateCoordinator[SchoolData]):
    """Henter beskeder, lektier og ugeplaner."""

    config_entry: SkoleintraEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SkoleintraEntry,
        client: SkoleintraClient,
        children: list[Child],
    ) -> None:
        """Opret coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.children = children
        # Kun id'er gemmes på disken, aldrig beskedernes tekst.
        self._store: Store[dict] = Store(
            hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True
        )
        self._seen: list[str] | None = None
        self._done: dict[str, str] = {}
        self._cache: dict[str, list[Message]] = {}
        self._new: list[InboxMessage] = []
        # Sættes i async_setup_entry, før entiteterne oprettes.
        self.account_device_id = ""
        # Automationer lytter først lidt efter, at Home Assistant er startet.
        self.ready = False

    async def _async_setup(self) -> None:
        stored = await self._store.async_load() or {}
        self._seen = stored.get("seen")
        self._done = stored.get("done", {})

    def _stored(self) -> dict:
        return {"seen": self._seen, "done": self._done}

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self._stored, 1)

    async def async_flush(self) -> None:
        """Gem straks, så intet går tabt ved genindlæsning."""
        await self._store.async_save(self._stored())

    def is_done(self, uid: str) -> bool:
        """Er lektien krydset af?"""
        return uid in self._done

    @callback
    def set_done(self, uid: str, done: bool) -> None:
        """Kryds en lektie af, eller fortryd."""
        if done:
            self._done[uid] = dt_util.now().date().isoformat()
        else:
            self._done.pop(uid, None)
        self._save()
        self.async_update_listeners()

    async def _async_update_data(self) -> SchoolData:
        now = dt_util.now()
        self.update_interval = next_interval(now)
        old = self.data or SchoolData()
        data = SchoolData(
            messages=old.messages,
            homework=dict(old.homework),
            plans=dict(old.plans),
            last_success=old.last_success,
        )
        succeeded = False
        for name, step in (
            ("Beskeder", self._update_messages),
            ("Lektier", self._update_homework),
            ("Ugeplaner", self._update_plans),
        ):
            try:
                await step(data, now)
            except AuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except ContactsError as err:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    f"{ISSUE_CONTACTS}_{self.config_entry.entry_id}",
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=ISSUE_CONTACTS,
                )
                raise UpdateFailed(str(err)) from err
            except (SkoleintraError, PageFormatError) as err:
                # Behold de gamle data, og vis fejlen på statussensoren.
                data.errors[name] = str(err)
                _LOGGER.warning("%s kunne ikke hentes: %s", name, err)
            else:
                succeeded = True
        if not succeeded:
            raise UpdateFailed("; ".join(sorted(set(data.errors.values()))))
        ir.async_delete_issue(
            self.hass, DOMAIN, f"{ISSUE_CONTACTS}_{self.config_entry.entry_id}"
        )
        if not data.errors:
            data.last_success = dt_util.utcnow()
        return data

    async def _update_messages(self, data: SchoolData, now: datetime) -> None:
        today = now.date()
        found: dict[str, tuple[Message, set[str], bool]] = {}
        cache: dict[str, list[Message]] = {}
        failed = 0
        total = 0
        for child in self.children:
            conversations = await self.client.conversations(child)
            for conversation in conversations[:MAX_CONVERSATIONS]:
                key = conversation.key
                if key not in cache:
                    total += 1
                    if key in self._cache:
                        cache[key] = self._cache[key]
                    else:
                        try:
                            cache[key] = await self.client.messages(
                                child, conversation, today
                            )
                        except PageFormatError as err:
                            failed += 1
                            _LOGGER.warning("En besked kunne ikke læses: %s", err)
                            continue
                for message in cache[key]:
                    _, names, unread = found.setdefault(
                        message.id, (message, set(), False)
                    )
                    names.add(child.name)
                    found[message.id] = (message, names, unread or conversation.unread)
        if failed and failed == total:
            raise PageFormatError("Beskederne har et ukendt format")
        self._cache = cache

        cutoff = today - timedelta(days=MESSAGE_DAYS)
        messages = [
            InboxMessage(message, tuple(sorted(names)), unread)
            for message, names, unread in found.values()
            if message.sent is None or message.sent.date() >= cutoff
        ]
        messages.sort(key=lambda item: item.message.sent or datetime.max, reverse=True)
        data.messages = messages[:MAX_MESSAGES]

        # Første gang er alt gammelt nyt.
        if self._seen is not None:
            known = set(self._seen)
            fresh = datetime(now.year, now.month, now.day) - timedelta(days=7)
            self._new += [
                item
                for item in data.messages
                if item.message.id not in known
                and not item.message.own
                and (item.message.sent is None or item.message.sent >= fresh)
            ]
        merged = list(dict.fromkeys([*found, *(self._seen or [])]))[:1000]
        if merged != self._seen:
            self._seen = merged
            self._save()

    async def _update_homework(self, data: SchoolData, now: datetime) -> None:
        cutoff = now.date() - timedelta(days=HOMEWORK_PAST_DAYS)
        for child in self.children:
            items: list[Homework] = await self.client.homework(child)
            data.homework[child.id] = [
                item for item in items if item.due is None or item.due >= cutoff
            ]
        # Afkrydsninger ældre end 60 dage er ligegyldige.
        limit = (now.date() - timedelta(days=60)).isoformat()
        kept = {uid: day for uid, day in self._done.items() if day >= limit}
        if kept != self._done:
            self._done = kept
            self._save()

    async def _update_plans(self, data: SchoolData, now: datetime) -> None:
        weeks = [
            (now + timedelta(days=offset)).date().isocalendar()[:2] for offset in (0, 7)
        ]
        for child in self.children:
            links = [
                link
                for link in await self.client.plan_links(child)
                if (link.year, link.week) in weeks
            ]
            links.sort(key=lambda link: (link.year, link.week, link.kind))
            data.plans[child.id] = [await self.client.week_plan(link) for link in links]

    @callback
    def fire_new_messages(self) -> None:
        """Fortæl automationer om nye beskeder.

        Hændelsen indeholder kun id og børn, fordi hændelser gemmes i historikken.
        """
        if not self.ready:
            return
        new, self._new = self._new, []
        for item in sorted(new, key=lambda m: m.message.sent or datetime.max):
            self.hass.bus.async_fire(
                EVENT_NEW_MESSAGE,
                {"besked_id": item.message.id, "boern": list(item.children)},
            )
