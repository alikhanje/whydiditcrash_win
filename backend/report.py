from backend.stop_codes import STOP_CODES


def build_report(incident):
    when = f"Перезагрузка после сбоя: {incident['first_time']:%d.%m.%Y %H:%M:%S}"
    if incident["last_alive"]:
        when = f"Последний раз система работала: {incident['last_alive']:%d.%m.%Y %H:%M:%S}\n{when}"

    if incident["type"] == "power_button_hold":
        return (
            f"{when}\n"
            "Тип: принудительное выключение кнопкой питания.\n"
            "Что это значит: кнопку питания удерживали несколько секунд, и Windows "
            "записала это в журнал. Обычно так делают, когда компьютер завис.\n"
            "Что проверить: если компьютер зависал, вспомните, какая программа или игра "
            "была запущена, обновите драйвер видеокарты, проверьте диск и температуру."
        )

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
    lines = [when, "Тип: синий экран", f"Код ошибки: 0x{code:X}"]
    if entry is None:
        lines.append("Этого кода пока нет в справочнике.")
    else:
        lines.append(f"Название: {entry['name']}")
        lines.append(f"Что произошло: {entry['meaning']}")
        lines.append("Возможные причины: " + "; ".join(entry["causes"]))
        lines.append("Что проверить: " + "; ".join(entry["check"]))
    return "\n".join(lines)