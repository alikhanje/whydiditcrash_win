from datetime import datetime, timedelta

from backend.db import load_incidents, save_incidents

NOW = datetime.now().astimezone()
BUGCHECK = {"code": 0x0A, "params": ["0x2028", "0xff", "0x0", "0x0"]}


def make_incident(when=NOW, incident_type="bsod", bugcheck=BUGCHECK, last_alive=None):
    return {"first_time": when, "last_alive": last_alive, "type": incident_type, "bugcheck": bugcheck}


def test_saved_incident_is_loaded_unchanged():
    incident = make_incident(last_alive=NOW - timedelta(minutes=5))
    save_incidents([incident])
    assert load_incidents(hours=1) == [incident]


def test_incident_without_code_is_loaded_unchanged():
    incident = make_incident(incident_type="unexpected_shutdown", bugcheck=None)
    save_incidents([incident])
    assert load_incidents(hours=1) == [incident]


def test_large_stop_code_fits():
    save_incidents([make_incident(bugcheck={"code": 0xC000021A, "params": []})])
    assert load_incidents(hours=1)[0]["bugcheck"]["code"] == 0xC000021A


def test_save_returns_only_new_incidents():
    old, new = make_incident(NOW - timedelta(hours=1)), make_incident()
    assert save_incidents([old]) == [old]
    assert save_incidents([old, new]) == [new]
    assert save_incidents([old, new]) == []


def test_incident_cut_by_period_border_is_not_duplicated():
    full = make_incident(last_alive=NOW - timedelta(minutes=5))
    cut = make_incident(NOW + timedelta(seconds=10))
    save_incidents([full])
    assert save_incidents([cut]) == []
    assert load_incidents(hours=1) == [full]


def test_full_incident_completes_partial_one():
    full = make_incident(last_alive=NOW - timedelta(minutes=5))
    save_incidents([make_incident(NOW + timedelta(seconds=10), bugcheck=None)])
    assert save_incidents([full]) == []
    assert load_incidents(hours=1) == [full]


def test_known_code_is_not_replaced_with_empty_one():
    save_incidents([make_incident()])
    save_incidents([make_incident(incident_type="unexpected_shutdown", bugcheck=None)])
    assert load_incidents(hours=1) == [make_incident()]


def test_load_respects_period_and_order():
    old, recent, latest = (make_incident(NOW - timedelta(hours=h)) for h in (50, 10, 1))
    save_incidents([latest, old, recent])
    assert load_incidents(hours=24) == [recent, latest]
