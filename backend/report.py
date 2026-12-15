from backend.repeats import find_repeats
from backend.stop_codes import STOP_CODES
from backend.vendors import is_microsoft

HOT_GPU = 90
FULL_MEMORY = 95

METRIC_LABELS = {
    "gpu_temp": ("Температура видеокарты", "°C"),
    "zone_temp": ("Датчик температуры ПК", "°C"),
    "gpu_load": ("Загрузка видеокарты", "%"),
    "cpu_load": ("Загрузка процессора", "%"),
    "memory_load": ("Оперативная память", "%"),
    "commit_load": ("Память вместе с файлом подкачки", "%"),
}

TYPE_LABELS = {
    "bsod": "Синий экран",
    "power_button_hold": "Выключение кнопкой питания",
    "unexpected_shutdown": "Выключение без синего экрана",
}

UNEXPECTED_SHUTDOWN = {
    "name": None,
    "meaning": "Компьютер выключился, не успев записать данные о сбое.",
    "causes": ["пропало питание", "компьютер завис, и его выключили принудительно", "перегрев"],
    "check": ["питание, розетку и блок питания", "температуру процессора и видеокарты",
              "не нажималась ли кнопка питания"],
}

UNKNOWN_CODE = {"name": None, "meaning": "Этого кода пока нет в справочнике.", "causes": [], "check": []}


def times(count):
    few = count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14)
    return f"{count} {'раза' if few else 'раз'}"


def period(incidents):
    moments = [i["first_time"] for i in incidents]
    return f"с {min(moments):%d.%m.%Y} по {max(moments):%d.%m.%Y}"


def describe_repeats(incident, history):
    if not incident["bugcheck"]:
        return None
    same_code, same_place = find_repeats(incident["bugcheck"], history)
    if len(same_code) < 2:
        return None
    text = f"Этот код встречался {times(len(same_code))} {period(same_code)}."
    if len(same_place) > 1:
        text += (f" Из них {times(len(same_place))} сбой произошёл в одном и том же месте кода: "
                 "скорее всего, это одна и та же проблема.")
    return text


def driver_title(driver):
    details = ", ".join(filter(None, (driver["product"], driver["vendor"])))
    unknown = "производитель не указан" if driver["on_disk"] else "файла уже нет на диске"
    return f"{driver['name']} ({details or unknown})"


def describe_crash_place(dump):
    driver = dump["crash_driver"]
    if not driver:
        return "Место сбоя в дампе не указано."
    if is_microsoft(driver):
        return (f"Сбой произошёл в самой Windows, файл {driver['name']}. Обычно он не виноват: "
                "его подвёл другой драйвер или оперативная память.")
    return (f"Сбой произошёл в драйвере {driver_title(driver)}. "
            "Это главный подозреваемый: обновите, откатите или удалите его.")


def describe_stack(dump):
    others = [d for d in dump["stack_drivers"] if not is_microsoft(d) and d != dump["crash_driver"]]
    names = "; ".join(map(driver_title, others))
    if not others:
        if dump["crash_driver"] and not is_microsoft(dump["crash_driver"]):
            return "Других сторонних драйверов в стеке сбоя нет."
        return "Сторонних драйверов в стеке сбоя нет."
    if dump["stack_is_exact"]:
        return (f"Сторонние драйверы в стеке сбоя: {names}. "
                "Они работали перед сбоем и могли его вызвать, но это не доказано.")
    return (f"Сторонние драйверы, следы которых есть в памяти: {names}. "
            "Это слабая подсказка: следы могли остаться от работы до сбоя.")


def find_warnings(samples):
    highest = {field: max((s[field] for s in samples if s[field] is not None), default=0) for field in METRIC_LABELS}
    warnings = []
    if highest["gpu_temp"] >= HOT_GPU:
        warnings.append("Видеокарта была очень горячей, проверьте охлаждение.")
    if highest["commit_load"] >= FULL_MEMORY:
        warnings.append("Память почти закончилась. Проверьте, какая программа её занимает, "
                        "и не отключён ли файл подкачки.")
    return warnings


def explain(incident):
    if incident["type"] == "unexpected_shutdown":
        return UNEXPECTED_SHUTDOWN
    if incident["bugcheck"] is None:
        return {**UNKNOWN_CODE, "meaning": "Код ошибки разобрать не удалось."}
    return STOP_CODES.get(incident["bugcheck"]["code"], UNKNOWN_CODE)


def build_report(incident, history=(), dump=None, samples=()):
    lines = []
    if dump:
        lines.append(f"Время сбоя: {dump['crashed_at']:%d.%m.%Y %H:%M:%S}")
    elif incident["last_alive"]:
        lines.append(f"Последний раз система работала: {incident['last_alive']:%d.%m.%Y %H:%M:%S}")
    lines.append(f"Перезагрузка после сбоя: {incident['first_time']:%d.%m.%Y %H:%M:%S}")

    entry = explain(incident)
    lines.append(f"Тип: {TYPE_LABELS[incident['type']].lower()}")
    if incident["bugcheck"]:
        lines.append(f"Код ошибки: 0x{incident['bugcheck']['code']:X}")
    if entry["name"]:
        lines.append(f"Название: {entry['name']}")
    lines.append(f"Что произошло: {entry['meaning']}")
    if entry["causes"]:
        lines.append("Возможные причины: " + "; ".join(entry["causes"]))
    if entry["check"]:
        lines.append("Что проверить: " + "; ".join(entry["check"]))
    if repeats := describe_repeats(incident, history):
        lines.append(f"Повторы. {repeats}")
    if dump:
        lines += ["", "Из минидампа:", describe_crash_place(dump), describe_stack(dump)]
    if samples:
        lines += ["", f"Перед сбоем (последняя запись в {samples[-1]['time']:%H:%M:%S}):"]
        for field, (label, unit) in METRIC_LABELS.items():
            values = [s[field] for s in samples if s[field] is not None]
            if values:
                lines.append(f"{label}: {values[-1]} {unit}, за последние минуты от {min(values)} до {max(values)} {unit}")
        lines += [f"На что обратить внимание: {warning}" for warning in find_warnings(samples)]
    return "\n".join(lines)
