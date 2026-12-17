import html, json
from unittest.mock import patch
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

HOST = "testskole.m.skoleintra.dk"
BASE = f"https://{HOST}"

LOGIN = '<form action="/Account/IdpLogin" method="post"><input name="__RequestVerificationToken" value="tok"><input name="UserName"><input name="Password" type="password"></form>'
SAML = f'<form action="{BASE}/sso/assertionconsumerservice" method="post"><input name="SAMLResponse" value="abc"></form>'
HOME = '<a href="/parent/1/Sofie/Index">Sofie 3.B</a><a href="/parent/2/Emil/Index">Emil 1.B</a><a href="/parent/1/Sofie/settings">x</a>'


def pin(id, text, author="Lærer Test", to="<span>3.B</span>", sent="16. dec. 2026 13:54", expires="5. jan. 2027", files=()):
    links = "".join(f'<a href="/Faelles/Opslag/{id}/{f}">{f}{"," if i < len(files) - 1 else ""}</a>' for i, f in enumerate(files))
    files_html = f'<div class="sk-attachments-list"><i></i>{links}</div>' if files else ""
    return (f'<div><div class="sk-news-item" data-feed-item-type="skoleintra-pin" data-feed-item-id="{id}"><div class="sk-news-item-body"><div class="sk-news-item-header">'
        f'<div class="sk-news-item-author"><span>{author}</span> <span class="sk-news-item-for"> til </span> {to}</div><div class="sk-news-item-timestamp">{sent}</div></div>'
        f'<div class="sk-news-item-content"><div class="sk-user-input">{text}</div><div class="sk-news-item-footer">{files_html}<div class="sk-news-item-timestamp">Udløbsdato: {expires}</div></div></div></div></div></div>')


MANGE = '<span>1.B, 3.B</span> <span class="sk-news-item-and"> og </span> <span style="display: none" class="sk-news-show-more-container">, 4.A, 4.B</span> <a class="sk-news-show-more-link" href="javascript:void(0);"> 2 andre </a>'


def attr(name, value):
    return f'<div data-clientlogic-settings-{name}="{html.escape(json.dumps(value), quote=True)}"></div>'


class FakeSite:
    """Efterligner ForældreIntra."""

    def __init__(self):
        self.password = "rigtig"
        self.logged_in = False
        self.logins = 0
        self.posts = []
        self.contacts = False
        self.broken = set()
        self.threads = {
            "t1": [{"Id": 11, "Subject": "Nyt om temadagen i 3.B", "BaseText": "<p>Kære forældre</p><p>Vi holder <b>idrætsdag</b> fredag.<br>Husk madpakke.</p>", "SentReceivedDateText": "Torsdag, 17. dec. 2026 09:15", "SenderName": "Lærer Test"}],
        }
        self.pins = {
            "p1": pin("501", "<p>Kære forældre</p><p>Skolen holder <b>åbent hus</b>.</p>", "Kontoret Test", MANGE, "8. dec. 2026 09:30 opdateret 8. dec. 2026 09:33", files=("Plan.pdf", "Brev.docx")),
            "p2": pin("502", "<p>Hej alle!</p><p>Så er ugebrevet ude!</p>", files=("Ugebrev.pdf",)),
        }
        self.board = {"1": ["p1", "p2"], "2": ["p1"]}
        self.inbox = {"1": ["t1"], "2": ["t1"]}
        self.homework = '<ul class="sk-list"><li><div class="sk-white-box"><b>Fredag, 18. dec. 2026:</b><div class="sk-user-input"><p><strong>Dansk:</strong> Læs side 14</p><p>Matematik: side 20-24</p></div></div></li><li><div class="sk-white-box"><b>Mandag, 7. dec. 2026:</b><div class="sk-user-input"><p>Gammel</p></div></div></li></ul>'

    async def request(self, method, url, data=None):
        from custom_components.skoleintra.api import SkoleintraError
        path = url.removeprefix(BASE)
        if method == "POST":
            self.posts.append((path, data))
            if "Password" in data:
                if data["Password"] != self.password:
                    return LOGIN, url
                return SAML, url
            assert "SAMLResponse" in data
            self.logged_in = True
            self.logins += 1
            if self.contacts:
                return "<form method=post><button>Bekræft</button></form>", f"{BASE}/parent/1/Sofie/confirmcontacts"
            return HOME, f"{BASE}/parent/1/Sofie/Index"
        if path == "/Account/IdpLogin" or not self.logged_in:
            return LOGIN, f"{BASE}/Account/IdpLogin"
        for part in self.broken:
            if part in path:
                raise SkoleintraError("fejl 500")
        if "loadmessages" in path:
            thread = path.split("threadId=")[1].split("&")[0]
            return json.dumps(self.threads[thread]), url
        if path.endswith("/messages/conversations"):
            kid = path.split("/")[2]
            return attr("messageconversationswitharchivefunctionality", {"Conversations": [{"ThreadId": t, "LatestMessageId": self.threads[t][-1]["Id"], "IsUnread": True} for t in self.inbox[kid]]}), url
        if path.endswith("/news/pins"):
            return '<div data-clientlogic-settings-news="{}"></div>' + "".join(self.pins[p] for p in self.board[path.split("/")[2]]), url
        if path.endswith("/diary"):
            return '<a href="/parent/1/Sofieitem/weeklyplansandhomework/diary/notes/99">x</a>', url
        if "/diary/notes/99" in path:
            return (self.homework if path.startswith("/parent/1/") else '<ul class="sk-list"></ul>'), url
        if path.endswith("/list"):
            return '<ul><a href="/parent/1/Sofieitem/weeklyplansandhomework/item/class/51-2026">u</a><a href="/parent/1/Sofieitem/weeklyplansandhomework/item/class/40-2026">u</a></ul>' if path.startswith("/parent/1/") else "<ul></ul>", url
        if "/item/class/51-2026" in path:
            return attr("weeklyplansapp", {"SelectedPlan": {"ClassOrGroup": "3.B", "GeneralPlan": {"LessonPlans": [{"Subject": {"Title": "Uden angivelse af fag"}, "Content": "<p>Husk skiftetøj</p>"}]}, "DailyPlans": [{"Day": "Mandag", "FormattedDate": "14. dec.", "LessonPlans": [{"Subject": {"Title": "Dansk"}, "Content": "<p>Vi læser</p>"}]}]}}), url
        raise AssertionError(path)


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    return


@pytest.fixture
def site():
    fake = FakeSite()
    async def request(self, method, url, data=None):
        return await fake.request(method, url, data)
    with patch("custom_components.skoleintra.api.SkoleintraClient._request", request):
        yield fake


@pytest.fixture
def entry(hass):
    e = MockConfigEntry(domain="skoleintra", unique_id=f"{HOST}:mig", data={"host": HOST, "username": "mig", "password": "rigtig", "children": [{"id": "1", "slug": "Sofie", "name": "Sofie"}, {"id": "2", "slug": "Emil", "name": "Emil"}]})
    e.add_to_hass(hass)
    return e
