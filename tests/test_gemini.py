import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from backend import gemini

THOUGHT = {"type": "thought", "signature": "abc"}


def output(*texts):
    return {"type": "model_output", "content": [{"type": "text", "text": text} for text in texts]}


@pytest.fixture
def google(monkeypatch):
    class Google(BaseHTTPRequestHandler):
        status, reply, location, requests = 200, {}, None, []

        def answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.requests.append((self.command, self.path, dict(self.headers), json.loads(body) if body else None))
            content = self.reply if isinstance(self.reply, bytes) else json.dumps(self.reply).encode()
            self.send_response(self.status)
            if self.location:
                self.send_header("Location", self.location)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        do_GET = do_POST = answer

        def log_message(self, *args):
            pass

    Google.requests = []
    server = HTTPServer(("127.0.0.1", 0), Google)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    monkeypatch.setattr(gemini, "API_URL", f"http://127.0.0.1:{server.server_port}/v1beta")
    yield Google
    server.shutdown()
    server.server_close()


def test_request_is_not_stored_and_key_is_only_in_header(google):
    google.reply = {"status": "completed", "steps": [THOUGHT, output("Привет")]}
    steps = [gemini.user_step("Вопрос")]
    assert gemini.ask("secret", "Правила", steps) == {
        "text": "Привет", "steps": [THOUGHT, output("Привет")], "is_cut": False}
    [(method, path, headers, body)] = google.requests
    assert (method, path) == ("POST", "/v1beta/interactions")
    assert {name.lower(): value for name, value in headers.items()}["x-goog-api-key"] == "secret"
    assert body["store"] is False and body["input"] == steps and body["system_instruction"] == "Правила"
    assert "secret" not in path and "secret" not in json.dumps(body)


def test_answer_is_joined_and_marked_when_cut(google):
    google.reply = {"status": "incomplete", "steps": [output("Раз", " "), THOUGHT, output("Два")]}
    answer = gemini.ask("key", "", [])
    assert answer["text"] == "Раз\n\nДва" and answer["is_cut"]


@pytest.mark.parametrize("reply, expected", [
    ({"status": "completed", "steps": []}, "пустой ответ"),
    ({"status": "incomplete", "steps": [THOUGHT]}, "допустимую длину"),
    ({"status": "failed", "errors": [{"code": "safety", "message": "x"}]}, "отказался отвечать (safety)"),
    ([], "непонятный ответ"),
    (b"<html>", "непонятный ответ"),
])
def test_useless_reply_is_explained(google, reply, expected):
    google.reply = reply
    with pytest.raises(gemini.GeminiError, match=expected.replace("(", r"\(").replace(")", r"\)")):
        gemini.ask("key", "", [])


@pytest.mark.parametrize("status, error, expected", [
    (400, {"message": "API key not valid.", "details": [{"reason": "API_KEY_INVALID"}]}, "не принял ключ"),
    (401, {"code": "authentication"}, "не принял ключ"),
    (400, {"message": "User location is not supported for the API use."}, "в вашей стране"),
    (403, {"message": "Your API key was reported as leaked."}, "заблокировал этот ключ"),
    (403, {"message": "Permission denied"}, "Permission denied"),
    (404, {}, "Нужна новая версия"),
    (429, {"code": "quota_exceeded"}, "Дневной лимит"),
    (429, {"code": "rate_limit_exceeded"}, "Подождите минуту"),
    (503, {}, "перегружен"),
    (400, {"message": "Bad field"}, "ошибку 400: Bad field"),
])
@pytest.mark.parametrize("wrap", [lambda error: {"error": error}, lambda error: [{"error": error}]])
def test_errors_are_explained(google, status, error, expected, wrap):
    google.status, google.reply = status, wrap(error)
    with pytest.raises(gemini.GeminiError, match=expected):
        gemini.check_key("key")


@pytest.mark.parametrize("reply", [b"", b"<html>", [], {"error": "text"}, {"error": {"details": ["x"]}}])
def test_unknown_error_format_does_not_break(google, reply):
    google.status, google.reply = 500, reply
    with pytest.raises(gemini.GeminiError, match="перегружен"):
        gemini.check_key("key")


def test_key_is_not_sent_to_another_address(google):
    google.status, google.location = 302, "/elsewhere"
    with pytest.raises(gemini.GeminiError):
        gemini.check_key("key")
    assert len(google.requests) == 1


def test_no_connection_is_explained(monkeypatch):
    monkeypatch.setattr(gemini, "API_URL", "http://127.0.0.1:1")
    with pytest.raises(gemini.GeminiError, match="Нет связи"):
        gemini.check_key("key")
