from datetime import datetime, timedelta

import pytest

from backend.metrics import FIELDS, KEEP, MetricsWriter, load_samples, samples_before_crash

CRASH = datetime.now().astimezone().replace(microsecond=0) - timedelta(hours=1)


@pytest.fixture
def writer():
    writer = MetricsWriter()
    yield writer
    writer.close()


def record(writer, start, end, step=5, **values):
    while start <= end:
        writer.add(start, {**dict.fromkeys(FIELDS, 50), **values})
        start += timedelta(seconds=step)


def make_incident(last_alive=CRASH, reboot=CRASH + timedelta(minutes=3)):
    return {"first_time": reboot, "last_alive": last_alive}


def test_sample_is_loaded_unchanged(writer):
    values = {"cpu_load": 10, "memory_load": 20, "commit_load": 30, "gpu_temp": None, "gpu_load": None, "zone_temp": 60}
    writer.add(CRASH, values)
    assert load_samples(CRASH, CRASH) == [{"time": CRASH, **values}]


def test_no_samples_without_recording():
    assert load_samples(CRASH, CRASH) == []


def test_old_samples_are_removed(writer):
    now = datetime.now().astimezone()
    record(writer, now - KEEP - timedelta(minutes=1), now - KEEP - timedelta(minutes=1))
    record(writer, now, now)
    writer.remove_old(now)
    assert len(load_samples(now - KEEP * 2, now)) == 1


def test_only_last_minutes_before_crash_are_returned(writer):
    record(writer, CRASH - timedelta(minutes=20), CRASH)
    samples = samples_before_crash(make_incident())
    assert samples[0]["time"] == CRASH - timedelta(minutes=5)
    assert samples[-1]["time"] == CRASH


def test_recording_can_go_on_after_last_alive_mark(writer):
    record(writer, CRASH - timedelta(hours=2), CRASH, step=30)
    samples = samples_before_crash(make_incident(last_alive=CRASH - timedelta(hours=1)))
    assert samples[-1]["time"] == CRASH


def test_old_recording_is_not_shown_as_crash_data(writer):
    record(writer, CRASH - timedelta(minutes=10), CRASH - timedelta(minutes=2))
    assert samples_before_crash(make_incident()) == []


def test_samples_after_reboot_are_ignored(writer):
    record(writer, CRASH + timedelta(minutes=4), CRASH + timedelta(minutes=10))
    assert samples_before_crash(make_incident()) == []


def test_crash_time_comes_from_dump(writer):
    record(writer, CRASH - timedelta(minutes=1), CRASH)
    assert samples_before_crash(make_incident(last_alive=None)) == []
    assert samples_before_crash(make_incident(last_alive=None), {"crashed_at": CRASH})
