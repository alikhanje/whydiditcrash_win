import struct
from datetime import datetime, timedelta, timezone

from backend.reader import normalize_code
from backend.repeats import fault_address

SIGNATURE = b"PAGEDU64"
TRIAGE_DUMP = 4

BUGCHECK_CODE, BUGCHECK_PARAMS = 0x38, 0x40
CONTEXT_RSP = 0x348 + 0x98
DUMP_TYPE, SYSTEM_TIME = 0xF98, 0xFA8

CALL_STACK, CALL_STACK_SIZE = 0x2028, 0x202C
DRIVER_LIST, DRIVER_COUNT = 0x2030, 0x2034
TOP_OF_STACK = 0x2048

DRIVER_ENTRY_SIZE, DRIVER_BASE, DRIVER_IMAGE_SIZE = 0x90, 0x38, 0x48
MAX_DRIVERS = 5000
IMAGE_HEADERS_SIZE = 0x1000


def parse_minidump(data):
    if data[:8] != SIGNATURE:
        raise ValueError("это не 64-битный дамп ядра Windows")
    try:
        if _u32(data, DUMP_TYPE) != TRIAGE_DUMP:
            raise ValueError("это полный дамп, а не минидамп")
        bugcheck = {
            "code": normalize_code(_u32(data, BUGCHECK_CODE)),
            "params": [hex(_u64(data, BUGCHECK_PARAMS + 8 * i)) for i in range(4)],
        }
        drivers = _read_drivers(data)
        return {
            "crashed_at": _read_time(data),
            "bugcheck": bugcheck,
            "crash_driver": _find_driver(drivers, fault_address(bugcheck)),
            "stack_drivers": _read_stack(data, drivers),
            "stack_is_exact": 0 <= _u64(data, CONTEXT_RSP) - _u64(data, TOP_OF_STACK) < _u32(data, CALL_STACK_SIZE),
        }
    except (struct.error, UnicodeDecodeError, OverflowError) as error:
        raise ValueError(f"файл повреждён: {error}") from error


def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def _u64(data, offset):
    return struct.unpack_from("<Q", data, offset)[0]


def _read_time(data):
    return datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=_u64(data, SYSTEM_TIME) // 10)


def _read_drivers(data):
    start, count = _u32(data, DRIVER_LIST), _u32(data, DRIVER_COUNT)
    if count > MAX_DRIVERS:
        raise ValueError("файл повреждён: неверный список драйверов")
    drivers = []
    for entry in range(start, start + count * DRIVER_ENTRY_SIZE, DRIVER_ENTRY_SIZE):
        name_at = _u32(data, entry)
        name_bytes = _u32(data, name_at) * 2
        name = data[name_at + 4:name_at + 4 + name_bytes].decode("utf-16-le")
        base = _u64(data, entry + DRIVER_BASE)
        drivers.append((base, base + _u32(data, entry + DRIVER_IMAGE_SIZE), name))
    return drivers


def _find_driver(drivers, address):
    if address is None:
        return None
    return next((name for start, end, name in drivers if start <= address < end), None)


def _read_stack(data, drivers):
    start, size = _u32(data, CALL_STACK), _u32(data, CALL_STACK_SIZE)
    code_ranges = [(base + IMAGE_HEADERS_SIZE, end, name) for base, end, name in drivers]
    names = []
    for (value,) in struct.iter_unpack("<Q", data[start:start + size - size % 8]):
        name = _find_driver(code_ranges, value)
        if name and name not in names:
            names.append(name)
    return names


def find_dump(incident, dumps):
    if not incident["bugcheck"]:
        return None
    key = _bugcheck_key(incident["bugcheck"])
    matching = [d for d in dumps
                if _bugcheck_key(d["bugcheck"]) == key
                and timedelta(0) <= incident["first_time"] - d["crashed_at"] < timedelta(days=1)]
    return max(matching, key=lambda d: d["crashed_at"], default=None)


def _bugcheck_key(bugcheck):
    try:
        return bugcheck["code"], [int(p, 16) for p in bugcheck["params"]]
    except ValueError:
        return bugcheck["code"], None
