"""Заключение и передача администратору (задача 10).

Python-эталон чистой модели `БенчмаркЗаключение` (docs/guest-report.md):
Вход{выводы 03 (03-2.1), сравнение 05 или Неопределено, паспорт-снимок 01
если дан, Идентификаторы} -> МодельЗаключения. Одна модель для формы (11)
и экспорта; сила вывода не усиливается (мутация «Не определено» не даёт
«Подтверждено»), неполный прогон не получает зелёного общего статуса,
сравнение не пересчитывается, экспорт — только после санитизации и с
предварительным просмотром, автоматической отправки нет.

ЧЕСТНО: живое исполнение BSL и чтение из ИБ здесь не доказаны (окно 13).
Тест доказывает эталон, фикстуры report-* и статику модуля/доков.
"""

import json
import re
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркЗаключение/Module.bsl"
DOC = ROOT / "docs/guest-report.md"

VERSION_MODEL = "10-1.0"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else default


def as_list(value):
    return list(value) if isinstance(value, list) else []


def as_str(value):
    return value if isinstance(value, str) else ("" if value is None else str(value))


def fmt_num(value):
    if value is None:
        return "не задано"
    if isinstance(value, bool):
        return "да" if value else "нет"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def fact_str(v):
    unit = as_str(get(v, "Единица", ""))
    text = f"{as_str(get(v, 'Операция', ''))}: {fmt_num(get(v, 'Значение'))}"
    if unit:
        text += f" {unit}"
    text += f" при бюджете {fmt_num(get(v, 'Бюджет'))}"
    if unit:
        text += f" {unit}"
    return text


COPY_FIELDS = [
    "Идентификатор", "КодПравила", "СтрокаГипотезы", "Операция",
    "ИзмеренныйУчасток", "Значение", "Единица", "Бюджет", "ТипСвидетельства",
    "СостояниеДанных", "Вердикт", "УверенностьЛокализации",
    "СтатусВнешнейГипотезы", "Наблюдение", "Контроль", "Гипотеза",
    "КодДоступнойПроверки", "УсловиеПроведения", "ИнтерпретацияИсходов",
    "КритерийПовторногоЗамера", "ОпровергающееНаблюдение", "СледующаяПроверка",
    "Адресат", "ДиагностикаПоКомпонентуИсключена",
]


def interval_of(v):
    return {
        "НачалоUtc": as_str(get(v, "ИнтервалНачалоUtc", "")),
        "КонецUtc": as_str(get(v, "ИнтервалКонецUtc", "")),
        "СмещениеЧасовогоПояса": as_str(get(v, "СмещениеЧасовогоПояса", "")),
    }


def copy_verdict(v):
    out = {}
    for field in COPY_FIELDS:
        value = get(v, field)
        if field in ("Значение", "Бюджет"):
            out[field] = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        elif field == "ДиагностикаПоКомпонентуИсключена":
            out[field] = value if isinstance(value, bool) else False
        else:
            out[field] = as_str(value)
    out["Интервал"] = interval_of(v)
    out["СсылкиНаФакты"] = [as_str(x) for x in as_list(get(v, "СсылкиНаФакты"))]
    out["Противоречия"] = [as_str(x) for x in as_list(get(v, "Противоречия"))]
    out["Альтернативы"] = [as_str(x) for x in as_list(get(v, "Альтернативы"))]
    return out


def copy_compare_side(side):
    """Дословная копия стороны До/После выхода 05 (Гость05СторонаДоПосле)."""
    if not isinstance(side, dict):
        return None
    def num(key):
        value = get(side, key)
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    return {"Значение": num("Значение"), "Единица": as_str(get(side, "Единица", "")),
            "Бюджет": num("Бюджет"), "ИндексКБюджету": num("ИндексКБюджету"),
            "Статус": as_str(get(side, "Статус", ""))}


def normalize_comparison(raw):
    empty = {
        "ЕстьСравнение": False, "Доступно": False,
        "Причина": "Сравнение не передано: явная пара A→C и заявленное "
                   "изменение не заданы; автоматическая база "
                   "(«последний прогон») не подбиралась",
        "ИсходныйID": "", "ПовторныйID": "", "КодОперации": "",
        "ЗаявленноеИзменение": "", "Состояние": "", "Сопоставимо": False,
        "АбсолютнаяРазница": None, "ОтносительнаяРазницаПроцентов": None,
        "ЕдиницаИзмерения": "", "ДоЗначение": None, "ПослеЗначение": None,
        "Направление": "", "ВПределахШума": False,
        "ПределыВывода": [], "Причины": [],
        "До": None, "После": None,
        "ИндексКБюджетуДо": None, "ИндексКБюджетуПосле": None,
        "ОбъёмРаботы": None, "ЕдиницаОбъёма": "",
    }
    if not isinstance(raw, dict) or not raw:
        return empty
    base = get(raw, "БазаСравнения") if isinstance(get(raw, "БазаСравнения"), dict) else {}
    id_from = as_str(get(base, "ИсходныйID", "") or get(raw, "ИсходныйID", "") or get(raw, "ИсточникID", ""))
    id_to = as_str(get(base, "ПовторныйID", "") or get(raw, "ПовторныйID", ""))
    code = as_str(get(base, "КодОперации", "") or get(raw, "КодОперации", ""))
    change = as_str(get(base, "НамеренноеИзменение", "")
                    or get(raw, "НамеренноеИзменение", "")
                    or get(raw, "ЗаявленноеИзменение", "")
                    or get(raw, "Изменение", ""))
    comparable = get(raw, "Сравнимо", get(raw, "Сопоставимо", False))
    if not isinstance(comparable, bool):
        comparable = False
    state = as_str(get(raw, "Состояние", "") or ("Сопоставимо" if comparable else "Несопоставимо"))
    def side_value(key, side_key):
        value = get(raw, key)
        if value is None and isinstance(get(raw, side_key), dict):
            value = get(get(raw, side_key), "Значение")
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    unit = (as_str(get(raw, "ЕдиницаИзмерения", ""))
            or (as_str(get(get(raw, "До"), "Единица", "")) if isinstance(get(raw, "До"), dict) else ""))
    limits = [as_str(x) for x in as_list(get(raw, "ПределыВывода") or get(raw, "Ограничения"))]
    reasons = [as_str(x) for x in as_list(get(raw, "Причины"))]
    has_pair = bool(id_from and id_to and code)
    result = {
        "ЕстьСравнение": has_pair, "Доступно": has_pair,
        "Причина": "" if has_pair else ("; ".join(reasons) or
                    "Явная пара A→C не задана; автоматическая база "
                    "(«последний прогон») не подбиралась"),
        "ИсходныйID": id_from, "ПовторныйID": id_to, "КодОперации": code,
        "ЗаявленноеИзменение": change, "Состояние": state,
        "Сопоставимо": comparable,
        "АбсолютнаяРазница": get(raw, "АбсолютнаяРазница"),
        "ОтносительнаяРазницаПроцентов": get(raw, "ОтносительнаяРазницаПроцентов"),
        "ЕдиницаИзмерения": unit,
        "ДоЗначение": side_value("ДоЗначение", "До"),
        "ПослеЗначение": side_value("ПослеЗначение", "После"),
        "Направление": (as_str(get(raw, "Направление", "")) if comparable
                        or not as_str(get(raw, "Направление", "")) else "Не определено"),
        "ВПределахШума": get(raw, "ВПределахШума") is True,
        "ПределыВывода": limits, "Причины": reasons,
        "До": copy_compare_side(get(raw, "До")),
        "После": copy_compare_side(get(raw, "После")),
        "ИндексКБюджетуДо": (get(raw, "ИндексКБюджетуДо")
                             if isinstance(get(raw, "ИндексКБюджетуДо"), (int, float))
                             and not isinstance(get(raw, "ИндексКБюджетуДо"), bool)
                             else (copy_compare_side(get(raw, "До")) or {}).get("ИндексКБюджету")),
        "ИндексКБюджетуПосле": (get(raw, "ИндексКБюджетуПосле")
                                if isinstance(get(raw, "ИндексКБюджетуПосле"), (int, float))
                                and not isinstance(get(raw, "ИндексКБюджетуПосле"), bool)
                                else (copy_compare_side(get(raw, "После")) or {}).get("ИндексКБюджету")),
        "ОбъёмРаботы": get(raw, "ОбъёмРаботы") if isinstance(get(raw, "ОбъёмРаботы"), (int, float))
                       and not isinstance(get(raw, "ОбъёмРаботы"), bool) else None,
        "ЕдиницаОбъёма": as_str(get(raw, "ЕдиницаОбъёма", "")),
    }
    for key in ("АбсолютнаяРазница", "ОтносительнаяРазницаПроцентов"):
        if result[key] is not None and (not isinstance(result[key], (int, float)) or isinstance(result[key], bool)):
            result[key] = None
    return result


MARKER_BOUNDARY = " \t\n\r;,{(\"'"
PATH_BOUNDARY = " \t\n\r;,{}()\"'=:".replace("()", "()")  # то же значение продублировано у транслитерации путей ниже


def _value_after_key(text, key):
    upper_text, upper_key = text.upper(), key.upper()
    search = 0
    while True:
        idx = upper_text.find(upper_key, search)
        if idx < 0:
            return ""
        if idx > 0 and upper_text[idx - 1] not in MARKER_BOUNDARY:
            search = idx + 1
            continue
        pos = idx + len(upper_key)
        while pos < len(text) and upper_text[pos] in " \t\"'=:":
            pos += 1
        if pos >= len(text):
            return ""
        start = pos
        while pos < len(text) and upper_text[pos] not in ";,\"'\n\r)":
            pos += 1
        return text[start:pos].strip()


def collect_denylist(passport, inp):
    """Зеркало БенчмаркЗаключение.СобиратьДенлистЭкспорта (до белого списка)."""
    entries, seen = [], set()

    def add(value, typ):
        value = as_str(value).strip()
        if len(value) < 4 or value.casefold() in seen:
            return
        seen.add(value.casefold())
        entries.append({"Значение": value, "ТипИсключения": typ})

    def add_direct(src):
        if not isinstance(src, dict):
            return
        for key in ("Hostname", "Host", "ComputerName", "ИмяХоста"):
            add(get(src, key, ""), "hostname")
        for key in ("Username", "UserName", "User", "Пользователь", "Login"):
            add(get(src, key, ""), "имя пользователя")
        for key in ("OS", "ОперационнаяСистема", "OperatingSystem"):
            add(get(src, key, ""), "ОС")

    def add_json_keys(text):
        for key, typ in (('"HOSTNAME"', "hostname"), ('"HOST"', "hostname"),
                         ('"COMPUTERNAME"', "hostname"), ('"USERNAME"', "имя пользователя"),
                         ('"USER"', "имя пользователя"), ('"LOGIN"', "имя пользователя"),
                         ('"OS"', "ОС"), ('"OPERATINGSYSTEM"', "ОС"),
                         ('"SRVR"', "строка подключения"), ('"REF"', "строка подключения"),
                         ('"SERVER"', "строка подключения"), ('"DATABASE"', "строка подключения"),
                         ('"UID"', "строка подключения")):
            add(_value_after_key(text, key), typ)

    if isinstance(passport, dict):
        for field in ("СтрокаПодключения", "ConnectionString"):
            conn = as_str(get(passport, field, ""))
            if conn.strip():
                for key in ("SRVR=", "REF=", "SERVER=", "DATABASE=", "UID=", "USER=", "FILE="):
                    add(_value_after_key(conn, key), "строка подключения")
        add_direct(passport)
    for source in (get(passport, "ПаспортаСистем") if isinstance(passport, dict) else None,
                   get(inp, "ПаспортаСистем")):
        if isinstance(source, dict):
            for value in source.values():
                if isinstance(value, dict):
                    add_direct(value)
                elif isinstance(value, str):
                    add_json_keys(value)
        elif isinstance(source, str):
            add_json_keys(source)
    return entries


def form_report(inp):
    """Эталон БенчмаркЗаключение.СформироватьЗаключение (чистая функция)."""
    if not isinstance(inp, dict):
        return {"Доступно": False, "Причина": "Вход не является структурой",
                "ВерсияМодели": VERSION_MODEL, "ВерсияКонтракта": "guest/1",
                "ОбщийСтатус": "Недоступно", "КраткийОтвет": "",
                "Измерения": [], "ВыводыПоУчасткам": [], "Сравнение": normalize_comparison(None),
                "ГраницыПрименимости": [], "ЗаявкаВнешнемуСпециалисту": []}
    if isinstance(get(inp, "ДиагностикаГостя"), dict) and "Выводы03" not in inp and "Выводы" not in inp:
        return form_report_from_block(get(inp, "ДиагностикаГостя"), get(inp, "Идентификаторы"))

    src = get(inp, "Выводы03", get(inp, "Выводы"))
    items, dostupno03, prichina03, version_rules = [], None, "", ""
    unmapped, top_prot = [], []
    if isinstance(src, dict):
        items = [v for v in as_list(get(src, "Выводы")) if isinstance(v, dict)]
        dostupno03 = get(src, "Доступно")
        prichina03 = as_str(get(src, "Причина", ""))
        version_rules = as_str(get(src, "ВерсияПравил", ""))
        unmapped = [u for u in as_list(get(src, "НеотображённыеНаблюдения")) if isinstance(u, dict)]
        top_prot = [as_str(x) for x in as_list(get(src, "Противоречия"))]
    elif isinstance(src, list):
        items = [v for v in src if isinstance(v, dict)]
        dostupno03 = True if items else None

    passport = get(inp, "Паспорт") if isinstance(get(inp, "Паспорт"), dict) else {}
    denylist = collect_denylist(passport, inp)
    # Паспорт берётся только белым списком: ПаспортаСистем и сырьё Native в модель не попадают.
    passport_view = {
        "РежимИБ": as_str(get(passport, "РежимИБ", "")),
        "ТипСУБД": as_str(get(passport, "ТипСУБД", "")),
        "Доступность": get(passport, "Доступность") if isinstance(get(passport, "Доступность"), dict) else {},
        "ДоступностьПрогона": get(passport, "ДоступностьПрогона") if isinstance(get(passport, "ДоступностьПрогона"), dict) else {},
    }
    ident = get(inp, "Идентификаторы") if isinstance(get(inp, "Идентификаторы"), dict) else {}
    run_id = (as_str(get(ident, "ИдентификаторПрогона", ""))
              or as_str(get(inp, "ИдентификаторПрогона", ""))
              or (as_str(get(src, "ИдентификаторПрогона", "")) if isinstance(src, dict) else "")
              or as_str(get(passport, "ИдентификаторПрогона", "")))
    run_status = as_str(get(ident, "СтатусПрогона", "") or get(inp, "СтатусПрогона", ""))

    covered = get(ident, "ПокрытиеПроверенных", get(ident, "Покрыто"))
    total = get(ident, "ПокрытиеВсего", get(ident, "Всего"))
    if covered is None and isinstance(get(ident, "СтрокаПокрытия"), str) and "/" in get(ident, "СтрокаПокрытия"):
        left, _, right = get(ident, "СтрокаПокрытия").partition("/")
        try:
            covered, total = int(left.strip()), int(right.strip())
        except ValueError:
            covered = total = None
    if not (isinstance(covered, (int, float)) and not isinstance(covered, bool)):
        covered = None
    if not (isinstance(total, (int, float)) and not isinstance(total, bool)):
        total = None
    # D31-12/13: структуры Непокрытое сохраняются со всеми полями (шапка
    # формы читает Код), строки — строками; текстовая проекция отдельно.
    uncovered = []
    for part in as_list(get(ident, "Непокрытое") or get(ident, "НепокрытыеУчастки")):
        if isinstance(part, dict):
            uncovered.append(deepcopy(part))
        elif as_str(part):
            uncovered.append(as_str(part))

    def uncovered_text(part):
        if isinstance(part, dict):
            return (as_str(part.get("Код", "")) or as_str(part.get("Операция", ""))
                    or as_str(part.get("Причина", "")))
        return as_str(part)

    uncovered_texts = [t for t in (uncovered_text(x) for x in uncovered) if t]

    passport_unav = passport_view["ДоступностьПрогона"].get("Доступно") is False
    unav_reason = as_str(passport_view["ДоступностьПрогона"].get("Причина", "")) if passport_unav else ""
    unavailable = passport_unav or (dostupno03 is False and not items and bool(prichina03))
    if unavailable and not unav_reason:
        unav_reason = prichina03 or "причина недоступности не сохранена в паспорте и выводе 03"
    status_upper = run_status.upper()
    interrupted = ("ЧАСТИЧН" in status_upper or "ОСТАНОВЛЕН" in status_upper
                   or "НЕПОДТВЕРЖДЕНО" in status_upper or "НЕ ПОДТВЕРЖДЕНО" in status_upper)
    incomplete = (covered is not None and total is not None and covered < total) or bool(uncovered) or interrupted

    discarded = len(items) if passport_unav else 0
    verdicts = [] if passport_unav else [copy_verdict(v) for v in items]
    flag03 = dostupno03 is False and len(items) > 0
    confirmed = [v for v in verdicts if v["Вердикт"] == "Подтверждено"]
    all_budget = bool(verdicts) and all(v["Вердикт"] == "В пределах бюджета в этом опыте" for v in verdicts)
    if unavailable:
        overall = "Недоступно"
    elif incomplete:
        overall = "Неполный"
    elif flag03:
        overall = "Не определено"
    elif confirmed:
        overall = "Есть подтверждённое отклонение"
    elif all_budget:
        overall = "В пределах бюджета в этом опыте"
    else:
        overall = "Не определено"

    comparison = normalize_comparison(get(inp, "Сравнение05", get(inp, "Сравнение")))

    boundaries = []
    if unavailable:
        boundaries.append(f"Прогон недоступен: {unav_reason}")
    if discarded:
        boundaries.append(f"Противоречие входа: паспорт помечает прогон недоступным, но переданы выводы "
                          f"({discarded} шт.); свидетельства не приняты, тело заключения пусто.")
    if incomplete and not unavailable:
        if covered is not None and total is not None:
            head = f"Покрыто {fmt_num(covered)} из {fmt_num(total)}"
        else:
            head = "Покрыто частично"
        tail = f"; не покрыто: {'; '.join(uncovered_texts)}" if uncovered else ""
        boundaries.append(f"{head}{tail}. Общий статус Неполный; зелёного общего статуса нет.")
    if interrupted and not unavailable:
        boundaries.append(f"Статус прогона ({run_status}) не является завершённым подтверждённым; "
                          "выводы ограничены выполненной частью.")
    for part_name, part in passport_view["Доступность"].items():
        if isinstance(part, dict) and part.get("Доступно") is False:
            boundaries.append(f"Недоступная часть: {part_name} — {as_str(part.get('Причина', ''))}")
    steps = as_list(get(inp, "Ступени")) or as_list(get(passport, "Ступени"))
    for step in steps:
        if not isinstance(step, dict):
            continue
        sign = as_str(get(step, "ПризнакПригодности", "") or get(step, "Пригодность", ""))
        if sign and sign != "Пригодна":
            boundaries.append(f"Ступень {as_str(get(step, 'Идентификатор', ''))} не пригодна для сильного вывода ({sign}): "
                              f"{as_str(get(step, 'Причина', ''))}; заключение ступень не повышает.")
    for v in verdicts:
        for contra in v["Противоречия"]:
            boundaries.append(f"Противоречие ({v['Операция']}): {contra}")
    for txt in top_prot:
        boundaries.append(f"Противоречие верхнего уровня 03: {txt}")
    for u in unmapped:
        boundaries.append(f"Неотображённое наблюдение {as_str(get(u, 'КодПробы', ''))} "
                          f"({as_str(get(u, 'КодМетодики', ''))}): вердикт по строке гипотез не вынесен.")
    if comparison["ЕстьСравнение"] and comparison["ВПределахШума"]:
        boundaries.append("Разница сравнения находится в пределах шума по результату 05; направление не подтверждено.")
    if not comparison["Сопоставимо"]:
        for reason in comparison["Причины"]:
            boundaries.append(f"Причина несопоставимости сравнения 05: {reason}")
    for limit in comparison["ПределыВывода"]:
        boundaries.append(f"Предел сравнения 05: {limit}")
    if covered is not None and total is not None and covered >= total and total > 0:
        boundaries.append("Полное покрытие проверенной части не означает исправности всей инфраструктуры.")
    boundaries += [as_str(x) for x in as_list(get(inp, "_ГраницыДополнительно")) if as_str(x)]

    measurements = []
    applications = []
    for v in verdicts:
        measurements.append({
            "Операция": v["Операция"], "Значение": v["Значение"], "Единица": v["Единица"],
            "Бюджет": v["Бюджет"], "МестоИсполнения": v["ИзмеренныйУчасток"],
            "ИзмеренныйУчасток": v["ИзмеренныйУчасток"], "Интервал": v["Интервал"],
            "ТипСвидетельства": v["ТипСвидетельства"], "СостояниеДанных": v["СостояниеДанных"],
            "СсылкиНаФакты": v["СсылкиНаФакты"],
        })
        if (v["СтатусВнешнейГипотезы"] == "Гипотеза" and v["Вердикт"] == "Подтверждено"
                and (v["Адресат"] or v["СледующаяПроверка"])):
            applications.append({
                "Адресат": v["Адресат"], "Интервал": v["Интервал"],
                "Факты": [f"{fact_str(v)} на участке {v['ИзмеренныйУчасток']} целиком."],
                "Гипотеза": (f"Гипотеза (не доказана): {v['Гипотеза']}" if v["Гипотеза"] else ""),
                "ЧтоПроверить": v["СледующаяПроверка"],
                "КодДоступнойПроверки": v["КодДоступнойПроверки"],
                "УсловиеПроведения": v["УсловиеПроведения"],
                "ИнтерпретацияИсходов": v["ИнтерпретацияИсходов"],
                "ОпровергающееНаблюдение": v["ОпровергающееНаблюдение"],
                "КритерийПовторногоЗамера": v["КритерийПовторногоЗамера"],
                "СсылкиНаФакты": v["СсылкиНаФакты"],
            })

    if unavailable:
        brief = (f"Свидетельств нет: прогон недоступен — {unav_reason}. "
                 "Новых выводов заключение не содержит; зелёный общий статус не выдаётся.")
    elif verdicts:
        # D2: одна строка КраткийОтвет на ключ метрики; каноничен вывод
        # с прямым свидетельством (контекстный сигнал той же метрики в
        # краткий ответ вторым фактом не попадает; выводы сохраняются).
        def brief_key(v):
            return (
                as_str(get(v, "Операция", "")).strip().upper(),
                as_str(get(v, "ИзмеренныйУчасток", "")).strip().upper(),
                as_str(get(v, "Единица", "")).strip().upper(),
                fmt_num(get(v, "Бюджет")),
            )

        def brief_priority(v):
            score = 0
            if (as_str(get(v, "ТипСвидетельства", "")) == "Прямое измерение"
                    and as_str(get(v, "СостояниеДанных", "")) != "Контекстные"):
                score += 2
            verdict_v = as_str(get(v, "Вердикт", ""))
            if verdict_v and verdict_v != "Не определено":
                score += 1
            return score

        representatives = {}
        key_order = []
        for v in verdicts:
            key = brief_key(v)
            if key not in representatives:
                key_order.append(key)
                representatives[key] = v
            elif brief_priority(v) > brief_priority(representatives[key]):
                representatives[key] = v
        brief_verdicts = [representatives[k] for k in key_order]
        parts = []
        for v in brief_verdicts:
            parts.append(f"{v['Вердикт']}: {v['ИзмеренныйУчасток']} — {fact_str(v)}; "
                         f"уверенность локализации — {v['УверенностьЛокализации']}; "
                         f"статус внешней гипотезы — {v['СтатусВнешнейГипотезы']}")
        first = "; ".join(parts) + "."
        if incomplete and all(v["Вердикт"] == "В пределах бюджета в этом опыте" for v in verdicts):
            first = "В покрытой части — " + first
        second = []
        if incomplete:
            if covered is not None and total is not None:
                head = f"покрыто {fmt_num(covered)} из {fmt_num(total)}"
            else:
                head = "покрыто частично"
            tail = f", не покрыто: {'; '.join(uncovered_texts)}" if uncovered else ""
            second.append(f"Общий статус — Неполный: {head}{tail}; зелёного общего статуса нет.")
        if confirmed:
            second.append("Внешняя причина не доказана этим замером: измерен участок целиком, "
                          "компонент внутри участка не диагностируется.")
        brief = first + ((" " + " ".join(second)) if second else "")
    else:
        brief = "Локализованных выводов нет."
        if prichina03:
            brief = f"Локализованных выводов нет: {prichina03}."

    return {
        "Доступно": True, "Причина": "", "ВерсияМодели": VERSION_MODEL,
        "ВерсияКонтракта": "guest/1", "ВерсияПравил": version_rules,
        "ИдентификаторПрогона": run_id, "СтатусПрогона": run_status,
        "ОбщийСтатус": overall, "КраткийОтвет": brief,
        "СвидетельстваДоступны": not unavailable,
        "Покрытие": {"Проверено": covered, "Всего": total, "Непокрытое": uncovered},
        "Паспорт": {"РежимИБ": passport_view["РежимИБ"], "ТипСУБД": passport_view["ТипСУБД"]},
        "Измерения": measurements, "ВыводыПоУчасткам": verdicts,
        "Сравнение": comparison, "ГраницыПрименимости": boundaries,
        "ЗаявкаВнешнемуСпециалисту": applications,
        "ДенлистЭкспорта": denylist,
    }


def form_report_from_block(block, identifiers=None):
    """Модель из сохранённого блока ДиагностикаГостя без повторных измерений."""
    if not isinstance(block, dict):
        return form_report(None)
    mapped, extra = [], []
    legacy = False
    for raw in as_list(get(block, "Выводы")):
        if not isinstance(raw, dict):
            continue
        if "Вердикт" in raw:
            mapped.append(raw)
        else:
            legacy = True
            mapped.append({
                "Идентификатор": as_str(get(raw, "Идентификатор", "")),
                "Операция": as_str(get(raw, "Операция", "")),
                "ИзмеренныйУчасток": as_str(get(raw, "Участок", "") or get(raw, "ИзмеренныйУчасток", "")),
                "Значение": None, "Единица": "", "Бюджет": None,
                "Вердикт": "Не определено",
                "УверенностьЛокализации": as_str(get(raw, "УверенностьЛокализации", "")),
                "СтатусВнешнейГипотезы": as_str(get(raw, "СтатусВнешнейГипотезы", "")),
                "Гипотеза": as_str(get(raw, "Влияние", "") or get(raw, "Гипотеза", "")),
                "Противоречия": as_list(get(raw, "Противоречия")) + as_list(get(raw, "Ограничения")),
                "Альтернативы": as_list(get(raw, "Альтернативы")),
                "СсылкиНаФакты": as_list(get(raw, "СсылкиНаФакты")),
                "Адресат": as_str(get(raw, "Адресат", "")),
                "СледующаяПроверка": as_str(get(raw, "СледующаяПроверка", "")),
                "ДиагностикаПоКомпонентуИсключена": True,
                "ИнтервалНачалоUtc": "", "ИнтервалКонецUtc": "", "СмещениеЧасовогоПояса": "",
            })
    if legacy:
        extra.append("Сохранённый блок содержит вывод старого формата без вердикта 03-2.1; "
                     "сила вывода не повышена (вердикт «Не определено»).")
    ident = deepcopy(identifiers) if isinstance(identifiers, dict) else {}
    passport = get(block, "Паспорт") if isinstance(get(block, "Паспорт"), dict) else {}
    ident.setdefault("ИдентификаторПрогона",
                      as_str(get(block, "ИдентификаторПрогона", "") or get(passport, "ИдентификаторПрогона", "")))
    return form_report({
        "Выводы03": {"Доступно": True, "Причина": "",
                     "ВерсияПравил": as_str(get(block, "ВерсияПравил", "")),
                     "ИдентификаторПрогона": ident["ИдентификаторПрогона"],
                     "Выводы": mapped,
                     "НеотображённыеНаблюдения": as_list(get(block, "НеотображённыеНаблюдения")),
                     "Противоречия": as_list(get(block, "Противоречия"))},
        "Сравнение05": get(block, "Сравнение"),
        "Паспорт": passport, "Идентификаторы": ident,
        "_ГраницыДополнительно": extra,
    })


# ------------------------------------------------------------- текст/экспорт

# Транслитерация BSL-алгоритма санитизации (ЗаменитьМаркерССанитизацией +
# ЗаменитьАбсолютныеПути + ЗаменитьДенлистВТексте): тот же порядок маркеров,
# та же граница слева, то же правило разделителя (D1: маркеры, оканчивающиеся
# на «=»/«:»/«://», разделитель НЕ требуют) и те же разделители значения.
# Регрессии D1/D3/(в)/(г) ловят именно эту функцию; дополнительно статика
# проверяет, что BSL содержит те же маркеры и правило D1.
BS_MARKERS = [
    ("SRVR=", "строка подключения"), ("REF=", "строка подключения"),
    ("SERVER=", "строка подключения"), ("DATABASE=", "строка подключения"),
    ("UID=", "строка подключения"), ("FILE=", "строка подключения"),
    ("СТРОКИ ПОДКЛЮЧЕНИЯ", "строка подключения"), ("СТРОКА ПОДКЛЮЧЕНИЯ", "строка подключения"),
    ("HOSTNAME", "hostname"), ("COMPUTERNAME", "hostname"),
    ("ИМЯ ХОСТА", "hostname"), ("ХОСТ=", "hostname"),
    ("OPERATINGSYSTEM", "ОС"), ("OS", "ОС"),
    ("ПОЛЬЗОВАТЕЛЬ=", "имя пользователя"), ("ПОЛЬЗОВАТЕЛЬ:", "имя пользователя"),
    ("USERNAME", "имя пользователя"), ("USER=", "имя пользователя"),
    ("ЛОГИН=", "имя пользователя"), ("LOGIN=", "имя пользователя"),
    ("PASSWORD", "учётные данные"), ("PWD=", "учётные данные"),
    ("ПАРОЛЬ", "учётные данные"),
    ("СОДЕРЖИМОЕ ДОКУМЕНТА", "содержимое документа"),
    ("СОДЕРЖИМОЕДОКУМЕНТА", "содержимое документа"),
    ('"SRVR"', "строка подключения"), ('"REF"', "строка подключения"),
    ('"HOSTNAME"', "hostname"), ('"COMPUTERNAME"', "hostname"), ('"HOST"', "hostname"),
    ('"OS"', "ОС"),
    ('"USERNAME"', "имя пользователя"), ('"USER"', "имя пользователя"),
    ('"LOGIN"', "имя пользователя"),
    ('"PASSWORD"', "учётные данные"),
    ("TCP://", "строка подключения"),
]
_VALUE_DELIMS = ";,\n\r\"')"
_SKIP_AFTER_MARKER = " \t\"'=:"
PATH_BOUNDARY = " \t\n\r;,{}()\"'=:"


def _bsl_boundary(upper, idx):
    return idx == 0 or upper[idx - 1] in MARKER_BOUNDARY


def bsl_replace_marker(text, marker, typ, labels):
    replacement = f"исключено: {typ}"
    required = not (marker.endswith("://") or marker.endswith("=") or marker.endswith(":"))
    search = 0
    for _ in range(500):
        upper = text.upper()
        idx = upper.find(marker, search)
        if idx < 0:
            break
        if not _bsl_boundary(upper, idx):
            search = idx + 1
            continue
        pos = idx + len(marker)
        while pos < len(upper) and upper[pos] == " ":
            pos += 1
        if pos < len(upper) and required and upper[pos] not in "=:":
            search = idx + 1
            continue
        while pos < len(upper) and upper[pos] in _SKIP_AFTER_MARKER:
            pos += 1
        if pos >= len(upper):
            break
        end = pos
        while end < len(upper) and upper[end] not in _VALUE_DELIMS:
            end += 1
        end_exclusive = end + 1 if end < len(upper) and upper[end] == '"' else end
        if end_exclusive <= pos:
            search = idx + 1
            continue
        text = text[:idx] + replacement + text[end_exclusive:]
        labels.append(typ)
        search = idx + len(replacement)
    return text


def _bsl_path_at(upper, idx):
    if idx > 0 and upper[idx - 1] not in PATH_BOUNDARY:
        return 0
    end = idx
    while end < len(upper) and upper[end] not in " \t\n\r;,()[]{}\"'":
        end += 1
    token = upper[idx:end]
    if not token:
        return 0
    if token[0] == "/":
        return len(token) if token.count("/") >= 2 else 0
    if token[0] == "\\":
        return len(token) if token.startswith("\\\\") and token.count("\\") >= 3 else 0
    if (len(token) >= 3 and "A" <= token[0] <= "Z" and token[1] == ":" and token[2] == "\\"
            and token.count("\\") >= 2):
        return len(token)
    return 0


def bsl_sanitize_paths(text, labels):
    upper = text.upper()
    result, pos = [], 0
    while pos < len(text):
        length = _bsl_path_at(upper, pos)
        if length > 0:
            result.append("исключено: абсолютный путь")
            labels.append("абсолютный путь")
            pos += length
        else:
            result.append(text[pos])
            pos += 1
    return "".join(result)


def bsl_sanitize_text(text):
    labels = []
    clean = text
    for marker, typ in BS_MARKERS:
        clean = bsl_replace_marker(clean, marker, typ, labels)
    clean = bsl_sanitize_paths(clean, labels)
    return clean, labels


def bsl_denylist_replace(text, denylist, labels):
    """Зеркало ЗаменитьДенлистВТексте: литеральные значения без маркеров."""
    for entry in denylist or []:
        value, typ = as_str(get(entry, "Значение", "")), as_str(get(entry, "ТипИсключения", ""))
        if not value.strip():
            continue
        replacement = f"исключено: {typ}"
        search = 0
        while True:
            idx = text.upper().find(value.upper(), search)
            if idx < 0:
                break
            text = text[:idx] + replacement + text[idx + len(value):]
            labels.append(typ)
            search = idx + len(replacement)
    return text


def sanitize_text(text):
    return bsl_sanitize_text(text)


def _text_value(value):
    if value is None:
        return "не задано"
    if isinstance(value, bool):
        return "да" if value else "нет"
    if isinstance(value, str):
        return value
    return fmt_num(value)


def build_text(model):
    lines = ["Краткий ответ", as_str(get(model, "КраткийОтвет", "")), "",
             "Измерения"]
    if not get(model, "Измерения"):
        lines.append("- нет доступных измерений")
    for m in get(model, "Измерения") or []:
        iv = get(m, "Интервал") or {}
        lines.append(f"- {m['Операция']}: {_text_value(m['Значение'])} {_text_value(m['Единица'])} "
                     f"при бюджете {_text_value(m['Бюджет'])} {_text_value(m['Единица'])}; "
                     f"место: {m['МестоИсполнения']} (участок целиком); "
                     f"интервал {iv.get('НачалоUtc', '')} — {iv.get('КонецUtc', '')} UTC "
                     f"(смещение для отображения {iv.get('СмещениеЧасовогоПояса', '')}); "
                     f"свидетельство: {m['ТипСвидетельства']}")
    lines += ["", "Выводы по участкам"]
    if not get(model, "ВыводыПоУчасткам"):
        lines.append("- нет выводов")
    for v in get(model, "ВыводыПоУчасткам") or []:
        lines.append(f"- {v['ИзмеренныйУчасток']}: вердикт — {v['Вердикт']}; "
                     f"уверенность локализации — {v['УверенностьЛокализации']}; "
                     f"статус внешней гипотезы — {v['СтатусВнешнейГипотезы']}. "
                     f"Гипотеза: {v['Гипотеза']}")
        if v["КодДоступнойПроверки"]:
            lines.append(f"  Доступная проверка: {v['КодДоступнойПроверки']}. Условие: {v['УсловиеПроведения']}")
        if v["ИнтерпретацияИсходов"]:
            lines.append(f"  Интерпретация исходов: {v['ИнтерпретацияИсходов']}")
        if v["ОпровергающееНаблюдение"]:
            lines.append(f"  Опровергающее наблюдение: {v['ОпровергающееНаблюдение']}")
        if v["КритерийПовторногоЗамера"]:
            lines.append(f"  Критерий повторного замера: {v['КритерийПовторногоЗамера']}")
    lines += ["", "Сравнение"]
    cmp_ = get(model, "Сравнение") or {}
    if cmp_.get("ЕстьСравнение"):
        lines.append(f"- {cmp_.get('ИсходныйID', '')} → {cmp_.get('ПовторныйID', '')}, "
                     f"{cmp_.get('КодОперации', '')}: {cmp_.get('ЗаявленноеИзменение', '')}; "
                     f"состояние — {cmp_.get('Состояние', '')}; "
                     f"абсолютная разница {_text_value(cmp_.get('АбсолютнаяРазница'))} {cmp_.get('ЕдиницаИзмерения', '')}, "
                     f"относительная {_text_value(cmp_.get('ОтносительнаяРазницаПроцентов'))}% "
                     f"(до {_text_value(cmp_.get('ДоЗначение'))}, после {_text_value(cmp_.get('ПослеЗначение'))}); "
                     f"направление по 05: {cmp_.get('Направление', '')}")
    else:
        lines.append(f"- сравнение отсутствует: {cmp_.get('Причина', '')}")
    lines += ["", "Границы применимости"]
    if not get(model, "ГраницыПрименимости"):
        lines.append("- ограничений не зафиксировано")
    for bound in get(model, "ГраницыПрименимости") or []:
        lines.append(f"- {bound}")
    lines += ["", "Заявка внешнему специалисту"]
    if not get(model, "ЗаявкаВнешнемуСпециалисту"):
        lines.append("- заявки нет: выводов с адресатом нет")
    for app in get(model, "ЗаявкаВнешнемуСпециалисту") or []:
        iv = app.get("Интервал") or {}
        lines.append(f"- Адресат: {app['Адресат']}. Интервал: {iv.get('НачалоUtc', '')} — "
                     f"{iv.get('КонецUtc', '')} UTC (смещение {iv.get('СмещениеЧасовогоПояса', '')}). "
                     f"{app['Гипотеза']}")
        for fact in app.get("Факты") or []:
            lines.append(f"  Факт: {fact}")
        lines.append(f"  Что проверить: {app['ЧтоПроверить']}")
        lines.append(f"  Критерий повторного замера: {app['КритерийПовторногоЗамера']}")
    return "\n".join(lines)


def prepare_export(model):
    """Сборка -> денлист -> санитизация -> предпросмотр. Файл модуль не пишет."""
    raw = build_text(model)
    denylist_labels = []
    after_denylist = bsl_denylist_replace(raw, get(model, "ДенлистЭкспорта"), denylist_labels)
    clean, labels = sanitize_text(after_denylist)
    labels = denylist_labels + labels
    preview = clean
    if labels:
        preview += "\n\nПеречень исключений экспорта:\n" + "\n".join(f"- исключено: {x}" for x in labels)
    return {
        "Доступно": True, "ТекстПредпросмотра": preview,
        "Исключения": [{"ТипИсключения": x} for x in labels],
        "ПредпросмотрДоИсключенияПоказана": False,
        "ФайлЗаписан": False, "ТребуетсяПодтверждениеПользователя": True,
        "ФорматЭкспорта": "текст",
    }


def strip_comments(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))


class FixtureSubsetTests(unittest.TestCase):
    def _check(self, name):
        fixture = load(name)
        model = form_report(fixture["Вход"])
        exp = fixture["ОжидаемоеЗаключение"]
        self.assertEqual(model["ОбщийСтатус"], exp["ОбщийСтатус"], name)
        for needle in exp.get("КраткийОтветСодержит") or []:
            self.assertIn(needle, model["КраткийОтвет"], (name, needle))
        self.assertEqual(len(model["ВыводыПоУчасткам"]), exp["ЧислоВыводов"], name)
        for got, want in zip(model["ВыводыПоУчасткам"], exp.get("ВыводыПоУчасткам") or []):
            for key, value in want.items():
                self.assertEqual(got[key], value, (name, key))
        for key, value in (exp.get("Сравнение") or {}).items():
            if key == "ПричинаСодержит":
                self.assertIn(value, model["Сравнение"]["Причина"], name)
            else:
                self.assertEqual(model["Сравнение"][key], value, (name, key))
        joined = "\n".join(model["ГраницыПрименимости"])
        for needle in exp.get("ГраницыПрименимостиСодержит") or []:
            self.assertIn(needle, joined, (name, needle))
        if "ЧислоЗаявок" in exp:
            self.assertEqual(len(model["ЗаявкаВнешнемуСпециалисту"]), exp["ЧислоЗаявок"], name)
        return fixture, model

    def test_tx_full(self):
        fixture, model = self._check("report-tx-full.json")
        app = model["ЗаявкаВнешнемуСпециалисту"][0]
        self.assertTrue(app["Адресат"].startswith("DBA"))
        self.assertEqual(app["Интервал"], {"НачалоUtc": "2026-12-13T10:00:00",
                                           "КонецUtc": "2026-12-13T10:04:00",
                                           "СмещениеЧасовогоПояса": "+03:00"})
        self.assertTrue(app["Гипотеза"].startswith("Гипотеза (не доказана):"))
        src = fixture["Вход"]["Выводы03"]["Выводы"][0]
        self.assertEqual(model["ВыводыПоУчасткам"][0]["СтатусВнешнейГипотезы"], src["СтатусВнешнейГипотезы"])
        self.assertEqual(model["ВыводыПоУчасткам"][0]["УверенностьЛокализации"], src["УверенностьЛокализации"])
        cmp05 = fixture["Вход"]["Сравнение05"]
        self.assertEqual(model["Сравнение"]["АбсолютнаяРазница"], cmp05["АбсолютнаяРазница"])
        self.assertEqual(model["Сравнение"]["ОтносительнаяРазницаПроцентов"], cmp05["ОтносительнаяРазницаПроцентов"])
        self.assertIn("снизилось", model["Сравнение"]["Направление"])
        exp_app = fixture["ОжидаемоеЗаключение"]["ЗаявкаВнешнемуСпециалисту"][0]
        self.assertTrue(app["Адресат"].startswith(exp_app["АдресатНачинаетсяС"]))

    def test_incomplete_no_green_overall(self):
        _, model = self._check("report-incomplete.json")
        self.assertEqual(model["ОбщийСтатус"], "Неполный")
        self.assertNotEqual(model["ОбщийСтатус"], "В пределах бюджета в этом опыте")
        self.assertIn("В покрытой части", model["КраткийОтвет"])
        self.assertIn("В пределах бюджета в этом опыте", model["КраткийОтвет"])

    def test_unavailable(self):
        _, model = self._check("report-unavailable.json")
        self.assertFalse(model["СвидетельстваДоступны"])
        self.assertEqual(model["Измерения"], [])
        self.assertEqual(model["ЗаявкаВнешнемуСпециалисту"], [])
        self.assertIsNone(re.search(r"\bПодтверждено\b", model["КраткийОтвет"]))

    def test_no_compare(self):
        _, model = self._check("report-no-compare.json")
        self.assertFalse(model["Сравнение"]["ЕстьСравнение"])
        self.assertEqual(model["Сравнение"]["ИсходныйID"], "")
        self.assertIn("последний прогон", model["Сравнение"]["Причина"])
        self.assertIn("не подбиралась", model["Сравнение"]["Причина"])
        self.assertIsNone(re.search(r"\bПодтверждено\b", model["КраткийОтвет"]))

    def test_two_deviations_separate(self):
        _, model = self._check("report-two-deviations.json")
        areas = [v["ИзмеренныйУчасток"] for v in model["ВыводыПоУчасткам"]]
        self.assertEqual(len(set(areas)), 2)
        addrs = [a["Адресат"] for a in model["ЗаявкаВнешнемуСпециалисту"]]
        self.assertTrue(addrs[0].startswith("DBA"))
        self.assertTrue(addrs[1].startswith("Администратор ВМ"))
        blob = json.dumps(model, ensure_ascii=False)
        self.assertNotIn("одна внешняя причина", blob.lower())
        self.assertTrue(all(v["ДиагностикаПоКомпонентуИсключена"] for v in model["ВыводыПоУчасткам"]))


class MutationTests(unittest.TestCase):
    def test_undefined_verdict_never_becomes_confirmed(self):
        fixture = load("report-tx-full.json")
        inp = deepcopy(fixture["Вход"])
        v = inp["Выводы03"]["Выводы"][0]
        v["Вердикт"] = "Не определено"
        v["УверенностьЛокализации"] = "Низкая"
        v["СтатусВнешнейГипотезы"] = "Не определена"
        model = form_report(inp)
        self.assertIsNone(re.search(r"\bПодтверждено\b", model["КраткийОтвет"]))
        self.assertEqual(model["ВыводыПоУчасткам"][0]["Вердикт"], "Не определено")
        self.assertEqual(model["ВыводыПоУчасткам"][0]["УверенностьЛокализации"], "Низкая")
        self.assertEqual(model["ВыводыПоУчасткам"][0]["СтатусВнешнейГипотезы"], "Не определена")
        self.assertEqual(model["ОбщийСтатус"], "Не определено")

    def test_comparison_numbers_copied_not_recomputed(self):
        fixture = load("report-tx-full.json")
        inp = deepcopy(fixture["Вход"])
        inp["Сравнение05"]["АбсолютнаяРазница"] = -999
        inp["Сравнение05"]["ОтносительнаяРазницаПроцентов"] = -99.9
        model = form_report(inp)
        self.assertEqual(model["Сравнение"]["АбсолютнаяРазница"], -999)
        self.assertEqual(model["Сравнение"]["ОтносительнаяРазницаПроцентов"], -99.9)


class SanitizationTests(unittest.TestCase):
    def _mutated_input(self):
        inp = deepcopy(load("report-tx-full.json")["Вход"])
        v = inp["Выводы03"]["Выводы"][0]
        v["Гипотеза"] += (" hostname=secret-host-77.example; Пользователь=ivan.petrov; "
                          'Srvr="db-secret-host";Ref="secret-base"; Password=hunter2; '
                          "OS=SecretOS-9; СодержимоеДокумента=секретный текст документа")
        inp["Паспорт"]["СтрокаПодключения"] = 'File="passport-only-secret-path"'
        inp["ПаспортаСистем"] = {"Сервер": '{"hostname":"native-secret-host","os":"SecretOS-9","username":"ivan.petrov"}'}
        return inp

    def test_secrets_absent_from_export_and_allowlisted_model(self):
        model = form_report(self._mutated_input())
        exp = prepare_export(model)
        text = exp["ТекстПредпросмотра"]
        for secret in ("secret-host-77.example", "ivan.petrov", "db-secret-host",
                       "secret-base", "hunter2", "SecretOS-9", "секретный текст документа",
                       "passport-only-secret-path", "native-secret-host"):
            self.assertNotIn(secret, text, secret)
        model_blob = json.dumps(model, ensure_ascii=False)
        # Значение из паспорта осознанно живёт только в служебном денлисте модели;
        # в содержательных разделах и в экспорте его быть не должно.
        self.assertIn("passport-only-secret-path", model_blob.split("ДенлистЭкспорта")[1]
                      if "ДенлистЭкспорта" in model_blob else "")
        public_blob = json.dumps({k: model[k] for k in
                                  ("Паспорт", "ВыводыПоУчасткам", "Измерения", "Сравнение")},
                                 ensure_ascii=False)
        self.assertNotIn("passport-only-secret-path", public_blob)
        self.assertNotIn("native-secret-host", public_blob)
        self.assertNotIn("native-secret-host", text)
        self.assertNotIn("ПаспортаСистем", model_blob)
        self.assertIn("исключено: строка подключения", text)
        self.assertIn("Перечень исключений экспорта", text)
        types = {x["ТипИсключения"] for x in exp["Исключения"]}
        self.assertTrue({"строка подключения", "hostname", "имя пользователя",
                         "учётные данные", "ОС", "содержимое документа"} <= types, types)
        self.assertFalse(exp["ФайлЗаписан"])
        self.assertFalse(exp["ПредпросмотрДоИсключенияПоказана"])
        self.assertTrue(exp["ТребуетсяПодтверждениеПользователя"])

    def test_time_kept_in_utc_with_offset(self):
        model = form_report(load("report-tx-full.json")["Вход"])
        exp = prepare_export(model)
        self.assertEqual(model["Измерения"][0]["Интервал"]["СмещениеЧасовогоПояса"], "+03:00")
        self.assertIn("2026-12-13T10:00:00", exp["ТекстПредпросмотра"])
        self.assertIn("2026-12-13T10:04:00", exp["ТекстПредпросмотра"])
        self.assertIn("+03:00", exp["ТекстПредпросмотра"])
        self.assertIn("UTC", exp["ТекстПредпросмотра"])
        self.assertNotIn("2026-12-13T13:00:00", exp["ТекстПредпросмотра"])


class HistoryReopenTests(unittest.TestCase):
    def test_from_saved_guest_block_without_remeasurement(self):
        fixture = load("report-tx-full.json")
        verdict = fixture["Вход"]["Выводы03"]["Выводы"][0]
        block = {
            "Паспорт": fixture["Вход"]["Паспорт"],
            "Наблюдения": [{"Идентификатор": "obs-059-1"}],
            "Выводы": [verdict],
            "Сравнение": {
                "ИсходныйID": "report-before-059", "ПовторныйID": "run-03",
                "КодОперации": "TX_SPLIT_COMMIT",
                "ЗаявленноеИзменение": "пакетная запись 060 вместо раздельной 059 при том же объёме",
                "Сопоставимо": True, "АбсолютнаяРазница": -57,
                "ОтносительнаяРазницаПроцентов": -60.0,
                "ПределыВывода": ["причинный механизм изменением не устанавливается"],
            },
        }
        model = form_report_from_block(block, {"ИдентификаторПрогона": "run-03",
                                               "СтатусПрогона": "Завершён",
                                               "ПокрытиеПроверенных": 7, "ПокрытиеВсего": 7,
                                               "Непокрытое": []})
        self.assertEqual(model["Сравнение"]["АбсолютнаяРазница"], -57)
        self.assertEqual(model["Сравнение"]["ОтносительнаяРазницаПроцентов"], -60.0)
        self.assertEqual(model["Сравнение"]["ЗаявленноеИзменение"],
                         "пакетная запись 060 вместо раздельной 059 при том же объёме")
        self.assertIn("Подтверждено", model["КраткийОтвет"])
        self.assertEqual(model["ОбщийСтатус"], "Есть подтверждённое отклонение")
        doc = {"ИдентификаторПрогона": "run-03", "ДиагностикаГостя": block}
        via_doc = form_report({**doc, "Идентификаторы": {"ИдентификаторПрогона": "run-03",
                                                         "СтатусПрогона": "Завершён"}})
        self.assertEqual(via_doc["Сравнение"]["АбсолютнаяРазница"], -57)

    def test_legacy_block_verdict_not_raised(self):
        block = {"Паспорт": {}, "Выводы": [{
            "Участок": "Сервер 1С ↔ СУБД; запись и транзакции",
            "Влияние": "Пакетная фиксация на том же объёме быстрее раздельной",
            "УверенностьЛокализации": "Высокая",
            "СтатусВнешнейГипотезы": "Не подтверждена",
            "СсылкиНаФакты": ["obs-059-1"], "Адресат": "DBA",
            "СледующаяПроверка": "При жалобе на фиксацию — заявка DBA по интервалу",
        }]}
        model = form_report_from_block(block, {"ИдентификаторПрогона": "run-old"})
        v = model["ВыводыПоУчасткам"][0]
        self.assertEqual(v["Вердикт"], "Не определено")
        self.assertEqual(v["УверенностьЛокализации"], "Высокая")  # скопировано, не усилено и не склеено
        self.assertEqual(v["СтатусВнешнейГипотезы"], "Не подтверждена")
        self.assertIsNone(re.search(r"\bПодтверждено\b", model["КраткийОтвет"]))
        self.assertTrue(any("старого формата" in b for b in model["ГраницыПрименимости"]))


class ReviewRegressionTests(unittest.TestCase):
    """D1–D8 + (в)/(г) независимого ревью: регрессии на BSL-алгоритм
    (транслитерация bsl_* выше) и на модель эталона."""

    def test_d1_bsl_markers_ending_with_separator(self):
        # Ловит именно BSL: маркеры SRVR=/REF=/UID= уже содержат «=» и не
        # должны требовать второй разделитель перед значением.
        clean, labels = bsl_sanitize_text('Srvr="srv01-secret";Ref="db-secret";Uid=svc-user-1')
        for secret in ("srv01-secret", "db-secret", "svc-user-1"):
            self.assertNotIn(secret, clean, secret)
        self.assertGreaterEqual(labels.count("строка подключения"), 3)
        clean2, _ = bsl_sanitize_text("Пользователь: ivan.petrov")
        self.assertNotIn("ivan.petrov", clean2)

    def test_d3_quoted_json_keys_bsl(self):
        cases = [
            ("hostname", "hostname", "secret-host-31"), ("host", "hostname", "secret-host-32"),
            ("computername", "hostname", "secret-host-33"),
            ("username", "имя пользователя", "secret-user-31"), ("user", "имя пользователя", "secret-user-32"),
            ("login", "имя пользователя", "secret-user-33"),
            ("password", "учётные данные", "secret-pass-31"),
            ("srvr", "строка подключения", "secret-srvr-31"), ("ref", "строка подключения", "secret-ref-31"),
            ("os", "ОС", "SecretOS-31"),
        ]
        for key, typ, secret in cases:
            with self.subTest(key=key):
                clean, labels = bsl_sanitize_text(f'{{"{key}":"{secret}"}}')
                self.assertNotIn(secret, clean, (key, clean))
                self.assertIn(typ, labels, (key, labels))
                # и на эталонном экспорте через свободный текст гипотезы
                inp = deepcopy(load("report-tx-full.json")["Вход"])
                inp["Выводы03"]["Выводы"][0]["Гипотеза"] += f' {{"{key}":"{secret}"}}'
                text = prepare_export(form_report(inp))["ТекстПредпросмотра"]
                self.assertNotIn(secret, text, (key, "export"))

    def test_paths_cut_but_legit_text_intact(self):
        dirty = ('log=/var/log/app/secret.log win=C:\\Users\\secret\\file.txt '
                 'unc=\\\\srv01\\share\\secret.txt end')
        clean, labels = bsl_sanitize_text(dirty)
        for secret in ("/var/log/app/secret.log", "C:\\Users\\secret\\file.txt",
                       "\\\\srv01\\share\\secret.txt"):
            self.assertNotIn(secret, clean, secret)
        self.assertIn("абсолютный путь", labels)
        legit = ("db.transaction.split_ms; владельцу хоста; пара 059/060; "
                 "Сервер 1С ↔ СУБД / Запись и транзакции; покрытие 6/7; "
                 "2026-12-13T10:00:00")
        clean_legit, labels_legit = bsl_sanitize_text(legit)
        self.assertEqual(clean_legit, legit)
        self.assertEqual(labels_legit, [])
        # путь в Гипотезе эталонного экспорта тоже вырезан
        inp = deepcopy(load("report-tx-full.json")["Вход"])
        inp["Выводы03"]["Выводы"][0]["Гипотеза"] += " файл /srv01-secret/logs/app.log недоступен"
        text = prepare_export(form_report(inp))["ТекстПредпросмотра"]
        self.assertNotIn("/srv01-secret/logs/app.log", text)

    def test_denylist_bare_hostname_from_passport(self):
        inp = deepcopy(load("report-tx-full.json")["Вход"])
        inp["ПаспортаСистем"] = {"Сервер": '{"hostname":"bare-secret-host-99","os":"SecretOS-99","username":"svc-hidden-99"}'}
        inp["Паспорт"]["СтрокаПодключения"] = 'Srvr="conn-secret-host-99";Ref="conn-secret-base-99"'
        inp["Выводы03"]["Выводы"][0]["Гипотеза"] += (" хост bare-secret-host-99 и conn-secret-host-99 "
                                                     "и conn-secret-base-99 упомянуты голым словом")
        model = form_report(inp)
        self.assertTrue(any(e["Значение"] == "bare-secret-host-99" for e in model["ДенлистЭкспорта"]))
        exp = prepare_export(model)
        for secret in ("bare-secret-host-99", "conn-secret-host-99", "conn-secret-base-99",
                       "SecretOS-99", "svc-hidden-99"):
            self.assertNotIn(secret, exp["ТекстПредпросмотра"], secret)
        # транслитерация BSL-денлиста на том же собранном тексте
        labels = []
        cleaned = bsl_denylist_replace(build_text(model), model["ДенлистЭкспорта"], labels)
        self.assertNotIn("bare-secret-host-99", cleaned)
        self.assertIn("hostname", labels)

    def test_d2_budget_overall_only_when_all_budget(self):
        budget_v = deepcopy(load("report-incomplete.json")["Вход"]["Выводы03"]["Выводы"][0])
        for bad in ("Ошибочные данные", "Отсутствующие данные", ""):
            with self.subTest(verdict=bad or "<empty>"):
                v = deepcopy(budget_v)
                v["Вердикт"] = bad
                inp = deepcopy(load("report-incomplete.json")["Вход"])
                inp["Выводы03"]["Выводы"] = [v]
                inp["Идентификаторы"] = {"ИдентификаторПрогона": "run-x", "СтатусПрогона": "Завершён",
                                         "ПокрытиеПроверенных": 7, "ПокрытиеВсего": 7, "Непокрытое": []}
                model = form_report(inp)
                self.assertEqual(model["ОбщийСтатус"], "Не определено", bad)
                self.assertNotEqual(model["ОбщийСтатус"], "В пределах бюджета в этом опыте")
        # отсутствующий вердикт (ключа нет вообще)
        v = deepcopy(budget_v)
        del v["Вердикт"]
        inp = deepcopy(load("report-incomplete.json")["Вход"])
        inp["Выводы03"]["Выводы"] = [v]
        inp["Идентификаторы"] = {"ИдентификаторПрогона": "run-x", "СтатусПрогона": "Завершён",
                                 "ПокрытиеПроверенных": 7, "ПокрытиеВсего": 7, "Непокрытое": []}
        self.assertEqual(form_report(inp)["ОбщийСтатус"], "Не определено")
        # смешанный бюджет+ошибочные → не зелёный; все бюджетные → зелёный (контроль перегиба)
        bad_v = deepcopy(budget_v)
        bad_v["Вердикт"] = "Ошибочные данные"
        inp["Выводы03"]["Выводы"] = [deepcopy(budget_v), bad_v]
        self.assertEqual(form_report(inp)["ОбщийСтатус"], "Не определено")
        inp["Выводы03"]["Выводы"] = [deepcopy(budget_v), deepcopy(budget_v)]
        self.assertEqual(form_report(inp)["ОбщийСтатус"], "В пределах бюджета в этом опыте")

    def test_d4_no_application_when_external_undefined(self):
        inp = deepcopy(load("report-tx-full.json")["Вход"])
        inp["Выводы03"]["Выводы"][0]["СтатусВнешнейГипотезы"] = "Не определена"
        model = form_report(inp)
        self.assertEqual(model["ЗаявкаВнешнемуСпециалисту"], [])
        self.assertEqual(len(model["ВыводыПоУчасткам"]), 1)
        self.assertEqual(model["ВыводыПоУчасткам"][0]["СтатусВнешнейГипотезы"], "Не определена")

    def test_p2_application_only_confirmed_with_hypothesis(self):
        # (а) QA: «Не определено» + Низкая + «Гипотеза» + адресат DBA → заявок 0.
        inp = deepcopy(load("report-tx-full.json")["Вход"])
        v = inp["Выводы03"]["Выводы"][0]
        v["Вердикт"] = "Не определено"
        v["УверенностьЛокализации"] = "Низкая"
        v["СтатусВнешнейГипотезы"] = "Гипотеза"
        self.assertEqual(form_report(inp)["ЗаявкаВнешнемуСпециалисту"], [])
        # (б) QA: бюджетный вердикт + «Не требуется» (реальный выход 03) → 0,
        #     включая целую фикстуру неполного прогона (адресат «оператор…») —
        #     следующее действие живёт в КраткийОтвет/СледующаяПроверка.
        model_inc = form_report(load("report-incomplete.json")["Вход"])
        self.assertEqual(model_inc["ВыводыПоУчасткам"][0]["Вердикт"],
                         "В пределах бюджета в этом опыте")
        self.assertEqual(model_inc["ВыводыПоУчасткам"][0]["СтатусВнешнейГипотезы"], "Не требуется")
        self.assertEqual(model_inc["ЗаявкаВнешнемуСпециалисту"], [])
        self.assertTrue(model_inc["ВыводыПоУчасткам"][0]["СледующаяПроверка"])
        self.assertIn("Неполный", model_inc["КраткийОтвет"])
        # (в) QA: legacy-статус «Не подтверждена» → 0.
        block = {"Паспорт": {}, "Выводы": [{
            "Участок": "Сервер 1С ↔ СУБД; запись и транзакции",
            "Влияние": "Пакетная фиксация быстрее раздельной",
            "УверенностьЛокализации": "Высокая",
            "СтатусВнешнейГипотезы": "Не подтверждена",
            "Адресат": "DBA", "СледующаяПроверка": "заявка DBA по интервалу",
        }]}
        self.assertEqual(form_report_from_block(block, {"ИдентификаторПрогона": "run-old"})
                         ["ЗаявкаВнешнемуСпециалисту"], [])
        # Контроль: TX полный (Подтверждено + Гипотеза) заявку даёт по-прежнему.
        model_tx = form_report(load("report-tx-full.json")["Вход"])
        self.assertEqual(len(model_tx["ЗаявкаВнешнемуСпециалисту"]), 1)
        self.assertTrue(model_tx["ЗаявкаВнешнемуСпециалисту"][0]["Адресат"].startswith("DBA"))
        # Статика BSL: строгий гейт дословно.
        self.assertIn('Вывод.СтатусВнешнейГипотезы = "Гипотеза" И Вывод.Вердикт = "Подтверждено"',
                      MODULE.read_text(encoding="utf-8"))

    def test_d5a_passport_unavailable_with_verdicts_body_empty(self):
        inp = deepcopy(load("report-tx-full.json")["Вход"])
        inp["Паспорт"]["ДоступностьПрогона"] = {"Доступно": False, "Причина": "паспорт недоступен по ревью"}
        model = form_report(inp)
        self.assertEqual(model["ОбщийСтатус"], "Недоступно")
        self.assertFalse(model["СвидетельстваДоступны"])
        self.assertEqual(model["Измерения"], [])
        self.assertEqual(model["ЗаявкаВнешнемуСпециалисту"], [])
        self.assertEqual(model["ВыводыПоУчасткам"], [])
        joined = "\n".join(model["ГраницыПрименимости"])
        self.assertIn("Противоречие входа", joined)
        self.assertIn("паспорт недоступен по ревью", joined)
        text = prepare_export(model)["ТекстПредпросмотра"]
        self.assertNotIn("db.transaction.split_ms", text)
        self.assertNotIn("95 мс", text)

    def test_d5b_03_unavailable_with_verdicts_capped(self):
        inp = deepcopy(load("report-tx-full.json")["Вход"])
        inp["Выводы03"]["Доступно"] = False
        inp["Выводы03"]["Причина"] = "анализ недоступен"
        model = form_report(inp)
        self.assertEqual(model["ОбщийСтатус"], "Не определено")
        self.assertEqual(len(model["Измерения"]), 1)

    def test_d6_incomparable_reasons_and_direction_suppressed(self):
        inp = deepcopy(load("report-tx-full.json")["Вход"])
        inp["Сравнение05"]["Сравнимо"] = False
        inp["Сравнение05"]["Состояние"] = "Несопоставимо"
        inp["Сравнение05"]["Причины"] = ["Масштаб нагрузки различается: 1 → 2"]
        inp["Сравнение05"]["Направление"] = "Измеренное время снизилось, диапазоны не перекрываются"
        model = form_report(inp)
        self.assertTrue(any("Масштаб нагрузки различается" in b for b in model["ГраницыПрименимости"]))
        self.assertEqual(model["Сравнение"]["Направление"], "Не определено")
        text = prepare_export(model)["ТекстПредпросмотра"]
        self.assertNotIn("Измеренное время снизилось", text)

    def test_d7_comparison_side_fields_copied(self):
        fixture = load("report-tx-full.json")
        model = form_report(fixture["Вход"])
        cmp05 = fixture["Вход"]["Сравнение05"]
        for key in ("До", "После", "ИндексКБюджетуДо", "ИндексКБюджетуПосле", "ОбъёмРаботы", "ЕдиницаОбъёма"):
            self.assertEqual(model["Сравнение"][key], cmp05[key], key)
        self.assertEqual(model["Сравнение"]["До"]["Бюджет"], 250)
        self.assertEqual(model["Сравнение"]["После"]["Статус"], "ОК")

    def test_d8_unconfirmed_status_is_incomplete(self):
        inp = deepcopy(load("report-incomplete.json")["Вход"])
        inp["Идентификаторы"] = {"ИдентификаторПрогона": "run-x", "СтатусПрогона": "Не подтверждено",
                                 "ПокрытиеПроверенных": 7, "ПокрытиеВсего": 7, "Непокрытое": []}
        model = form_report(inp)
        self.assertEqual(model["ОбщийСтатус"], "Неполный")
        filled = deepcopy(inp)
        filled["Идентификаторы"]["СтатусПрогона"] = "Неподтверждено"
        self.assertEqual(form_report(filled)["ОбщийСтатус"], "Неполный")


class RealBlockRegressionTests(unittest.TestCase):
    """Краш живого UI-прогона c2b8cdd6: БенчмаркЗаключение.Модуль(486)
    «Получение элемента по индексу для значения не определено».

    Причина: в BSL обход структуры возвращает пару (Ключ/Значение), а код
    делал Идентификаторы[Ключ] объектом итерации. Фикстурам не хватало
    непустой структуры Идентификаторы — цикл в BSL не выполнялся даже
    статически не ловился. Фрагмент — обрезанный реальный блок
    (build/cs-guest06/block-c2b8cdd6.json в репозиторий не копируется)."""

    def test_real_block_fragment_with_nonempty_identifiers(self):
        fixture = load("report-real-block-c2b8.json")
        block = fixture["Блок"]
        identifiers = fixture["ИдентификаторыФормы"]
        self.assertTrue(identifiers)  # непустая структура — условие краша
        self.assertIsNone(block["Наблюдения"][0]["ДлительностьМс"])  # JSON null
        self.assertEqual(block["Ступени"], [])
        self.assertEqual(block["Контроли"], [])
        self.assertNotIn("БазаСравнения", block["Сравнение"])
        model = form_report_from_block(block, deepcopy(identifiers))
        self.assertTrue(model["Доступно"], model.get("Причина"))
        self.assertTrue(model["СвидетельстваДоступны"])
        self.assertEqual(model["ИдентификаторПрогона"], identifiers["ИдентификаторПрогона"])
        self.assertEqual(len(model["ВыводыПоУчасткам"]), 1)
        self.assertEqual(model["ВыводыПоУчасткам"][0]["Вердикт"], "Не определено")
        self.assertFalse(model["Сравнение"]["ЕстьСравнение"])
        joined = "\n".join(model["ГраницыПрименимости"])
        self.assertIn("Причина несопоставимости сравнения 05:", joined)
        self.assertIn("Недоступная часть: ФоновыеЗадания", joined)
        exp = prepare_export(model)
        self.assertTrue(exp["Доступно"])
        self.assertIn("Краткий ответ", exp["ТекстПредпросмотра"])
        # Тот же вход целиком документом с ДиагностикаГостя.
        via_doc = form_report({"ДиагностикаГостя": block, "Идентификаторы": deepcopy(identifiers)})
        self.assertEqual(via_doc["ИдентификаторПрогона"], identifiers["ИдентификаторПрогона"])

    def test_brief_answer_dedupes_same_metric_key_d2(self):
        # D2 (T5, прогон dd2e4d05): два вывода одной метрики/участка —
        # контекстная проба 001 (620) и прямая 026 (канон шапки, 640).
        # КраткийОтвет не печатает оба разных факта одного ключа подряд;
        # оба вывода в ВыводыПоУчасткам/Измерения сохраняются.
        fixture = load("report-real-block-c2b8.json")
        block = deepcopy(fixture["Блок"])
        direct = deepcopy(block["Выводы"][0])
        direct["Значение"] = 640
        direct["ТипСвидетельства"] = "Прямое измерение"
        direct["СостояниеДанных"] = "Отклонение"
        direct["Идентификатор"] = "rule-R1-obs-BSL_ADAPTIVE_SPEED-1"
        contextual = deepcopy(direct)
        contextual["Значение"] = 620
        contextual["ТипСвидетельства"] = "Контекстный сигнал"
        contextual["СостояниеДанных"] = "Контекстные"
        contextual["Идентификатор"] = "rule-R1-obs-CPU_FIXED_PACKAGE-1"
        for ordered in ((contextual, direct), (direct, contextual)):
            trial = deepcopy(block)
            trial["Выводы"] = list(ordered)
            model = form_report_from_block(trial, {"ИдентификаторПрогона": "run-d2"})
            self.assertEqual(len(model["ВыводыПоУчасткам"]), 2)
            self.assertEqual(len(model["Измерения"]), 2)
            self.assertIn("640", model["КраткийОтвет"])
            self.assertNotIn("620", model["КраткийОтвет"])
        # Одна контекстная строка одна остаётся фактом краткого ответа.
        single = deepcopy(block)
        single["Выводы"] = [contextual]
        model_single = form_report_from_block(single, {"ИдентификаторПрогона": "run-d2"})
        self.assertIn("620", model_single["КраткийОтвет"])
        # Статика BSL: дедуп живёт в генерации КраткийОтвет модуля 10.
        source = MODULE.read_text(encoding="utf-8")
        self.assertIn("ПредставителиДляКраткогоОтвета(Выводы)", source)
        self.assertIn("КлючКраткойСтрокиВывода", source)

    def test_uncovered_structures_preserved_with_code_and_reason_d31(self):
        # D31-12/13: элементы Непокрытое-структуры модель 10 сохраняет как
        # структуры с Код+Причина (шапка формы читает только их); строковый
        # элемент остаётся строкой (совместимость старых блоков).
        fixture = load("report-real-block-c2b8.json")
        block = deepcopy(fixture["Блок"])
        identifiers = {
            "ИдентификаторПрогона": "run-d31",
            "ПокрытиеПроверенных": 5,
            "ПокрытиеВсего": 7,
            "Непокрытое": [
                {"Код": "BSL_ADAPTIVE_SPEED", "Причина": "нет данных", "Операция": "bsl.iteration.mean_ns"},
                "DB_POINT_QUERY",
            ],
        }
        model = form_report_from_block(block, identifiers)
        uncovered = model["Покрытие"]["Непокрытое"]
        self.assertEqual(len(uncovered), 2)
        self.assertIsInstance(uncovered[0], dict)
        self.assertEqual(uncovered[0]["Код"], "BSL_ADAPTIVE_SPEED")
        self.assertEqual(uncovered[0]["Причина"], "нет данных")
        self.assertEqual(uncovered[0]["Операция"], "bsl.iteration.mean_ns")
        self.assertEqual(uncovered[1], "DB_POINT_QUERY")
        self.assertIn("не покрыто: BSL_ADAPTIVE_SPEED; DB_POINT_QUERY", model["КраткийОтвет"])

    def test_bsl_no_index_access_on_unchecked_bases(self):
        code = strip_comments(MODULE.read_text(encoding="utf-8"))
        self.assertNotIn("Идентификаторы[Ключ]", code)
        self.assertNotIn("ИсточникПаспортов[КлючИсточника]", code)
        self.assertIn("ПараИдентификатора.Ключ", code)
        self.assertIn("ПараИдентификатора.Значение", code)
        self.assertIn("ПараИсточника.Значение", code)
        # Аудит: единственные индексирования в коде — защищённые Части[0]/[1]
        # (Количество()=2 выше) и скобки внутри строковых литералов-разделителей.
        allowed = ("Части[0]", "Части[1]", "()[]{}")
        offenders = [line.strip() for line in code.splitlines()
                     if "[" in line and not any(a in line for a in allowed)]
        self.assertEqual(offenders, [])


class BslStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = MODULE.read_text(encoding="utf-8")
        cls.code = strip_comments(cls.text)
        cls.doc = DOC.read_text(encoding="utf-8")

    def test_exports_and_pure_model(self):
        for needle in ("Функция СформироватьЗаключение(", "Функция СформироватьЗаключениеИзБлока(",
                       "Функция ПодготовитьЭкспортЗаключения(", "Функция СанитизироватьТекст(",
                       "10-1.0", "ПредпросмотрДоИсключенияПоказана"):
            self.assertIn(needle, self.text)
        for forbidden in ("HTTPСоединение", "ОтправитьПисьмо", "ЗаписатьТекстовыйФайл",
                          "ЗаписатьЗначениеВФайл", "БенчмаркРаннер.", "ВыполнитьПоКоду",
                          "Новый Массив("):
            self.assertNotIn(forbidden, self.code, forbidden)

    def test_sanitize_markers_and_no_recompute(self):
        for needle in ('"исключено: "', '"строка подключения"', '"имя пользователя"',
                       '"учётные данные"', '"содержимое документа"',
                       "автоматическая база", "не подбиралась", "явная пара A→C"):
            self.assertIn(needle, self.text)
        self.assertIn('Сравнение.АбсолютнаяРазница = БенчмаркЯдро.ЗначениеПоляСтруктуры(Сырьё, "АбсолютнаяРазница", Неопределено)', self.code)
        self.assertNotIn("ПослеЗначение - ДоЗначение", self.code)

    def test_field_reads_delegated_to_core(self):
        # simplify-миграция: локальный ПолучитьПоле удалён, все прежние места
        # чтения полей (148 вызовов до миграции, вкл. тела обёрток) идут в Ядро
        # с явным умолчанием у каждого вызова; обёртки сохранены. Санитизатор-
        # транслитерация (bsl_replace_marker и др.) чтением полей не является
        # и миграцией не затронута — её регрессии остаются отдельными тестами.
        self.assertNotIn("Функция ПолучитьПоле", self.code)
        self.assertNotIn("ПолучитьПоле(", self.code)
        # 151 = 148 прежних + 3 чтения Код/Операция/Причина в СтрокиНепокрытого (D31-12/13).
        self.assertEqual(self.code.count("БенчмаркЯдро.ЗначениеПоляСтруктуры("), 151)
        self.assertIn("Функция ПолучитьМассивПоля(", self.code)
        self.assertIn("Функция ЧислоПоля(", self.code)
        self.assertEqual(
            self.code.count("Значение = БенчмаркЯдро.ЗначениеПоляСтруктуры(Источник, Имя, Неопределено);"), 2)

    def test_review_fixes_present_in_bsl(self):
        # D1: маркеры с «=»/«:»/«://» на конце не требуют второй разделитель.
        self.assertIn('ЗаканчиваетсяНа(Маркер, "=")', self.code)
        self.assertIn('ЗаканчиваетсяНа(Маркер, ":")', self.code)
        self.assertIn('ЗаканчиваетсяНа(Маркер, "://")', self.code)
        # D3: кавычечные JSON-ключи; (в) абсолютные пути; (г) денлист паспорта.
        for needle in ('"""HOSTNAME"""', '"""USERNAME"""', '"""PASSWORD"""',
                       '"""HOST"""', '"""USER"""', '"""LOGIN"""',
                       "ЗаменитьАбсолютныеПути", "СобиратьДенлистЭкспорта",
                       "ЗаменитьДенлистВТексте"):
            self.assertIn(needle, self.text, needle)
        # EDT-validate: переменная цикла «Исключение» — ключевое слово BSL,
        # дало 8 синтаксических находок QA 2026-12-13 каскадом с одной строки.
        self.assertNotIn("Для Каждого Исключение Из", self.code)
        self.assertNotIn(".Тип)", self.code)
        self.assertIn("ТипИсключения", self.code)

    def test_preview_only_after_sanitize_in_code_order(self):
        self.assertLess(self.text.index("ТекстСырой = СобратьТекстЗаключения"),
                        self.text.index("Санитизация = СанитизироватьТекст"))
        self.assertIn("ПредпросмотрПослеСанитизации", self.text)

    def test_docs_cover_rules(self):
        for needle in ("10-1.0", "ПредпросмотрДоИсключенияПоказана", "файл не пишет",
                       "автоматической отправки нет", "явная пара", "не усиливается",
                       "строка подключения", "hostname", "содержимое документа"):
            self.assertIn(needle, self.doc)

    def test_all_report_fixtures_present(self):
        for name in ("report-tx-full.json", "report-incomplete.json", "report-unavailable.json",
                     "report-no-compare.json", "report-two-deviations.json"):
            fixture = load(name)
            self.assertIn("Вход", fixture, name)
            self.assertIn("ОжидаемоеЗаключение", fixture, name)


if __name__ == "__main__":
    unittest.main()
