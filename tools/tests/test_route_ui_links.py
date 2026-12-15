"""UI03: связи фактов + подбор сравнимых (route-links/1).

Python-зеркало чистого адаптера
``edt/benchmark/src/CommonModules/БенчмаркСвязиМаршрута/Module.bsl``
по контракту route-ui/1 (UI00 §2.2/§5) и tree-and-comparison.md:
явные ссылки вместо «последнего по дате», отдельный от строгого A→C (05)
подбор по выбранной оси с вердиктами Сопоставимо/ТолькоРядом/НетДанных,
процент только при Сопоставимо (база B, ноль-база без процента),
семантика индекса к бюджету 100*Бюджет/Значение сохранена.

Фикстуры UI01 (``benchmarks/fixtures/route-ui/`` 11-19, 21) прогоняются
зеркалом напрямую в FixtureRunTests: согласие вердикта/процента/
победителя/причин с ОжидаемыйРезультат обязательно (расхождение =
дефект зеркала/BSL, не фикстуры). Синтетические входы ниже остаются
для граничных случаев, которых нет в UI01.

Ограничение зеркала ступеней: _steps_separable повторяет проверки
разрешения таймера 02 для полей, которые отдаёт РассчитатьСтупень;
в проде BSL делегирует настоящий БенчмаркСтатистикаНагрузки.
СравнитьСтупени - зеркало не заменяет его в рантайме.

ЧЕСТНО: тест доказывает эталон и согласованность текстов BSL.
Живое исполнение BSL в ИБ тестом НЕ доказано; модуль зарегистрирован
в Configuration.mdo волной UI05 - это тест фиксирует явно.
"""

from copy import deepcopy
from pathlib import Path
import importlib.util
import json
import re
import statistics
import unittest


ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / (
    "edt/benchmark/src/CommonModules/БенчмаркСвязиМаршрута/Module.bsl"
)
MD = ROOT / (
    "edt/benchmark/src/CommonModules/БенчмаркСвязиМаршрута/"
    "БенчмаркСвязиМаршрута.mdo"
)
CONFIG_MDO = ROOT / "edt/benchmark/src/Configuration/Configuration.mdo"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GUEST05 = _load("test_guest_05_ui03", "tools/tests/test_guest_05.py")


# ------------------------------------------------------------------ зеркало

def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _text(value):
    return "" if value is None else str(value).strip()


def _profile_text(value):
    """Зеркало НормализоватьПрофиль: {Код}/{КодПрофиля} -> строка; absent -> ''."""
    if isinstance(value, dict):
        return _text(value.get("Код") or value.get("КодПрофиля") or "")
    return _text(value)


def _field(measurement, name, default=None):
    """ЗначениеИзмерения BSL: прямое поле, затем принятые алиасы."""
    if not isinstance(measurement, dict):
        return default
    if measurement.get(name) is not None:
        if name == "Профиль":
            return _profile_text(measurement[name])
        return measurement[name]
    aliases = {
        "ВерсияРеализации": "ИдентификаторРеализации",
        "Статистика": "ТипСтатистики",
        "ФактическийОбъём": "ОбъёмРаботы",
        "ЕдиницаОбъёма": "ЕдиницаОбъёмаРаботы",
        "КодМетрики": "Операция",
        "ИдентификаторТочки": "КодПробы",
        "Значение": "ЗначениеМетрики",
        "Единица": "ЕдиницаИзмерения",
        "Бюджет": "ЦелевоеЗначение",
        "ПерекрытиеПодтверждено": "ПодтвержденоПерекрытие",
        "МестоИсполнения": "МестоИсполнение",
    }
    alias = aliases.get(name)
    if alias and measurement.get(alias) is not None:
        return measurement[alias]
    # Соседний паспорт легаси: скаляры прогона могут лежать в Паспорте.
    if name in ("ВерсияМетодики", "РежимИБ", "ТипСУБД", "МасштабНагрузки", "Профиль"):
        passport = measurement.get("Паспорт")
        if isinstance(passport, dict) and passport.get(name) is not None:
            if name == "Профиль":
                return _profile_text(passport[name])
            return passport[name]
    return default


def metric_direction(unit, metric=""):
    """Зеркало ОпределитьНаправлениеМетрики."""
    unit_low = _text(unit).lower()
    code_low = _text(metric).lower()
    if ("оп/с" in unit_low or "оп./с" in unit_low or "ops" in unit_low
            or "throughput" in code_low
            or "operations_per_second" in code_low or "ops." in code_low
            or ".ops_" in code_low or "ops_" in code_low):
        return "БольшеЛучше"
    if ("/итер" in unit_low or unit_low in ("мс", "нс", "с") or "мс" in unit_low
            or "нс" in unit_low or ".ms" in code_low or "_ms" in code_low
            or "mean_ns" in code_low or "elapsed" in code_low):
        return "МеньшеЛучше"
    return "Неизвестно"


def normalize_statistic(value):
    text = _text(value).upper()
    return {"MEDIAN": "медиана", "МЕДИАНА": "медиана", "MEAN": "среднее",
            "СРЕДНЕЕ": "среднее", "СРЕДНЯЯ": "среднее", "P50": "p50",
            "P95": "p95", "P99": "p99",
            "ФИКСИРОВАННОЕ": "фиксированное"}.get(text, text.lower())


def normalize_axis(axis):
    """Зеркало НормализоватьОсь -> {ВидОси, ОсьЗадана, Известна, РазрешённыеОтличия}.

    Словарь осей (§5.2): "CPU" (фикстуры UI01) = "Процессор";
    "Процессор"; "Конфигурация"; структура дополняет только внутри
    известных осей. Ось обязательна: пустая -> ОсьЗадана=False,
    неизвестная -> Известна=False; молчаливого умолчания нет.
    """
    if isinstance(axis, dict):
        kind = _text(axis.get("ВидОси") or axis.get("ТипОси") or "")
        allowed = [_text(p) for p in axis.get("РазрешённыеОтличия") or []]
    else:
        kind = _text(axis)
        allowed = []
    if kind.upper() == "CPU":
        kind = "Процессор"
    known = kind.upper() in ("ПРОЦЕССОР", "КОНФИГУРАЦИЯ")
    if kind.upper() == "ПРОЦЕССОР":
        kind = "Процессор"
    elif kind.upper() == "КОНФИГУРАЦИЯ":
        kind = "Конфигурация"
    return {"ВидОси": kind, "ОсьЗадана": bool(kind), "Известна": known,
            "РазрешённыеОтличия": allowed}


def build_measurement_id(run_id, point, repeat=0, attempt=0):
    return (f"{_text(run_id)}|{_text(point).upper()}|"
            f"{int(repeat) if _is_number(repeat) else 0}|"
            f"{int(attempt) if _is_number(attempt) else 0}")


def parse_snapshot_param(text, key):
    """Зеркало РазобратьПараметрСнимка (маркер после начала или ';')."""
    source = str(text or "")
    marker = f"{key.strip()}="
    pos = source.find(marker)
    while pos > 0 and source[pos - 1] != ";":
        nxt = source.find(marker, pos + len(marker))
        if nxt < 0:
            return ""
        pos = nxt
    if pos < 0:
        return ""
    value = source[pos + len(marker):]
    end = value.find(";")
    return value[:end].strip() if end > 0 else value.strip()


def measurement_from_row(row, run_id, ordinal=1, same_code_count=1,
                         observation=None, context=None):
    """Зеркало СформироватьИзмерениеИзСтроки (плоский путь)."""
    row = row or {}
    observation = observation or {}
    context = context or {}
    code_point = _text(row.get("КодПробы") or observation.get("ИдентификаторТочки")).upper()
    repeat = observation.get("НомерПовтора", 0) if observation else 0
    attempt = observation.get("НомерПопытки", 0) if observation else 0
    kind = "ПлоскаяСтрока"
    if _is_number(repeat) and repeat != 0:
        kind = "ПовторTX"
    elif _is_number(attempt) and attempt != 0:
        kind = "Попытка"
    else:
        repeat, attempt = 0, 0
        # Агрегат по факту хранилища: 0/0 при агрегатной статистике.
        if observation and normalize_statistic(observation.get("Статистика", "")) in (
                "медиана", "фиксированное"):
            kind = "Агрегат"
    value = row.get("ЗначениеМетрики")
    if not _is_number(value):
        value = observation.get("Значение") if observation else None
    if not _is_number(value):
        value = None
    budget = row.get("ЦелевоеЗначение")
    if not _is_number(budget):
        budget = observation.get("Бюджет") if observation else None
    if not _is_number(budget):
        budget = None
    unit = _text(row.get("ЕдиницаИзмерения") or (observation.get("Единица") if observation else ""))
    metric = _text(observation.get("Операция")) if observation else ""
    volume = observation.get("ФактическийОбъём") if observation else None
    return {
        "ИдентификаторПрогона": _text(run_id),
        "ИдентификаторТочки": code_point,
        "КодПробыМетодики": _text(observation.get("КодМетодики")) if observation else "",
        "КодМетрики": metric,
        "НомерПовтора": int(repeat) if _is_number(repeat) else 0,
        "НомерПопытки": int(attempt) if _is_number(attempt) else 0,
        "ВидКлюча": kind,
        "ИдентификаторИзмерения": build_measurement_id(run_id, code_point, repeat, attempt),
        "ПорядковыйНомерПоКоду": ordinal,
        "КоличествоСтрокСКодом": same_code_count,
        "ИдентификаторНаблюденияГостя": _text(observation.get("Идентификатор")) if observation else "",
        "НаименованиеПробы": _text(row.get("НаименованиеПробы")
                                   or (observation.get("НаименованиеПробы") if observation else "")),
        "МестоИсполнения": _text(observation.get("МестоИсполнения")) if observation else "",
        "Звено": _text(row.get("Звено")),
        "Ресурс": _text(row.get("Ресурс")),
        "Значение": value,
        "Единица": unit,
        "Бюджет": budget,
        "ИндексКБюджету": round(100 * budget / value, 1)
        if _is_number(value) and _is_number(budget) and value > 0 and budget > 0 else None,
        "Статус": _text(row.get("Статус")),
        "ТипСвидетельства": "",
        "СостояниеДанных": "",
        "Источник": _text(observation.get("Источник")) if observation else "",
        "ФактическийОбъём": volume if _is_number(volume) else None,
        "ЕдиницаОбъёма": _text(observation.get("ЕдиницаОбъёма")) if observation else "",
        "ПризнакГлавногоОтклонения": False,
        "ВерсияМетодики": _text(context.get("ВерсияМетодики")),
        "ВерсияРеализации": _text(context.get("ВерсияРеализации")),
        "Вариант": _text(context.get("Вариант")),
        "Профиль": _profile_text(context.get("Профиль")),
        "РежимИБ": _text(context.get("РежимИБ")),
        "ТипСУБД": _text(context.get("ТипСУБД")),
        "МасштабНагрузки": context.get("МасштабНагрузки"),
        "Паспорт": context.get("Паспорт"),
        "Статистика": _text(observation.get("Статистика")) if observation else "",
        "РазмерВыборки": observation.get("Выборка") if observation else None,
        "НаправлениеМетрики": metric_direction(unit, metric),
        "ПризнакАдресногоКонтроля": code_point in ("TX_TRIAGE_SINGLE", "TX_TRIAGE_BATCH"),
        "ПризнакПараллельногоСценария": False,
        "ФактическийПараллелизм": None,
        "ПерекрытиеПодтверждено": False,
        "Квартиль1": None,
        "Квартиль3": None,
        "Ступень": None,
    }


UNFIT_STATUSES = {"ОШИБКА", "НЕДОСТУПНО", "НЕДОСТУПЕН", "ПРЕРВАНО",
                  "НЕ ЗАПУСКАЛАСЬ", "НЕ ЗАПУСКАЛОСЬ"}


def _status_unfit(status):
    return _text(status).upper() in UNFIT_STATUSES


def _side_block(measurement):
    value = _field(measurement, "Значение")
    budget = _field(measurement, "Бюджет")
    index = round(100 * budget / value, 1) if (
        _is_number(value) and _is_number(budget) and value > 0 and budget > 0) else None
    return {
        "Значение": value if _is_number(value) else None,
        "Единица": _text(_field(measurement, "Единица", "")),
        "Бюджет": budget if _is_number(budget) else None,
        "ИндексКБюджету": index,
        "Статус": _text(_field(measurement, "Статус", "")),
    }


def _check_text(diffs, a, b, field, label, required, ignore_case):
    va, vb = _text(_field(a, field, "")), _text(_field(b, field, ""))
    if not va and not vb:
        if required:
            diffs.append(f"{label} не сохранена на обеих сторонах.")
        return
    if not va:
        diffs.append(f"{label} не сохранена на стороне A (выбранное измерение).")
        return
    if not vb:
        diffs.append(f"{label} не сохранена на стороне B (кандидат).")
        return
    same = (va.upper() == vb.upper()) if ignore_case else (va == vb)
    if not same:
        diffs.append(f"{label} различается: «{va}» → «{vb}».")


# ФизическаяМодельCPU контрактом не нормируется (§5.1): вердикт не
# определяет; читается зеркалом только в запрете атрибуции (_set_cpu_attribution_ban).
ROLE_FIELDS = ("ТипСреды", "ВидимаяМодельCPU",
               "АрхитектураCPU", "ЛогическиеПроцессорыДоступны",
               "ДоступнаяПамять", "ОС", "ВерсииПО", "КлассХранения",
               "РазмещениеОтносительноРолей")
ROLES = ("Клиент", "Сервер1С", "СУБД")
IDENTITY_ROLE_FIELDS = {"ТипСреды", "ВидимаяМодельCPU", "АрхитектураCPU"}


def _characteristic(passport, role, field):
    """-> (известно, текст значения)."""
    if not isinstance(passport, dict):
        return False, ""
    role_data = passport.get(role)
    if not isinstance(role_data, dict) or role_data.get(field) is None:
        return False, ""
    value = role_data[field]
    if isinstance(value, dict):
        text = _text(value.get("Значение"))
        source = _text(value.get("ИсточникДанных"))
    else:
        text, source = _text(value), ""
    return bool(text) and source.upper() != "НЕИЗВЕСТНО", text


def _empty_snapshot_role():
    """Зеркало ПустаяРольСнимка: все поля — пустая характеристика."""
    return {field: {"Значение": "", "ИсточникДанных": "Неизвестно"}
            for field in ROLE_FIELDS}


def snapshot_has_known_values(roles):
    """Зеркало цикла ЕстьДанные в СформироватьСнимокСтендаПрогона (фикс T4).

    Перебор Структуры в BSL даёт КлючИЗначениеСтруктуры (роль в .Значение);
    отсутствующее поле роли (например, ТипСреды в старом JSON-паспорте)
    читается как пустая характеристика «Неизвестно», не исключение.
    """
    if not isinstance(roles, dict):
        return False
    for role in roles:
        for field in ROLE_FIELDS:
            known, _text_value = _characteristic(roles, role, field)
            if known:
                return True
    return False


def _axis_allows(axis, role, field):
    if f"{role}.{field}" in axis["РазрешённыеОтличия"]:
        return True
    kind = axis["ВидОси"].upper()
    if kind == "ПРОЦЕССОР":
        return f"{role}.{field}" == "Сервер1С.ВидимаяМодельCPU"
    if kind == "КОНФИГУРАЦИЯ":
        return field in ("ВидимаяМодельCPU", "КлассХранения",
                         "ЛогическиеПроцессорыДоступны", "ДоступнаяПамять")
    return False


def _check_role_field(result, passport_a, passport_b, role, field, axis):
    known_a, text_a = _characteristic(passport_a, role, field)
    known_b, text_b = _characteristic(passport_b, role, field)
    label = f"{role}.{field}"
    if not known_a and not known_b:
        return
    if known_a and known_b:
        if text_a.upper() == text_b.upper():
            return
        if _axis_allows(axis, role, field):
            # D3: различие видимой модели ВМ при оси «Процессор» -
            # разрешённое различие; физическая неизвестность блокирует
            # только атрибуцию (ЗапретАтрибуцииФизическомуCPU ниже).
            result["РазрешённыеОтличия"].append(
                f"{label} различается (разрешено осью «{axis['ВидОси']}»): "
                f"«{text_a}» → «{text_b}».")
            return
        result["Отличия"].append(f"{label} различается: «{text_a}» → «{text_b}».")
        return
    side = "B (кандидат)" if known_a else "A (выбранное измерение)"
    text = (f"{label} неизвестно на стороне {side} "
            "(пусто или источник не подтверждён).")
    # D3: неизвестная модель CPU серверной роли при оси «Процессор»
    # не блокирует сравнение - только атрибуцию физическому CPU.
    if (axis["ВидОси"].upper() == "ПРОЦЕССОР" and role == "Сервер1С"
            and field == "ВидимаяМодельCPU"):
        result["Ограничения"].append(text + " Атрибуция физическому CPU запрещена.")
        return
    if field in IDENTITY_ROLE_FIELDS or _axis_allows(axis, role, field):
        result["Отличия"].append(text)
    else:
        result["Ограничения"].append(text)


def roles_for_comparison(a, b):
    """Зеркало РолиДляСравнения: фильтр ролей по МестоИсполнение."""
    place = _text(_field(a, "МестоИсполнения", "")).lower()
    if not place:
        place = _text(_field(b, "МестоИсполнения", "")).lower()
    if "субд" in place:
        return ("СУБД", "Сервер1С")
    if "клиент" in place:
        return ("Клиент", "Сервер1С")
    if "сервер" in place:
        return ("Сервер1С", "СУБД")
    return ROLES


def _set_cpu_attribution_ban(result, passport_a, passport_b):
    """Зеркало УстановитьЗапретАтрибуцииCPU (D3)."""
    for passport in (passport_a, passport_b):
        known_env, env = _characteristic(passport, "Сервер1С", "ТипСреды")
        known_phys, _ = _characteristic(passport, "Сервер1С", "ФизическаяМодельCPU")
        known_vis, _ = _characteristic(passport, "Сервер1С", "ВидимаяМодельCPU")
        guest_or_unknown = not known_env or env.upper() == "GUEST"
        if guest_or_unknown and not known_phys:
            if not result.get("ЗапретАтрибуцииФизическомуCPU"):
                result["ЗапретАтрибуцииФизическомуCPU"] = True
                result["Ограничения"].append(
                    "Атрибуция физическому CPU запрещена: видна "
                    + ("виртуальная модель CPU" if known_vis
                       else "неизвестная модель CPU")
                    + ", физическая модель хоста не сохранена.")
            break


def _check_passport(result, a, b, axis):
    passport_a, passport_b = _field(a, "Паспорт"), _field(b, "Паспорт")
    roles = roles_for_comparison(a, b)

    def has_roles(p):
        return isinstance(p, dict) and any(p.get(r) is not None for r in roles)

    if not has_roles(passport_a) and not has_roles(passport_b):
        result["Отличия"].append(
            "Паспорт стенда по ролям не сохранён на обеих сторонах: условия не подтверждены.")
        return
    if not has_roles(passport_a):
        result["Отличия"].append(
            "Паспорт стенда по ролям не сохранён на стороне A (выбранное измерение).")
        return
    if not has_roles(passport_b):
        result["Отличия"].append(
            "Паспорт стенда по ролям не сохранён на стороне B (кандидат).")
        return
    for role in roles:
        for field in ROLE_FIELDS:
            _check_role_field(result, passport_a, passport_b, role, field, axis)
    _set_cpu_attribution_ban(result, passport_a, passport_b)


def _steps_separable(step_a, step_b, resolution_ms=1):
    """Исход зеркала 02 (СравнитьСтупени) для полных ступеней; BSL зовёт настоящий 02.

    Повторяет проверки разрешения таймера 02 (строки 441-463):
    разрешение параметра сравнения и обеих ступеней должно быть
    подтверждено числом > 0 (поле РазрешениеТаймераКорректно или
    РазрешениеТаймераМс); признак пригодности обязан быть известным.
    Отсутствие этих полей ступенью = не различимы, как в 02.
    """
    def resolution_ok(step):
        if step.get("РазрешениеТаймераКорректно") is not None:
            return step["РазрешениеТаймераКорректно"] is True
        value = step.get("РазрешениеТаймераМс")
        return _is_number(value) and value > 0

    if not (_is_number(resolution_ms) and resolution_ms > 0):
        return False
    if not resolution_ok(step_a) or not resolution_ok(step_b):
        return False
    def median(step):
        for key in ("P50Мс", "МедианаМс"):
            if _is_number(step.get(key)):
                return step[key]
        return None

    med_a, med_b = median(step_a), median(step_b)
    q = [step_a.get("Квартиль1Мс"), step_a.get("Квартиль3Мс"),
         step_b.get("Квартиль1Мс"), step_b.get("Квартиль3Мс")]
    n_a = step_a.get("ЧислоУспешных", step_a.get("Выборка"))
    n_b = step_b.get("ЧислоУспешных", step_b.get("Выборка"))
    fit = ("Пригодна", "Ограниченно пригодна")
    if (med_a is None or med_b is None or any(v is None for v in q)
            or not _is_number(n_a) or not _is_number(n_b) or n_a < 20 or n_b < 20
            or step_a.get("ПризнакПригодности") not in fit
            or step_b.get("ПризнакПригодности") not in fit
            or med_a <= resolution_ms or med_b <= resolution_ms):
        return False
    overlap = not (q[1] < q[2] or q[3] < q[0])
    return (not overlap and abs(med_b - med_a) > resolution_ms
            and abs(med_b - med_a) >= 0.10 * med_a)


def _scatter(a, b, result):
    step_a, step_b = _field(a, "Ступень"), _field(b, "Ступень")
    unit = _text(_field(a, "Единица", ""))
    if isinstance(step_a, dict) and isinstance(step_b, dict) and "мс" in unit.lower():
        return not _steps_separable(step_a, step_b)
    qa1, qa3 = _field(a, "Квартиль1"), _field(a, "Квартиль3")
    qb1, qb3 = _field(b, "Квартиль1"), _field(b, "Квартиль3")
    if all(_is_number(v) for v in (qa1, qa3, qb1, qb3)):
        return not (qa3 < qb1 or qb3 < qa1)
    range_a, range_b = _field(a, "РазбросДиапазон"), _field(b, "РазбросДиапазон")
    if isinstance(range_a, dict) and isinstance(range_b, dict):
        vals = [range_a.get("Минимум"), range_a.get("Максимум"),
                range_b.get("Минимум"), range_b.get("Максимум")]
        if all(_is_number(v) for v in vals):
            return not (vals[1] < vals[2] or vals[3] < vals[0])
    result["Ограничения"].append(
        "Разброс не сохранён на одной или обеих сторонах: "
        "различимость не установлена, победитель не объявляется.")
    return None


def compare_measurements(a, b, axis):
    """Зеркало СравнитьИзмерения -> СтруктураСопоставления."""
    ax = normalize_axis(axis)
    result = {
        "ВерсияСопоставления": "route-compare/1",
        "Вердикт": "НетДанных",
        "Ось": ax["ВидОси"],
        "ИдентификаторИзмеренияА": "", "ИдентификаторИзмеренияБ": "",
        "НаправлениеМетрики": "Неизвестно",
        "До": None, "После": None,
        "ЗначениеВыбранного": None, "ЗначениеКандидата": None,
        "Изменение": {"АбсолютнаяРазница": None, "ПроцентКБазе": None,
                      "БазаСравнения": "Б", "ИдентификаторБазы": "",
                      "Победитель": "", "Направление": ""},
        "ВПределахРазброса": None,
        "Отличия": [], "РазрешённыеОтличия": [], "Ограничения": [],
        "Причины": [], "ПричиныНетДанных": [],
        "ЗапретАтрибуцииФизическомуCPU": False,
        "АтрибуцияЭффекта": "",
        "СтрогийРежим05": "Неприменимо",
        "ТекстПользователю": "",
    }
    if not isinstance(a, dict) or not isinstance(b, dict):
        result["Причины"].append("Не переданы оба измерения: выбранное и кандидат.")
        result["ТекстПользователю"] = "Нет данных для сопоставления."
        return result
    result["ИдентификаторИзмеренияА"] = _text(_field(a, "ИдентификаторИзмерения", ""))
    result["ИдентификаторИзмеренияБ"] = _text(_field(b, "ИдентификаторИзмерения", ""))
    result["До"] = _side_block(a)
    result["После"] = _side_block(b)
    result["ЗначениеВыбранного"] = result["До"]["Значение"]
    result["ЗначениеКандидата"] = result["После"]["Значение"]
    value_a, value_b = result["ЗначениеВыбранного"], result["ЗначениеКандидата"]
    if (not _is_number(value_a) or not _is_number(value_b)
            or _status_unfit(_field(a, "Статус", ""))
            or _status_unfit(_field(b, "Статус", ""))):
        result["Вердикт"] = "НетДанных"
        if not _is_number(value_a):
            result["Причины"].append(
                "Нет пригодного значения выбранного измерения; ноль не подставляется.")
        if not _is_number(value_b):
            result["Причины"].append(
                "Нет пригодного значения измерения кандидата; ноль не подставляется.")
        result["ТекстПользователю"] = "Нет данных для сопоставления."
        return result

    def direction(m):
        # Регистронезависимая нормализация явного направления (BSL:
        # ВРег(...) = "МЕНЬШЕЛУЧШЕ"/"БОЛЬШЕЛУЧШЕ"); формы фикстур -
        # camelCase "большеЛучше"/"меньшеЛучше".
        explicit = _text(_field(m, "НаправлениеМетрики", ""))
        if explicit.upper() == "МЕНЬШЕЛУЧШЕ":
            return "МеньшеЛучше"
        if explicit.upper() == "БОЛЬШЕЛУЧШЕ":
            return "БольшеЛучше"
        return metric_direction(_field(m, "Единица", ""), _field(m, "КодМетрики", ""))

    dir_a, dir_b = direction(a), direction(b)
    result["НаправлениеМетрики"] = dir_a if dir_a != "Неизвестно" else dir_b
    # Ось обязательна (§5.2): пустая/неизвестная -> НетДанных с причиной.
    if not ax["ОсьЗадана"]:
        result["ПричиныНетДанных"].append(
            "Ось сравнения не задана: вызывающий обязан передать ось явно.")
    elif not ax["Известна"]:
        result["ПричиныНетДанных"].append(
            f"Неизвестная ось сравнения «{ax['ВидОси']}»: допустимы "
            "«Процессор» и «Конфигурация» (алиас фикстур «CPU»).")
    if result["ПричиныНетДанных"]:
        result["Вердикт"] = "НетДанных"
        result["Изменение"]["АбсолютнаяРазница"] = value_a - value_b
        result["Изменение"]["ИдентификаторБазы"] = result["ИдентификаторИзмеренияБ"]
        result["ТекстПользователю"] = ("Нет данных для сопоставления. "
                                       + " ".join(result["ПричиныНетДанных"]))
        return result
    diffs = result["Отличия"]
    _check_text(diffs, a, b, "КодМетрики", "Код метрики", True, True)
    _check_text(diffs, a, b, "Единица", "Единица измерения", True, True)
    stat_a = normalize_statistic(_field(a, "Статистика", ""))
    stat_b = normalize_statistic(_field(b, "Статистика", ""))
    if not stat_a and not stat_b:
        diffs.append("Статистика не сохранена на обеих сторонах.")
    elif not stat_a:
        diffs.append("Статистика не сохранена на стороне A (выбранное измерение).")
    elif not stat_b:
        diffs.append("Статистика не сохранена на стороне B (кандидат).")
    elif stat_a != stat_b:
        diffs.append(f"Статистика различается: «{stat_a}» → «{stat_b}»; "
                     "среднее и P95 не сравниваются.")
    # Версия методики: отсутствие = НетДанных (фикстура 16), различие = ТолькоРядом.
    meth_a = _text(_field(a, "ВерсияМетодики", ""))
    meth_b = _text(_field(b, "ВерсияМетодики", ""))
    no_data = result["ПричиныНетДанных"]
    if not meth_a and not meth_b:
        no_data.append("Версия методики не сохранена на обеих сторонах.")
    elif not meth_a:
        no_data.append("Версия методики не сохранена на стороне A (выбранное измерение).")
    elif not meth_b:
        no_data.append("Версия методики не сохранена на стороне B (кандидат).")
    elif meth_a != meth_b:
        diffs.append(f"Версия методики различается: «{meth_a}» → «{meth_b}».")
    _check_text(diffs, a, b, "ВерсияРеализации", "Версия реализации", True, False)
    _check_text(diffs, a, b, "Профиль", "Профиль", True, True)
    _check_text(diffs, a, b, "РежимИБ", "Режим ИБ", True, True)
    _check_text(diffs, a, b, "Вариант", "Вариант данных", False, True)
    _check_text(diffs, a, b, "МестоИсполнения", "Место исполнения", False, True)
    vol_a, vol_b = _field(a, "ФактическийОбъём"), _field(b, "ФактическийОбъём")
    if not _is_number(vol_a) and not _is_number(vol_b):
        diffs.append("Фактический объём работы не сохранён на обеих сторонах.")
    elif not _is_number(vol_a):
        diffs.append("Фактический объём работы не сохранён на стороне A (выбранное измерение).")
    elif not _is_number(vol_b):
        diffs.append("Фактический объём работы не сохранён на стороне B (кандидат).")
    _check_text(diffs, a, b, "ЕдиницаОбъёма", "Единица объёма работы", True, True)
    if _is_number(vol_a) and _is_number(vol_b) and vol_a != vol_b:
        diffs.append(f"Фактический объём работы различается: {vol_a} → {vol_b}.")
    scale_a, scale_b = _field(a, "МасштабНагрузки"), _field(b, "МасштабНагрузки")
    if _is_number(scale_a) and _is_number(scale_b) and scale_a != scale_b:
        diffs.append(f"Масштаб нагрузки различается: {scale_a} → {scale_b}.")
    par_a = _field(a, "ФактическийПараллелизм")
    par_b = _field(b, "ФактическийПараллелизм")
    parallel = (_field(a, "ПризнакПараллельногоСценария") is True
                or _field(b, "ПризнакПараллельногоСценария") is True
                or (_is_number(par_a) and par_a > 1)
                or (_is_number(par_b) and par_b > 1))
    if _is_number(par_a) and _is_number(par_b) and par_a != par_b:
        diffs.append(f"Фактический параллелизм различается: {par_a} → {par_b}.")
    if parallel:
        if not _is_number(par_a):
            diffs.append("Фактический параллелизм параллельного сценария не сохранён на стороне A.")
        if not _is_number(par_b):
            diffs.append("Фактический параллелизм параллельного сценария не сохранён на стороне B.")
        # Неподтверждённое перекрытие = НетДанных (фикстура 15).
        if _field(a, "ПерекрытиеПодтверждено") is not True:
            no_data.append("Параллельный сценарий без подтверждённого перекрытия "
                           "на стороне A; сравнение запрещено.")
        if _field(b, "ПерекрытиеПодтверждено") is not True:
            no_data.append("Параллельный сценарий без подтверждённого перекрытия "
                           "на стороне B; сравнение запрещено.")
    _check_passport(result, a, b, ax)
    if dir_a != "Неизвестно" and dir_b != "Неизвестно" and dir_a != dir_b:
        diffs.append(f"Направление метрики различается: «{dir_a}» → «{dir_b}».")
    # Норма §5.2: неизвестное направление -> ограничение без победителя
    # (обе стороны или одна); процент направленно-нейтрален.
    if dir_a == "Неизвестно" or dir_b == "Неизвестно":
        side = ("A и B" if dir_a == "Неизвестно" and dir_b == "Неизвестно"
                else "A (выбранное измерение)" if dir_a == "Неизвестно"
                else "B (кандидат)")
        result["Ограничения"].append(
            "Направление метрики не определено по единице и коду метрики "
            f"на стороне: {side}; ограничение без победителя.")

    # Нулевая база процента -> ТолькоРядом (фикстура 17).
    if value_b == 0 and not no_data:
        diffs.append("Нулевая база (значение кандидата B равно 0): "
                     "процент не рассчитывается (НулеваяБаза).")
    if no_data:
        result["Вердикт"] = "НетДанных"
    elif diffs:
        result["Вердикт"] = "ТолькоРядом"
    else:
        result["Вердикт"] = "Сопоставимо"
    scatter = _scatter(a, b, result)
    result["ВПределахРазброса"] = scatter
    change = result["Изменение"]
    change["АбсолютнаяРазница"] = value_a - value_b
    change["ИдентификаторБазы"] = result["ИдентификаторИзмеренияБ"]
    if result["Вердикт"] == "Сопоставимо" and value_b != 0:
        change["ПроцентКБазе"] = round((value_a / value_b - 1) * 100, 1)
    winner = ""
    if (result["Вердикт"] == "Сопоставимо" and scatter is False
            and dir_a == dir_b and dir_a != "Неизвестно" and value_a != value_b):
        if result["НаправлениеМетрики"] == "МеньшеЛучше":
            winner = "A" if value_a < value_b else "B"
        else:
            winner = "A" if value_a > value_b else "B"
    change["Победитель"] = winner
    if scatter is True:
        change["Направление"] = "Направление не подтверждено: разница в пределах разброса."
    elif value_a == value_b:
        change["Направление"] = "Значения равны."
    elif scatter is None:
        change["Направление"] = ("Численно: выбранное значение "
                                 + ("больше" if value_a > value_b else "меньше")
                                 + " значения кандидата; различимость не установлена "
                                 "(разброс не сохранён).")
    elif result["Вердикт"] != "Сопоставимо":
        change["Направление"] = ("Численно: выбранное значение "
                                 + ("больше" if value_a > value_b else "меньше")
                                 + f" значения кандидата; вердикт «{result['Вердикт']}» - "
                                 "победитель не объявляется.")
    elif result["НаправлениеМетрики"] == "Неизвестно":
        change["Направление"] = ("Численно: выбранное значение "
                                 + ("больше" if value_a > value_b else "меньше")
                                 + " значения кандидата; направление метрики неизвестно.")
    elif not winner:
        # Направление известно не с обеих сторон: ограничение без победителя.
        change["Направление"] = ("Численно: выбранное значение "
                                 + ("больше" if value_a > value_b else "меньше")
                                 + " значения кандидата; направление не подтверждено "
                                 "с обеих сторон, победитель не объявляется.")
    else:
        change["Направление"] = ("Лучше по метрике («" + result["НаправлениеМетрики"]
                                 + "»): "
                                 + ("выбранное измерение" if winner == "A"
                                    else "измерение кандидата") + ".")
    result["АтрибуцияЭффекта"] = (
        "Эффект относится к выбранной оси «Процессор» только при подтверждённой "
        "физической модели CPU." if ax["ВидОси"].upper() == "ПРОЦЕССОР"
        else "Эффект относится ко всему стенду, а не к одному компоненту "
        "(например, физическому CPU).")
    if result["Вердикт"] == "Сопоставимо":
        percent = (f" ({change['ПроцентКБазе']:.1f}% к базе B)"
                   if change["ПроцентКБазе"] is not None else "")
        result["ТекстПользователю"] = (
            f"Сопоставимо по оси «{ax['ВидОси']}». Выбранное значение {value_a} "
            f"{result['До']['Единица']}, значение кандидата {value_b} "
            f"{result['После']['Единица']}{percent}.")
    elif result["Вердикт"] == "ТолькоРядом":
        result["ТекстПользователю"] = (
            "Только рядом: числа показаны без процента, ранга и победителя.")
    else:
        result["ТекстПользователю"] = "Нет данных для сопоставления."
    if diffs:
        result["ТекстПользователю"] += " Отличия: " + " ".join(diffs)
    if no_data:
        result["ТекстПользователю"] += " " + " ".join(no_data)
    return result


def full_key(measurement):
    if not isinstance(measurement, dict):
        return ""
    ident = _text(_field(measurement, "ИдентификаторИзмерения", ""))
    if ident:
        return ident
    point = _text(_field(measurement, "ИдентификаторТочки", ""))
    if not point:
        return ""
    return build_measurement_id(_field(measurement, "ИдентификаторПрогона", ""),
                                point, _field(measurement, "НомерПовтора", 0),
                                _field(measurement, "НомерПопытки", 0))


def group_median(group, min_group=3):
    """Зеркало РассчитатьМедиануГруппы."""
    minimum = int(min_group) if _is_number(min_group) and min_group > 0 else 3
    result = {"Доступно": False, "Медиана": None, "РазмерГруппы": 0,
              "МинимальныйРазмерГруппы": minimum,
              "ИсключеноАдресныхКонтролей": 0, "ИсключеноНепригодных": 0,
              "ИсключеноДублей": 0, "Причина": ""}
    if not isinstance(group, list):
        result["Причина"] = "Группа не передана массивом; медиана не рассчитана."
        return result
    values, seen = [], set()
    for item in group:
        if _is_number(item):
            values.append(item)
            continue
        if not isinstance(item, dict):
            result["ИсключеноНепригодных"] += 1
            continue
        if _field(item, "ПризнакАдресногоКонтроля") is True:
            result["ИсключеноАдресныхКонтролей"] += 1
            continue
        key = full_key(item)
        if key and key in seen:
            result["ИсключеноДублей"] += 1
            continue
        if key:
            seen.add(key)
        value = _field(item, "Значение")
        if value is None:
            value = _field(item, "ЗначениеМетрики")
        if _status_unfit(_field(item, "Статус", "")):
            value = None
        if not _is_number(value):
            result["ИсключеноНепригодных"] += 1
            continue
        values.append(value)
    result["РазмерГруппы"] = len(values)
    if not values:
        result["Причина"] = ("Пустая группа: медиана и рейтинг недоступны, "
                             "ноль не подставляется.")
        return result
    if len(values) < minimum:
        result["Причина"] = (f"Группа меньше минимума ({minimum}): "
                             "один/несколько контролей норму не формируют.")
        return result
    result["Медиана"] = statistics.median(values)
    result["Доступно"] = True
    return result


def pick_comparable(selected, candidates, axis, min_group=3):
    """Зеркало ПодобратьСравнимыеИзмерения."""
    ax = normalize_axis(axis)
    result = {"ВерсияСопоставления": "route-compare/1", "Ось": ax["ВидОси"],
              "Кандидаты": [], "ВсегоКандидатов": 0, "Сопоставимых": 0,
              "ИсключеноДублей": 0,
              "МедианаГруппы": group_median([], min_group)}
    if not isinstance(candidates, list):
        result["Причина"] = "Список кандидатов не передан; подбор не выполнялся."
        return result
    seen = set()
    key_selected = full_key(selected) if isinstance(selected, dict) else ""
    if key_selected:
        seen.add(key_selected)
    # Медиана по структурам кандидатов: group_median сама исключает
    # адресные контроли (обход голыми числами закрыт, как в BSL).
    comparable_measurements = []
    for candidate in candidates:
        key = full_key(candidate)
        if key and key in seen:
            result["ИсключеноДублей"] += 1
            continue
        if key:
            seen.add(key)
        comparison = compare_measurements(selected, candidate, axis)
        result["Кандидаты"].append(comparison)
        result["ВсегоКандидатов"] += 1
        if comparison["Вердикт"] == "Сопоставимо":
            result["Сопоставимых"] += 1
            comparable_measurements.append(candidate)
    result["МедианаГруппы"] = group_median(comparable_measurements, min_group)
    return result


def new_link():
    return {"Состояние": "СравнениеНевозможно", "Причина": "",
            "ИдентификаторИсходногоПрогона": "",
            "ИдентификаторПовторногоПрогона": "",
            "КодИсходнойОперации": "", "НамеренноеИзменение": "",
            "ИдентификаторДиагностическогоПрогона": "",
            "ИзмерениеКонтроля": None, "КоличествоСтрокСКодом": 1,
            "ВПределахРазброса": None, "ДоступнаСтрогаяПара05": False}


def repeat_link(run_id, source_id, source_code, change, status=""):
    """Зеркало СформироватьСвязьПовтораПоМетаданным."""
    link = new_link()
    run_id, source_id = _text(run_id), _text(source_id)
    code, change = _text(source_code).upper(), _text(change)
    link.update({"ИдентификаторПовторногоПрогона": run_id,
                 "ИдентификаторИсходногоПрогона": source_id,
                 "КодИсходнойОперации": code, "НамеренноеИзменение": change})
    link["ДоступнаСтрогаяПара05"] = bool(
        source_id and code and change and source_id.upper() != run_id.upper())
    if not run_id:
        link.update({"Состояние": "Недоступно",
                     "Причина": "Идентификатор повторного прогона не задан."})
        return link
    if not source_id:
        link.update({"Состояние": "СравнениеНевозможно",
                     "Причина": "В повторном прогоне нет явной ссылки на исходный "
                                "прогон (ИсходныйПрогонДляСравнения); автоматическая "
                                "база не подбиралась, последний прогон по дате "
                                "не выбирается."})
        return link
    if source_id.upper() == run_id.upper():
        link.update({"Состояние": "СравнениеНевозможно",
                     "Причина": "Исходный и повторный прогоны совпадают; сравнение "
                                "прогона с самим собой не является экспериментом."})
        return link
    if not code:
        link.update({"Состояние": "СравнениеНевозможно",
                     "Причина": "В повторном прогоне не сохранён код операции "
                                "сравнения (КодОперацииДляСравнения)."})
        return link
    if not change:
        link.update({"Состояние": "СравнениеНевозможно",
                     "Причина": "Не записано одно намеренное изменение между "
                                "прогонами (НамеренноеИзменение)."})
        return link
    link.update({"Состояние": "Получен",
                 "Причина": "Явная ссылка C->A сохранена в метаданных повторного "
                            "прогона; сопоставимость пары решает строгий режим 05, "
                            "адаптер её не подменяет."})
    return link


def pair_link(measurement, pair):
    """Зеркало СформироватьСвязьКонтроляПоПаре."""
    link = new_link()
    code = ""
    if isinstance(measurement, dict):
        code = _text(_field(measurement, "ИдентификаторТочки", "")).upper()
        link["ИдентификаторИсходногоПрогона"] = _text(
            _field(measurement, "ИдентификаторПрогона", ""))
    link["КодИсходнойОперации"] = code
    if not isinstance(pair, dict):
        link.update({"Состояние": "НеЗапускалось",
                     "Причина": "Адресная пара 059/060 для исходного прогона "
                                "не сохранена: контроль не запускался."})
        return link
    link["ИдентификаторДиагностическогоПрогона"] = _text(
        pair.get("ИдентификаторДиагностическогоПрогона"))
    if pair.get("ЕстьРезультат") is not True:
        link.update({"Состояние": "НеЗапускалось",
                     "Причина": "Адресная пара 059/060 не запускалась для этой "
                                "исходной операции."})
        return link
    single, batch = pair.get("ЗначениеSingle"), pair.get("ЗначениеBatch")
    status_single = _text(pair.get("СтатусSingle"))
    status_batch = _text(pair.get("СтатусBatch"))
    if not _is_number(single) or not _is_number(batch):
        joined = (status_single + " " + status_batch).upper()
        if "ОШИБКА" in joined or "НЕДОСТАТОЧНО" in joined:
            link.update({"Состояние": "Ошибка",
                         "Причина": "Адресная пара завершилась без пригодного "
                                    f"значения: Single={status_single}, "
                                    f"Batch={status_batch}."})
        else:
            link.update({"Состояние": "НеЗапускалось",
                         "Причина": "Стороны адресной пары не измерены: "
                                    f"Single={status_single}, Batch={status_batch}."})
        return link
    link["Состояние"] = "Получен"
    link["ВПределахРазброса"] = None
    link["Причина"] = ("Разброс пары раннером не отдаётся: различимость по "
                       "разбросу не установлена адаптером.")
    if code == "TX_BATCH_COMMIT":
        control = {"ИдентификаторТочки": "TX_TRIAGE_SINGLE", "Значение": single,
                   "Единица": _text(pair.get("ЕдиницаSingle")),
                   "Статус": status_single}
    else:
        control = {"ИдентификаторТочки": "TX_TRIAGE_BATCH", "Значение": batch,
                   "Единица": _text(pair.get("ЕдиницаBatch")),
                   "Статус": status_batch}
    control.update({
        "ИдентификаторПрогона": link["ИдентификаторДиагностическогоПрогона"],
        "ФактическийОбъём": pair.get("ОбъемРаботы") if _is_number(pair.get("ОбъемРаботы")) else None,
        "ЕдиницаОбъёма": _text(pair.get("ЕдиницаОбъема")),
    })
    link["ИзмерениеКонтроля"] = control
    return link


# ------------------------------------------------------------------ фикстуры

def comparable_pair(**overrides):
    """Два сопоставимых стенда 026 (B03): одинаковые условия, кроме CPU."""
    base = {
        "ИдентификаторПрогона": "run-a", "ИдентификаторТочки": "BSL_ADAPTIVE_SPEED",
        "КодМетрики": "bsl.iteration.mean_ns", "Единица": "нс/итер",
        "Статистика": "медиана", "ВерсияМетодики": "0.0.3",
        "ВерсияРеализации": "impl-7", "Профиль": "baseline",
        "РежимИБ": "Клиент-серверный", "Вариант": "A",
        "ФактическийОбъём": 100000, "ЕдиницаОбъёма": "итераций",
        "МасштабНагрузки": 1,
        "Паспорт": {
            "Клиент": {"ТипСреды": "host"},
            "Сервер1С": {"ТипСреды": "host", "ВидимаяМодельCPU": "CPU-A",
                         "АрхитектураCPU": "x86_64", "КлассХранения": "SSD"},
            "СУБД": {"ТипСреды": "host", "ВидимаяМодельCPU": "DB-CPU-1",
                     "АрхитектураCPU": "x86_64"},
        },
        "Квартиль1": 580, "Квартиль3": 620,
    }
    a = deepcopy(base)
    a.update({"ИдентификаторПрогона": "run-a", "Значение": 600, "Бюджет": 500,
              "Квартиль1": 580, "Квартиль3": 620})
    b = deepcopy(base)
    b.update({"ИдентификаторПрогона": "run-b", "Значение": 500, "Бюджет": 500,
              "Квартиль1": 480, "Квартиль3": 510,
              "Паспорт": deepcopy(base["Паспорт"])})
    b["Паспорт"]["Сервер1С"]["ВидимаяМодельCPU"] = "CPU-B"
    for key, value in overrides.items():
        # ключ вида "a.Поле"/"b.Поле" или общее поле для обеих сторон
        if key.startswith("a."):
            a[key[2:]] = value
        elif key.startswith("b."):
            b[key[2:]] = value
        else:
            a[key] = value
            b[key] = value
    a["ИдентификаторИзмерения"] = build_measurement_id(
        a["ИдентификаторПрогона"], a["ИдентификаторТочки"])
    b["ИдентификаторИзмерения"] = build_measurement_id(
        b["ИдентификаторПрогона"], b["ИдентификаторТочки"])
    return a, b


def _diffs_text(result):
    return " ".join(result["Отличия"])


# ------------------------------------------------------------------ тесты

class RepeatLinkTests(unittest.TestCase):
    def test_explicit_c_to_a_through_stranger_b(self):
        link = repeat_link("run-c", "run-a", "TX_SPLIT_COMMIT", "индекс")
        self.assertEqual(link["Состояние"], "Получен")
        self.assertEqual(link["ИдентификаторИсходногоПрогона"], "run-a")
        self.assertTrue(link["ДоступнаСтрогаяПара05"])

    def test_missing_link_is_honest_no_last_by_date(self):
        link = repeat_link("run-c", "", "TX_SPLIT_COMMIT", "индекс")
        self.assertEqual(link["Состояние"], "СравнениеНевозможно")
        self.assertIn("явной ссылки", link["Причина"])
        self.assertIn("последний прогон по дате не выбирается", link["Причина"])
        self.assertFalse(link["ДоступнаСтрогаяПара05"])

    def test_self_link_code_and_change_each_refused(self):
        for args, needle in (
            (("run-a", "run-a", "TX_SPLIT_COMMIT", "x"), "совпадают"),
            (("run-c", "run-a", "", "x"), "КодОперацииДляСравнения"),
            (("run-c", "run-a", "TX_SPLIT_COMMIT", ""), "НамеренноеИзменение"),
        ):
            with self.subTest(args=args):
                link = repeat_link(*args)
                self.assertEqual(link["Состояние"], "СравнениеНевозможно")
                self.assertIn(needle, link["Причина"])
                self.assertFalse(link["ДоступнаСтрогаяПара05"])

    def test_empty_run_is_unavailable(self):
        link = repeat_link("", "run-a", "TX_SPLIT_COMMIT", "x")
        self.assertEqual(link["Состояние"], "Недоступно")


class PairLinkTests(unittest.TestCase):
    MEASUREMENT = {"ИдентификаторТочки": "TX_SPLIT_COMMIT",
                   "ИдентификаторПрогона": "run-a"}

    def test_pair_not_run(self):
        self.assertEqual(pair_link(self.MEASUREMENT, None)["Состояние"],
                         "НеЗапускалось")
        not_run = {"ЕстьРезультат": False}
        self.assertEqual(pair_link(self.MEASUREMENT, not_run)["Состояние"],
                         "НеЗапускалось")

    def test_pair_error(self):
        pair = {"ЕстьРезультат": True, "ЗначениеSingle": None,
                "ЗначениеBatch": 12, "СтатусSingle": "Ошибка",
                "СтатусBatch": "Измерено"}
        link = pair_link(self.MEASUREMENT, pair)
        self.assertEqual(link["Состояние"], "Ошибка")
        self.assertIsNone(link["ИзмерениеКонтроля"])

    def test_pair_received_partner_is_batch(self):
        pair = {"ЕстьРезультат": True, "ЗначениеSingle": 18, "ЗначениеBatch": 4,
                "ЕдиницаSingle": "мс", "ЕдиницаBatch": "мс",
                "СтатусSingle": "Измерено", "СтатусBatch": "Измерено",
                "ИдентификаторДиагностическогоПрогона": "diag-1",
                "ОбъемРаботы": 15, "ЕдиницаОбъема": "документов на повтор"}
        link = pair_link(self.MEASUREMENT, pair)
        self.assertEqual(link["Состояние"], "Получен")
        self.assertIsNone(link["ВПределахРазброса"])
        control = link["ИзмерениеКонтроля"]
        self.assertEqual(control["ИдентификаторТочки"], "TX_TRIAGE_BATCH")
        self.assertEqual(control["Значение"], 4)
        self.assertEqual(control["ФактическийОбъём"], 15)

    def test_pair_for_batch_source_partner_is_single(self):
        pair = {"ЕстьРезультат": True, "ЗначениеSingle": 18, "ЗначениеBatch": 4,
                "ЕдиницаSingle": "мс", "ЕдиницаBatch": "мс",
                "СтатусSingle": "Измерено", "СтатусBatch": "Измерено"}
        meas = {"ИдентификаторТочки": "TX_BATCH_COMMIT",
                "ИдентификаторПрогона": "run-a"}
        link = pair_link(meas, pair)
        self.assertEqual(link["ИзмерениеКонтроля"]["ИдентификаторТочки"],
                         "TX_TRIAGE_SINGLE")


class LegacyMeasurementTests(unittest.TestCase):
    def test_old_row_without_block_reads_honestly(self):
        row = {"КодПробы": "TX_SPLIT_COMMIT", "ЗначениеМетрики": 60,
               "ЦелевоеЗначение": 250, "ЕдиницаИзмерения": "мс",
               "Статус": "ОК", "НаименованиеПробы": "TX одна",
               "Детали": "work_records=15"}
        m = measurement_from_row(row, "old-run")
        self.assertEqual(m["ВидКлюча"], "ПлоскаяСтрока")
        self.assertEqual(m["ИдентификаторИзмерения"],
                         "old-run|TX_SPLIT_COMMIT|0|0")
        self.assertEqual(m["КодМетрики"], "")
        self.assertIsNone(m["ФактическийОбъём"])  # объём из Детали не выдумывается
        self.assertAlmostEqual(m["ИндексКБюджету"], 100 * 250 / 60, places=1)

    def test_duplicate_code_not_collapsed(self):
        row = {"КодПробы": "DB_POINT_QUERY", "ЗначениеМетрики": 10,
               "ЦелевоеЗначение": 20, "ЕдиницаИзмерения": "мс", "Статус": "ОК"}
        measurements = [
            measurement_from_row(row, "run-dup", ordinal=i, same_code_count=2)
            for i in (1, 2)
        ]
        self.assertEqual(len(measurements), 2)
        self.assertTrue(all(m["КоличествоСтрокСКодом"] == 2 for m in measurements))
        self.assertEqual([m["ПорядковыйНомерПоКоду"] for m in measurements], [1, 2])

    def test_aggregate_key_kind_from_observation_statistic(self):
        # D7: 0/0 + агрегатная статистика в наблюдении -> ВидКлюча=Агрегат.
        row = {"КодПробы": "BSL_ADAPTIVE_SPEED", "ЗначениеМетрики": 500,
               "ЦелевоеЗначение": 600, "ЕдиницаИзмерения": "нс/итер",
               "Статус": "ОК"}
        observation = {"ИдентификаторТочки": "BSL_ADAPTIVE_SPEED",
                       "Операция": "bsl.iteration.mean_ns", "Статистика": "медиана",
                       "НомерПовтора": 0, "НомерПопытки": 0}
        m = measurement_from_row(row, "run-agg", observation=observation)
        self.assertEqual(m["ВидКлюча"], "Агрегат")
        self.assertEqual((m["НомерПовтора"], m["НомерПопытки"]), (0, 0))

    def test_unavailable_value_is_undefined_not_zero(self):
        row = {"КодПробы": "X", "ЗначениеМетрики": None, "Статус": "Ошибка"}
        m = measurement_from_row(row, "run-x")
        self.assertIsNone(m["Значение"])

    def test_snapshot_param_parsing(self):
        snapshot = ("profile=tx-triage;source_run_id=run-a;"
                    "source_probe_code=TX_SPLIT_COMMIT;scale=1")
        self.assertEqual(parse_snapshot_param(snapshot, "source_run_id"), "run-a")
        self.assertEqual(parse_snapshot_param(snapshot, "profile"), "tx-triage")
        self.assertEqual(parse_snapshot_param("xprofile=bad;profile=good",
                                              "profile"), "good")


class ComparableSelectionTests(unittest.TestCase):
    def test_b03_percent_relative_to_b_axis_processor(self):
        a, b = comparable_pair()
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "Сопоставимо", result["Отличия"])
        self.assertEqual(result["Изменение"]["ПроцентКБазе"], 20.0)
        self.assertEqual(result["Изменение"]["БазаСравнения"], "Б")
        self.assertEqual(result["Изменение"]["Победитель"], "B")
        self.assertEqual(result["До"]["ИндексКБюджету"], round(100 * 500 / 600, 1))
        self.assertEqual(result["После"]["ИндексКБюджету"], 100.0)
        self.assertTrue(any("ВидимаяМодельCPU" in t
                            for t in result["РазрешённыеОтличия"]))

    def test_axis_alias_cpu_equals_processor(self):
        # D2: словарь осей - "CPU" фикстур = "Процессор" автора.
        self.assertEqual(normalize_axis("CPU")["ВидОси"], "Процессор")
        self.assertEqual(normalize_axis({"ВидОси": "CPU"})["ВидОси"], "Процессор")
        a, b = comparable_pair()
        by_cpu = compare_measurements(a, b, "CPU")
        by_proc = compare_measurements(a, b, "Процессор")
        self.assertEqual(by_cpu["Вердикт"], by_proc["Вердикт"])
        self.assertEqual(by_cpu["Ось"], "Процессор")

    def test_explicit_configuration_axis_attributes_to_whole_stand(self):
        a, b = comparable_pair()
        result = compare_measurements(a, b, "Конфигурация")
        self.assertEqual(result["Вердикт"], "Сопоставимо")
        self.assertIn("ко всему стенду", result["АтрибуцияЭффекта"])

    def test_empty_axis_is_no_data_with_reason(self):
        # §5.2 п.2: пустая ось - обязательный параметр, не тихий дефолт.
        a, b = comparable_pair()
        result = compare_measurements(a, b, "")
        self.assertEqual(result["Вердикт"], "НетДанных")
        self.assertTrue(any("Ось сравнения не задана" in t
                            for t in result["ПричиныНетДанных"]))
        self.assertIsNone(result["Изменение"]["ПроцентКБазе"])
        self.assertEqual(result["Изменение"]["Победитель"], "")
        picked = pick_comparable(a, [b], "")
        self.assertEqual(picked["Кандидаты"][0]["Вердикт"], "НетДанных")
        self.assertEqual(picked["Сопоставимых"], 0)

    def test_unknown_axis_is_no_data_with_reason(self):
        # §5.2 п.1: неизвестная ось - НетДанных, не ТолькоРядом/Сопоставимо.
        a, b = comparable_pair()
        result = compare_measurements(a, b, "Сеть")
        self.assertEqual(result["Вердикт"], "НетДанных")
        self.assertTrue(any("Неизвестная ось" in t
                            for t in result["ПричиныНетДанных"]))
        struct_axis = compare_measurements(
            a, b, {"ВидОси": "Сеть", "РазрешённыеОтличия": ["Сервер1С.ВидимаяМодельCPU"]})
        self.assertEqual(struct_axis["Вердикт"], "НетДанных")


class IncomparableAxisTests(unittest.TestCase):
    """B04: каждая причина отказа отдельно, без процента и победителя."""

    CASES = (
        ("среднее_vs_p95", {"b.Статистика": "P95"}, "Статистика различается"),
        ("объём", {"b.ФактическийОбъём": 50000}, "Фактический объём работы различается"),
        ("режим_иб", {"b.РежимИБ": "Файловый"}, "Режим ИБ различается"),
        ("параллелизм_values", {"a.ФактическийПараллелизм": 2,
                                "b.ФактическийПараллелизм": 4,
                                "a.ПерекрытиеПодтверждено": True,
                                "b.ПерекрытиеПодтверждено": True},
         "Фактический параллелизм различается"),
    )

    def test_each_reason_separately(self):
        for label, overrides, needle in self.CASES:
            with self.subTest(label=label):
                a, b = comparable_pair(**overrides)
                result = compare_measurements(a, b, "Процессор")
                self.assertEqual(result["Вердикт"], "ТолькоРядом")
                self.assertIn(needle, _diffs_text(result))
                self.assertIsNone(result["Изменение"]["ПроцентКБазе"])
                self.assertEqual(result["Изменение"]["Победитель"], "")
                self.assertNotIn("Лучше по метрике",
                                 result["Изменение"]["Направление"])

    def test_parallel_without_confirmed_overlap_refused(self):
        # Решение по фикстуре 15: неподтверждённое перекрытие = НетДанных.
        a, b = comparable_pair(**{"a.ФактическийПараллелизм": 2,
                                  "b.ФактическийПараллелизм": 2})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "НетДанных")
        self.assertTrue(any("без подтверждённого перекрытия" in t
                            for t in result["ПричиныНетДанных"]))
        self.assertIsNone(result["Изменение"]["ПроцентКБазе"])

    def test_missing_methodology_version_is_no_data(self):
        # Решение по фикстуре 16: нет версии методики = НетДанных.
        a, b = comparable_pair(**{"b.ВерсияМетодики": ""})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "НетДанных")
        self.assertTrue(any("Версия методики не сохранена" in t
                            for t in result["ПричиныНетДанных"]))

    def test_missing_implementation_version_refused(self):
        a, b = comparable_pair(**{"a.ВерсияРеализации": ""})
        result = compare_measurements(a, b, "Процессор")
        self.assertIn("Версия реализации не сохранена", _diffs_text(result))
        self.assertEqual(result["Вердикт"], "ТолькоРядом")


class VmAndDirectionTests(unittest.TestCase):
    """B05: ВМ с неизвестным физическим CPU, отдельная СУБД, ops, ноль-база."""

    def _vm_pair(self):
        a, b = comparable_pair()
        for m in (a, b):
            m["Паспорт"]["Сервер1С"].update(
                {"ТипСреды": "guest", "ВидимаяМодельCPU": "Virtual CPU"})
            m["Паспорт"].pop("ФизическаяМодельCPU", None)
        b["Паспорт"]["Сервер1С"]["ВидимаяМодельCPU"] = "Virtual CPU B"
        # СУБД - отдельная роль с собственными характеристиками.
        a["Паспорт"]["СУБД"]["ВидимаяМодельCPU"] = "DB-CPU-1"
        b["Паспорт"]["СУБД"]["ВидимаяМодельCPU"] = "DB-CPU-2"
        return a, b

    def test_vm_unknown_physical_cpu_not_attributed_to_processor(self):
        # D3: неизвестная физическая модель CPU гостя не блокирует
        # сравнение; блокируется только атрибуция физическому CPU.
        a, b = self._vm_pair()
        for m in (a, b):
            m["Паспорт"]["СУБД"]["ВидимаяМодельCPU"] = "DB-CPU-1"
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "Сопоставимо", result["Отличия"])
        self.assertTrue(result["ЗапретАтрибуцииФизическомуCPU"])
        self.assertEqual(result["Изменение"]["ПроцентКБазе"], 20.0)
        self.assertTrue(any("Атрибуция физическому CPU запрещена" in t
                            for t in result["Ограничения"]))

    def test_dbms_role_is_separate_not_inherited(self):
        a, b = self._vm_pair()
        result = compare_measurements(a, b, "Процессор")
        db_diffs = [t for t in result["Отличия"] if t.startswith("СУБД.")]
        self.assertTrue(db_diffs, result["Отличия"])
        self.assertEqual(result["Вердикт"], "ТолькоРядом")
        self.assertFalse(any("СУБД" in t and "физическая модель CPU ВМ" in t
                             for t in result["Отличия"]))

    def test_ops_direction_more_is_better(self):
        a, b = comparable_pair(**{"Единица": "оп/с", "КодМетрики": "ops.throughput",
                                  "a.Значение": 120, "b.Значение": 100,
                                  "a.Квартиль1": 115, "a.Квартиль3": 125,
                                  "b.Квартиль1": 95, "b.Квартиль3": 105})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "Сопоставимо", result["Отличия"])
        self.assertEqual(result["НаправлениеМетрики"], "БольшеЛучше")
        self.assertEqual(result["Изменение"]["ПроцентКБазе"], 20.0)
        self.assertEqual(result["Изменение"]["Победитель"], "A")

    def test_direction_explicit_camelcase_fixture17_form(self):
        # D-mirror: явное поле фикстуры 17 - camelCase "большеЛучше";
        # BSL нормализует ВРег без учёта регистра, зеркало обязано тоже.
        a, b = comparable_pair(**{"a.НаправлениеМетрики": "большеЛучше",
                                  "b.НаправлениеМетрики": "БОЛЬШЕЛУЧШЕ"})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["НаправлениеМетрики"], "БольшеЛучше")
        self.assertEqual(result["Вердикт"], "Сопоставимо")

    def test_unknown_direction_both_sides_is_limitation_not_diff(self):
        # Норма §5.2: «Неизвестное направление по норме → ограничение
        # без победителя» - обе стороны неизвестны: не отличие,
        # вердикт не понижается, процент направленно-нейтрален.
        a, b = comparable_pair(**{"Единица": "widgets", "КодМетрики": "custom.value",
                                  "a.НаправлениеМетрики": "",
                                  "b.НаправлениеМетрики": ""})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "Сопоставимо", result["Отличия"])
        self.assertEqual(result["Изменение"]["ПроцентКБазе"], 20.0)
        self.assertEqual(result["Изменение"]["Победитель"], "")
        self.assertTrue(any("Направление метрики не определено" in t
                            and "без победителя" in t
                            for t in result["Ограничения"]))
        self.assertFalse(any("Направление метрик" in t for t in result["Отличия"]))

    def test_unknown_direction_one_side_is_limitation_without_winner(self):
        # Норма §5.2 без различия сторон: одна сторона неизвестна -
        # тоже ограничение без победителя (процент сохраняется).
        a, b = comparable_pair(**{"Единица": "widgets", "КодМетрики": "custom.value",
                                  "a.НаправлениеМетрики": "БольшеЛучше",
                                  "b.НаправлениеМетрики": ""})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "Сопоставимо", result["Отличия"])
        self.assertEqual(result["НаправлениеМетрики"], "БольшеЛучше")
        self.assertEqual(result["Изменение"]["ПроцентКБазе"], 20.0)
        self.assertEqual(result["Изменение"]["Победитель"], "")
        self.assertTrue(any("на стороне: B (кандидат)" in t
                            for t in result["Ограничения"]))
        self.assertNotIn("Лучше по метрике", result["Изменение"]["Направление"])

    def test_direction_unit_and_code_dictionary_fixture17(self):
        # D8: словарь фикстур "оп./с" и ".ops_" в эвристике BSL/зеркала.
        self.assertEqual(metric_direction("оп./с", ""), "БольшеЛучше")
        self.assertEqual(metric_direction("", "db.point_query.ops_per_s"),
                         "БольшеЛучше")
        self.assertEqual(metric_direction("нс/итерацию", "bsl.iteration.mean_ns"),
                         "МеньшеЛучше")

    def test_profile_object_form_normalizes_to_code(self):
        # Паспорт 01: Профиль={Код: baseline}; строка обязана совпасть
        # со строковой формой другой стороны. КодПрофиля - алиас.
        for profile in ({"Код": "baseline"}, {"КодПрофиля": "baseline"}):
            with self.subTest(profile=profile):
                a, b = comparable_pair(**{"a.Профиль": profile})
                result = compare_measurements(a, b, "Процессор")
                self.assertEqual(result["Вердикт"], "Сопоставимо", result["Отличия"])
                self.assertFalse(any("Профиль" in t for t in result["Отличия"]))

    def test_profile_empty_object_stays_absent(self):
        a, b = comparable_pair(**{"a.Профиль": {}})
        result = compare_measurements(a, b, "Процессор")
        self.assertIn("Профиль не сохранена на стороне A", _diffs_text(result))

    def test_zero_base_no_percent(self):
        # Фикстура 17/UI01: нулевая база -> ТолькоРядом, без процента
        # и без победителя, деления на ноль нет.
        a, b = comparable_pair(**{"Единица": "оп/с", "КодМетрики": "ops.throughput",
                                  "a.Значение": 10, "b.Значение": 0,
                                  "a.Квартиль1": 9, "a.Квартиль3": 11,
                                  "b.Квартиль1": -1, "b.Квартиль3": 1})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "ТолькоРядом")
        self.assertIsNone(result["Изменение"]["ПроцентКБазе"])
        self.assertEqual(result["Изменение"]["Победитель"], "")
        self.assertIn("Нулевая база", _diffs_text(result))


class ScatterTests(unittest.TestCase):
    def test_overlap_no_winner_but_percent_kept_when_comparable(self):
        a, b = comparable_pair(**{"b.Квартиль1": 550, "b.Квартиль3": 650})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "Сопоставимо")
        self.assertIs(result["ВПределахРазброса"], True)
        self.assertEqual(result["Изменение"]["Победитель"], "")
        self.assertEqual(result["Изменение"]["ПроцентКБазе"], 20.0)

    def test_no_scatter_data_no_winner_honest(self):
        a, b = comparable_pair(**{"a.Квартиль1": None, "a.Квартиль3": None,
                                  "b.Квартиль1": None, "b.Квартиль3": None})
        result = compare_measurements(a, b, "Процессор")
        self.assertIsNone(result["ВПределахРазброса"])
        self.assertEqual(result["Изменение"]["Победитель"], "")
        self.assertTrue(any("Разброс не сохранён" in t
                            for t in result["Ограничения"]))

    def test_step_delegation_separable_and_not(self):
        def step(median, q1, q3):
            return {"P50Мс": median, "Квартиль1Мс": q1, "Квартиль3Мс": q3,
                    "ЧислоУспешных": 30, "ПризнакПригодности": "Пригодна",
                    "РазрешениеТаймераМс": 1}

        a, b = comparable_pair(**{"Единица": "мс", "a.Значение": 20,
                                  "b.Значение": 10,
                                  "a.Ступень": step(20, 18, 22),
                                  "b.Ступень": step(10, 9, 11)})
        result = compare_measurements(a, b, "Процессор")
        self.assertIs(result["ВПределахРазброса"], False)
        self.assertEqual(result["Изменение"]["Победитель"], "B")
        a2, b2 = comparable_pair(**{"Единица": "мс", "a.Значение": 20,
                                    "b.Значение": 10,
                                    "a.Ступень": step(20, 5, 30),
                                    "b.Ступень": step(10, 9, 11)})
        result2 = compare_measurements(a2, b2, "Процессор")
        self.assertIs(result2["ВПределахРазброса"], True)
        self.assertEqual(result2["Изменение"]["Победитель"], "")

    def test_step_without_timer_resolution_not_separable(self):
        # Зеркало 02: без подтверждённого разрешения таймера ступени
        # не различимы (БенчмаркСтатистикаНагрузки:441-463).
        def step(median, q1, q3, resolution=None):
            data = {"P50Мс": median, "Квартиль1Мс": q1, "Квартиль3Мс": q3,
                    "ЧислоУспешных": 30, "ПризнакПригодности": "Пригодна"}
            if resolution is not None:
                data["РазрешениеТаймераМс"] = resolution
            return data

        a, b = comparable_pair(**{"Единица": "мс", "a.Значение": 20,
                                  "b.Значение": 10,
                                  "a.Ступень": step(20, 18, 22),
                                  "b.Ступень": step(10, 9, 11, resolution=1)})
        result = compare_measurements(a, b, "Процессор")
        self.assertIs(result["ВПределахРазброса"], True)
        self.assertEqual(result["Изменение"]["Победитель"], "")

    def test_role_filter_by_execution_place(self):
        # D5: МестоИсполнение=СУБД -> клиентская роль не проверяется,
        # серверная и СУБД проверяются.
        a, b = comparable_pair()
        for m in (a, b):
            m["МестоИсполнения"] = "СУБД"
        b["Паспорт"]["Клиент"]["ВидимаяМодельCPU"] = "Другой клиент"
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "Сопоставимо", result["Отличия"])
        # Контроль: та же разница клиента при пустом месте блокирует.
        a2, b2 = comparable_pair()
        b2["Паспорт"]["Клиент"]["ВидимаяМодельCPU"] = "Другой клиент"
        blocked = compare_measurements(a2, b2, "Процессор")
        self.assertIn("Клиент.ВидимаяМодельCPU", _diffs_text(blocked))

    def test_missing_value_is_no_data_not_zero(self):
        a, b = comparable_pair(**{"b.Значение": None})
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["Вердикт"], "НетДанных")
        self.assertTrue(any("кандидата" in t for t in result["Причины"]))


class GroupMedianTests(unittest.TestCase):
    """B08: один контроль не формирует норму; пустая группа без рейтинга."""

    def test_empty_group(self):
        result = group_median([])
        self.assertFalse(result["Доступно"])
        self.assertIsNone(result["Медиана"])
        self.assertIn("Пустая группа", result["Причина"])

    def test_below_minimum_default_three(self):
        result = group_median([10, 20])
        self.assertFalse(result["Доступно"])
        self.assertEqual(result["МинимальныйРазмерГруппы"], 3)

    def test_median_with_minimum_met(self):
        result = group_median([30, 10, 20])
        self.assertTrue(result["Доступно"])
        self.assertEqual(result["Медиана"], 20)

    def test_single_address_control_does_not_form_norm(self):
        control = {"Значение": 999, "ПризнакАдресногоКонтроля": True,
                   "ИдентификаторИзмерения": "slow-run|TX_TRIAGE_SINGLE|0|0"}
        result = group_median([control])
        self.assertFalse(result["Доступно"])
        self.assertEqual(result["ИсключеноАдресныхКонтролей"], 1)
        self.assertEqual(result["РазмерГруппы"], 0)

    def test_failed_attempt_excluded_not_zero(self):
        failed = {"Значение": None, "Статус": "Ошибка",
                  "ИдентификаторИзмерения": "run-x|P|0|1"}
        good = [{"Значение": v, "ИдентификаторИзмерения": f"run-{v}|P|0|0"}
                for v in (10, 20, 30)]
        result = group_median(good + [failed])
        self.assertTrue(result["Доступно"])
        self.assertEqual(result["ИсключеноНепригодных"], 1)
        self.assertEqual(result["Медиана"], 20)


class PickComparableTests(unittest.TestCase):
    """B08: дубли в подборе; порядок входа не пересортирутеся по дате."""

    def test_duplicate_candidate_counted_not_silent(self):
        a, b = comparable_pair()
        picked = pick_comparable(a, [b, deepcopy(b)], "Процессор")
        self.assertEqual(picked["ВсегоКандидатов"], 1)
        self.assertEqual(picked["ИсключеноДублей"], 1)
        self.assertEqual(picked["Сопоставимых"], 1)

    def test_self_candidate_excluded_as_duplicate(self):
        a, _ = comparable_pair()
        picked = pick_comparable(a, [deepcopy(a)], "Процессор")
        self.assertEqual(picked["ВсегоКандидатов"], 0)
        self.assertEqual(picked["ИсключеноДублей"], 1)

    def test_pick_group_median_excludes_address_control_candidate(self):
        # Минор statistics: медиана подбора не обходит исключение
        # адресных контролей голыми числами.
        a, b = comparable_pair(**{"a.ИдентификаторТочки": "TX_TRIAGE_SINGLE",
                                  "b.ИдентификаторТочки": "TX_TRIAGE_SINGLE"})
        b["ПризнакАдресногоКонтроля"] = True
        picked = pick_comparable(a, [b], "Процессор")
        self.assertEqual(picked["Сопоставимых"], 1)
        median = picked["МедианаГруппы"]
        self.assertFalse(median["Доступно"])
        self.assertEqual(median["ИсключеноАдресныхКонтролей"], 1)

    def test_failed_candidate_verdict_no_data_in_pick(self):
        a, b = comparable_pair()
        b["Статус"] = "Ошибка"
        b["Значение"] = None
        picked = pick_comparable(a, [b], "Процессор")
        self.assertEqual(picked["Кандидаты"][0]["Вердикт"], "НетДанных")
        self.assertEqual(picked["Сопоставимых"], 0)

    def test_input_order_preserved_newest_not_auto_chosen(self):
        a, b = comparable_pair()
        older, newer = deepcopy(b), deepcopy(b)
        older["ИдентификаторПрогона"] = "run-older"
        older["ИдентификаторИзмерения"] = build_measurement_id(
            "run-older", older["ИдентификаторТочки"])
        newer["ИдентификаторПрогона"] = "run-newer"
        newer["ИдентификаторИзмерения"] = build_measurement_id(
            "run-newer", newer["ИдентификаторТочки"])
        newer["РежимИБ"] = "Файловый"  # новейший несовместим
        picked = pick_comparable(a, [newer, older], "Процессор")
        ids = [c["ИдентификаторИзмеренияБ"] for c in picked["Кандидаты"]]
        self.assertEqual(ids[0], newer["ИдентификаторИзмерения"])
        self.assertEqual(picked["Сопоставимых"], 1)


FIXTURES_UI01 = ROOT / "benchmarks/fixtures/route-ui"


def _fixture_measurement(side):
    """Прод-форма входа UI03 из стороны фикстуры UI01.

    Измерение + паспорт по ролям из СнимокСтенда.Роли; скаляры
    ВерсияМетодики/РежимИБ/ТипСУБД - из соседнего Паспорт стороны
    (D4: BSL-помощник ЗначениеИзмерения делает тот же fallback).
    """
    measurement = deepcopy(side["Измерение"])
    snapshot = side.get("СнимокСтенда") or {}
    measurement["Паспорт"] = deepcopy(snapshot.get("Роли") or {})
    legacy = side.get("Паспорт") or {}
    for field in ("ВерсияМетодики", "РежимИБ", "ТипСУБД"):
        if measurement.get(field) is None and legacy.get(field) is not None:
            measurement[field] = legacy[field]
    return measurement


class FixtureRunTests(unittest.TestCase):
    """D1: зеркало по реальным фикстурам UI01 11-19, 21.

    Расхождение с ОжидаемыйРезультат = дефект зеркала/BSL,
    не фикстуры. Ярлыки 15/16 = НетДанных (решение ведущего, D6).
    """

    def _compare_fixture(self, name):
        data = json.loads((FIXTURES_UI01 / name).read_text(encoding="utf-8"))
        pair = data["Вход"]["ПараСравнения"]
        axis = data["Вход"].get("ОсьСравнения", "")
        result = compare_measurements(
            _fixture_measurement(pair["A"]), _fixture_measurement(pair["B"]), axis)
        return data, result

    def test_fixture11_comparable_cpu_axis(self):
        data, result = self._compare_fixture("11-compare-026-a-b.json")
        expected = data["ОжидаемыйРезультат"]
        self.assertEqual(result["Вердикт"], "Сопоставимо", result["Отличия"])
        self.assertEqual(result["Вердикт"], expected["Решение"])
        self.assertEqual(result["Изменение"]["ПроцентКБазе"],
                         expected["ОтносительнаяРазницаПроцентов"])
        self.assertEqual(result["Изменение"]["АбсолютнаяРазница"],
                         expected["АбсолютнаяРазница"])
        self.assertEqual(result["НаправлениеМетрики"], "МеньшеЛучше")
        self.assertTrue(result["ЗапретАтрибуцииФизическомуCPU"])
        self.assertTrue(any("ВидимаяМодельCPU" in t
                            for t in result["РазрешённыеОтличия"]))

    def test_fixtures12_14_only_nearby_each_reason(self):
        expectations = (
            ("12-compare-026-mean-vs-p95.json", "Статистика"),
            ("13-compare-026-different-volume.json", "объём"),
            ("14-compare-026-different-ib-mode.json", "Режим ИБ"),
        )
        for name, needle in expectations:
            with self.subTest(name=name):
                data, result = self._compare_fixture(name)
                self.assertEqual(result["Вердикт"], "ТолькоРядом")
                self.assertEqual(result["Вердикт"],
                                 data["ОжидаемыйРезультат"]["Решение"])
                self.assertIsNone(result["Изменение"]["ПроцентКБазе"])
                self.assertEqual(result["Изменение"]["Победитель"], "")
                joined = _diffs_text(result) + " ".join(result["ПричиныНетДанных"])
                self.assertIn(needle, joined)

    def test_fixture15_unconfirmed_overlap_no_data(self):
        data, result = self._compare_fixture(
            "15-compare-026-unconfirmed-parallelism.json")
        self.assertEqual(result["Вердикт"], "НетДанных")
        self.assertEqual(result["Вердикт"], data["ОжидаемыйРезультат"]["Решение"])
        self.assertTrue(any("перекрытия" in t
                            for t in result["ПричиныНетДанных"]))

    def test_fixture16_missing_methodology_no_data(self):
        _, result = self._compare_fixture(
            "16-compare-026-missing-methodology.json")
        self.assertEqual(result["Вердикт"], "НетДанных")
        self.assertTrue(any("Версия методики" in t
                            for t in result["ПричиныНетДанных"]))

    def test_fixture17_vm_unknown_cpu_zero_base(self):
        _, result = self._compare_fixture(
            "17-unknown-vm-cpu-separate-dbms.json")
        self.assertEqual(result["Вердикт"], "ТолькоРядом")
        self.assertIsNone(result["Изменение"]["ПроцентКБазе"])
        self.assertEqual(result["Изменение"]["Победитель"], "")
        self.assertEqual(result["НаправлениеМетрики"], "БольшеЛучше")
        self.assertTrue(result["ЗапретАтрибуцииФизическомуCPU"])
        self.assertIn("НулеваяБаза", _diffs_text(result))
        # Характеристики гостя на СУБД не перенесены: отличий СУБД нет
        # (обе стороны неизвестны раздельно), серверного запрета на СУБД нет.
        self.assertFalse(any(t.startswith("СУБД.") for t in result["Отличия"]))

    def test_fixture18_reimport_no_duplicates(self):
        data = json.loads((FIXTURES_UI01 / "18-reimport-package.json")
                          .read_text(encoding="utf-8"))
        package = data["Вход"]["ПакетИмпорта"]
        measurements = package["Измерения"]
        store = {}
        for _ in range(2):  # первичный импорт + повторный того же пакета
            for m in measurements:
                store[full_key(m)] = m
        self.assertEqual(len(store), 2)
        self.assertEqual(len(store),
                         data["ОжидаемыйРезультат"]["ИзмеренийПослеДвухИмпортов"])
        self.assertEqual(package["КлючПовторнойПодачиПакета"],
                         data["Вход"]["ПовторныйИмпортТогоЖеПакета"]
                         ["КлючПовторнойПодачиПакета"])

    def test_fixture19_control_only_slow_stand(self):
        data = json.loads((FIXTURES_UI01 / "19-control-only-slow-stand.json")
                          .read_text(encoding="utf-8"))
        side_a = data["Вход"]["ПараСравнения"]["A"]
        measurements = side_a["ИзмеренияМаршрута"]
        ok_values = [m for m in measurements if _is_number(m.get("Значение"))]
        failed = [m for m in measurements if not _is_number(m.get("Значение"))]
        self.assertEqual(len(failed), 1)  # неудачная попытка учтена отдельно
        group = group_median(measurements)  # пропуск не становится нулём (B08)
        self.assertFalse(group["Доступно"])
        self.assertIsNone(group["Медиана"])
        self.assertLess(group["РазмерГруппы"], group["МинимальныйРазмерГруппы"])
        self.assertEqual(len(ok_values), 1)
        empty = group_median([])
        self.assertFalse(empty["Доступно"])
        self.assertIsNone(empty["Медиана"])

    def test_fixture21_repeat_link_explicit_c_to_a(self):
        data = json.loads((FIXTURES_UI01 / "21-repeat-c-linked-to-a.json")
                          .read_text(encoding="utf-8"))
        entry = data["Вход"]
        bond = entry["СвязьПовтора"]
        link = repeat_link(entry["ИдентификаторПрогона"],
                           bond["ИсходныйИдентификаторПрогона"],
                           bond["КодОперации"], bond["ЗаявленноеИзменение"])
        self.assertEqual(link["Состояние"], "Получен")
        self.assertEqual(link["ИдентификаторИсходногоПрогона"],
                         data["ОжидаемыйРезультат"]["ИсходныйID"])
        self.assertTrue(link["ДоступнаСтрогаяПара05"])


class Strict05NotWeakenedTests(unittest.TestCase):
    def test_guest05_explicit_pair_still_strict(self):
        bundle = GUEST05.load_fixture("history-explicit-abc.json")
        runs = {r["ИдентификаторПрогона"]: r for r in bundle["Прогоны"]}
        result = GUEST05.guest_compare(
            runs["history-run-a-001"], runs["history-run-c-001"],
            "TX_SPLIT_COMMIT")
        self.assertEqual(result["Состояние"], "Сопоставимо")
        self.assertEqual(result["БазаСравнения"]["ИсходныйID"],
                         "history-run-a-001")
        # Посторонний B базой не становится и в строгом режиме 05.
        wrong = GUEST05.guest_compare(
            runs["history-run-b-001"], runs["history-run-c-001"],
            "TX_SPLIT_COMMIT")
        self.assertFalse(wrong["Сравнимо"])

    def test_pick_result_marks_strict_mode_not_applicable(self):
        a, b = comparable_pair()
        result = compare_measurements(a, b, "Процессор")
        self.assertEqual(result["СтрогийРежим05"], "Неприменимо")


class SnapshotRoleSafetyTests(unittest.TestCase):
    """T4 (поколение 22739fc1): роль без ТипСреды не роняет снимок стенда."""

    def test_role_without_env_type_from_old_json_passport(self):
        # Старый JSON-паспорт (guest full/legacy: только schemaVersion/
        # context) поля ТипСреды не несёт; роль без этого поля после
        # ЗаполнитьРольИзJSONПаспорта в цикле ЕстьДанные обязана читаться
        # как «Неизвестно», а не падать «Поле объекта не обнаружено».
        client = _empty_snapshot_role()
        del client["ТипСреды"]
        client["ВидимаяМодельCPU"] = {
            "Значение": "CPU-old", "ИсточникДанных": "Наблюдалось"}
        server = _empty_snapshot_role()
        server["ТипСреды"] = {
            "Значение": "host", "ИсточникДанных": "Наблюдалось"}
        roles = {"Клиент": client, "Сервер1С": server,
                 "СУБД": _empty_snapshot_role()}
        self.assertEqual(_characteristic(roles, "Клиент", "ТипСреды"),
                         (False, ""))
        self.assertTrue(snapshot_has_known_values(roles))
        # Остальные роли и поля целы.
        self.assertEqual(_characteristic(roles, "Сервер1С", "ТипСреды"),
                         (True, "host"))
        self.assertEqual(
            _characteristic(roles, "Клиент", "ВидимаяМодельCPU"),
            (True, "CPU-old"))

    def test_all_roles_without_env_type_and_no_known_values(self):
        roles = {}
        for name in ROLES:
            role = _empty_snapshot_role()
            del role["ТипСреды"]
            roles[name] = role
        self.assertFalse(snapshot_has_known_values(roles))
        for name in ROLES:
            self.assertEqual(_characteristic(roles, name, "ТипСреды"),
                             (False, ""))


class BslStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bsl = MODULE.read_text(encoding="utf-8")
        cls.md = MD.read_text(encoding="utf-8")

    def _code_only(self):
        lines = []
        for line in self.bsl.splitlines():
            if line.lstrip().startswith("//"):
                continue
            lines.append(line)
        return "\n".join(lines)

    def test_exported_contract_signatures(self):
        for needle in (
            "Функция ВерсияСвязей() Экспорт",
            "Функция ПолучитьИзмеренияПрогона(Знач ИдентификаторПрогона) Экспорт",
            "Функция НайтиСвязанныйКонтроль(Знач Измерение) Экспорт",
            "Функция ПолучитьСвязанныйКонтроль(Знач Измерение) Экспорт",
            "Функция НайтиПару059060(Знач ИдентификаторПрогона, Знач КодИсходнойПробы = \"\") Экспорт",
            "Функция НайтиПовторПосле(Знач ИдентификаторПрогона) Экспорт",
            "Функция ПолучитьПовторПосле(Знач ИдентификаторПовторногоПрогона) Экспорт",
            "Функция НайтиИсходнуюОперацию(Знач Измерение) Экспорт",
            "Функция СравнитьИзмерения(Знач ИзмерениеА, Знач ИзмерениеБ, Знач Ось) Экспорт",
            "Функция ПодобратьСравнимыеИзмерения(Знач ВыбранноеИзмерение, Знач Кандидаты,",
            "Знач МинимальныйРазмерГруппы = 3) Экспорт",
            "Функция РассчитатьМедиануГруппы(Знач Группа, Знач МинимальныйРазмерГруппы = 3) Экспорт",
        ):
            self.assertIn(needle, self.bsl)

    def test_no_last_run_and_no_network(self):
        self.assertNotIn("ПолучитьСводкуПоследнегоПолногоПрогона", self.bsl)
        self.assertNotIn("ПолучитьПоследнийИдентификаторПрогона", self.bsl)
        self.assertNotIn("HTTP", self.bsl)
        self.assertNotIn("ЗапросПоHTTP", self._code_only())

    def test_explicit_links_and_existing_apis_used(self):
        for needle in (
            "ИсходныйПрогонДляСравнения",
            "КодОперацииДляСравнения",
            "НамеренноеИзменение",
            "source_run_id",
            "БенчмаркРаннер.ПолучитьАдреснуюПаруФиксации",
            "БенчмаркРаннер.ПолучитьРезультатыПрогона",
            "БенчмаркХранилищеПрогонов.ПолучитьСсылкуПрогона",
            "БенчмаркХранилищеПрогонов.ПрочитатьДиагностикуГостяПрогона",
            "БенчмаркСтатистикаНагрузки.СравнитьСтупени",
            "БенчмаркЯдро.МедианаСпискаЗначений",
            "100 * Бюджет / Значение",
            # D2/D3/D6/D7/D9 маркеры решений ведущего и ревью:
            "Результат.ВидОси = \"Процессор\"",
            "ЗапретАтрибуцииФизическомуCPU",
            "ПричиныНетДанных",
            "ВидКлюча = \"Агрегат\"",
            "ПодтвержденоПерекрытие",
            "паспорт 01 без ролей",
            "РолиДляСравнения",
            "НормализоватьПрофиль",
        ):
            self.assertIn(needle, self.bsl)

    def test_strict_05_not_called_from_adapter_code(self):
        # Имя строгой функции допустимо только в комментариях; вызовов нет.
        self.assertNotIn("СформироватьСравнениеГостевыхПрогонов(",
                         self._code_only())
        self.assertNotIn("СформироватьСравнениеГостевыхПрогоновПоID(",
                         self._code_only())

    def test_states_present(self):
        for state in ("НеЗапускалось", "Недоступно", "Ошибка", "Получен",
                      "ВПределахРазброса", "СравнениеНевозможно"):
            self.assertIn(state, self.bsl)

    def test_mdo_uuid_unique_and_preset(self):
        match = re.search(r'uuid="([^"]+)"', self.md)
        self.assertIsNotNone(match)
        uuid_value = match.group(1)
        owners = []
        for path in (ROOT / "edt").rglob("*.mdo"):
            if uuid_value in path.read_text(encoding="utf-8", errors="ignore"):
                owners.append(path)
        self.assertEqual(owners, [MD])
        self.assertIn("<server>true</server>", self.md)
        self.assertIn("<externalConnection>true</externalConnection>", self.md)

    def test_module_registered_by_ui05(self):
        # UI05 зарегистрировал модуль в Configuration.mdo (прежний пин
        # «не зарегистрирован до UI05» заменён фактом регистрации).
        configuration = CONFIG_MDO.read_text(encoding="utf-8")
        self.assertIn("CommonModule.БенчмаркСвязиМаршрута", configuration)
        self.assertIn("CommonModule.БенчмаркМаршрутДиагностики", configuration)

    def test_snapshot_role_access_unwraps_key_and_value(self):
        # T4: перебор Структуры Роли даёт КлючИЗначениеСтруктуры; прямой
        # РольСтруктура[ИмяПоля] падал (677) «Поле объекта не обнаружено
        # (ТипСреды)». Роль — в .Значение, поля — только безопасно.
        code = self._code_only()
        self.assertNotIn("РольСтруктура[ИмяПоля]", code)
        self.assertNotIn("РолиПакета[ИмяРоли][ИмяПоля]", code)
        self.assertIsNotNone(re.search(
            r"Для Каждого ПараРоли Из Роли Цикл.*?"
            r"РольСтруктура\s*=\s*ПараРоли\.Значение",
            code, re.DOTALL))
        normalized = " ".join(code.split())
        self.assertIn(
            "ЗначениеПоляСтруктуры(РольСтруктура, ИмяПоля, "
            "ПустаяХарактеристикаСнимка())",
            normalized)

    def test_composite_key_and_duplicate_fields(self):
        for needle in ("КоличествоСтрокСКодом", "ПорядковыйНомерПоКоду",
                       "СобратьИдентификаторИзмерения"):
            self.assertIn(needle, self.bsl)


if __name__ == "__main__":
    unittest.main()
