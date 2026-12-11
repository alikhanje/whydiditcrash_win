from unittest import mock

import pytest

from backend import db


@pytest.mark.parametrize("rowcount, is_new", [(1, True), (0, False)])
def test_save_incident_reports_whether_row_is_new(rowcount, is_new):
    with mock.patch.object(db, "get_connection") as get_connection:
        conn = get_connection.return_value.__enter__.return_value
        conn.execute.return_value.rowcount = rowcount
        assert db.save_incident("2026-11-06T17:24:10+05:00", "bsod", 0x0A) is is_new
