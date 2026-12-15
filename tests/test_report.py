from datetime import datetime

import pytest

from backend.report import build_report
from backend.stop_codes import STOP_CODES


def make_incident(incident_type, code=None, last_alive=None):
    return {
        "type": incident_type,
        "first_time": datetime(2026, 11, 6, 17, 24, 10),
        "last_alive": last_alive,
        "bugcheck": {"code": code, "params": []} if code else None,
        "events": [],
    }


@pytest.mark.parametrize("incident_type, code, expected", [
    ("bsod", 0x0A, "IRQL_NOT_LESS_OR_EQUAL"),
    ("bsod", 0x999, "Этого кода пока нет в справочнике"),
    ("bsod", None, "Код ошибки разобрать не удалось"),
    ("power_button_hold", 0x1C8, "кнопкой питания"),
    ("unexpected_shutdown", None, "без синего экрана"),
])
def test_report_describes_each_incident_type(incident_type, code, expected):
    assert expected in build_report(make_incident(incident_type, code))


def test_report_shows_both_times_when_last_alive_is_known():
    report = build_report(make_incident("bsod", 0x0A, datetime(2026, 11, 6, 17, 18, 47)))
    assert "Последний раз система работала: 06.11.2026 17:18:47" in report
    assert "Перезагрузка после сбоя: 06.11.2026 17:24:10" in report


def test_report_omits_last_alive_when_unknown():
    assert "Последний раз" not in build_report(make_incident("bsod", 0x0A))


@pytest.mark.parametrize("code", sorted(STOP_CODES))
def test_every_stop_code_has_full_description(code):
    entry = STOP_CODES[code]
    assert set(entry) == {"name", "meaning", "causes", "check"}
    assert all(entry.values())
    report = build_report(make_incident("bsod", code))
    assert entry["name"] in report and entry["check"][0] in report


def test_stop_code_names_are_unique():
    assert len({entry["name"] for entry in STOP_CODES.values()}) == len(STOP_CODES)


def make_driver(name, vendor, product=None, on_disk=True):
    return {"name": name, "vendor": vendor, "product": product, "on_disk": on_disk}


KERNEL = make_driver("ntoskrnl.exe", "Microsoft Corporation", "NT Kernel & System")
VPN = make_driver("vpn.sys", "VPN Corp", "VPN Adapter")


def report_with_dump(crash_driver=KERNEL, stack_drivers=(KERNEL,), stack_is_exact=True):
    dump = {"crashed_at": datetime(2026, 11, 6, 17, 21, 17), "crash_driver": crash_driver,
            "stack_drivers": list(stack_drivers), "stack_is_exact": stack_is_exact}
    return build_report(make_incident("bsod", 0x0A, datetime(2026, 11, 6, 17, 18, 47)), dump=dump)


def test_dump_gives_exact_crash_time():
    report = report_with_dump()
    assert "Время сбоя: 06.11.2026 17:21:17" in report
    assert "Последний раз" not in report


def test_windows_file_is_not_blamed():
    report = report_with_dump()
    assert "в самой Windows, файл ntoskrnl.exe" in report
    assert "Сторонних драйверов в стеке сбоя нет" in report
    assert "подозреваемый" not in report


def test_third_party_crash_driver_is_main_suspect():
    report = report_with_dump(crash_driver=VPN, stack_drivers=[VPN, KERNEL])
    assert "в драйвере vpn.sys (VPN Adapter, VPN Corp)" in report
    assert "главный подозреваемый" in report
    assert "Других сторонних драйверов в стеке сбоя нет" in report


@pytest.mark.parametrize("exact, expected", [(True, "это не доказано"), (False, "слабая подсказка")])
def test_stack_drivers_are_described_with_confidence(exact, expected):
    report = report_with_dump(stack_drivers=[KERNEL, VPN], stack_is_exact=exact)
    assert "vpn.sys (VPN Adapter, VPN Corp)" in report and expected in report


@pytest.mark.parametrize("on_disk, expected", [(True, "производитель не указан"), (False, "файла уже нет на диске")])
def test_driver_without_vendor_is_explained(on_disk, expected):
    report = report_with_dump(stack_drivers=[make_driver("x.sys", None, on_disk=on_disk)])
    assert f"x.sys ({expected})" in report


def make_samples(**values):
    base = {"cpu_load": 20, "memory_load": 50, "commit_load": 60, "gpu_temp": 70, "gpu_load": 90, "zone_temp": 60}
    times = [datetime(2026, 11, 6, 17, 21, second) for second in (5, 10)]
    return [{"time": times[0], **base}, {"time": times[1], **base, **values}]


def test_samples_are_shown_with_range():
    report = build_report(make_incident("unexpected_shutdown"), samples=make_samples(gpu_temp=84))
    assert "последняя запись в 17:21:10" in report
    assert "Температура видеокарты: 84 °C, за последние минуты от 70 до 84 °C" in report
    assert "На что обратить внимание" not in report


def test_missing_sensor_is_not_shown():
    samples = [{**s, "gpu_temp": None} for s in make_samples()]
    assert "Температура видеокарты" not in build_report(make_incident("bsod", 0x0A), samples=samples)


@pytest.mark.parametrize("values, expected", [({"gpu_temp": 93}, "очень горячей"), ({"commit_load": 97}, "Память почти закончилась")])
def test_dangerous_values_are_highlighted(values, expected):
    assert expected in build_report(make_incident("bsod", 0x0A), samples=make_samples(**values))
