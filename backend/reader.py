import json
import re
import struct
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

CRASH_EVENT_IDS = [41, 1001, 6008]

#
POWER_BUTTON_HOLD = 0x1C8


def get_events(event_ids, hours=24):
    ids = ",".join(str(i) for i in event_ids)
    ps = f"""
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $since = (Get-Date).AddHours(-{hours})
    try {{
        $events = Get-WinEvent -FilterHashtable @{{LogName='System'; Id={ids}; StartTime=$since}} -ErrorAction Stop
    }} catch {{
        # "Событий не найдено" - это нормальный пустой результат, а не ошибка.
        if ($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') {{ exit 0 }}
        [Console]::Error.WriteLine($_.Exception.Message)
        exit 1
    }}
    $events |
      Select-Object @{{n='Time';e={{$_.TimeCreated.ToString('o')}}}}, Id, ProviderName, Message, @{{n='Xml';e={{$_.ToXml()}}}} |
      ConvertTo-Json
    """
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True, text=True, encoding="utf-8",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"PowerShell завершился с кодом {result.returncode}")
    out = result.stdout.strip()
    if not out:
        return []
    data = json.loads(out)
    return [data] if isinstance(data, dict) else data


def normalize_code(code):
    return code & 0x0FFFFFFF if code >> 28 == 1 else code


def parse_bugcheck(message):
    m = re.search(r"(0x[0-9a-fA-F]+)\s*\(([^)]*)\)", message or "")
    if not m:
        return None
    return {
        "code": normalize_code(int(m.group(1), 16)),
        "params": [p.strip() for p in m.group(2).split(",")],
    }


def parse_kernel_power(xml):
    if not xml:
        return None
    data = {d.get("Name"): d.text for d in ET.fromstring(xml).iterfind(".//{*}Data")}
    code = int(data.get("BugcheckCode") or "0", 0)
    if code == 0:
        return None
    return {
        "code": normalize_code(code),
        "params": [data.get(f"BugcheckParameter{i}") or "0x0" for i in range(1, 5)],
    }


def parse_last_alive(xml):
    binary = ET.fromstring(xml).findtext(".//{*}Binary") if xml else None
    if not binary:
        return None
    try:
        year, month, _, day, hour, minute, second, ms = struct.unpack_from(
            "<8H", bytes.fromhex(binary), 16)
        return datetime(year, month, day, hour, minute, second, ms * 1000, tzinfo=timezone.utc)
    except (ValueError, struct.error):
        return None


def event_time(event):
    return datetime.fromisoformat(event["Time"][:26] + event["Time"][-6:])


def find_bugcheck(events):
    for e in events:
        if e["Id"] == 1001 and (info := parse_bugcheck(e["Message"])):
            return info
    for e in events:
        if e["Id"] == 41 and (info := parse_kernel_power(e.get("Xml"))):
            return info
    return None


def group_incidents(events, window_seconds=120):
    parsed = sorted(events, key=event_time)
    incidents = []
    for e in parsed:
        if e["Id"] == 6008:
            continue
        t = event_time(e)
        if incidents and (t - incidents[-1]["last_time"]).total_seconds() <= window_seconds:
            incidents[-1]["events"].append(e)
            incidents[-1]["last_time"] = t
        else:
            incidents.append({"first_time": t, "last_time": t, "events": [e], "last_alive": None})

    for e in parsed:
        if e["Id"] != 6008 or not incidents:
            continue
        t = event_time(e)
        nearest = min(incidents, key=lambda inc: abs(t - inc["first_time"]))
        alive = parse_last_alive(e.get("Xml"))
        if (alive and alive <= nearest["first_time"]
                and abs(t - nearest["first_time"]).total_seconds() <= window_seconds):
            nearest["last_alive"] = alive.astimezone(nearest["first_time"].tzinfo)

    for inc in incidents:
        inc["bugcheck"] = find_bugcheck(inc["events"])
        if inc["bugcheck"] and inc["bugcheck"]["code"] == POWER_BUTTON_HOLD:
            inc["type"] = "power_button_hold"
        elif inc["bugcheck"] or any(e["Id"] == 1001 for e in inc["events"]):
            inc["type"] = "bsod"
        else:
            inc["type"] = "unexpected_shutdown"
    return incidents


if __name__ == "__main__":
    for e in get_events(CRASH_EVENT_IDS, hours=72):
        print(e["Time"], e["Id"], e["ProviderName"])
        print((e["Message"] or "")[:200], "\n")

        if e["Id"] == 1001:
            print(parse_bugcheck(e["Message"]))
            print()