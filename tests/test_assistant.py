from datetime import datetime, timedelta
from unittest import mock

import pytest

from backend import assistant, gemini, key_store
from backend.dashboard import incident_id
from backend.db import load_chat, save_incidents

THOUGHT = {"type": "thought", "signature": "abc"}


@pytest.fixture
def crash():
    incident = {"type": "bsod", "first_time": datetime.now().astimezone() - timedelta(days=1), "last_alive": None,
                "bugcheck": {"code": 0x999, "params": ["0x1", "0xfffff80062c3f8a6"]}}
    save_incidents([incident])
    return incident_id(incident)


@pytest.fixture
def google():
    key_store.save_key("key")
    with mock.patch.object(gemini, "ask") as ask:
        ask.side_effect = lambda key, instruction, steps: {
            "text": f"Ответ {len(steps)}", "steps": [THOUGHT, {"type": "model_output"}], "is_cut": False}
        yield ask


def test_key_is_encrypted_on_disk():
    key_store.save_key("my-secret-key")
    assert key_store.load_key() == "my-secret-key"
    assert b"my-secret-key" not in key_store.KEY_PATH.read_bytes()
    key_store.delete_key()
    key_store.delete_key()
    assert key_store.load_key() is None


def test_damaged_key_file_means_no_key():
    key_store.save_key("key")
    key_store.KEY_PATH.write_bytes(b"broken")
    assert key_store.load_key() is None


def test_facts_contain_code_params_and_history(crash):
    facts = assistant.build_facts(30, crash)
    for text in ("Код ошибки: 0x999", "0xfffff80062c3f8a6", "Всего сбоев за 30 дн.: 1", "Windows "):
        assert text in facts


def test_sent_text_is_exactly_what_was_shown(crash, google):
    shown = assistant.open_chat(30, crash)["facts"]
    assistant.ask(30, crash, "")
    [step] = google.call_args.args[2]
    assert step["content"][0]["text"] == f"Данные о сбое:\n\n{shown}\n\nВопрос: {assistant.FIRST_QUESTION}"


def test_conversation_continues_with_unchanged_steps(crash, google):
    assistant.ask(30, crash, "")
    messages = assistant.ask(30, crash, " А дальше? ")["messages"]
    assert [(m["question"], m["answer"]) for m in messages] == [("", "Ответ 1"), ("А дальше?", "Ответ 4")]
    steps = google.call_args.args[2]
    assert steps[1:3] == [THOUGHT, {"type": "model_output"}]
    assert steps[3] == gemini.user_step("А дальше?")
    assert assistant.open_chat(30, crash)["messages"] == messages


def test_failed_question_is_not_saved(crash, google):
    google.side_effect = gemini.GeminiError("нет связи")
    with pytest.raises(gemini.GeminiError):
        assistant.ask(30, crash, "Почему?")
    assert load_chat(crash) is None


def test_chat_can_be_started_again(crash, google):
    assistant.ask(30, crash, "")
    assistant.forget(crash)
    assert assistant.open_chat(30, crash)["messages"] == []


def test_saved_answer_is_visible_without_key(crash, google):
    assistant.ask(30, crash, "")
    key_store.delete_key()
    chat = assistant.open_chat(30, crash)
    assert not chat["connected"] and len(chat["messages"]) == 1


@pytest.mark.parametrize("number_shift, question, expected", [
    (1, "", "нет в истории"), (0, "x" * 2001, "слишком длинный"),
])
def test_wrong_question_is_not_sent(crash, google, number_shift, question, expected):
    with pytest.raises(assistant.AssistantError, match=expected):
        assistant.ask(30, crash + number_shift, question)
    google.assert_not_called()


def test_empty_next_question_is_not_sent(crash, google):
    assistant.ask(30, crash, "")
    with pytest.raises(assistant.AssistantError, match="Напишите вопрос"):
        assistant.ask(30, crash, "  ")
    assert google.call_count == 1


def test_question_needs_key(crash):
    with pytest.raises(assistant.AssistantError, match="подключите Gemini"):
        assistant.ask(30, crash, "")


@pytest.mark.parametrize("text, expected", [
    (r"C:\Users\Ivan\App Data\game.exe упал", "game.exe упал"),
    (r"a.exe, \\SERVER\share\b.sys и D:/x y/c.exe", "a.exe, b.sys и c.exe"),
    (r"папка C:\Users\Ivan", "папка [скрыто]"),
    ("Меня зовут ivan, ПК HOME-PC", "Меня зовут [скрыто], ПК [скрыто]"),
    ("Ivanhoe.sys", "Ivanhoe.sys"),
    ("см. https://example.com/a и 10:30", "см. https://example.com/a и 10:30"),
])
def test_personal_data_is_removed(monkeypatch, text, expected):
    monkeypatch.setenv("USERNAME", "Ivan")
    monkeypatch.setenv("COMPUTERNAME", "HOME-PC")
    assert assistant.remove_personal(text) == expected


def test_common_user_name_does_not_damage_text(monkeypatch):
    monkeypatch.setenv("USERNAME", "User")
    monkeypatch.setenv("COMPUTERNAME", "HOME-PC")
    monkeypatch.setattr(assistant.Path, "home", lambda: assistant.Path("C:/Users/User"))
    assert assistant.remove_personal("User-mode driver") == "User-mode driver"
