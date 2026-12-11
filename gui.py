import sqlite3
import threading
import tkinter as tk
from tkinter import ttk

from backend.db import load_incidents, save_incidents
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
        self.button.pack(side="left", padx=12)
        self.status = ttk.Label(top, text="Нажмите «Проверить»")
        self.status.pack(side="left")


        body = ttk.Frame(self, padding=(10, 0, 10, 10))
        body.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(body, width=32, exportselection=False)
        self.listbox.pack(side="left", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self.show_selected)
        self.text = tk.Text(body, wrap="word", state="disabled",font=("Segoe UI",11),padx=12,pady=10)
        self.text.pack(side="left", fill="both", expand=True, padx=(10, 0))

    def start_scan(self):
        self.button.config(state="disabled")
        self.status.config(text="Проверяю журнал Windows...")
        hours = int(self.days.get()) * 24
        threading.Thread(target=self.scan, args=(hours,), daemon=True).start()

    def scan(self, hours):
        try:
            incidents = group_incidents(get_events(CRASH_EVENT_IDS, hours=hours))
        except Exception as error:
            self.after(0, self.show_error, str(error))
            return
        try:
            save_incidents(incidents)
            incidents, history_ok = load_incidents(hours), True
        except (sqlite3.Error, OSError):
            history_ok = False
        self.after(0, self.show_results, incidents, history_ok)

    def show_results(self, incidents, history_ok=True):
        self.reports = []
        self.listbox.delete(0, "end")
        if len(incidents) > 1:
            self.listbox.insert("end", "Сводка за период")
            self.reports.append(build_summary(incidents))
        for incident in reversed(incidents):  # сначала самые свежие
            when = (incident["last_alive"] or incident["first_time"]).strftime("%d.%m.%Y %H:%M")
            kind = TYPE_LABELS[incident["type"]]
            self.listbox.insert("end", f"{when}  {kind}")
            self.reports.append(build_report(incident, incidents))

        if incidents:
            self.status.config(text=f"Найдено вылетов: {len(incidents)}")
            self.listbox.selection_set(0)
            self.show_selected()
        else:
            self.status.config(text="Вылетов за этот период не найдено")
            self.set_text("Всё спокойно: за выбранный период синих экранов и "
                          "неожиданных выключений не было.")
        if not history_ok:
            self.status.config(text=self.status["text"] + " (история недоступна)")
        self.button.config(state="normal")

    def show_error(self, message):
        self.status.config(text="Ошибка при чтении журнала")
        self.set_text(f"Не удалось прочитать журнал событий:\n{message}")
        self.button.config(state="normal")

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
    App().mainloop()