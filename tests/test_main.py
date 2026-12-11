import sqlite3
from datetime import datetime, timedelta
from unittest import mock

import pytest

import main


def crash_event(days_ago):
    when = datetime.now().astimezone() - timedelta(days=days_ago)
    return {"Time": when.isoformat(timespec="microseconds"), "Id": 1001, "ProviderName": "test", "Xml": None,
            "Message": "Код ошибки: 0x0000000a (0x1, 0x2, 0x3, 0x4)"}


EVENTS, EARLIER = [crash_event(days_ago=1)], [crash_event(days_ago=2)]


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


def test_popup_counts_repeats_from_history(popup):
    with mock.patch.object(main, "get_events", return_value=EARLIER):
        main.main()
    with mock.patch.object(main, "get_events", return_value=EVENTS):
        main.main()
    assert "встречался 2 раза" in popup.call_args.args[1]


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
