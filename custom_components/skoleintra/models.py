"""Datamodeller for Skoleintra."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True, slots=True)
class Child:
    """Et barn på forældrekontoen."""

    id: str
    slug: str
    name: str


@dataclass(frozen=True, slots=True)
class Conversation:
    """En samtale i indbakken."""

    thread_id: str
    latest_id: str
    unread: bool

    @property
    def key(self) -> str:
        """Skifter, når der kommer et nyt svar i samtalen."""
        return f"{self.thread_id}:{self.latest_id}"


@dataclass(frozen=True, slots=True)
class Message:
    """En besked med fuld tekst."""

    id: str
    subject: str
    text: str
    sender: str
    sent: datetime | None
    own: bool = False
    attachments: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class InboxMessage:
    """En besked og de børn, den ligger hos."""

    message: Message
    children: tuple[str, ...]
    unread: bool


@dataclass(frozen=True, slots=True)
class Notice:
    """Et opslag på opslagstavlen."""

    id: str
    title: str
    text: str
    author: str
    recipients: str
    sent: datetime | None
    updated: datetime | None
    expires: date | None
    attachments: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BoardNotice:
    """Et opslag og de børn, det gælder."""

    notice: Notice
    children: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Homework:
    """Én lektie."""

    uid: str
    due: date | None
    subject: str
    text: str


@dataclass(frozen=True, slots=True)
class PlanLink:
    """Link til en ugeplan."""

    kind: str
    week: int
    year: int
    url: str


@dataclass(frozen=True, slots=True)
class WeekPlan:
    """En ugeplan for klasse eller SFO."""

    kind: str
    title: str
    week: int
    year: int
    url: str
    general: str
    days: tuple[dict[str, str], ...]


@dataclass(slots=True)
class SchoolData:
    """Alt, hvad der er hentet for kontoen."""

    messages: list[InboxMessage] = field(default_factory=list)
    notices: list[BoardNotice] = field(default_factory=list)
    homework: dict[str, list[Homework]] = field(default_factory=dict)
    plans: dict[str, list[WeekPlan]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    last_success: datetime | None = None
