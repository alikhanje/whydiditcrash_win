# main.py
import ctypes
import time

from backend.db import init_db, save_incident
from backend.reader import CRASH_EVENT_IDS, get_events, group_incidents
from backend.report import build_report
from backend.stop_codes import STOP_CODES


def store_incident(incident):
    code, name = None, None
    if incident["bugcheck"]:
        code = incident["bugcheck"]["code"]
        entry = STOP_CODES.get(code)
        name = entry["name"] if entry else None
    return save_incident(incident["first_time"], incident["type"], code, name)


def show_popup(title, text):
    ctypes.windll.user32.MessageBoxW(0, text, title, 0x40)


def wait_for_db(attempts=10, delay=15):
    for _ in range(attempts):
        try:
            init_db()
            return True
        except Exception:
            time.sleep(delay)
    return False


if __name__ == "__main__":
    if not wait_for_db():
        show_popup("WhyDidItCrash", "Не удалось подключиться к базе данных. Запущен ли Docker?")
        raise SystemExit(1)

    try:
        events = get_events(CRASH_EVENT_IDS, hours=720)
    except RuntimeError as error:
        show_popup("WhyDidItCrash", f"Не удалось прочитать журнал событий:\n{error}")
        raise SystemExit(1)
    incidents = group_incidents(events)

    new_reports = []
    for incident in incidents:
        if store_incident(incident):
            new_reports.append(build_report(incident))

    if new_reports:
        show_popup(
            f"WhyDidItCrash: найдено новых вылетов: {len(new_reports)}",
            "\n\n".join(new_reports[-3:]),
        )