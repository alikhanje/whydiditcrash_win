import json
import urllib.error
import urllib.request

API_URL = "https://generativelanguage.googleapis.com/v1beta"
API_REVISION = "2026-05-20"
MODEL = "gemini-4-hydrogen"
THINKING_LEVEL = "medium"
MAX_OUTPUT_TOKENS = 16_000
ANSWER_TIMEOUT, CHECK_TIMEOUT = 180, 20


class GeminiError(RuntimeError):
    pass


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


opener = urllib.request.build_opener(NoRedirects)


def check_key(key):
    send(key, f"models/{MODEL}", timeout=CHECK_TIMEOUT)


def ask(key, instruction, steps):
    reply = send(key, "interactions", {
        "model": MODEL,
        "system_instruction": instruction,
        "input": steps,
        "generation_config": {"thinking_level": THINKING_LEVEL, "max_output_tokens": MAX_OUTPUT_TOKENS},
        "store": False,
    }, timeout=ANSWER_TIMEOUT)
    new_steps = reply.get("steps") or []
    text = "\n\n".join(
        part["text"].strip()
        for step in new_steps if step.get("type") == "model_output"
        for part in step.get("content") or [] if part.get("type") == "text" and part.get("text", "").strip()
    )
    if not text:
        raise GeminiError(explain_empty_reply(reply))
    return {"text": text, "steps": new_steps, "is_cut": reply.get("status") == "incomplete"}


def user_step(text):
    return {"type": "user_input", "content": [{"type": "text", "text": text}]}


def send(key, path, data=None, timeout=CHECK_TIMEOUT):
    request = urllib.request.Request(
        f"{API_URL}/{path}",
        data=None if data is None else json.dumps(data).encode(),
        headers={"x-goog-api-key": key, "Content-Type": "application/json", "Api-Revision": API_REVISION},
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            reply = json.load(response)
    except urllib.error.HTTPError as error:
        with error:
            raise GeminiError(explain_error(error.code, read_error(error))) from None
    except TimeoutError:
        raise GeminiError("Gemini не ответил вовремя. Попробуйте ещё раз.") from None
    except (urllib.error.URLError, OSError):
        raise GeminiError("Нет связи с Gemini. Проверьте интернет.") from None
    except ValueError:
        raise GeminiError("Gemini прислал непонятный ответ. Попробуйте ещё раз.") from None
    if not isinstance(reply, dict):
        raise GeminiError("Gemini прислал непонятный ответ. Попробуйте ещё раз.")
    return reply


def read_error(response):
    try:
        body = json.load(response)
        if isinstance(body, list):
            body = body[0]
        error = body["error"]
        details = [d.get("reason") for d in error.get("details") or [] if isinstance(d, dict)]
        return {"message": str(error.get("message") or ""),
                "reasons": {str(r).upper() for r in (error.get("code"), error.get("status"), *details) if r}}
    except (ValueError, LookupError, TypeError, AttributeError, OSError):
        return {"message": "", "reasons": set()}


def explain_error(status, error):
    message, reasons = error["message"], error["reasons"]
    if status == 401 or "API_KEY_INVALID" in reasons:
        return "Gemini не принял ключ. Проверьте, что он скопирован целиком, или создайте новый."
    if "location is not supported" in message.lower():
        return "Gemini недоступен в вашей стране."
    if "leaked" in message.lower():
        return "Google заблокировал этот ключ, потому что он попал в открытый доступ. Создайте новый."
    if status == 403:
        return ("Google не разрешил запрос с этим ключом. Проверьте в AI Studio, что ключ активен, "
                f"а возраст в аккаунте Google не меньше 18 лет. Ответ Google: {message or 'без пояснения'}")
    if status == 402:
        return "На счёте Gemini закончились средства."
    if status == 404:
        return f"Модель {MODEL} больше недоступна. Нужна новая версия программы."
    if status == 429:
        if "QUOTA_EXCEEDED" in reasons:
            return "Дневной лимит Gemini закончился. Попробуйте завтра."
        return "Слишком много запросов к Gemini. Подождите минуту; если не поможет, закончился дневной лимит."
    if status >= 500:
        return "Gemini сейчас перегружен. Попробуйте через пару минут."
    return f"Gemini вернул ошибку {status}: {message or 'без пояснения'}"


def explain_empty_reply(reply):
    codes = [str(e["code"]) for e in reply.get("errors") or [] if isinstance(e, dict) and e.get("code")]
    if codes:
        return f"Gemini отказался отвечать ({', '.join(codes)}). Попробуйте задать вопрос иначе."
    if reply.get("status") == "incomplete":
        return "Gemini не уложился в допустимую длину ответа. Попробуйте задать вопрос проще."
    return "Gemini прислал пустой ответ. Попробуйте ещё раз."
