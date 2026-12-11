import http.client
import json
import re
import threading
import time
from unittest import mock

import pytest

from backend import server
from backend.dumps import AccessDenied


@pytest.fixture
def running():
    instance = server.DashboardServer(port=0)
    threading.Thread(target=instance.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield instance
    instance.shutdown()
    instance.server_close()


@pytest.fixture(autouse=True)
def recorder():
    with mock.patch.object(server, "recorder") as fake:
        fake.is_enabled.return_value = False
        yield fake


def ask(instance, path, method="GET", token=True, host=None, body=None):
    connection = http.client.HTTPConnection(*instance.server_address, timeout=5)
    headers = {"Host": host or instance.address}
    if token:
        headers["X-Token"] = instance.token if token is True else token
    connection.request(method, path, body=body, headers=headers)
    response = connection.getresponse()
    content = response.read()
    connection.close()
    return response, content


def ask_json(*args, **kwargs):
    response, content = ask(*args, **kwargs)
    return response.status, json.loads(content)


def test_listens_only_on_this_computer(running):
    assert running.server_address[0] == "127.0.0.1"


def test_page_contains_token_and_is_protected(running):
    response, content = ask(running, "/", token=False)
    assert response.status == 200
    assert f'name="token" content="{running.token}"'.encode() in content
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"


def test_every_file_used_by_the_page_is_served(running):
    _, page = ask(running, "/", token=False)
    files = set(re.findall(r'(?:src|href)="(/[^"]+)"', page.decode()))
    scripts = [name for name in files if name.endswith(".js")]
    while scripts:
        _, script = ask(running, scripts.pop(), token=False)
        new = set(re.findall(r'^import .* from "(/[^"]+)"', script.decode(), re.M)) - files
        files |= new
        scripts += new
    assert files == set(server.PAGES) - {"/"}
    assert all(ask(running, name, token=False)[0].status == 200 for name in files)


@pytest.mark.parametrize("path", ["/../gui.py", "/backend/db.py", "/%2e%2e/gui.py", "/index.html", "//gui.py"])
def test_other_files_are_not_served(running, path):
    assert ask(running, path)[0].status == 404


@pytest.mark.parametrize("token", [False, "wrong", "неверный".encode().decode("latin-1")])
@pytest.mark.parametrize("method, path", [
    ("GET", "/api/report?days=30"), ("GET", "/api/live"), ("POST", "/api/scan?days=30"),
    ("POST", "/api/dumps"), ("POST", "/api/recording?enabled=1"), ("GET", "/api/assistant?days=30&id=1"),
    ("POST", "/api/assistant?days=30&id=1"), ("POST", "/api/assistant/forget?id=1"),
    ("POST", "/api/key"), ("POST", "/api/key/forget"),
])
def test_api_needs_token(running, recorder, method, path, token):
    status, data = ask_json(running, path, method, token=token)
    assert status == 403 and "error" in data
    recorder.enable.assert_not_called()


def test_alive_connection_needs_token(running):
    assert ask(running, "/api/alive?token=wrong", token=False)[0].status == 404


@pytest.mark.parametrize("host", ["evil.example", "evil.example:80", "localhost"])
def test_foreign_host_is_rejected(running, host):
    response, content = ask(running, "/", host=host)
    assert response.status == 403 and running.token.encode() not in content


def test_changes_are_not_allowed_by_get(running, recorder):
    assert ask(running, "/api/recording?enabled=1")[0].status == 404
    recorder.enable.assert_not_called()


@pytest.mark.parametrize("query", ["", "?days=", "?days=0", "?days=-1", "?days=abc", "?days=99999999", "?days=²"])
def test_wrong_period_is_rejected(running, query):
    path = "/api/report" + query.replace("²", "%C2%B2")
    assert ask_json(running, path) == (400, {"error": "Неверный период."})


def test_scan_reads_log_and_returns_report(running):
    with mock.patch.object(server, "scan_log") as scan_log:
        status, data = ask_json(running, "/api/scan?days=30", "POST")
    scan_log.assert_called_once_with(30)
    assert status == 200 and data["days"] == 30 and data["incidents"] == [] and data["recording"] is False


def test_log_failure_is_shown(running):
    with mock.patch.object(server, "scan_log", side_effect=RuntimeError("журнал недоступен")):
        assert ask_json(running, "/api/scan?days=30", "POST") == (500, {"error": "журнал недоступен"})


def test_dumps_are_saved(running):
    with mock.patch.object(server, "read_dumps", return_value=([{"file": "1.dmp"}], ["2.dmp"])), \
            mock.patch.object(server, "save_dumps") as save_dumps:
        assert ask_json(running, "/api/dumps", "POST") == (200, {"count": 1, "errors": ["2.dmp"]})
    save_dumps.assert_called_once_with([{"file": "1.dmp"}])


def test_refused_rights_are_explained(running):
    with mock.patch.object(server, "read_dumps", side_effect=AccessDenied("Нужны права")):
        assert ask_json(running, "/api/dumps", "POST") == (403, {"error": "Нужны права"})


@pytest.mark.parametrize("value, called", [("1", "enable"), ("0", "disable")])
def test_recording_is_switched(running, recorder, value, called):
    assert ask_json(running, f"/api/recording?enabled={value}", "POST")[0] == 200
    assert [call[0] for call in recorder.method_calls] == [called, "is_enabled"]


def test_wrong_recording_value_changes_nothing(running, recorder):
    assert ask_json(running, "/api/recording?enabled=yes", "POST")[0] == 400
    recorder.enable.assert_not_called()
    recorder.disable.assert_not_called()


def test_connection_works_after_request_with_body(running):
    connection = http.client.HTTPConnection(*running.server_address, timeout=5)
    for _ in range(2):
        connection.request("POST", "/api/unknown", body=b"x" * 100, headers={"Host": running.address})
        response = connection.getresponse()
        assert response.status == 404 and response.read()
    connection.close()


def wait_until(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.02)
    return condition()


def test_program_stops_only_after_page_is_closed(running, monkeypatch):
    monkeypatch.setattr(server, "HEARTBEAT_SECONDS", 0.05)
    monkeypatch.setattr(server, "CLOSED_PAGE_TIMEOUT", 0.1)
    assert not running.is_abandoned()
    connection = http.client.HTTPConnection(*running.server_address, timeout=5)
    connection.request("GET", f"/api/alive?token={running.token}", headers={"Host": running.address})
    response = connection.getresponse()
    running._exit_at = 0
    time.sleep(0.2)
    assert not running.is_abandoned()
    response.close()
    connection.close()
    assert wait_until(running.is_abandoned)


def test_program_does_not_stop_while_working(running):
    running._exit_at = 0
    assert running.is_abandoned()
    with running.work_lock:
        assert not running.is_abandoned()


def test_second_start_opens_the_running_dashboard(running, monkeypatch):
    monkeypatch.setattr(server, "PORT", running.server_port)
    monkeypatch.setattr(server, "DashboardServer", mock.Mock(side_effect=OSError))
    opened = []
    server.run_dashboard(opened.append)
    assert opened == [running.url]


def test_busy_port_is_replaced(monkeypatch):
    monkeypatch.setattr(server, "FIRST_PAGE_TIMEOUT", 0)
    other = http.client.socket.create_server(("127.0.0.1", 0))
    real_server, port = server.DashboardServer, other.getsockname()[1]
    monkeypatch.setattr(server, "DashboardServer", lambda port=port: real_server(port))
    monkeypatch.setattr(server, "is_already_open", lambda: False)
    opened = []
    server.run_dashboard(opened.append)
    other.close()
    assert len(opened) == 1 and str(port) not in opened[0]


def test_question_reaches_assistant(running):
    with mock.patch.object(server.assistant, "ask", return_value={"messages": []}) as ask_assistant:
        body = json.dumps({"question": "Почему?"})
        assert ask_json(running, "/api/assistant?days=30&id=5", "POST", body=body) == (200, {"messages": []})
    ask_assistant.assert_called_once_with(30, 5, "Почему?")


@pytest.mark.parametrize("body", [None, "", "[]", "{}", "null", '{"question": 1}', "x" * 20_000])
def test_wrong_body_is_rejected(running, body):
    with mock.patch.object(server.assistant, "ask") as ask_assistant:
        assert ask_json(running, "/api/assistant?days=30&id=5", "POST", body=body)[0] == 400
    ask_assistant.assert_not_called()


@pytest.mark.parametrize("number", ["", "-1", "abc", "9" * 13])
def test_wrong_crash_number_is_rejected(running, number):
    assert ask_json(running, f"/api/assistant?days=30&id={number}") == (400, {"error": "Неверный номер сбоя."})


def test_key_is_saved_only_after_check(running):
    body = json.dumps({"key": " good-key\n"})
    with mock.patch.object(server.gemini, "check_key", side_effect=server.gemini.GeminiError("не принял ключ")):
        assert ask_json(running, "/api/key", "POST", body=body) == (500, {"error": "не принял ключ"})
    assert server.key_store.load_key() is None
    with mock.patch.object(server.gemini, "check_key") as check_key:
        assert ask_json(running, "/api/key", "POST", body=body) == (200, {})
    check_key.assert_called_once_with("good-key")
    assert server.key_store.load_key() == "good-key"
    assert ask_json(running, "/api/key/forget", "POST")[0] == 200
    assert server.key_store.load_key() is None


@pytest.mark.parametrize("key", ["", "  ", "ключ", "two words", "a\r\nX-Header: 1", "x" * 501])
def test_text_that_is_not_a_key_is_not_sent(running, key):
    with mock.patch.object(server.gemini, "check_key") as check_key:
        assert ask_json(running, "/api/key", "POST", body=json.dumps({"key": key}))[0] == 400
    check_key.assert_not_called()


def test_key_is_never_returned_to_the_page(running):
    server.key_store.save_key("my-secret-key")
    for path in ("/", "/api/report?days=30", "/api/live", "/api/assistant?days=30&id=1"):
        assert b"my-secret-key" not in ask(running, path)[1]


def test_program_waits_for_the_answer(running):
    running._exit_at = 0
    with running.assistant_lock:
        assert not running.is_abandoned()
