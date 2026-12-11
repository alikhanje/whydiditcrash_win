import ctypes
import time
from ctypes import wintypes

PDH_FMT_DOUBLE = 0x200
ZONE_COUNTER = r"\Thermal Zone Information(*)\High Precision Temperature"
GPU_RETRY_SECONDS = 60

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)


class MemoryStatus(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong)
        for name in ("total", "free", "commit_limit", "commit_free", "virtual", "virtual_free", "extended")
    ]


class PowerStatus(ctypes.Structure):
    _fields_ = [("on_mains", ctypes.c_ubyte), ("battery_flag", ctypes.c_ubyte), ("battery_percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("time_left", wintypes.DWORD), ("time_full", wintypes.DWORD)]


class DisplayDevice(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("name", wintypes.WCHAR * 32), ("title", wintypes.WCHAR * 128),
                ("flags", wintypes.DWORD), ("id", wintypes.WCHAR * 128), ("key", wintypes.WCHAR * 128)]


class CounterItem(ctypes.Structure):
    _fields_ = [("name", ctypes.c_void_p), ("status", wintypes.DWORD), ("value", ctypes.c_double)]


class GpuUtilization(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class Sensors:
    def __init__(self):
        self._cpu = CpuLoad()
        self._gpu = Gpu()
        self._zone = ThermalZone()

    def read(self):
        memory_load, commit_load = read_memory()
        gpu_temp, gpu_load = self._gpu.read()
        return {
            "cpu_load": self._cpu.read(),
            "memory_load": memory_load,
            "commit_load": commit_load,
            "gpu_temp": gpu_temp,
            "gpu_load": gpu_load,
            "zone_temp": self._zone.read(),
        }


def read_memory():
    status = MemoryStatus(size=ctypes.sizeof(MemoryStatus))
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None, None
    return status.load, round(100 * (1 - status.commit_free / status.commit_limit))


class CpuLoad:
    def __init__(self):
        self._previous = self._times()

    @staticmethod
    def _times():
        idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
        kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        return idle.value, kernel.value + user.value

    def read(self):
        current = self._times()
        idle, total = (now - before for now, before in zip(current, self._previous))
        self._previous = current
        return round(100 * (1 - idle / total)) if total > 0 else None


class Gpu:
    def __init__(self):
        try:
            self._nvml = ctypes.WinDLL("nvml.dll")
        except OSError:
            self._nvml = None
        self._device = None
        self._retry_at = 0
        self._hybrid = has_several_gpus()

    def _open(self):
        if time.monotonic() < self._retry_at:
            return
        self._retry_at = time.monotonic() + GPU_RETRY_SECONDS
        device = ctypes.c_void_p()
        if (self._nvml.nvmlInit_v2() == 0
                and self._nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(device)) == 0):
            self._device = device

    def read(self):
        if self._nvml is None or (self._hybrid and on_battery()):
            return None, None
        if self._device is None:
            self._open()
        if self._device is None:
            return None, None
        temperature, load = ctypes.c_uint(), GpuUtilization()
        if self._nvml.nvmlDeviceGetTemperature(self._device, 0, ctypes.byref(temperature)) != 0:
            self._device = None
            return None, None
        has_load = self._nvml.nvmlDeviceGetUtilizationRates(self._device, ctypes.byref(load)) == 0
        return temperature.value, load.gpu if has_load else None


def on_battery():
    status = PowerStatus()
    return bool(kernel32.GetSystemPowerStatus(ctypes.byref(status))) and status.on_mains == 0


def has_several_gpus():
    titles, index = set(), 0
    device = DisplayDevice(size=ctypes.sizeof(DisplayDevice))
    while user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
        titles.add(device.title)
        index += 1
    return len(titles) > 1


class ThermalZone:
    def __init__(self):
        self._pdh = ctypes.WinDLL("pdh.dll")
        self._query, self._counter = ctypes.c_void_p(), ctypes.c_void_p()
        self._ready = (
            self._pdh.PdhOpenQueryW(None, None, ctypes.byref(self._query)) == 0
            and self._pdh.PdhAddEnglishCounterW(self._query, ZONE_COUNTER, None, ctypes.byref(self._counter)) == 0
        )

    def read(self):
        if not self._ready or self._pdh.PdhCollectQueryData(self._query) != 0:
            return None
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        arguments = self._counter, PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count)
        self._pdh.PdhGetFormattedCounterArrayW(*arguments, None)
        if not size.value:
            return None
        buffer = ctypes.create_string_buffer(size.value)
        if self._pdh.PdhGetFormattedCounterArrayW(*arguments, buffer) != 0:
            return None
        items = (CounterItem * count.value).from_buffer(buffer)
        celsius = [item.value / 10 - 273.15 for item in items if item.status == 0]
        return round(max((t for t in celsius if 0 < t < 150), default=0)) or None
