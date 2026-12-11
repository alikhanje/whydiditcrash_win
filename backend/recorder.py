import ctypes
import os
import sqlite3
import subprocess
import sys
import time
import winreg
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

from backend.metrics import MetricsWriter
from backend.sensors import Sensors

RECORD_FLAG = "--record"
ENTRY_POINT = Path(__file__).resolve().parent.parent / "gui.py"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "WhyDidItCrash"
MUTEX_NAME = r"Local\WhyDidItCrashRecorder"
STOP_EVENT_NAME = r"Local\WhyDidItCrashRecorderStop"

INTERVAL_SECONDS = 5
CLEANUP_EVERY = 720

SYNCHRONIZE, EVENT_MODIFY_STATE = 0x100000, 0x2
ERROR_ALREADY_EXISTS, WAIT_TIMEOUT = 183, 0x102

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
for function in (kernel32.CreateMutexW, kernel32.OpenMutexW, kernel32.CreateEventW, kernel32.OpenEventW):
    function.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenMutexW.argtypes = kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.SetEvent.argtypes = kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def run_recorder():
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(mutex)
        return
    stop_event = kernel32.CreateEventW(None, True, False, STOP_EVENT_NAME)
    writer, sensors, count = MetricsWriter(), Sensors(), 0
    try:
        while kernel32.WaitForSingleObject(stop_event, INTERVAL_SECONDS * 1000) == WAIT_TIMEOUT:
            now = datetime.now(timezone.utc)
            try:
                writer.add(now, sensors.read())
                if count % CLEANUP_EVERY == 0:
                    writer.remove_old(now)
            except sqlite3.Error:
                pass
            count += 1
    finally:
        writer.close()
        kernel32.CloseHandle(stop_event)
        kernel32.CloseHandle(mutex)


def is_running():
    mutex = kernel32.OpenMutexW(SYNCHRONIZE, False, MUTEX_NAME)
    if not mutex:
        return False
    kernel32.CloseHandle(mutex)
    return True


def recorder_command():
    if getattr(sys, "frozen", False):
        return [sys.executable, RECORD_FLAG]
    return [str(Path(sys.executable).with_name("pythonw.exe")), str(ENTRY_POINT), RECORD_FLAG]


def start():
    if is_running():
        return
    subprocess.Popen(
        recorder_command(), close_fds=True, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
        cwd=Path(sys.executable).parent, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def stop(timeout=5):
    event = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, STOP_EVENT_NAME)
    if event:
        kernel32.SetEvent(event)
        kernel32.CloseHandle(event)
    deadline = time.monotonic() + timeout
    while is_running() and time.monotonic() < deadline:
        time.sleep(0.05)


def is_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_NAME)
            return True
    except FileNotFoundError:
        return False


def enable():
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(recorder_command()))
    start()


def disable():
    if is_enabled():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, RUN_NAME)
    stop()
