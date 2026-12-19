"""Blueprintene indlæses og kører med Home Assistants egen validering (fiktive data)."""
import pathlib
import shutil
from datetime import datetime, timedelta

from homeassistant.core import SupportsResponse
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

BP = pathlib.Path(__file__).parents[1] / "blueprints/automation/skoleintra"


def _phone(hass):
    entry = MockConfigEntry(domain="mobile_app", data={"webhook_id": "w1"})
    entry.add_to_hass(hass)
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mobile_app", "w1")}, name="Fars telefon"
    )


async def _load(hass, path, inputs):
    dst = pathlib.Path(hass.config.path("blueprints/automation/skoleintra"))
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy(BP / path, dst)
    assert await async_setup_component(hass, "automation", {"automation": {
        "id": "t", "use_blueprint": {"path": f"skoleintra/{path}", "input": inputs}}})
    await hass.async_block_till_done()
    assert [s.state for s in hass.states.async_all("automation")] == ["on"]


async def test_beskeder_og_opslag(hass):
    tlf = _phone(hass)
    push = async_mock_service(hass, "notify", "mobile_app_fars_telefon")
    hass.states.async_set("sensor.skoleintra_beskeder", 1, {"beskeder": [
        {"id": "7", "emne": "Juleklip", "tekst": "Husk saks.", "afsender": "Lærer Test", "boern": ["Sofie"]}]})
    hass.states.async_set("sensor.skoleintra_opslag", 1, {"opslag": [
        {"id": "9", "titel": None, "tekst": "Skolen er lukket fredag.", "afsender": "Kontoret", "boern": ["Sofie", "Emil"]}]})
    await _load(hass, "beskeder_og_opslag.yaml", {"telefoner": [tlf.id], "link": "/skole/oversigt",
                                                  "stille_fra": "00:00:00", "stille_til": "00:00:00"})

    hass.bus.async_fire("skoleintra_ny_besked", {"besked_id": "7", "boern": ["Sofie"]})
    await hass.async_block_till_done()
    assert push[0].data["title"] == "Sofie: Juleklip"
    assert push[0].data["message"] == "Lærer Test\nHusk saks."
    assert push[0].data["data"] == {"push": {"interruption-level": "active"}, "group": "skoleintra",
                                    "url": "/skole/oversigt", "clickAction": "/skole/oversigt"}

    hass.bus.async_fire("skoleintra_nyt_opslag", {"opslag_id": "9", "boern": ["Sofie", "Emil"]})
    await hass.async_block_till_done()
    assert push[1].data["title"] == "Sofie og Emil: Nyt opslag"

    hass.bus.async_fire("skoleintra_ny_besked", {"besked_id": "findes-ikke", "boern": []})
    await hass.async_block_till_done()
    assert len(push) == 2


async def test_uden_lyd_om_natten(hass):
    tlf = _phone(hass)
    push = async_mock_service(hass, "notify", "mobile_app_fars_telefon")
    hass.states.async_set("sensor.skoleintra_beskeder", 1, {"beskeder": [
        {"id": "7", "emne": "Nat", "tekst": "x", "afsender": "", "boern": []}]})
    nu = dt_util.now()
    fra = (nu - timedelta(minutes=5)).strftime("%H:%M:%S")
    til = (nu + timedelta(minutes=5)).strftime("%H:%M:%S")
    await _load(hass, "beskeder_og_opslag.yaml", {"telefoner": [tlf.id], "stille_fra": fra, "stille_til": til,
                                                  "send_opslag": False})
    hass.bus.async_fire("skoleintra_ny_besked", {"besked_id": "7", "boern": []})
    hass.bus.async_fire("skoleintra_nyt_opslag", {"opslag_id": "9", "boern": []})
    await hass.async_block_till_done()
    assert len(push) == 1
    assert push[0].data["title"] == "Nat" and push[0].data["message"] == "x"
    assert push[0].data["data"] == {"push": {"interruption-level": "passive"}, "group": "skoleintra"}


async def test_lektier_til_i_morgen(hass):
    tlf = _phone(hass)
    push = async_mock_service(hass, "notify", "mobile_app_fars_telefon")
    barn = MockConfigEntry(domain="skoleintra")
    barn.add_to_hass(hass)
    sofie = dr.async_get(hass).async_get_or_create(config_entry_id=barn.entry_id, identifiers={("skoleintra", "1")}, name="Sofie")
    from homeassistant.helpers import entity_registry as er
    er.async_get(hass).async_get_or_create("todo", "skoleintra", "l1", suggested_object_id="skoleintra_lektier_sofie", device_id=sofie.id)
    imorgen = (dt_util.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    async_mock_service(hass, "todo", "get_items", supports_response=SupportsResponse.ONLY, response={
        "todo.skoleintra_lektier_sofie": {"items": [
            {"summary": "Dansk: Læs side 4", "description": "Læs side 4 og 5", "due": imorgen},
            {"summary": "Matematik", "due": "2000-01-01"}]}})
    tid = (dt_util.now() + timedelta(minutes=2)).replace(second=0, microsecond=0)
    alle = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    await _load(hass, "lektier_til_i_morgen.yaml", {"telefoner": [tlf.id], "lister": ["todo.skoleintra_lektier_sofie"],
                                                    "tidspunkt": tid.strftime("%H:%M:%S"), "dage": alle})
    async_fire_time_changed(hass, tid + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert push[0].data["title"] == "Lektier til i morgen"
    assert push[0].data["message"] == "Sofie – Dansk: Læs side 4 og 5"
    # Slå automationen fra, så dens tidsudløser ikke hænger efter testen.
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)
