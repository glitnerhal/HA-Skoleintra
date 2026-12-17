"""Læser ForældreIntras sider.

Lektie- og ugeplansformatet er udledt af CagosDk/ha-foraeldreintra
(MIT, se NOTICE).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import hashlib
import html as html_lib
import json
import re
from typing import Any
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

from .const import MAX_TEXT
from .models import (
    Child,
    Conversation,
    Homework,
    Message,
    Notice,
    PlanLink,
    WeekPlan,
)

MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "jan",
            "feb",
            "mar",
            "apr",
            "maj",
            "jun",
            "jul",
            "aug",
            "sep",
            "okt",
            "nov",
            "dec",
        ),
        start=1,
    )
}
SUBJECTS = {
    "afleveringsmatematik", "billedkunst", "biologi", "børnehaveklasse", "dansk",
    "engelsk", "fransk", "fysik", "geografi", "historie", "håndværk og design", "idræt",
    "klassens tid", "kristendom", "læsning", "madkundskab", "matematik", "musik",
    "natur/teknologi", "natur/teknik", "n/t", "samfundsfag", "svømning", "tysk",
}  # fmt: skip
BLOCK_TAGS = ("p", "div", "li", "tr", "table", "ul", "ol", "h1", "h2", "h3", "h4", "h5")

_GREETING = re.compile(r"(kære|hej|hey|hallo|halløj|goddag|godmorgen)\b", re.I)
_CHILD_PATH = re.compile(r"/parent/(\d+)/([^/?#]+)(?:/|$)", re.I)
_PLAN_PATH = re.compile(
    r"/weeklyplansandhomework/item/(class|sfo)/(\d{1,2})-(\d{4})", re.I
)
_DIARY_PATH = re.compile(r"weeklyplansandhomework/diary/(?:notes/)?(\d+)", re.I)
_DATE = re.compile(r"(\d{1,2})\.\s*([a-zæøå]{3})[a-zæøå]*\.?\s+(\d{4})", re.I)
_TIME = re.compile(r"\b(\d{1,2})[:.](\d{2})\s*$")
_LABEL = re.compile(r"^([^:\n]{2,30}):\s*(.*)$", re.S)


class PageFormatError(Exception):
    """Siden ser ikke ud som ventet."""


def to_text(fragment: str) -> str:
    """Lav HTML om til læsbar tekst med linjeskift og links."""
    if not fragment:
        return ""
    if "<" not in fragment:
        return _tidy(html_lib.unescape(fragment))
    soup = BeautifulSoup(fragment, "html.parser")
    for junk in soup.find_all(["script", "style"]):
        junk.decompose()
    for node in list(soup.find_all(string=True)):
        node.replace_with(NavigableString(re.sub(r"\s+", " ", str(node))))
    for anchor in soup.find_all("a", href=True):
        url = str(anchor["href"])
        label = anchor.get_text(" ", strip=True)
        if url.startswith(("http://", "https://")) and url.rstrip("/") != label.rstrip(
            "/"
        ):
            anchor.append(f" ({url})")
    for item in soup.find_all("li"):
        item.insert(0, "• ")
    for line_break in soup.find_all("br"):
        line_break.replace_with("\n")
    for block in soup.find_all(BLOCK_TAGS):
        block.insert_before("\n")
        block.append("\n")
    return _tidy(soup.get_text(""))


def _tidy(value: str) -> str:
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in value.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _compact(value: str) -> str:
    return re.sub(r"\n+", "\n", value)


def _parse_date(value: str) -> date | None:
    match = _DATE.search(value)
    if match is None or (month := MONTHS.get(match[2].lower())) is None:
        return None
    try:
        return date(int(match[3]), month, int(match[1]))
    except ValueError:
        return None


def parse_sent(value: str, today: date) -> datetime | None:
    """Læs fx 'Torsdag, 17. dec. 2026 09:15' eller 'I dag 09:15' (lokal tid)."""
    lowered = value.strip().lower()
    if lowered.startswith("i dag"):
        day: date | None = today
    elif lowered.startswith("i går"):
        day = today - timedelta(days=1)
    else:
        day = _parse_date(value)
    if day is None:
        return None
    clock = _TIME.search(lowered)
    hour, minute = (int(clock[1]), int(clock[2])) if clock else (0, 0)
    try:
        return datetime(day.year, day.month, day.day, hour, minute)
    except ValueError:
        return None


def parse_children(html: str, url: str = "") -> list[Child]:
    """Find børnene i menuen og i sidens egen adresse."""
    hrefs = [url] + [
        str(anchor["href"])
        for anchor in BeautifulSoup(html, "html.parser").find_all("a", href=True)
    ]
    children: dict[str, Child] = {}
    for href in hrefs:
        if (match := _CHILD_PATH.search(href)) is None:
            continue
        slug = match[2]
        if slug.lower().endswith("item"):
            slug = slug[:-4]
        if slug:
            children.setdefault(match[1], Child(match[1], slug, unquote(slug)))
    return sorted(children.values(), key=lambda child: child.name.casefold())


def _settings(html: str, name_part: str) -> dict[str, Any] | None:
    """Find det JSON, siden selv bruger til at tegne indholdet."""
    for element in BeautifulSoup(html, "html.parser").find_all(True):
        for name, raw in element.attrs.items():
            if name_part not in name.lower() or not isinstance(raw, str):
                continue
            for candidate in (raw, html_lib.unescape(raw)):
                try:
                    value = json.loads(candidate)
                except ValueError:
                    continue
                if isinstance(value, dict):
                    return value
    return None


def parse_conversations(html: str) -> list[Conversation]:
    """Læs samtalerne i indbakken, nyeste først."""
    settings = _settings(html, "messageconversations")
    if settings is None or not isinstance(settings.get("Conversations"), list):
        raise PageFormatError("Indbakken har et ukendt format")
    return [
        Conversation(
            thread_id=str(item.get("ThreadId") or ""),
            latest_id=str(item["LatestMessageId"]),
            unread=bool(item.get("IsUnread")),
        )
        for item in settings["Conversations"]
        if isinstance(item, dict) and item.get("LatestMessageId")
    ]


def parse_message(payload: dict[str, Any], today: date) -> Message | None:
    """Læs én besked med hele teksten."""
    subject = to_text(str(payload.get("Subject") or ""))
    text = to_text(str(payload.get("BaseText") or ""))[:MAX_TEXT]
    if not subject and not text:
        return None
    sent_label = str(payload.get("SentReceivedDateText") or "")
    message_id = str(payload.get("Id") or "") or _digest(sent_label, subject, text)
    return Message(
        id=message_id,
        subject=subject or "(uden emne)",
        text=text,
        sender=_sender(payload),
        sent=parse_sent(sent_label, today),
        own=payload.get("IsOutbox") is True,
        attachments=_attachments(payload.get("AttachmentsLinks")),
    )


def _notice_title(text: str) -> str:
    """Første linje, der ikke bare er en hilsen."""
    lines = [line for line in text.splitlines() if line]
    title = next(
        (line for line in lines if not (_GREETING.match(line) and len(line) < 50)),
        lines[0] if lines else "",
    )
    return title if len(title) <= 80 else title[:79].rstrip() + "…"


def _notice_people(header: Tag | None) -> tuple[str, str]:
    """Afsender og modtagere, også dem bag 'og 22 andre'."""
    if header is None:
        return "", ""
    spans = header.find_all("span", recursive=False)
    author = spans[0].get_text(" ", strip=True) if spans else ""
    hidden = any("sk-news-show-more-container" in (s.get("class") or []) for s in spans)
    parts = []
    for span in spans[1:]:
        classes = span.get("class") or []
        if "sk-news-item-for" in classes or (hidden and "sk-news-item-and" in classes):
            continue
        parts.append(span.get_text())
    recipients = re.sub(r"\s+", " ", "".join(parts))
    return author, re.sub(r"\s+,", ",", recipients).strip(" ,")


def parse_notices(html: str, today: date) -> list[Notice]:
    """Læs opslagstavlen."""
    soup = BeautifulSoup(html, "html.parser")
    items = soup.select(".sk-news-item")
    if not items and soup.find(attrs={"data-clientlogic-settings-news": True}) is None:
        raise PageFormatError("Opslagstavlen har et ukendt format")
    notices = []
    for item in items:
        body = item.select_one(".sk-user-input")
        text = to_text(body.decode_contents())[:MAX_TEXT] if body else ""
        files = tuple(
            name
            for link in item.select(".sk-attachments-list a")
            if (name := link.get_text(" ", strip=True).rstrip(" ,"))
        )
        if not text and not files:
            continue
        stamp = item.select_one(".sk-news-item-header .sk-news-item-timestamp")
        sent_label, _, updated_label = (
            stamp.get_text(" ", strip=True) if stamp else ""
        ).partition("opdateret")
        expires = item.select_one(".sk-news-item-footer .sk-news-item-timestamp")
        author, recipients = _notice_people(item.select_one(".sk-news-item-author"))
        notices.append(
            Notice(
                id=str(item.get("data-feed-item-id") or "")
                or _digest(sent_label, author, text),
                title=_notice_title(text) or files[0],
                text=text,
                author=author,
                recipients=recipients,
                sent=parse_sent(sent_label, today),
                updated=parse_sent(updated_label, today),
                expires=_parse_date(expires.get_text(" ")) if expires else None,
                attachments=files,
            )
        )
    if items and not notices:
        raise PageFormatError("Opslagene har et ukendt format")
    return notices


def _attachments(value: Any) -> tuple[str, ...]:
    """Navne på vedhæftede filer. Er navnet ukendt, vises kun, at der er en fil."""
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return ()
    names = []
    for item in value:
        name = item if isinstance(item, str) else ""
        if isinstance(item, dict):
            name = next(
                (
                    text
                    for key, text in item.items()
                    if isinstance(text, str)
                    and text.strip()
                    and any(part in key.lower() for part in ("name", "title", "text"))
                ),
                "",
            )
        names.append(to_text(name) or "Vedhæftet fil")
    return tuple(names)


def _sender(payload: dict[str, Any]) -> str:
    for key in ("SenderName", "Sender", "FromName", "From", "AuthorName", "Author"):
        value = payload.get(key)
        if isinstance(value, dict):
            value = value.get("Name") or value.get("FullName")
        if isinstance(value, str) and value.strip():
            return to_text(value)
    return ""


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:20]


def find_diary_id(html: str) -> str | None:
    """Find lektiebogens nummer."""
    match = _DIARY_PATH.search(html)
    return match[1] if match else None


def parse_homework(html: str, child_id: str) -> list[Homework]:
    """Læs lektiebogens noter."""
    result: dict[str, Homework] = {}
    for entry in BeautifulSoup(html, "html.parser").select("ul.sk-list > li"):
        heading = entry.select_one("div.sk-white-box > b")
        content = entry.select_one("div.sk-user-input")
        if heading is None or content is None:
            continue
        label = heading.get_text(" ", strip=True)
        due = _parse_date(label)
        for subject, text in _homework_blocks(content):
            uid = _digest(child_id, due.isoformat() if due else label, subject, text)
            result.setdefault(uid, Homework(uid, due, subject, text))
    return sorted(
        result.values(), key=lambda item: (item.due or date.max, item.subject)
    )


def _homework_blocks(content: Tag) -> list[tuple[str, str]]:
    blocks: list[tuple[str, list[str]]] = []

    def start(subject: str) -> None:
        subject = subject.strip(" :-–").strip()
        blocks.append((subject[:1].upper() + subject[1:], []))

    def add(text: str) -> None:
        for line in _compact(text).splitlines():
            label = _LABEL.match(line)
            if label and label[1].strip().lower() in SUBJECTS:
                start(label[1])
                line = label[2].strip()
            if not line:
                continue
            if not blocks:
                start("")
            blocks[-1][1].append(line)

    for table in content.find_all("table"):
        rows = [row.find_all(["td", "th"]) for row in table.find_all("tr")]
        header = (
            [cell.get_text(strip=True).lower().rstrip(":") for cell in rows[0]]
            if rows
            else []
        )
        if header[:2] != ["fag", "lektier"]:
            continue
        for cells in rows[1:]:
            if len(cells) >= 2 and (text := to_text(cells[1].decode_contents())):
                start(cells[0].get_text(" ", strip=True))
                blocks[-1][1].append(_compact(text))
        table.decompose()
        start("")

    nodes = [node for node in content.contents if str(node).strip()]
    while len(nodes) == 1 and isinstance(nodes[0], Tag) and nodes[0].name == "div":
        nodes = [node for node in nodes[0].contents if str(node).strip()]
    # Løs tekst og fed/kursiv i samme linje hører sammen.
    pending = ""
    for node in nodes:
        if isinstance(node, Tag) and node.name in BLOCK_TAGS:
            if pending:
                _add_fragment(pending, start, add)
                pending = ""
            _add_fragment(node.decode(), start, add)
        else:
            pending += (
                str(node) if isinstance(node, Tag) else html_lib.escape(str(node))
            )
    if pending:
        _add_fragment(pending, start, add)
    return [
        (subject or "Lektier", "\n".join(lines)) for subject, lines in blocks if lines
    ]


def _add_fragment(fragment: str, start: Any, add: Any) -> None:
    """Fed skrift først i et afsnit er fagets navn."""
    soup = BeautifulSoup(fragment, "html.parser")
    bold = soup.find(["strong", "b"])
    if bold is not None:
        title = bold.get_text(" ", strip=True)
        whole = soup.get_text(" ", strip=True)
        if title and len(title) <= 40 and whole.startswith(title):
            rest = whole[len(title) :].strip()
            # "Husk bogen" med fed "Husk" er ikke et fag.
            if (
                title.endswith(":")
                or rest.startswith(":")
                or title.lower().strip(" :") in SUBJECTS
                or not rest
            ):
                bold.extract()
                start(title)
                add(re.sub(r"^\s*:\s*", "", to_text(str(soup))))
                return
    add(to_text(fragment))


def parse_plan_links(html: str, base_url: str) -> list[PlanLink]:
    """Find links til ugeplaner."""
    links: dict[tuple[str, int, int], PlanLink] = {}
    for anchor in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        href = str(anchor["href"])
        if (match := _PLAN_PATH.search(href)) is None:
            continue
        key = (match[1].lower(), int(match[2]), int(match[3]))
        links.setdefault(key, PlanLink(*key, urljoin(base_url, href)))
    return list(links.values())


def parse_week_plan(html: str, link: PlanLink) -> WeekPlan:
    """Læs en ugeplan."""
    settings = _settings(html, "weeklyplansapp")
    plan = settings.get("SelectedPlan") if settings else None
    if not isinstance(plan, dict):
        raise PageFormatError("Ugeplanen har et ukendt format")
    days = []
    for day in plan.get("DailyPlans") or []:
        if isinstance(day, dict) and (text := _lesson_text(day)):
            days.append(
                {
                    "dag": str(day.get("Day") or ""),
                    "dato": str(day.get("FormattedDate") or day.get("Date") or ""),
                    "tekst": text,
                }
            )
    group = str(plan.get("ClassOrGroup") or "").strip()
    return WeekPlan(
        kind=link.kind,
        title=f"Ugeplan for {group}" if group else "Ugeplan",
        week=link.week,
        year=link.year,
        url=link.url,
        general=_lesson_text(plan.get("GeneralPlan")),
        days=tuple(days),
    )


def _lesson_text(plan: Any) -> str:
    if not isinstance(plan, dict):
        return ""
    blocks = []
    for lesson in plan.get("LessonPlans") or []:
        if not isinstance(lesson, dict):
            continue
        text = to_text(str(lesson.get("Content") or ""))
        if not text:
            continue
        subject = lesson.get("Subject")
        title = ""
        if isinstance(subject, dict):
            title = str(
                subject.get("FormattedTitle") or subject.get("Title") or ""
            ).strip()
        if title and title.lower() != "uden angivelse af fag":
            text = f"{title}: {text}"
        blocks.append(text)
    return "\n\n".join(blocks)
