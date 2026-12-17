from datetime import datetime, timedelta
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from custom_components.skoleintra.coordinator import next_interval
from custom_components.skoleintra.diagnostics import async_get_config_entry_diagnostics

pytestmark = pytest.mark.freeze_time("2026-12-17 17:30:00+00:00")


@pytest.fixture(autouse=True)
async def tz(hass):
    await hass.config.async_set_time_zone("Europe/Copenhagen")


async def setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def wait(hass, freezer):
    freezer.tick(16)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def todo_items(hass, entity):
    r = await hass.services.async_call("todo", "get_items", {"entity_id": entity, "status": ["needs_action", "completed"]}, blocking=True, return_response=True)
    return r[entity]["items"]


async def test_all_data(hass, site, entry):
    await setup(hass, entry)
    s = hass.states.get("sensor.skoleintra_beskeder")
    assert s.state == "1"
    m = s.attributes["beskeder"][0]
    assert m["tekst"] == "Kære forældre\n\nVi holder idrætsdag fredag.\nHusk madpakke."
    assert m["boern"] == ["Emil", "Sofie"] and m["afsender"] == "Lærer Test"
    items = await todo_items(hass, "todo.skoleintra_lektier_sofie")
    assert [i["summary"] for i in items] == ["Dansk: Læs side 14", "Matematik: side 20-24"]
    assert hass.states.get("todo.skoleintra_lektier_emil").state == "0"
    plan = hass.states.get("sensor.skoleintra_ugeplan_sofie")
    assert plan.state == "Uge 51" and plan.attributes["planer"][0]["generelt"] == "Husk skiftetøj"
    assert hass.states.get("sensor.skoleintra_ugeplan_emil").state == "Ingen"
    assert site.logins == 1
    # Kun login sendes nogensinde.
    assert {p for p, _ in site.posts} == {"/Account/IdpLogin", "/sso/assertionconsumerservice"}


async def test_devices_per_child(hass, site, entry, caplog):
    from homeassistant.helpers import device_registry as dr, entity_registry as er
    site.threads["t2"] = [{"Id": 50, "Subject": "Kun Emil", "BaseText": "x", "SentReceivedDateText": "Torsdag, 17. dec. 2026 09:00"}]
    site.inbox["2"].append("t2")
    # Som installeret med 1.0.2: alt på én enhed
    ereg, dreg = er.async_get(hass), dr.async_get(hass)
    old = dreg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("skoleintra", entry.unique_id)}, name="Skoleintra")
    old_entity = ereg.async_get_or_create("todo", "skoleintra", f"{entry.unique_id}_lektier_1", suggested_object_id="skoleintra_lektier_sofie", config_entry=entry, device_id=old.id)
    await setup(hass, entry)
    devices = {d.name: d for d in dr.async_entries_for_config_entry(dreg, entry.entry_id)}
    assert set(devices) == {"Skoleintra", "Sofie", "Emil"}
    assert devices["Sofie"].via_device_id == devices["Skoleintra"].id == old.id
    assert "deprecated" not in caplog.text
    moved = ereg.async_get(old_entity.entity_id)
    assert moved.id == old_entity.id and moved.device_id == devices["Sofie"].id
    ids = {n: sorted(e.entity_id for e in er.async_entries_for_device(ereg, d.id)) for n, d in devices.items()}
    assert ids == {
        "Skoleintra": ["sensor.skoleintra_beskeder", "sensor.skoleintra_lektier", "sensor.skoleintra_opslag", "sensor.skoleintra_sidst_hentet"],
        "Sofie": ["sensor.skoleintra_beskeder_sofie", "sensor.skoleintra_opslag_sofie", "sensor.skoleintra_ugeplan_sofie", "todo.skoleintra_lektier_sofie"],
        "Emil": ["sensor.skoleintra_beskeder_emil", "sensor.skoleintra_opslag_emil", "sensor.skoleintra_ugeplan_emil", "todo.skoleintra_lektier_emil"]}
    assert hass.states.get("todo.skoleintra_lektier_sofie").name == "Sofie Lektier"
    emner = lambda e: [b["emne"] for b in hass.states.get(e).attributes["beskeder"]]
    assert emner("sensor.skoleintra_beskeder_sofie") == ["Nyt om temadagen i 3.B"]
    assert emner("sensor.skoleintra_beskeder_emil") == ["Nyt om temadagen i 3.B", "Kun Emil"]
    assert len(emner("sensor.skoleintra_beskeder")) == 2
    assert "beskeder" in hass.states.get("sensor.skoleintra_beskeder_sofie").state_info["unrecorded_attributes"]


async def test_new_message_event(hass, site, entry, hass_storage, freezer):
    events = []
    def on(e):
        msgs = hass.states.get("sensor.skoleintra_beskeder").attributes["beskeder"]
        events.append((dict(e.data), next(m["tekst"] for m in msgs if m["id"] == e.data["besked_id"])))
    hass.bus.async_listen("skoleintra_ny_besked", on)
    await setup(hass, entry)
    await wait(hass, freezer)
    assert events == []
    site.threads["t1"].append({"Id": 12, "Subject": "Sv", "BaseText": "Nyt svar", "SentReceivedDateText": "Torsdag, 17. dec. 2026 18:00"})
    await entry.runtime_data.async_refresh(); await hass.async_block_till_done()
    assert events == [({"besked_id": "12", "boern": ["Emil", "Sofie"]}, "Nyt svar")]
    await entry.runtime_data.async_refresh(); await hass.async_block_till_done()
    assert len(events) == 1
    # Ny besked mens HA var slukket
    await hass.config_entries.async_unload(entry.entry_id)
    site.threads["t2"] = [{"Id": 20, "Subject": "Ny", "BaseText": "Hej", "SentReceivedDateText": "Torsdag, 17. dec. 2026 18:10"}]
    site.inbox["2"].insert(0, "t2")
    await setup(hass, entry)
    assert len(events) == 1
    await wait(hass, freezer)
    assert len(events) == 2 and events[1][1] == "Hej"
    assert "Hej" not in str(hass_storage["skoleintra." + entry.entry_id])


async def test_check_off_survives_restart(hass, site, entry):
    await setup(hass, entry)
    e = "todo.skoleintra_lektier_sofie"
    item = (await todo_items(hass, e))[0]
    await hass.services.async_call("todo", "update_item", {"entity_id": e, "item": item["uid"], "status": "completed"}, blocking=True)
    assert hass.states.get(e).state == "1"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("todo", "update_item", {"entity_id": e, "item": item["uid"], "rename": "x"}, blocking=True)
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert hass.states.get(e).state == "1"


async def test_edit_dialog(hass, site, entry):
    """Det, HA's redigeringsvindue sender."""
    site.homework = site.homework.replace("Læs side 14", "Læs side 14<br>Husk bogen")
    await setup(hass, entry)
    e = "todo.skoleintra_lektier_sofie"
    for item in await todo_items(hass, e):
        data = {"entity_id": e, "item": item["uid"], "rename": item["summary"], "status": "completed", "due_date": item["due"]}
        if "description" in item:
            data["description"] = item["description"]
        await hass.services.async_call("todo", "update_item", data, blocking=True)
    assert hass.states.get(e).state == "0"
    for change in ({"due_date": "2027-01-01"}, {"description": "nyt"}, {"rename": "nyt"}, {"due_date": None}):
        with pytest.raises(ServiceValidationError, match="ikke omskrives"):
            await hass.services.async_call("todo", "update_item", data | change, blocking=True)


async def test_partial_failure_keeps_data(hass, site, entry):
    await setup(hass, entry)
    site.broken = {"diary"}
    await entry.runtime_data.async_refresh(); await hass.async_block_till_done()
    assert hass.states.get("todo.skoleintra_lektier_sofie").state == "2"
    assert "Lektier" in hass.states.get("sensor.skoleintra_sidst_hentet").attributes["fejl"]
    site.broken = {"/parent/"}
    await entry.runtime_data.async_refresh(); await hass.async_block_till_done()
    assert hass.states.get("sensor.skoleintra_beskeder").state == "unavailable"
    assert hass.states.get("sensor.skoleintra_sidst_hentet").state != "unavailable"
    site.broken = set()
    await entry.runtime_data.async_refresh(); await hass.async_block_till_done()
    assert hass.states.get("sensor.skoleintra_beskeder").state == "1"


async def test_homework_sensor(hass, site, entry):
    await setup(hass, entry)
    s = hass.states.get("sensor.skoleintra_lektier")
    assert s.state == "2" and "lektier" in s.state_info["unrecorded_attributes"]
    assert s.attributes["lektier"][0] == {"barn": "Sofie", "fag": "Dansk", "tekst": "Læs side 14", "dato": "2026-12-18", "faerdig": False}
    e = "todo.skoleintra_lektier_sofie"
    uid = (await todo_items(hass, e))[0]["uid"]
    await hass.services.async_call("todo", "update_item", {"entity_id": e, "item": uid, "status": "completed"}, blocking=True)
    s = hass.states.get("sensor.skoleintra_lektier")
    assert s.state == "1" and s.attributes["lektier"][0]["faerdig"]


async def test_own_reply_and_attachment(hass, site, entry, freezer):
    events = []
    hass.bus.async_listen("skoleintra_ny_besked", lambda e: events.append(e.data["besked_id"]))
    await setup(hass, entry); await wait(hass, freezer)
    when = "Torsdag, 17. dec. 2026 18:00"
    site.threads["t1"] += [{"Id": 30, "Subject": "Sv", "BaseText": "Tak", "SentReceivedDateText": when, "IsOutbox": True},
        {"Id": 31, "Subject": "Fil", "BaseText": "Se fil", "SentReceivedDateText": when, "IsOutbox": False, "AttachmentsLinks": [{"Url": "/hemmelig", "FileName": "hemmeligplan.pdf"}, {"x": 1}]}]
    await entry.runtime_data.async_refresh(); await hass.async_block_till_done()
    assert events == ["31"]
    m = {b["id"]: b for b in hass.states.get("sensor.skoleintra_beskeder").attributes["beskeder"]}
    assert m["30"]["egen"] and m["31"]["vedhaeftninger"] == ["hemmeligplan.pdf", "Vedhæftet fil"]
    d = await async_get_config_entry_diagnostics(hass, entry)
    assert d["feltnavne"]["vedhaeftning"] == {"Url": "str", "FileName": "str"}
    assert "hemmelig" not in str(d)


async def test_expired_session(hass, site, entry):
    await setup(hass, entry)
    site.logged_in = False
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.last_update_success and site.logins == 2


async def test_wrong_password_starts_reauth_once(hass, site, entry):
    site.password = "ny"
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert sum("Password" in d for _, d in site.posts) == 1
    flow = hass.config_entries.flow.async_progress()[0]
    r = await hass.config_entries.flow.async_configure(flow["flow_id"], {"password": "forkert"})
    assert r["errors"] == {"base": "invalid_auth"}
    r = await hass.config_entries.flow.async_configure(flow["flow_id"], {"password": "ny"})
    await hass.async_block_till_done()
    assert r["reason"] == "reauth_successful" and entry.state is ConfigEntryState.LOADED


async def test_contacts_never_confirmed(hass, site, entry):
    site.contacts = True
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert len(ir.async_get(hass).issues) == 1
    assert all("Account" in p or "sso" in p for p, _ in site.posts)


async def test_config_flow(hass, site):
    r = await hass.config_entries.flow.async_init("skoleintra", context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "evil.com", "username": "mig", "password": "x"})
    assert r["errors"] == {"host": "invalid_host"} and site.posts == []
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "testskole", "username": "mig", "password": "rigtig"})
    await hass.async_block_till_done()
    assert r["type"] == "create_entry" and [c["name"] for c in r["data"]["children"]] == ["Emil", "Sofie"]


async def test_diagnostics_private(hass, site, entry):
    await setup(hass, entry)
    d = str(await async_get_config_entry_diagnostics(hass, entry))
    for secret in ("Sofie", "rigtig", "idrætsdag", "Lærer", "temadagen", "åbent hus", "Plan.pdf", "Kontoret"):
        assert secret not in d
    assert "BaseText" in d


async def test_not_recorded(hass, site, entry):
    await setup(hass, entry)
    from homeassistant.components.recorder.db_schema import StateAttributes
    s = hass.states.get("sensor.skoleintra_beskeder")
    assert "beskeder" in s.state_info["unrecorded_attributes"]


def test_schedule():
    z = dt_util.get_time_zone("Europe/Copenhagen")
    assert next_interval(datetime(2026, 12, 17, 12, 0, tzinfo=z)) == timedelta(minutes=30)
    late = datetime(2026, 12, 17, 21, 45, tzinfo=z)
    assert (late + next_interval(late)).strftime("%d %H") == "18 06"
    night = datetime(2026, 12, 18, 2, 0, tzinfo=z)
    assert (night + next_interval(night)).strftime("%d %H") == "18 06"


async def test_notice_board(hass, site, entry, hass_storage, freezer):
    from tests.conftest import pin
    events = []
    hass.bus.async_listen("skoleintra_nyt_opslag", lambda e: events.append(dict(e.data)))
    await setup(hass, entry); await wait(hass, freezer)
    assert events == []
    s = hass.states.get("sensor.skoleintra_opslag")
    assert s.state == "1" and "opslag" in s.state_info["unrecorded_attributes"]
    assert [(o["id"], o["titel"], o["boern"], o["vedhaeftninger"]) for o in s.attributes["opslag"]] == [
        ("502", "Så er ugebrevet ude!", ["Sofie"], ["Ugebrev.pdf"]),
        ("501", "Skolen holder åbent hus.", ["Emil", "Sofie"], ["Plan.pdf", "Brev.docx"])]
    assert s.attributes["opslag"][1]["udloeber"] == "2027-01-05" and s.attributes["opslag"][1]["opdateret"] == "2026-12-08T09:33:00"
    assert [o["id"] for o in hass.states.get("sensor.skoleintra_opslag_emil").attributes["opslag"]] == ["501"]
    # Samme nye opslag hos begge børn giver kun én hændelse
    site.pins["p3"] = pin("503", "<p>Hemmelig tekst</p>", sent="17. dec. 2026 18:00")
    for kid in site.board.values():
        kid.insert(0, "p3")
    await entry.runtime_data.async_refresh(); await hass.async_block_till_done()
    assert events == [{"opslag_id": "503", "boern": ["Emil", "Sofie"]}]
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done(); await wait(hass, freezer)
    assert len(events) == 1
    assert "Hemmelig" not in str(hass_storage["skoleintra." + entry.entry_id])


async def test_upgrade_does_not_announce_old_notices(hass, site, entry, hass_storage, freezer):
    """Fra 1.0 findes kun de sete beskeder på disken."""
    hass_storage["skoleintra." + entry.entry_id] = {"version": 1, "minor_version": 1, "key": "skoleintra." + entry.entry_id, "data": {"seen": ["11"], "done": {"abc": "2026-12-16"}}}
    events = []
    for name in ("skoleintra_nyt_opslag", "skoleintra_ny_besked"):
        hass.bus.async_listen(name, lambda e: events.append(e.event_type))
    await setup(hass, entry); await wait(hass, freezer)
    assert events == [] and entry.runtime_data.is_done("abc")


async def test_board_failure_keeps_the_rest(hass, site, entry):
    await setup(hass, entry)
    site.broken = {"/news/pins"}
    await entry.runtime_data.async_refresh(); await hass.async_block_till_done()
    assert hass.states.get("sensor.skoleintra_opslag").state == "1" and hass.states.get("sensor.skoleintra_beskeder").state == "1"
    assert list(hass.states.get("sensor.skoleintra_sidst_hentet").attributes["fejl"]) == ["Opslag"]
