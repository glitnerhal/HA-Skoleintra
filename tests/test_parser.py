from datetime import date, datetime
import pytest
from custom_components.skoleintra import parser as p
from custom_components.skoleintra.api import normalize_host, _trusted


def hw(inner):
    html = f'<ul class="sk-list"><li><div class="sk-white-box"><b>Torsdag, 10. dec. 2026:</b><div class="sk-user-input">{inner}</div></div></li></ul>'
    return [(h.due, h.subject, h.text) for h in p.parse_homework(html, "1")]

D = date(2026, 12, 10)

def test_homework_variants():
    assert hw('<p><strong>Afleveringsopgaver</strong></p><p>Der er "ekstraopgaver"</p><p>Dansk: Læs side 12</p>') == [(D, "Afleveringsopgaver", 'Der er "ekstraopgaver"'), (D, "Dansk", "Læs side 12")]
    assert hw("<p><strong>Husk</strong> bogen i morgen</p>") == [(D, "Lektier", "Husk bogen i morgen")]
    assert hw("Løs tekst uden afsnit") == [(D, "Lektier", "Løs tekst uden afsnit")]
    assert hw("<strong>Dansk:</strong> Læs side 14 &lt;3<br>Skriv") == [(D, "Dansk", "Læs side 14 <3\nSkriv")]
    assert hw("<div><p><b>Engelsk</b></p><p>Øv <i>ord</i></p></div>") == [(D, "Engelsk", "Øv ord")]
    assert hw("<table><tr><th>FAG</th><th>LEKTIER</th></tr><tr><td>Dansk</td><td>Side 1<br>Side 2</td></tr></table><p>Andet</p>") == [(D, "Dansk", "Side 1\nSide 2"), (D, "Lektier", "Andet")]
    assert hw('<p>Se <a href="https://x.dk/a">siden</a></p>') == [(D, "Lektier", "Se siden (https://x.dk/a)")]
    assert hw("<p>Kl. 10: mød op</p>") == [(D, "Lektier", "Kl. 10: mød op")]
    assert hw("<ul><li>Et</li><li>To</li></ul>") == [(D, "Lektier", "• Et\n• To")]

def test_text():
    assert p.to_text("linje 1\nlinje 2 &amp; 3") == "linje 1\nlinje 2 & 3"
    assert p.to_text("<p>a <b>b</b>\n c</p><p>d</p><script>x</script>") == "a b c\n\nd"

def test_dates():
    t = date(2026, 12, 17)
    assert p.parse_sent("Torsdag, 17. dec. 2026 09:15", t) == datetime(2026, 12, 17, 9, 15)
    assert p.parse_sent("I går 07.12", t) == datetime(2026, 12, 16, 7, 12)
    assert p.parse_sent("1. januar 2027", t) == datetime(2027, 1, 1)
    assert p.parse_sent("vrøvl", t) is None

def test_bad_pages():
    with pytest.raises(p.PageFormatError):
        p.parse_conversations("<html></html>")
    with pytest.raises(p.PageFormatError):
        p.parse_week_plan("<html></html>", p.PlanLink("class", 1, 2026, "x"))

def test_host():
    assert normalize_host("Minskole") == "minskole.m.skoleintra.dk"
    assert normalize_host("https://minskole.m.skoleintra.dk/x") == "minskole.m.skoleintra.dk"
    for bad in ("evil.com", "https://evil.com/.skoleintra.dk", "a b", ""):
        with pytest.raises(ValueError):
            normalize_host(bad)
    assert not _trusted("http://a.m.skoleintra.dk/") and not _trusted("https://evilskoleintra.dk/")
    assert not _trusted("https://a.m.skoleintra.dk@evil.com/")
