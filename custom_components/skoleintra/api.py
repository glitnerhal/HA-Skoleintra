"""Henter sider fra ForældreIntra. Sender aldrig andet end login."""

from __future__ import annotations

import asyncio
from datetime import date
import json
import re
from typing import Any
from urllib.parse import quote, urljoin, urlparse

from aiohttp import ClientError, ClientSession
from bs4 import BeautifulSoup, Tag

from .const import HOST_SUFFIX
from .models import (
    Child,
    Conversation,
    Homework,
    Message,
    Notice,
    PlanLink,
    WeekPlan,
)
from .parser import (
    PageFormatError,
    find_diary_id,
    parse_children,
    parse_conversations,
    parse_homework,
    parse_message,
    parse_notices,
    parse_plan_links,
    parse_week_plan,
)


class SkoleintraError(Exception):
    """Noget gik galt."""


class AuthError(SkoleintraError):
    """Forkert brugernavn eller adgangskode."""


class ContactsError(SkoleintraError):
    """ForældreIntra vil have kontaktoplysningerne bekræftet af et menneske."""


def normalize_host(value: str) -> str:
    """Gør 'minskole' eller en hel adresse til et værtsnavn."""
    host = value.strip().lower()
    host = (urlparse(host).hostname or "") if "://" in host else host.split("/")[0]
    if re.fullmatch(r"[a-z0-9-]+", host):
        host = f"{host}.m{HOST_SUFFIX}"
    if not re.fullmatch(r"[a-z0-9.-]+", host) or not host.endswith(HOST_SUFFIX):
        raise ValueError("Ikke en ForældreIntra-adresse")
    return host


def _trusted(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and (parsed.hostname or "").endswith(HOST_SUFFIX)


class SkoleintraClient:
    """Klient til én forældrekonto."""

    def __init__(
        self, session: ClientSession, host: str, username: str, password: str
    ) -> None:
        """Gem login og adresse."""
        self._session = session
        self._base = f"https://{normalize_host(host)}"
        self._username = username
        self._password = password
        self._logged_in = False
        self._timeout = 30
        # Kun feltnavne og typer, aldrig indhold. Bruges til fejlsøgning.
        self.seen_fields: dict[str, dict[str, str]] = {}

    async def _request(
        self, method: str, url: str, data: dict[str, str] | None = None
    ) -> tuple[str, str]:
        if not _trusted(url):
            raise SkoleintraError("ForældreIntra henviste til en ukendt adresse")
        try:
            async with asyncio.timeout(self._timeout):
                async with self._session.request(method, url, data=data) as response:
                    if response.status >= 400:
                        raise SkoleintraError(
                            f"ForældreIntra svarede med fejl {response.status}"
                        )
                    return await response.text(), str(response.url)
        except (ClientError, TimeoutError) as err:
            raise SkoleintraError("ForældreIntra kunne ikke kontaktes") from err

    @staticmethod
    def _form_with(html: str, *names: str) -> Tag | None:
        for form in BeautifulSoup(html, "html.parser").find_all("form"):
            if all(form.find(attrs={"name": name}) for name in names):
                return form
        return None

    @staticmethod
    def _check_contacts(url: str) -> None:
        if urlparse(url).path.rstrip("/").lower().endswith("/confirmcontacts"):
            raise ContactsError("Kontaktoplysningerne skal bekræftes i ForældreIntra")

    async def login(self) -> list[Child]:
        """Log ind og returnér børnene på kontoen."""
        self._logged_in = False
        html, url = await self._request("GET", f"{self._base}/Account/IdpLogin")
        sent_login = False
        for _ in range(6):
            self._check_contacts(url)
            if (form := self._form_with(html, "SAMLResponse")) is not None:
                fields = self._fields(form)
            elif (form := self._form_with(html, "UserName", "Password")) is not None:
                if sent_login:
                    raise AuthError("Brugernavn eller adgangskode blev afvist")
                sent_login = True
                fields = self._fields(form) | {
                    "RoleType": "Parent",
                    "UserName": self._username,
                    "Password": self._password,
                }
            else:
                break
            html, url = await self._request(
                "POST", urljoin(url, str(form.get("action") or url)), fields
            )
        children = parse_children(html, url)
        if not children:
            raise SkoleintraError("Forsiden med børnene blev ikke fundet efter login")
        self._logged_in = True
        return children

    @staticmethod
    def _fields(form: Tag) -> dict[str, str]:
        return {
            str(field["name"]): str(field.get("value") or "")
            for field in form.find_all("input", attrs={"name": True})
        }

    async def _get(self, path: str) -> tuple[str, str]:
        """Hent en side, og log ind igen, hvis sessionen er udløbet."""
        target = urljoin(self._base, path)
        for attempt in range(2):
            if not self._logged_in:
                await self.login()
            html, url = await self._request("GET", target)
            self._check_contacts(url)
            if (
                self._form_with(html, "UserName", "Password") is None
                and self._form_with(html, "SAMLResponse") is None
            ):
                return html, url
            self._logged_in = False
            if attempt:
                break
        raise SkoleintraError("ForældreIntra afviste sessionen efter nyt login")

    def _note(self, name: str, value: Any) -> None:
        if not isinstance(value, dict):
            return
        seen = self.seen_fields.setdefault(name, {})
        for key, item in value.items():
            if item is not None or key not in seen:
                seen[str(key)] = type(item).__name__
            if key == "AttachmentsLinks" and isinstance(item, list) and item:
                self._note("vedhaeftning", item[0])

    async def conversations(self, child: Child) -> list[Conversation]:
        """Hent indbakkens samtaler."""
        html, _ = await self._get(
            f"/parent/{child.id}/{child.slug}/messages/conversations"
        )
        return parse_conversations(html)

    async def messages(
        self, child: Child, conversation: Conversation, today: date
    ) -> list[Message]:
        """Hent alle beskeder i en samtale."""
        base = f"/parent/{child.id}/{child.slug}/messages/conversations"
        latest = quote(conversation.latest_id, safe="")
        if conversation.thread_id:
            path = (
                f"{base}/loadmessagesforselectedconversation"
                f"?threadId={quote(conversation.thread_id, safe='')}"
                f"&takeFromRootMessageId={latest}&takeToMessageId=0&searchRequest="
            )
        else:
            path = f"{base}/getmessageforthreadlessconversation?messageId={latest}"
        raw, _ = await self._get(path)
        try:
            payload = json.loads(raw)
        except ValueError as err:
            raise PageFormatError("Beskeden har et ukendt format") from err
        items = payload if isinstance(payload, list) else [payload]
        result = []
        for item in items:
            if not isinstance(item, dict):
                continue
            self._note("besked", item)
            if (message := parse_message(item, today)) is not None:
                result.append(message)
        return result

    async def notices(self, child: Child, today: date) -> list[Notice]:
        """Hent opslagstavlen."""
        html, _ = await self._get(f"/parent/{child.id}/{child.slug}/news/pins")
        return parse_notices(html, today)

    async def homework(self, child: Child) -> list[Homework]:
        """Hent lektier."""
        base = f"/parent/{child.id}/{child.slug}item/weeklyplansandhomework/diary"
        html, url = await self._get(base)
        diary_id = find_diary_id(url) or find_diary_id(html)
        if diary_id is None:
            return []
        html, _ = await self._get(f"{base}/notes/{diary_id}")
        return parse_homework(html, child.id)

    async def plan_links(self, child: Child) -> list[PlanLink]:
        """Hent oversigten over ugeplaner."""
        html, _ = await self._get(
            f"/parent/{child.id}/{child.slug}item/weeklyplansandhomework/list"
        )
        return parse_plan_links(html, self._base)

    async def week_plan(self, link: PlanLink) -> WeekPlan:
        """Hent én ugeplan."""
        html, _ = await self._get(link.url)
        return parse_week_plan(html, link)
