from collections import Counter

ADDRESS_PARAM = {0x0A: 3, 0x1E: 1, 0x3B: 1, 0x50: 2, 0x7E: 1, 0xC5: 3, 0xD1: 3, 0x1000007E: 1}

KERNEL_SPACE = 0xFFFF800000000000


def fault_address(bugcheck):
    index = ADDRESS_PARAM.get(bugcheck["code"])
    if index is None or index >= len(bugcheck["params"]):
        return None
    try:
        address = int(bugcheck["params"][index], 16)
    except ValueError:
        return None
    return address if KERNEL_SPACE <= address < 2**64 - 1 else None


def crash_place(bugcheck):
    address = fault_address(bugcheck)
    return None if address is None else address & 0xFFF


def find_repeats(bugcheck, history):
    same_code = [i for i in history if i["bugcheck"] and i["bugcheck"]["code"] == bugcheck["code"]]
    place = crash_place(bugcheck)
    if place is None:
        return same_code, []
    return same_code, [i for i in same_code if crash_place(i["bugcheck"]) == place]


def most_common_codes(incidents):
    checks = [i["bugcheck"] for i in incidents if i["bugcheck"]]
    result = []
    for code, count in Counter(b["code"] for b in checks).most_common():
        places = Counter(crash_place(b) for b in checks if b["code"] == code)
        places.pop(None, None)
        result.append((code, count, max(places.values(), default=0)))
    return result
