import ctypes
import sqlite3

from backend.db import load_incidents, save_incidents
from backend.reader import CRASH_EVENT_IDS, get_events, group_incidents
from backend.report import build_report


def show_popup(title, text):
    ctypes.windll.user32.MessageBoxW(0, text, title, 0x40)


def main():
    try:
        incidents = group_incidents(get_events(CRASH_EVENT_IDS, hours=720))
    except RuntimeError as error:
        show_popup("WhyDidItCrash", f"Не удалось прочитать журнал событий:\n{error}")
        raise SystemExit(1)

    try:
        new_incidents = save_incidents(incidents)
        history = load_incidents(hours=24 * 365)
    except (sqlite3.Error, OSError) as error:
        show_popup("WhyDidItCrash", f"Не удалось сохранить историю вылетов:\n{error}")
        raise SystemExit(1)

    if new_incidents:
        show_popup(
            f"WhyDidItCrash: найдено новых вылетов: {len(new_incidents)}",
            "\n\n".join(build_report(incident, history) for incident in new_incidents[-3:]),
        )


if __name__ == "__main__":
    main()
