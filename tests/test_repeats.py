from datetime import datetime

import pytest

from backend.repeats import crash_place, find_repeats, most_common_codes
from backend.report import build_report, times

PLACE_A1, PLACE_A2, PLACE_B = "0xfffff80062c3f8a6", "0xfffff8031783f8a6", "0xfffff8033764849b"


def irql(address="0x0"):
    return {"code": 0x0A, "params": ["0x2028", "0xff", "0x0", address]}


def make_incident(bugcheck=None, incident_type="bsod", day=1):
    return {"type": incident_type, "first_time": datetime(2026, 10, day), "last_alive": None, "bugcheck": bugcheck}


def test_same_instruction_has_same_place_after_reboot():
    assert crash_place(irql(PLACE_A1)) == crash_place(irql(PLACE_A2)) == 0x8A6
    assert crash_place(irql(PLACE_B)) != crash_place(irql(PLACE_A1))


@pytest.mark.parametrize("bugcheck", [
    irql("0x0"),                                          # адрес не записан
    irql("0x7ff612345678"),                               # адрес не из ядра
    irql("мусор"),
    {"code": 0x0A, "params": []},
    {"code": 0x154, "params": [PLACE_A1] * 4},            # у этого кода адреса инструкции нет
    {"code": 0x1E, "params": ["0xffffffffc0000005", "0xffffffffffffffff", "0x0", "0x0"]},
])
def test_place_is_unknown(bugcheck):
    assert crash_place(bugcheck) is None


def test_find_repeats_separates_code_and_place():
    history = [make_incident(irql(a)) for a in (PLACE_A1, PLACE_A2, PLACE_B, "0x0")] + [make_incident()]
    same_code, same_place = find_repeats(irql(PLACE_A1), history)
    assert (len(same_code), len(same_place)) == (4, 2)


def test_unknown_places_are_not_treated_as_same():
    history = [make_incident(irql()), make_incident(irql())]
    assert find_repeats(irql(), history) == (history, [])
    assert most_common_codes(history) == [(0x0A, 2, 0)]


def test_report_mentions_repeats_and_dates():
    history = [make_incident(irql(PLACE_A1), day=3), make_incident(irql(PLACE_A2), day=9),
               make_incident(irql(PLACE_B), day=12)]
    report = build_report(history[0], history)
    assert "встречался 3 раза с 03.10.2026 по 12.10.2026" in report
    assert "Из них 2 раза сбой произошёл в одном и том же месте" in report
    assert "одном и том же месте" not in build_report(history[2], history)


def test_report_is_silent_about_single_crash():
    incident = make_incident(irql(PLACE_A1))
    assert "Повторы" not in build_report(incident, [incident])


@pytest.mark.parametrize("count, text", [(2, "2 раза"), (5, "5 раз"), (12, "12 раз"), (21, "21 раз"), (22, "22 раза")])
def test_times_uses_correct_word_form(count, text):
    assert times(count) == text
