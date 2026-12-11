from datetime import datetime

import pytest

from backend.report import build_report
from backend.stop_codes import STOP_CODES


def make_incident(incident_type, code=None, last_alive=None):
    return {
        "type": incident_type,
        "first_time": datetime(2026, 11, 6, 17, 24, 10),
        "last_alive": last_alive,
        "bugcheck": {"code": code, "params": []} if code else None,
        "events": [],
    }


@pytest.mark.parametrize("incident_type, code, expected", [
    ("bsod", 0x0A, "IRQL_NOT_LESS_OR_EQUAL"),
    ("bsod", 0x999, "Этого кода пока нет в справочнике"),
    ("bsod", None, "код ошибки разобрать не удалось"),
    ("power_button_hold", 0x1C8, "кнопкой питания"),
    ("unexpected_shutdown", None, "без синего экрана"),
])
def test_report_describes_each_incident_type(incident_type, code, expected):
    assert expected in build_report(make_incident(incident_type, code))


def test_report_shows_both_times_when_last_alive_is_known():
    report = build_report(make_incident("bsod", 0x0A, datetime(2026, 11, 6, 17, 18, 47)))
    assert "Последний раз система работала: 06.11.2026 17:18:47" in report
    assert "Перезагрузка после сбоя: 06.11.2026 17:24:10" in report


def test_report_omits_last_alive_when_unknown():
    assert "Последний раз" not in build_report(make_incident("bsod", 0x0A))


@pytest.mark.parametrize("code", sorted(STOP_CODES))
def test_every_stop_code_has_full_description(code):
    entry = STOP_CODES[code]
    assert set(entry) == {"name", "meaning", "causes", "check"}
    assert all(entry.values())
    report = build_report(make_incident("bsod", code))
    assert entry["name"] in report and entry["check"][0] in report
