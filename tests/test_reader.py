import subprocess
from datetime import datetime, timezone
from unittest import mock

import pytest

from backend.reader import (
    get_events, group_incidents, normalize_code, parse_bugcheck, parse_kernel_power, parse_last_alive,
)

NS = "http://schemas.microsoft.com/win/2004/08/events/event"
LAST_ALIVE_BINARY = (
    "EA070B0005000600110012002F006400EA070B00050006000C0012002F006400"
    "DC0500003C00000001000000DC050000010000001E0000000100000007000000"
)


def make_event(time, event_id, xml=None, message=""):
    return {"Time": time, "Id": event_id, "ProviderName": "test", "Message": message, "Xml": xml}


def kernel_power_xml(code, param1="0x0"):
    return (
        f"<Event xmlns='{NS}'><EventData>"
        f"<Data Name='BugcheckCode'>{code}</Data><Data Name='BugcheckParameter1'>{param1}</Data>"
        "<Data Name='BugcheckParameter2'>0xff</Data><Data Name='BugcheckParameter3'>0x0</Data>"
        "<Data Name='BugcheckParameter4'>0x0</Data></EventData></Event>"
    )


def last_alive_xml(binary=LAST_ALIVE_BINARY):
    return f"<Event xmlns='{NS}'><EventData><Data>17:18:47</Data><Binary>{binary}</Binary></EventData></Event>"


def test_parse_bugcheck_extracts_code_and_params():
    message = (
        "Компьютер был перезагружен после критической ошибки. "
        "Код ошибки: 0x0000000a (0x0000000000002028, 0x00000000000000ff, "
        "0x0000000000000000, 0xfffff80062c3f8a6). Дамп памяти сохранён"
    )
    result = parse_bugcheck(message)
    assert result["code"] == 10
    assert len(result["params"]) == 4


def test_parse_bugcheck_returns_none_without_code():
    assert parse_bugcheck("просто текст без кода") is None


def test_incident_is_bsod_when_1001_present():
    events = [
        make_event("2026-10-24T16:02:29.9026535+05:00", 41),
        make_event("2026-10-24T16:02:39.2368771+05:00", 1001),
    ]
    incidents = group_incidents(events)
    assert len(incidents) == 1
    assert incidents[0]["type"] == "bsod"


def test_incident_is_unexpected_shutdown_when_only_41():
    events = [make_event("2026-10-24T18:47:21.9491036+05:00", 41)]
    assert group_incidents(events)[0]["type"] == "unexpected_shutdown"


def test_distant_events_become_separate_incidents():
    events = [
        make_event("2026-10-24T16:02:29.9026535+05:00", 41),
        make_event("2026-10-24T18:47:21.9491036+05:00", 41),
    ]
    assert len(group_incidents(events)) == 2


@pytest.mark.parametrize("raw, expected", [
    (0x1000007E, 0x7E),
    (0x0A, 0x0A),
    (0x20001, 0x20001),
    (0xC000021A, 0xC000021A),
    (0xDEADDEAD, 0xDEADDEAD),
])
def test_normalize_code_strips_only_minidump_flag(raw, expected):
    assert normalize_code(raw) == expected


def test_parse_bugcheck_survives_missing_message():
    assert parse_bugcheck(None) is None


def test_parse_kernel_power_extracts_code_and_params():
    result = parse_kernel_power(kernel_power_xml(10, "0x2028"))
    assert result == {"code": 0x0A, "params": ["0x2028", "0xff", "0x0", "0x0"]}


def test_parse_kernel_power_returns_none_without_bugcheck():
    assert parse_kernel_power(kernel_power_xml(0)) is None


def test_incident_is_bsod_when_only_41_has_bugcheck_code():
    events = [make_event("2026-10-24T22:24:52.0000000+05:00", 41, kernel_power_xml(0x154))]
    incident = group_incidents(events)[0]
    assert incident["type"] == "bsod"
    assert incident["bugcheck"]["code"] == 0x154


def test_power_button_hold_is_not_bsod():
    events = [make_event("2026-10-02T17:37:23.0000000+05:00", 41, kernel_power_xml(0x1C8, "0x1b58"))]
    assert group_incidents(events)[0]["type"] == "power_button_hold"


def test_code_from_41_is_used_when_1001_message_is_unreadable():
    events = [
        make_event("2026-10-24T16:02:29.0000000+05:00", 41, kernel_power_xml(10)),
        make_event("2026-10-24T16:02:39.0000000+05:00", 1001, message=None),
    ]
    assert group_incidents(events)[0]["bugcheck"]["code"] == 0x0A


def test_parse_last_alive_reads_utc_time():
    expected = datetime(2026, 11, 6, 12, 18, 47, 100000, tzinfo=timezone.utc)
    assert parse_last_alive(last_alive_xml()) == expected


@pytest.mark.parametrize("xml", [None, last_alive_xml("EA07"), last_alive_xml("00" * 32), last_alive_xml("zz")])
def test_parse_last_alive_returns_none_for_bad_data(xml):
    assert parse_last_alive(xml) is None


@pytest.mark.parametrize("time_6008", ["2026-11-06T17:24:21.0000000+05:00", "2026-11-06T17:24:05.0000000+05:00"])
def test_6008_adds_last_alive_to_incident(time_6008):
    events = [
        make_event("2026-11-06T17:24:10.0000000+05:00", 41, kernel_power_xml(0)),
        make_event(time_6008, 6008, last_alive_xml()),
    ]
    incidents = group_incidents(events)
    assert len(incidents) == 1
    assert incidents[0]["first_time"].strftime("%H:%M:%S") == "17:24:10"
    assert incidents[0]["last_alive"].strftime("%H:%M:%S") == "17:18:47"


def test_6008_alone_does_not_create_incident():
    assert group_incidents([make_event("2026-11-06T17:24:21.0000000+05:00", 6008, last_alive_xml())]) == []


def fake_powershell(returncode, stdout="", stderr=""):
    result = subprocess.CompletedProcess([], returncode, stdout, stderr)
    return mock.patch("backend.reader.subprocess.run", return_value=result)


def test_get_events_raises_when_log_cannot_be_read():
    with fake_powershell(1, stderr="Отказано в доступе"), pytest.raises(RuntimeError, match="Отказано"):
        get_events([41])


def test_get_events_returns_empty_list_when_nothing_found():
    with fake_powershell(0):
        assert get_events([41]) == []
