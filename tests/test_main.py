import sqlite3
from unittest import mock

import pytest

import main

EVENTS = [{"Time": "2026-11-06T17:24:20.0000000+05:00", "Id": 1001, "ProviderName": "test", "Xml": None,
           "Message": "Код ошибки: 0x0000000a (0x1, 0x2, 0x3, 0x4)"}]


@pytest.fixture
def popup():
    with mock.patch.object(main, "show_popup") as show_popup:
        yield show_popup


def test_popup_appears_only_once_for_the_same_crash(popup):
    with mock.patch.object(main, "get_events", return_value=EVENTS):
        main.main()
        main.main()
    popup.assert_called_once()
    assert "IRQL_NOT_LESS_OR_EQUAL" in popup.call_args.args[1]


def test_no_popup_without_crashes(popup):
    with mock.patch.object(main, "get_events", return_value=[]):
        main.main()
    popup.assert_not_called()


def test_popup_explains_log_error(popup):
    with mock.patch.object(main, "get_events", side_effect=RuntimeError("нет доступа")), pytest.raises(SystemExit):
        main.main()
    assert "нет доступа" in popup.call_args.args[1]


def test_popup_explains_history_error(popup):
    with (mock.patch.object(main, "get_events", return_value=EVENTS),
          mock.patch.object(main, "save_incidents", side_effect=sqlite3.OperationalError("диск")),
          pytest.raises(SystemExit)):
        main.main()
    assert "диск" in popup.call_args.args[1]
