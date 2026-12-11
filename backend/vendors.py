import ctypes
import os
import winreg
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path

SERVICES = r"SYSTEM\CurrentControlSet\Services"


def describe_driver(name):
    path = find_driver_file(name)
    vendor = product = None
    if path:
        vendor = read_version_string(path, "CompanyName")
        product = read_version_string(path, "FileDescription")
    return {"name": name, "vendor": vendor, "product": product, "on_disk": path is not None}


def is_microsoft(driver):
    return (driver["vendor"] or "").startswith("Microsoft")


def find_driver_file(name):
    if Path(name).name != name:
        return None
    system32 = Path(os.environ["SystemRoot"]) / "System32"
    for path in (system32 / "drivers" / name, system32 / name, _service_files().get(name.lower())):
        if path and path.is_file():
            return path
    return None


@lru_cache(maxsize=1)
def _service_files():
    files = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SERVICES) as services:
        for i in range(winreg.QueryInfoKey(services)[0]):
            try:
                with winreg.OpenKey(services, winreg.EnumKey(services, i)) as service:
                    image = winreg.QueryValueEx(service, "ImagePath")[0]
            except OSError:
                continue
            if isinstance(image, str) and image.lower().endswith(".sys"):
                path = _normalize_path(image)
                files[path.name.lower()] = path
    return files


def _normalize_path(image):
    root = os.environ["SystemRoot"]
    image = image.removeprefix("\\??\\")
    if image.lower().startswith("\\systemroot\\"):
        image = root + image[len("\\systemroot"):]
    elif image.lower().startswith("system32\\"):
        image = f"{root}\\{image}"
    return Path(os.path.expandvars(image))


def read_version_string(path, key):
    version = ctypes.WinDLL("version")
    size = version.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    buffer = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(str(path), 0, size, buffer):
        return None
    value, length = ctypes.c_void_p(), wintypes.UINT()

    def query(block):
        return (version.VerQueryValueW(buffer, block, ctypes.byref(value), ctypes.byref(length))
                and length.value)

    if not query("\\VarFileInfo\\Translation"):
        return None
    language, codepage = (ctypes.c_ushort * 2).from_address(value.value)
    if not query(f"\\StringFileInfo\\{language:04x}{codepage:04x}\\{key}"):
        return None
    return ctypes.wstring_at(value.value).strip() or None
