import struct
from datetime import datetime, timedelta, timezone

import pytest

from backend.minidump import find_dump, parse_minidump

KERNEL, DRIVER = 0xFFFFF80062A00000, 0xFFFFF80070000000
STACK_TOP = 0xFFFFF8821ABB6000
CRASHED_AT = datetime(2026, 10, 24, 10, 59, 48, tzinfo=timezone.utc)
DRIVER_LIST, NAMES, STACK = 0x3000, 0x4000, 0x5000


def make_dump(code=0x0A, address=KERNEL + 0x23F8A6, stack=(), rsp=STACK_TOP, dump_type=4):
    data = bytearray(0x6000)
    data[:8] = b"PAGEDU64"
    struct.pack_into("<I", data, 0x38, code)
    struct.pack_into("<4Q", data, 0x40, 0x2028, 0xFF, 0, address)
    struct.pack_into("<Q", data, 0x348 + 0x98, rsp)
    struct.pack_into("<I", data, 0xF98, dump_type)
    ticks = (CRASHED_AT - datetime(1601, 1, 1, tzinfo=timezone.utc)) // timedelta(microseconds=1) * 10
    struct.pack_into("<Q", data, 0xFA8, ticks)
    struct.pack_into("<4I", data, 0x2028, STACK, len(stack) * 8, DRIVER_LIST, 2)
    struct.pack_into("<Q", data, 0x2048, STACK_TOP)
    for i, (base, size, name) in enumerate([(KERNEL, 0x1047000, "ntoskrnl.exe"), (DRIVER, 0x10000, "bad.sys")]):
        entry, name_at = DRIVER_LIST + i * 0x90, NAMES + i * 0x40
        struct.pack_into("<I", data, entry, name_at)
        struct.pack_into("<Q", data, entry + 0x38, base)
        struct.pack_into("<I", data, entry + 0x48, size)
        struct.pack_into("<I", data, name_at, len(name))
        data[name_at + 4:name_at + 4 + len(name) * 2] = name.encode("utf-16-le")
    struct.pack_into(f"<{len(stack)}Q", data, STACK, *stack)
    return bytes(data)


def test_parses_code_time_and_crash_driver():
    dump = parse_minidump(make_dump())
    assert dump["bugcheck"] == {"code": 0x0A, "params": ["0x2028", "0xff", "0x0", hex(KERNEL + 0x23F8A6)]}
    assert dump["crashed_at"] == CRASHED_AT
    assert dump["crash_driver"] == "ntoskrnl.exe"


def test_finds_third_party_crash_driver():
    assert parse_minidump(make_dump(address=DRIVER + 0x2000))["crash_driver"] == "bad.sys"


def test_crash_driver_is_unknown_without_address():
    assert parse_minidump(make_dump(code=0x20001))["crash_driver"] is None
    assert parse_minidump(make_dump(address=0))["crash_driver"] is None


def test_stack_drivers_are_unique_and_ordered():
    stack = [0, DRIVER + 0x1500, 0x1234, KERNEL + 0x5000, DRIVER + 0x2500]
    assert parse_minidump(make_dump(stack=stack))["stack_drivers"] == ["bad.sys", "ntoskrnl.exe"]


def test_pointer_to_driver_start_is_not_code():
    assert parse_minidump(make_dump(stack=[DRIVER]))["stack_drivers"] == []


@pytest.mark.parametrize("rsp, exact", [(STACK_TOP, True), (STACK_TOP + 8, True), (STACK_TOP + 16, False), (0x1000, False)])
def test_stack_is_exact_only_when_crash_used_it(rsp, exact):
    assert parse_minidump(make_dump(stack=[0, 0], rsp=rsp))["stack_is_exact"] is exact


def test_minidump_flag_is_removed_from_code():
    assert parse_minidump(make_dump(code=0x1000007E))["bugcheck"]["code"] == 0x7E


@pytest.mark.parametrize("data", [
    b"", b"MDMP" + bytes(100), make_dump()[:0x1000], make_dump()[:0x2030], make_dump()[:0x3010], make_dump(dump_type=1),
])
def test_wrong_files_raise_value_error(data):
    with pytest.raises(ValueError):
        parse_minidump(data)


def make_incident(reboot, address="0xfffff80062c3f8a6", code=0x0A):
    return {"first_time": reboot, "bugcheck": {"code": code, "params": ["0x0000000000002028", "0x00ff", "0x0", address]}}


def test_dump_is_matched_by_code_params_and_time():
    dump = parse_minidump(make_dump())
    reboot = CRASHED_AT + timedelta(minutes=3)
    assert find_dump(make_incident(reboot), [dump]) is dump
    assert find_dump(make_incident(reboot, address="0xfffff8031783f8a6"), [dump]) is None
    assert find_dump(make_incident(reboot, code=0xD1), [dump]) is None
    assert find_dump(make_incident(CRASHED_AT - timedelta(minutes=3)), [dump]) is None
    assert find_dump(make_incident(CRASHED_AT + timedelta(days=3)), [dump]) is None
    assert find_dump({"first_time": reboot, "bugcheck": None}, [dump]) is None
