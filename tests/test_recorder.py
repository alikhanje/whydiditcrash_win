import threading
import time
import winreg
from datetime import datetime, timedelta

import pytest

from backend import recorder
from backend.metrics import FIELDS, load_samples
from backend.sensors import Sensors

TEST_KEY = r"Software\WhyDidItCrashTests"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    suffix = tmp_path.name
    monkeypatch.setattr(recorder, "MUTEX_NAME", recorder.MUTEX_NAME + suffix)
    monkeypatch.setattr(recorder, "STOP_EVENT_NAME", recorder.STOP_EVENT_NAME + suffix)
    monkeypatch.setattr(recorder, "RUN_KEY", TEST_KEY)
    monkeypatch.setattr(recorder, "INTERVAL_SECONDS", 1)
    yield
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
    except FileNotFoundError:
        pass


def run_in_thread():
    thread = threading.Thread(target=recorder.run_recorder)
    thread.start()
    return thread


def wait_until_running():
    deadline = time.monotonic() + 5
    while not recorder.is_running() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert recorder.is_running()


def test_recorder_writes_samples_until_stopped():
    started = datetime.now().astimezone()
    thread = run_in_thread()
    wait_until_running()
    time.sleep(1.5)
    recorder.stop()
    thread.join(timeout=5)
    assert not recorder.is_running()
    assert load_samples(started - timedelta(seconds=1), started + timedelta(seconds=10))


def test_second_recorder_exits_at_once():
    first = run_in_thread()
    wait_until_running()
    second = run_in_thread()
    second.join(timeout=2)
    assert not second.is_alive() and first.is_alive()
    recorder.stop()
    first.join(timeout=5)


def test_enable_and_disable_change_autostart(monkeypatch):
    started = []
    monkeypatch.setattr(recorder, "start", lambda: started.append(True))
    assert not recorder.is_enabled()
    recorder.enable()
    recorder.enable()
    assert recorder.is_enabled() and started
    recorder.disable()
    recorder.disable()
    assert not recorder.is_enabled()


def test_exe_starts_itself(monkeypatch):
    monkeypatch.setattr(recorder.sys, "frozen", True, raising=False)
    monkeypatch.setattr(recorder.sys, "executable", "C:\\Apps\\WhyDidItCrash.exe")
    assert recorder.recorder_command() == ["C:\\Apps\\WhyDidItCrash.exe", "--record"]


def test_sensors_return_all_fields():
    sensors = Sensors()
    time.sleep(0.1)
    values = sensors.read()
    assert set(values) == set(FIELDS)
    assert 0 < values["memory_load"] <= 100 and 0 < values["commit_load"] <= 100
    assert values["cpu_load"] is None or 0 <= values["cpu_load"] <= 100
    assert values["zone_temp"] is None or 0 < values["zone_temp"] < 150
