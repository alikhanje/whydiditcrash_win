from backend.repeats import find_repeats, most_common_codes
from backend.stop_codes import STOP_CODES
from backend.vendors import is_microsoft

MANY_DIFFERENT_CODES = 4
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


def times(count):
    few = count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14)
    return f"{count} {'раза' if few else 'раз'}"


def period(incidents):
    moments = [i["first_time"] for i in incidents]
    return f"с {min(moments):%d.%m.%Y} по {max(moments):%d.%m.%Y}"


def describe_repeats(incident, history):
    same_code, same_place = find_repeats(incident["bugcheck"], history)
    if len(same_code) < 2:
        return None
    text = f"Повторы: этот код встречался {times(len(same_code))} {period(same_code)}."
    if len(same_place) > 1:
        text += (f" Из них {times(len(same_place))} сбой произошёл в одном и том же месте кода: "
                 "скорее всего, это одна и та же проблема.")
    return text


def build_summary(incidents):
    kinds = [i["type"] for i in incidents]
    lines = [f"Всего вылетов: {len(incidents)} ({period(incidents)})"]
    for kind, label in (("bsod", "Синих экранов"), ("power_button_hold", "Выключений кнопкой питания"),
                        ("unexpected_shutdown", "Выключений без синего экрана")):
        if kind in kinds:
            lines.append(f"{label}: {kinds.count(kind)}")

    repeated = [row for row in most_common_codes(incidents) if row[1] > 1]
    if repeated:
        lines += ["", "Что повторяется:"]
    for code, count, same_place in repeated:
        name = STOP_CODES[code]["name"] if code in STOP_CODES else "нет в справочнике"
        line = f"• 0x{code:X} {name}: {times(count)}"
        if same_place > 1:
            line += f", из них {same_place} в одном и том же месте кода"
        lines.append(line)

    codes = {i["bugcheck"]["code"] for i in incidents if i["type"] == "bsod" and i["bugcheck"]}
    if len(codes) >= MANY_DIFFERENT_CODES:
        lines += ["", (
            f"На что обратить внимание: синие экраны были с разными кодами ({len(codes)}). "
            "Так часто бывает из-за проблем с оперативной памятью или другим железом, "
            "хотя виноват может быть и драйвер. Начните с проверки памяти и сбросьте разгон, если он есть."
        )]
    return "\n".join(lines)


def driver_title(driver):
    details = ", ".join(filter(None, (driver["product"], driver["vendor"])))
    unknown = "производитель не указан" if driver["on_disk"] else "файла уже нет на диске"
    return f"{driver['name']} ({details or unknown})"


def describe_dump(dump):
    lines = []
    crash_driver = dump["crash_driver"]
    if crash_driver and is_microsoft(crash_driver):
        lines.append(f"Где произошёл сбой: в самой Windows, файл {crash_driver['name']}. Обычно он не виноват: "
                     "его подвёл другой драйвер или оперативная память.")
    elif crash_driver:
        lines.append(f"Где произошёл сбой: в драйвере {driver_title(crash_driver)}. "
                     "Это главный подозреваемый: обновите, откатите или удалите его.")
    else:
        lines.append("Где произошёл сбой: место в дампе не указано.")

    others = [d for d in dump["stack_drivers"] if not is_microsoft(d) and d != crash_driver]
    if not others:
        lines.append("Сторонние драйверы: в стеке сбоя их нет.")
    elif dump["stack_is_exact"]:
        lines.append("Сторонние драйверы в стеке сбоя: " + "; ".join(map(driver_title, others)) +
                     ". Они работали перед сбоем и могли его вызвать, но это не доказано.")
    else:
        lines.append("Сторонние драйверы, следы которых есть в памяти: " + "; ".join(map(driver_title, others)) +
                     ". Это слабая подсказка: следы могли остаться от работы до сбоя.")
    return "\n".join(["", "Из минидампа:", *lines])


def describe_samples(samples):
    lines = ["", f"Перед сбоем (последняя запись в {samples[-1]['time']:%H:%M:%S}):"]
    highest = {}
    for field, (label, unit) in METRIC_LABELS.items():
        values = [s[field] for s in samples if s[field] is not None]
        if values:
            highest[field] = max(values)
            lines.append(f"{label}: {values[-1]} {unit}, за последние минуты от {min(values)} до {max(values)} {unit}")
    if highest.get("gpu_temp", 0) >= HOT_GPU:
        lines.append("На что обратить внимание: видеокарта была очень горячей, проверьте охлаждение.")
    if highest.get("commit_load", 0) >= FULL_MEMORY:
        lines.append("На что обратить внимание: память почти закончилась. Проверьте, какая программа её занимает, "
                     "и не отключён ли файл подкачки.")
    return "\n".join(lines)


def build_report(incident, history=(), dump=None, samples=()):
    lines = [explain_incident(incident, history, dump)]
    if dump:
        lines.append(describe_dump(dump))
    if samples:
        lines.append(describe_samples(samples))
    return "\n".join(lines)


def explain_incident(incident, history, dump):
    when = f"Перезагрузка после сбоя: {incident['first_time']:%d.%m.%Y %H:%M:%S}"
    if dump:
        when = f"Время сбоя: {dump['crashed_at']:%d.%m.%Y %H:%M:%S}\n{when}"
    elif incident["last_alive"]:
        when = f"Последний раз система работала: {incident['last_alive']:%d.%m.%Y %H:%M:%S}\n{when}"

    if incident["type"] == "unexpected_shutdown":
        return (
            f"{when}\n"
            "Тип: неожиданное выключение или перезагрузка без синего экрана.\n"
            "Что это значит: компьютер выключился, не успев записать данные о сбое. "
            "Так бывает при потере питания, зависании с принудительным выключением "
            "или перегреве.\n"
            "Что проверить: питание и блок питания, температуру процессора и видеокарты, "
            "не нажималась ли кнопка питания."
        )

    info = incident["bugcheck"]
    if info is None:
        return f"{when}\nТип: синий экран, но код ошибки разобрать не удалось."

    code = info["code"]
    entry = STOP_CODES.get(code)
    kind = "выключение кнопкой питания" if incident["type"] == "power_button_hold" else "синий экран"
    lines = [when, f"Тип: {kind}", f"Код ошибки: 0x{code:X}"]
    if entry is None:
        lines.append("Этого кода пока нет в справочнике.")
    else:
        lines.append(f"Название: {entry['name']}")
        lines.append(f"Что произошло: {entry['meaning']}")
        lines.append("Возможные причины: " + "; ".join(entry["causes"]))
        lines.append("Что проверить: " + "; ".join(entry["check"]))
    if repeats := describe_repeats(incident, history):
        lines.append(repeats)
    return "\n".join(lines)
