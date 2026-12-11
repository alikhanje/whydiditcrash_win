import sqlite3

from backend.db import load_dumps, load_incidents, save_incidents
from backend.metrics import samples_before_crash
from backend.minidump import find_dump
from backend.reader import CRASH_EVENT_IDS, get_events, group_incidents
from backend.repeats import most_common_codes
from backend.report import (
    TYPE_LABELS, describe_crash_place, describe_repeats, describe_stack, explain, find_warnings,
)
from backend.stop_codes import STOP_CODES

MANY_DIFFERENT_CODES = 4


def scan_log(days):
    save_incidents(group_incidents(get_events(CRASH_EVENT_IDS, hours=days * 24)))


def build_dashboard(days):
    incidents, dumps = load_incidents(days * 24), load_dumps()
    cards = [build_card(incident, incidents, find_dump(incident, dumps)) for incident in reversed(incidents)]
    return {"days": days, "summary": summarize(incidents), "incidents": cards}


def incident_id(incident):
    return int(incident["first_time"].timestamp())


def crash_samples(incident, dump):
    try:
        return samples_before_crash(incident, dump)
    except sqlite3.Error:
        return []


def build_card(incident, history, dump):
    samples = crash_samples(incident, dump)
    if dump:
        moment, source = dump["crashed_at"], "dump"
    elif samples:
        moment, source = samples[-1]["time"], "samples"
    elif incident["last_alive"]:
        moment, source = incident["last_alive"], "log"
    else:
        moment, source = incident["first_time"], "reboot"
    entry = explain(incident)
    return {
        "id": incident_id(incident),
        "time": moment.isoformat(),
        "time_source": source,
        "reboot": incident["first_time"].isoformat(),
        "type": incident["type"],
        "type_label": TYPE_LABELS[incident["type"]],
        "code": f"0x{incident['bugcheck']['code']:X}" if incident["bugcheck"] else None,
        "name": entry["name"],
        "meaning": entry["meaning"],
        "causes": entry["causes"],
        "check": entry["check"],
        "repeats": describe_repeats(incident, history),
        "dump": {"place": describe_crash_place(dump), "stack": describe_stack(dump)} if dump else None,
        "samples": [sample_to_json(s) for s in samples],
        "warnings": find_warnings(samples),
    }


def sample_to_json(sample):
    return {**sample, "time": int(sample["time"].timestamp())}


def summarize(incidents):
    kinds = [i["type"] for i in incidents]
    codes = {i["bugcheck"]["code"] for i in incidents if i["type"] == "bsod" and i["bugcheck"]}
    return {
        "total": len(incidents),
        "kinds": {kind: kinds.count(kind) for kind in TYPE_LABELS},
        "repeated": [
            {"code": f"0x{code:X}", "name": STOP_CODES[code]["name"] if code in STOP_CODES else None,
             "count": count, "same_place": same_place}
            for code, count, same_place in most_common_codes(incidents) if count > 1
        ],
        "different_codes": len(codes) if len(codes) >= MANY_DIFFERENT_CODES else None,
    }
