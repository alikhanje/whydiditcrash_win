import sqlite3
import sys
import threading
import tkinter as tk
from tkinter import ttk

from backend import recorder
from backend.db import load_dumps, load_incidents, save_dumps, save_incidents
from backend.dumps import HELPER_FLAG, AccessDenied, read_dumps, run_helper
from backend.metrics import samples_before_crash
from backend.minidump import find_dump
from backend.reader import CRASH_EVENT_IDS, get_events, group_incidents
from backend.report import build_report, build_summary

TYPE_LABELS = {
    "bsod": "Синий экран",
    "power_button_hold": "Кнопка питания",
    "unexpected_shutdown": "Выключение",
}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("WhyDidItCrash")
        self.geometry("820x520")
        self.reports = []  # тексты в том же порядке, что и строки списка


        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="Период, дней:").pack(side="left")
        self.days = tk.StringVar(value="30")
        ttk.Combobox(
            top, textvariable=self.days, values=["1", "7", "30", "90", "365"],
            width=5, state="readonly",
        ).pack(side="left", padx=6)
        self.button = ttk.Button(top, text="Проверить", command=self.start_scan)
        self.button.pack(side="left", padx=(12, 6))
        self.dumps_button = ttk.Button(top, text="Разобрать минидампы", command=self.start_dumps)
        self.dumps_button.pack(side="left", padx=(0, 12))
        self.status = ttk.Label(top, text="Нажмите «Проверить»")
        self.status.pack(side="left")


        self.recording = tk.BooleanVar(value=recorder.is_enabled())
        ttk.Checkbutton(
            self, text="Записывать температуру, память и загрузку ПК в фоне (включается вместе с Windows)",
            variable=self.recording, command=self.toggle_recording,
        ).pack(anchor="w", padx=10, pady=(0, 8))

        body = ttk.Frame(self, padding=(10, 0, 10, 10))
        body.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(body, width=32, exportselection=False)
        self.listbox.pack(side="left", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self.show_selected)
        self.text = tk.Text(body, wrap="word", state="disabled",font=("Segoe UI",11),padx=12,pady=10)
        self.text.pack(side="left", fill="both", expand=True, padx=(10, 0))
        if self.recording.get():
            self.toggle_recording()

    def start_scan(self):
        self.start(self.scan, "Проверяю журнал Windows...")

    def start_dumps(self):
        self.start(self.scan_dumps, "Читаю минидампы, подтвердите запрос Windows...")

    def start(self, task, status):
        self.set_buttons("disabled")
        self.status.config(text=status)
        hours = int(self.days.get()) * 24
        threading.Thread(target=task, args=(hours,), daemon=True).start()

    def toggle_recording(self):
        try:
            if self.recording.get():
                recorder.enable()
            else:
                recorder.disable()
        except OSError as error:
            self.recording.set(recorder.is_enabled())
            self.show_error("Не удалось изменить запись", str(error))

    def set_buttons(self, state):
        self.button.config(state=state)
        self.dumps_button.config(state=state)

    def scan_dumps(self, hours):
        try:
            dumps, errors = read_dumps()
            save_dumps(dumps)
        except AccessDenied as error:
            self.after(0, self.show_error, "Минидампы не прочитаны", str(error))
            return
        except Exception as error:
            self.after(0, self.show_error, "Ошибка при чтении минидампов", f"Не удалось разобрать минидампы:\n{error}")
            return
        note = f", разобрано минидампов: {len(dumps)}"
        if errors:
            note += f", не удалось: {len(errors)}"
        self.scan(hours, note)

    def scan(self, hours, note=""):
        try:
            incidents = group_incidents(get_events(CRASH_EVENT_IDS, hours=hours))
        except Exception as error:
            self.after(0, self.show_error, "Ошибка при чтении журнала",
                       f"Не удалось прочитать журнал событий:\n{error}")
            return
        dumps = []
        try:
            save_incidents(incidents)
            incidents, dumps = load_incidents(hours), load_dumps()
        except (sqlite3.Error, OSError):
            note += " (история недоступна)"
        self.after(0, self.show_results, incidents, self.build_rows(incidents, dumps), note)

    @staticmethod
    def build_rows(incidents, dumps):
        rows = [("Сводка за период", build_summary(incidents))] if len(incidents) > 1 else []
        for incident in reversed(incidents):
            dump = find_dump(incident, dumps)
            try:
                samples = samples_before_crash(incident, dump)
            except sqlite3.Error:
                samples = []
            if dump:
                moment = dump["crashed_at"]
            elif samples:
                moment = samples[-1]["time"]
            else:
                moment = incident["last_alive"] or incident["first_time"]
            rows.append((f"{moment:%d.%m.%Y %H:%M}  {TYPE_LABELS[incident['type']]}",
                         build_report(incident, incidents, dump, samples)))
        return rows

    def show_results(self, incidents, rows, note):
        self.reports = [report for _, report in rows]
        self.listbox.delete(0, "end")
        self.listbox.insert("end", *(label for label, _ in rows))

        if incidents:
            self.status.config(text=f"Найдено вылетов: {len(incidents)}{note}")
            self.listbox.selection_set(0)
            self.show_selected()
        else:
            self.status.config(text=f"Вылетов за этот период не найдено{note}")
            self.set_text("Всё спокойно: за выбранный период синих экранов и "
                          "неожиданных выключений не было.")
        self.set_buttons("normal")

    def show_error(self, status, message):
        self.status.config(text=status)
        self.set_text(message)
        self.set_buttons("normal")

    def show_selected(self, event=None):
        selection = self.listbox.curselection()
        if selection:
            self.set_text(self.reports[selection[0]])

    def set_text(self, content):
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.config(state="disabled")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == HELPER_FLAG:
        run_helper(sys.argv[2])
    elif sys.argv[1:] == [recorder.RECORD_FLAG]:
        recorder.run_recorder()
    else:
        App().mainloop()
