import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from backend.minidump import parse_minidump
from backend.vendors import describe_driver

MINIDUMP_DIR = Path(os.environ["SystemRoot"]) / "Minidump"
HELPER_FLAG = "--read-dumps"
ENTRY_POINT = Path(__file__).resolve().parent.parent / "gui.py"


class AccessDenied(Exception):
    pass


def read_folder(folder):
    dumps, errors = [], []
    try:
        files = sorted(p for p in folder.iterdir() if p.suffix.lower() == ".dmp")
    except FileNotFoundError:
        return [], []
    for path in files:
        try:
            dump = parse_minidump(path.read_bytes())
        except ValueError as error:
            errors.append(f"{path.name}: {error}")
            continue
        dump["file"] = path.name
        dump["crash_driver"] = describe_driver(dump["crash_driver"]) if dump["crash_driver"] else None
        dump["stack_drivers"] = [describe_driver(name) for name in dump["stack_drivers"]]
        dumps.append(dump)
    return dumps, errors


def to_json(dump):
    return json.dumps({**dump, "crashed_at": dump["crashed_at"].isoformat()}, ensure_ascii=False)


def from_json(text):
    dump = json.loads(text)
    return {**dump, "crashed_at": datetime.fromisoformat(dump["crashed_at"]).astimezone()}


def read_dumps(folder=MINIDUMP_DIR):
    try:
        return read_folder(folder)
    except PermissionError:
        return _read_as_admin()


def _read_as_admin():
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "dumps.json"
        output.touch()
        if getattr(sys, "frozen", False):
            program, arguments = sys.executable, [HELPER_FLAG, str(output)]
        else:
            program, arguments = sys.executable, [str(ENTRY_POINT), HELPER_FLAG, str(output)]
        environment = {**os.environ, "WDIC_PROGRAM": program, "WDIC_ARGUMENTS": subprocess.list2cmdline(arguments)}
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "try { $p = Start-Process -FilePath $env:WDIC_PROGRAM -ArgumentList $env:WDIC_ARGUMENTS "
             "-Verb RunAs -WindowStyle Hidden -Wait -PassThru -ErrorAction Stop; exit $p.ExitCode } catch { exit 100 }"],
            env=environment, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode == 100:
            raise AccessDenied("Без прав администратора Windows не даёт читать минидампы.")
        content = output.read_text(encoding="utf-8")
        if not content:
            raise RuntimeError(f"Не удалось прочитать минидампы (код {result.returncode}).")
        answer = json.loads(content)
        return [from_json(text) for text in answer["dumps"]], answer["errors"]


def run_helper(output):
    dumps, errors = read_folder(MINIDUMP_DIR)
    answer = json.dumps({"dumps": [to_json(d) for d in dumps], "errors": errors}, ensure_ascii=False)
    with open(output, "r+", encoding="utf-8") as file:
        if file.read(1):
            raise FileExistsError(f"Файл не пустой: {output}")
        file.write(answer)
