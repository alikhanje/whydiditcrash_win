from datetime import datetime, timedelta, timezone

import pytest

from backend import dashboard, metrics
from backend.db import save_dumps, save_incidents
from backend.metrics import FIELDS, MetricsWriter

NOW = datetime.now().astimezone().replace(microsecond=0)
PLACE = "0xfffff80062c3f8a6"


def make_incident(code=0x0A, days_ago=1, incident_type="bsod", last_alive=True, params=("0x1", "0x2", "0x0", PLACE)):
    moment = NOW - timedelta(days=days_ago)
    return {
        "type": incident_type,
        "first_time": moment,
        "last_alive": moment - timedelta(minutes=2) if last_alive else None,
        "bugcheck": {"code": code, "params": list(params)} if code else None,
    }


def make_dump(incident):
    driver = {"name": "vpn.sys", "vendor": "VPN Corp", "product": None, "on_disk": True}
    return {"file": "1.dmp", "crashed_at": (incident["first_time"] - timedelta(minutes=1)).astimezone(timezone.utc),
            "bugcheck": incident["bugcheck"], "crash_driver": driver, "stack_drivers": [driver], "stack_is_exact": True}


def add_sample(moment, **values):
    writer = MetricsWriter()
    writer.add(moment, {**dict.fromkeys(FIELDS), **values})
    writer.close()


def only_card(incident):
    save_incidents([incident])
    [card] = dashboard.build_dashboard(30)["incidents"]
    return card


def test_empty_history():
    data = dashboard.build_dashboard(30)
    assert data["incidents"] == []
    assert data["summary"]["total"] == 0 and data["summary"]["repeated"] == []


def test_newest_crash_is_first_and_period_is_respected():
    save_incidents([make_incident(days_ago=days) for days in (40, 5, 1)])
    times = [card["time"] for card in dashboard.build_dashboard(30)["incidents"]]
    assert len(times) == 2 and times == sorted(times, reverse=True)


def test_known_code_is_explained():
    card = only_card(make_incident())
    assert (card["code"], card["name"], card["type_label"]) == ("0xA", "IRQL_NOT_LESS_OR_EQUAL", "Синий экран")
    assert card["check"] and card["causes"] and card["dump"] is None and card["repeats"] is None


def test_unknown_code_keeps_its_number():
    card = only_card(make_incident(code=0x999))
    assert card["code"] == "0x999" and card["name"] is None and "нет в справочнике" in card["meaning"]


@pytest.mark.parametrize("last_alive, source, minutes", [(True, "log", 2), (False, "reboot", 0)])
def test_crash_time_without_dump(last_alive, source, minutes):
    incident = make_incident(last_alive=last_alive)
    card = only_card(incident)
    assert card["time_source"] == source
    assert datetime.fromisoformat(card["time"]) == incident["first_time"] - timedelta(minutes=minutes)


def test_dump_gives_exact_time_and_suspect():
    incident = make_incident()
    save_dumps([make_dump(incident)])
    card = only_card(incident)
    assert card["time_source"] == "dump"
    assert datetime.fromisoformat(card["time"]) == incident["first_time"] - timedelta(minutes=1)
    assert "vpn.sys (VPN Corp)" in card["dump"]["place"]


def test_samples_and_warnings_reach_the_card():
    incident = make_incident()
    moment = incident["last_alive"] + timedelta(seconds=30)
    add_sample(moment, gpu_temp=95)
    card = only_card(incident)
    assert card["time_source"] == "samples"
    assert card["samples"] == [{**dict.fromkeys(FIELDS), "gpu_temp": 95, "time": int(moment.timestamp())}]
    assert "очень горячей" in card["warnings"][0]


def test_broken_metrics_do_not_hide_the_crash():
    metrics.METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    metrics.METRICS_PATH.write_bytes(b"not a database" * 100)
    assert only_card(make_incident())["samples"] == []


def test_summary_counts_types_and_repeats():
    save_incidents([
        make_incident(days_ago=1), make_incident(days_ago=2),
        make_incident(code=0x999, days_ago=3), make_incident(code=0x999, days_ago=4),
        make_incident(code=None, days_ago=5, incident_type="unexpected_shutdown"),
    ])
    summary = dashboard.build_dashboard(30)["summary"]
    assert summary["total"] == 5
    assert summary["kinds"] == {"bsod": 4, "power_button_hold": 0, "unexpected_shutdown": 1}
    assert {"code": "0xA", "name": "IRQL_NOT_LESS_OR_EQUAL", "count": 2, "same_place": 2} in summary["repeated"]
    assert {"code": "0x999", "name": None, "count": 2, "same_place": 0} in summary["repeated"]
    assert summary["different_codes"] is None


def test_summary_notices_many_different_codes():
    save_incidents([make_incident(code=code, days_ago=day) for day, code in enumerate((0x0A, 0x1E, 0x3B, 0x50), 1)])
    summary = dashboard.build_dashboard(30)["summary"]
    assert summary["different_codes"] == 4 and summary["repeated"] == []
