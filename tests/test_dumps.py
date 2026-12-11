import json
import subprocess
from unittest import mock

import pytest

from backend import dumps
from backend.db import load_dumps, save_dumps
from backend.vendors import describe_driver, find_driver_file, is_microsoft
from tests.test_minidump import DRIVER, make_dump


@pytest.fixture
def folder(tmp_path, monkeypatch):
    path = tmp_path / "Minidump"
    path.mkdir()
    (path / "good.dmp").write_bytes(make_dump(stack=[DRIVER + 0x1500]))
    (path / "broken.dmp").write_bytes(b"not a dump")
    (path / "notes.txt").write_text("skip me")
    monkeypatch.setattr(dumps, "MINIDUMP_DIR", path)
    return path


def test_read_folder_skips_broken_files(folder):
    result, errors = dumps.read_folder(folder)
    assert [d["file"] for d in result] == ["good.dmp"]
    assert result[0]["stack_drivers"] == [{"name": "bad.sys", "vendor": None, "product": None, "on_disk": False}]
    assert len(errors) == 1 and errors[0].startswith("broken.dmp")


def test_missing_folder_means_no_dumps(tmp_path):
    assert dumps.read_folder(tmp_path / "missing") == ([], [])


def test_saved_dumps_are_loaded_unchanged(folder):
    result, _ = dumps.read_folder(folder)
    save_dumps(result)
    save_dumps(result)
    assert load_dumps() == result


def fake_admin(returncode, run_helper=True):
    def run(command, env, **kwargs):
        if run_helper:
            dumps.run_helper(env["WDIC_ARGUMENTS"].split(dumps.HELPER_FLAG)[1].strip().strip('"'))
        return subprocess.CompletedProcess(command, returncode)
    return mock.patch.object(dumps.subprocess, "run", side_effect=run)


def test_admin_copy_is_used_when_access_is_denied(folder):
    expected = dumps.read_folder(folder)
    with mock.patch.object(dumps, "read_folder", side_effect=[PermissionError, expected]), fake_admin(0):
        assert dumps.read_dumps() == expected


def test_refused_rights_are_reported(folder):
    with (mock.patch.object(dumps, "read_folder", side_effect=PermissionError), fake_admin(100, run_helper=False),
          pytest.raises(dumps.AccessDenied)):
        dumps.read_dumps()


def test_failed_helper_is_reported(folder):
    with (mock.patch.object(dumps, "read_folder", side_effect=PermissionError), fake_admin(1, run_helper=False),
          pytest.raises(RuntimeError)):
        dumps.read_dumps()


def test_helper_writes_only_to_prepared_empty_file(folder, tmp_path):
    output = tmp_path / "result.json"
    with pytest.raises(FileNotFoundError):
        dumps.run_helper(output)
    output.touch()
    dumps.run_helper(output)
    content = output.read_text(encoding="utf-8")
    assert len(json.loads(content)["dumps"]) == 1
    with pytest.raises(FileExistsError):
        dumps.run_helper(output)
    assert output.read_text(encoding="utf-8") == content


def test_windows_kernel_is_recognized_as_microsoft():
    assert is_microsoft(describe_driver("ntoskrnl.exe"))


@pytest.mark.parametrize("name", ["..\\ntoskrnl.exe", "C:\\Windows\\System32\\ntoskrnl.exe", "no_such_driver.sys"])
def test_driver_file_is_not_found(name):
    assert find_driver_file(name) is None
