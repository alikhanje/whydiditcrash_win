import ctypes
import os
from ctypes import wintypes
from pathlib import Path

KEY_PATH = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "WhyDidItCrash" / "gemini.key"
NO_WINDOWS_PROMPT = 0x1


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
for function in (crypt32.CryptProtectData, crypt32.CryptUnprotectData):
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
kernel32.LocalFree.argtypes = [ctypes.c_void_p]
kernel32.LocalFree.restype = ctypes.c_void_p


def save_key(key):
    encrypted = convert(crypt32.CryptProtectData, key.encode())
    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    KEY_PATH.write_bytes(encrypted)


def load_key():
    try:
        return convert(crypt32.CryptUnprotectData, KEY_PATH.read_bytes()).decode()
    except (OSError, ValueError):
        return None


def delete_key():
    KEY_PATH.unlink(missing_ok=True)


def convert(function, data):
    buffer = ctypes.create_string_buffer(data, len(data))
    source, result = Blob(len(data), ctypes.addressof(buffer)), Blob()
    if not function(ctypes.byref(source), None, None, None, None, NO_WINDOWS_PROMPT, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)
