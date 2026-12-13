"""Профили нагрузки и пределы эксперимента (задача 04).

Python-эталон спецификации модуля БенчмаркПрофилиНагрузки
(guest-profiles/2, контракт guest/1): чистые данные профилей, валидатор
лимитов ДО старта (все ошибки списком, без падений), снимок плана с
решёткой ключей и замороженным фактическим объёмом TX (T3), константы TX
со ссылкой на раннер (C3). Ничего не запускается: профиль — данные.

ЧЕСТНО: тест доказывает эталон, согласованность JSON-профилей, фикстуры
снимка и статические числа раннера. Живое исполнение BSL НЕ доказано
(нет платформы 1С/YAxUnit здесь); YAxUnit-модуль Тест_Гость04_Профили
сознательно НЕ создан — незарегистрированный файл ломает
test_yaxunit_safe_filter (прецедент 01/03); запрос интегратору 13
зафиксирован в отчёте автора 04.
"""

import copy
import json
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILES = ROOT / "benchmarks/profiles"
FIXTURE = ROOT / "benchmarks/fixtures/guest/profiles-snapshot-posting.json"
BSL_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркПрофилиНагрузки/Module.bsl"
RUNNER_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"
STORAGE_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"

VERSION_CONTRACT = "guest/1"
VERSION_PROFILES = "guest-profiles/2"

# C3: числа эталона обязаны совпадать с раннером (проверяется статически).
TX_RECORDS_PER_SCALE = 15
TX_RECORDS_MIN = 2
TX_SPLIT_PER_SCALE = 250
TX_SPLIT_MIN = 20
TX_BATCH_PER_SCALE = 150
TX_BATCH_MIN = 15
TX_CODES = {"TX_SPLIT_COMMIT", "TX_BATCH_COMMIT"}
ALLOWED_KEY_MODES = {"одинаковые", "независимые", "не применимо"}
ALLOWED_BUDGET_UNITS = {"мс", "нс/итер"}
UNIT_BINDINGS = {"026": "нс/итер", "DB_POINT": "мс"}  # TX_* -> "мс" (см. _norm_code)
P95_MIN_PLANNED = 20
P95_LIMIT_TEXT = ("ниже минимума P95 (guest-stats/2): только описательные "
                  "перцентили, направление недопустимо")

SNAPSHOT_KEYS = [
    "ВерсияКонтракта", "ВерсияПрофилей", "КодПрофиля", "Масштаб",
    "ЗапрошеноРаботников", "СоздаватьПараллельнуюНагрузку", "ОкноСекунд",
    "ПределЧислаЗаданийПрофиля", "ПределМасштаба", "ПределОбъёмаДанных",
    "ПределВремениСекунд", "МаксимальнаяДоляОшибок", "РежимТяжёлый",
    "ПодтвержденаИзолированнаяТестоваяИБ", "ФактическийОбъёмTXЗаписей",
    "ИсточникФактическогоОбъёмаTX", "Шаги", "ОтпечатокПолейСравнения",
    "Доступно", "Ошибки", "Причина",
]
STEP_KEYS = [
    "ИдентификаторШага", "КодОперации", "ДоляСмеси", "РежимКлючей",
    "ПаузаМс", "Бюджет", "ЕдиницаБюджета", "Масштаб",
    "ЗапрошеноРаботников", "ОбъёмДанныхЗаписей", "ЧислоПовторов",
    "ПлановоеЧислоНаблюдений", "ОграничениеВыборки",
]


def is_number(v):
    # D5: NaN/inf не числа для валидатора (как конечные числа BSL).
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(float(v)))


def is_int(v):
    return is_number(v) and float(v) == int(float(v))


def _norm_code(code):
    """D4/D5: нормализация upper/strip, как ВРег(СокрЛП(...)) в BSL."""
    return str(code).strip().upper() if code is not None else ""


def _is_tx(code):
    return _norm_code(code) in TX_CODES


def tx_volume(scale):
    """Макс(2, Цел(15*Масштаб)) — только момент формирования снимка (C3)."""
    return max(TX_RECORDS_MIN, int(TX_RECORDS_PER_SCALE * scale))


def tx_budget(code, scale):
    code = _norm_code(code)
    if code == "TX_SPLIT_COMMIT":
        return max(TX_SPLIT_MIN, TX_SPLIT_PER_SCALE * scale)
    if code == "TX_BATCH_COMMIT":
        return max(TX_BATCH_MIN, TX_BATCH_PER_SCALE * scale)
    return None


def fmt_num(v):
    if v is None:
        return ""
    if is_number(v) and float(v) == int(float(v)):
        return str(int(float(v)))
    return str(v)


def fingerprint(snap_like):
    parts = [
        snap_like["КодПрофиля"], snap_like["ВерсияПрофилей"],
        fmt_num(snap_like["Масштаб"]), fmt_num(snap_like["ЗапрошеноРаботников"]),
        "1" if snap_like["СоздаватьПараллельнуюНагрузку"] else "0",
        fmt_num(snap_like["ОкноСекунд"]),
    ]
    rows = []
    for s in snap_like["Шаги"]:
        rows.append("|".join([
            s["ИдентификаторШага"], s["КодОперации"], fmt_num(s["ДоляСмеси"]),
            s["РежимКлючей"], fmt_num(s["ПаузаМс"]), fmt_num(s["Бюджет"]),
            s["ЕдиницаБюджета"], fmt_num(s["ОбъёмДанныхЗаписей"]),
            fmt_num(s["ЧислоПовторов"]),
            fmt_num(s.get("ПлановоеЧислоНаблюдений")),
            str(s.get("ОграничениеВыборки") or ""),
        ]))
    return "|".join(parts) + "#" + ";".join(rows)


def validate_profile(p):
    """Эталон ПроверитьПрофиль: ВСЕ ошибки списком, без исключений."""
    errors = []
    if not isinstance(p, dict):
        return ["Профиль не передан или не является структурой."]
    code = p.get("КодПрофиля")
    if not isinstance(code, str) or not code.strip():
        errors.append("КодПрофиля должен быть непустой строкой.")
    if "ВерсияПрофилей" not in p:
        errors.append(f"ВерсияПрофилей не указана; требуется {VERSION_PROFILES}.")
    elif str(p["ВерсияПрофилей"]) != VERSION_PROFILES:
        errors.append("Неподдерживаемая ВерсияПрофилей.")
    if "ВерсияКонтракта" not in p:
        errors.append("ВерсияКонтракта не указана; требуется guest/1.")
    elif str(p["ВерсияКонтракта"]) != VERSION_CONTRACT:
        errors.append("Неподдерживаемая ВерсияКонтракта.")

    scale = p.get("Масштаб")
    scale_ok = is_number(scale) and scale > 0
    if not scale_ok:
        errors.append("Масштаб должен быть числом больше нуля.")
    workers = p.get("ЗапрошеноРаботников")
    workers_ok = is_int(workers) and workers >= 1
    if not workers_ok:
        errors.append("ЗапрошеноРаботников должно быть целым числом не меньше одного.")
    parallel = p.get("СоздаватьПараллельнуюНагрузку")
    if not isinstance(parallel, bool):
        errors.append("СоздаватьПараллельнуюНагрузку должно быть явно указано (Истина/Ложь).")
    elif parallel is False and workers_ok and workers != 1:
        errors.append("СоздаватьПараллельнуюНагрузку = Ложь, но ЗапрошеноРаботников <> 1:")
        errors[-1] = errors[-1] + " одиночный запуск не создаёт параллельную нагрузку."
    if _norm_code(code) == "GUEST-FAST-SINGLE" and parallel is True:
        errors.append("Профиль guest-fast-single не должен создавать параллельную нагрузку.")

    window = p.get("ОкноСекунд")
    window_ok = is_number(window) and window > 0
    if not window_ok:
        errors.append("ОкноСекунд не задано или не больше нуля: единое окно обязательно.")
    time_limit = p.get("ПределВремениСекунд")
    if not is_number(time_limit) or time_limit <= 0:
        errors.append("ПределВремениСекунд должен быть числом больше нуля.")
    elif window_ok and window > time_limit:
        errors.append("ОкноСекунд превышает ПределВремениСекунд.")

    job_limit = p.get("ПределЧислаЗаданийПрофиля")
    if not is_int(job_limit) or job_limit < 1:
        errors.append("ПределЧислаЗаданийПрофиля должен быть целым числом не меньше одного.")
    elif workers_ok and workers > job_limit:
        errors.append("ЗапрошеноРаботников превышает ПределЧислаЗаданийПрофиля.")

    scale_limit = p.get("ПределМасштаба")
    if not is_number(scale_limit) or scale_limit <= 0:
        errors.append("ПределМасштаба должен быть числом больше нуля.")
    elif scale_ok and scale > scale_limit:
        errors.append("Масштаб превышает ПределМасштаба (объём данных выше предела профиля).")

    data_limit = p.get("ПределОбъёмаДанных")
    if not is_number(data_limit) or data_limit <= 0:
        errors.append("ПределОбъёмаДанных должен быть числом больше нуля.")

    err_share = p.get("МаксимальнаяДоляОшибок")
    if not is_number(err_share) or not (0 <= err_share <= 1):
        errors.append("МаксимальнаяДоляОшибок должна быть числом в диапазоне [0, 1].")

    heavy = p.get("РежимТяжёлый")
    confirmed = p.get("ПодтвержденаИзолированнаяТестоваяИБ")
    if not isinstance(heavy, bool):
        errors.append("РежимТяжёлый должно быть явно указано.")
    if not isinstance(confirmed, bool):
        errors.append("ПодтвержденаИзолированнаяТестоваяИБ должно быть явно указано.")
    if heavy is True and confirmed is not True:
        errors.append("Тяжёлый режим требует подтверждения изолированной тестовой ИБ.")

    ops = p.get("Операции")
    has_tx = False
    if not isinstance(ops, list) or not ops:
        errors.append("Операции не заданы или пусты.")
    else:
        total_share = 0.0
        seen = set()
        for i, op in enumerate(ops, 1):
            if not isinstance(op, dict):
                errors.append(f"Операция №{i} не является структурой.")
                continue
            op_code = op.get("КодОперации")
            if not isinstance(op_code, str) or not op_code.strip():
                errors.append(f"Операция №{i}: КодОперации должен быть непустой строкой.")
            share = op.get("ДоляСмеси")
            if not is_number(share) or share <= 0:
                errors.append(f"Операция {op_code}: ДоляСмеси должна быть больше нуля.")
            else:
                total_share += share
            pause = op.get("ПаузаМс")
            if pause is not None and (not is_number(pause) or pause < 0):
                errors.append(f"Операция {op_code}: ПаузаМс не должна быть отрицательной.")
            elif is_number(pause) and pause >= 0 and window_ok and pause > window * 1000:
                errors.append(f"Операция {op_code}: ПаузаМс превышает ОкноСекунд*1000"
                              " (пауза длиннее всего окна).")
            mode_raw = op.get("РежимКлючей")
            mode = str(mode_raw).strip() if mode_raw is not None else ""
            if mode.lower() not in ALLOWED_KEY_MODES:
                errors.append(f"Операция {op_code}: недопустимый РежимКлючей"
                              " (допустимы «одинаковые», «независимые»,"
                              " «не применимо»); пустое значение не допускается.")
            repeats = op.get("ЧислоПовторов", None)
            if "ЧислоПовторов" not in op:
                errors.append(f"Операция {op_code}: ЧислоПовторов обязательно"
                              " (целое не меньше одного).")
            elif not is_int(repeats) or repeats < 1:
                errors.append(f"Операция {op_code}: ЧислоПовторов должно быть"
                              " целым числом не меньше одного.")
            unit_raw = op.get("ЕдиницаБюджета")
            unit = str(unit_raw).strip().lower() if unit_raw is not None else ""
            if unit not in ALLOWED_BUDGET_UNITS:
                errors.append(f"Операция {op_code}: ЕдиницаБюджета обязательна"
                              " из whitelist {мс, нс/итер}.")
            norm = _norm_code(op_code)
            required_unit = UNIT_BINDINGS.get(norm, "мс" if norm in TX_CODES else None)
            if required_unit is not None and unit in ALLOWED_BUDGET_UNITS \
                    and unit != required_unit:
                errors.append(f"Операция {op_code}: ЕдиницаБюджета должна быть"
                              f" «{required_unit}».")
            # D3/ревью п.3 эталона: дубли детектятся нормализованно (upper кода,
            # lower режима) — зеркально D4; BSL сравнивает напрямую (граница
            # платформенной семантики, в отчёте фиксируется отдельно).
            key = (_norm_code(op_code), mode.strip().lower())
            if key in seen:
                errors.append(f"Дублирующаяся операция: {op_code}.")
            seen.add(key)
            if _is_tx(op_code):
                has_tx = True  # бюджет TX выводится из констант C3, поле в профиле не требуется
            else:
                budget = op.get("Бюджет", op.get("БюджетМс"))
                if not is_number(budget) or budget <= 0:
                    errors.append(f"Операция {op_code}: Бюджет должен быть больше нуля.")
        if total_share and abs(total_share - 1) > 1e-6:
            errors.append("Сумма ДоляСмеси операций должна равняться единице.")
    if has_tx and scale_ok and is_number(data_limit) and data_limit > 0:
        if tx_volume(scale) > data_limit:
            errors.append("Фактический объём TX превышает ПределОбъёмаДанных.")
    return errors


def build_snapshot(p):
    """Эталон СформироватьСнимокПлана: невалидный профиль — без шагов."""
    errors = validate_profile(p)
    snap = {
        "ВерсияКонтракта": VERSION_CONTRACT,
        "ВерсияПрофилей": VERSION_PROFILES,
        "Ошибки": errors,
        "Причина": "; ".join(errors),
    }
    if errors:
        snap.update({"Доступно": False, "Шаги": [],
                     "ФактическийОбъёмTXЗаписей": None,
                     "ИсточникФактическогоОбъёмаTX": "",
                     "ОтпечатокПолейСравнения": None})
        return snap
    scale, workers = p["Масштаб"], p["ЗапрошеноРаботников"]
    volume = tx_volume(scale)
    has_tx = any(_is_tx(op["КодОперации"]) for op in p["Операции"])
    steps = []
    for n, op in enumerate(p["Операции"], 1):
        step = {
            "ИдентификаторШага": f"S{n:02d}:{op['КодОперации']}:{op.get('РежимКлючей', '')}",
            "КодОперации": op["КодОперации"],
            "ДоляСмеси": op["ДоляСмеси"],
            "РежимКлючей": op.get("РежимКлючей", ""),
            "ПаузаМс": op.get("ПаузаМс", 0),
            "Масштаб": scale,
            "ЗапрошеноРаботников": workers,
        }
        if _is_tx(op["КодОперации"]):
            step.update({"Бюджет": tx_budget(op["КодОперации"], scale),
                         "ЕдиницаБюджета": op.get("ЕдиницаБюджета"),
                         "ОбъёмДанныхЗаписей": volume})
        else:
            step.update({"Бюджет": op.get("Бюджет", op.get("БюджетМс")),
                         "ЕдиницаБюджета": op.get("ЕдиницаБюджета"),
                         "ОбъёмДанныхЗаписей": None})
        # D1: повторы обязательны (проверено валидатором) — копируем как есть.
        repeats = op["ЧислоПовторов"]
        planned = int(repeats) * int(workers)
        step["ЧислоПовторов"] = repeats
        step["ПлановоеЧислоНаблюдений"] = planned
        step["ОграничениеВыборки"] = P95_LIMIT_TEXT if planned < P95_MIN_PLANNED else ""
        steps.append(step)
    snap.update({
        "КодПрофиля": p["КодПрофиля"],
        "Масштаб": scale,
        "ЗапрошеноРаботников": workers,
        "СоздаватьПараллельнуюНагрузку": p["СоздаватьПараллельнуюНагрузку"],
        "ОкноСекунд": p["ОкноСекунд"],
        "ПределЧислаЗаданийПрофиля": p["ПределЧислаЗаданийПрофиля"],
        "ПределМасштаба": p["ПределМасштаба"],
        "ПределОбъёмаДанных": p["ПределОбъёмаДанных"],
        "ПределВремениСекунд": p["ПределВремениСекунд"],
        "МаксимальнаяДоляОшибок": p["МаксимальнаяДоляОшибок"],
        "РежимТяжёлый": p["РежимТяжёлый"],
        "ПодтвержденаИзолированнаяТестоваяИБ": p["ПодтвержденаИзолированнаяТестоваяИБ"],
        "ФактическийОбъёмTXЗаписей": volume if has_tx else None,
        "ИсточникФактическогоОбъёмаTX": (
            "work_records точки плана A, заморожен в снимке" if has_tx else ""),
        "Шаги": steps,
        "Доступно": True,
    })
    snap["ОтпечатокПолейСравнения"] = fingerprint(snap)
    return snap


def plan_from_snapshot(snap):
    """Эталон ПланИзСнимка (T3): объёмы НЕ пересчитываются, только читаются."""
    errors = []
    if not isinstance(snap, dict):
        return {"Доступно": False,
                "Ошибки": ["Снимок не передан или не является структурой."],
                "Шаги": [], "ФактическийОбъёмTXЗаписей": None}
    if str(snap.get("ВерсияПрофилей")) != VERSION_PROFILES:
        errors.append("Снимок: неподдерживаемая ВерсияПрофилей.")
    steps = snap.get("Шаги") or []
    if not isinstance(steps, list) or not steps:
        errors.append("Снимок: шаги отсутствуют.")
        steps = []
    volume = snap.get("ФактическийОбъёмTXЗаписей")
    for step in steps:
        if not isinstance(step, dict):
            errors.append("Снимок: шаг не является структурой.")
            continue
        if _is_tx(step.get("КодОперации")):
            if not is_number(volume) or volume <= 0:
                errors.append("Снимок: ФактическийОбъёмTXЗаписей отсутствует;"
                              " пересчёт по формуле запрещён (work_records плана A).")
            elif step.get("ОбъёмДанныхЗаписей") != volume:
                errors.append("Снимок: ОбъёмДанныхЗаписей шага не совпадает"
                              " с ФактическийОбъёмTXЗаписей.")
    # Низкое (ревью): пересчёт отпечатка и сверка с сохранённым.
    # Fail-closed: отсутствие/пустой отпечаток — недоступен, а не пропуск.
    stored_fp = snap.get("ОтпечатокПолейСравнения")
    if stored_fp is None or (isinstance(stored_fp, str) and not stored_fp.strip()):
        errors.append("Снимок: ОтпечатокПолейСравнения отсутствует или пуст"
                      " (fail-closed: проверка отпечатка обязательна).")
    elif steps and all(isinstance(s, dict) for s in steps):
        try:
            recomputed = fingerprint({
                "КодПрофиля": snap.get("КодПрофиля", ""),
                "ВерсияПрофилей": snap.get("ВерсияПрофилей", ""),
                "Масштаб": snap.get("Масштаб"),
                "ЗапрошеноРаботников": snap.get("ЗапрошеноРаботников"),
                "СоздаватьПараллельнуюНагрузку":
                    snap.get("СоздаватьПараллельнуюНагрузку"),
                "ОкноСекунд": snap.get("ОкноСекунд"),
                "Шаги": [{**{k: s.get(k) for k in STEP_KEYS}} for s in steps],
            })
        except Exception:
            recomputed = None
        if recomputed != stored_fp:
            errors.append("Снимок: ОтпечатокПолейСравнения не совпадает"
                          " с пересчитанным по шагам (шаги или отпечаток изменены).")
    return {
        "Доступно": not errors,
        "Ошибки": errors,
        "Причина": "; ".join(errors),
        "Шаги": copy.deepcopy(steps),
        "ФактическийОбъёмTXЗаписей": volume,
        "ОтпечатокПолейСравнения": snap.get("ОтпечатокПолейСравнения"),
        "КодПрофиля": snap.get("КодПрофиля"),
    }


def load_profile(name):
    return json.loads((PROFILES / name).read_text(encoding="utf-8"))


def mutated(profile, **changes):
    p = copy.deepcopy(profile)
    p.update(changes)
    return p


class Guest04ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.fast = load_profile("guest-fast-single.json")
        self.posting = load_profile("guest-posting.json")
        self.mixed = load_profile("guest-mixed.json")

    def test_fast_and_light_posting_profiles_are_valid(self):
        self.assertEqual(validate_profile(self.fast), [])
        self.assertEqual(validate_profile(self.posting), [])

    def test_validator_rejects_five_kinds_of_bad_limits_not_crash(self):
        cases = [
            # отрицательный/нулевой масштаб
            (mutated(self.posting, Масштаб=0), "Масштаб должен"),
            (mutated(self.posting, Масштаб=-2), "Масштаб должен"),
            # работников больше предела числа заданий профиля
            (mutated(self.posting, ЗапрошеноРаботников=99), "ПределЧислаЗаданийПрофиля"),
            # масштаб больше предела (объём данных)
            (mutated(self.posting, Масштаб=99), "ПределМасштаба"),
            # бюджет операции неположителен
            (mutated(self.mixed, ПодтвержденаИзолированнаяТестоваяИБ=True,
                     Операции=[{**op, "Бюджет": 0} if op["КодОперации"] == "DB_POINT" else op
                               for op in self.mixed["Операции"]]), "Бюджет должен"),
            # отсутствие окна
            (mutated(self.posting, ОкноСекунд=0), "ОкноСекунд не задано"),
            # объём TX выше предела объёма данных при допустимом масштабе
            (mutated(self.posting, Масштаб=4, ПределОбъёмаДанных=10), "ПределОбъёмаДанных"),
            # отрицательная пауза и сумма долей != 1
            (mutated(self.posting, Операции=[
                {**op, "ПаузаМс": -5} if i == 0 else op
                for i, op in enumerate(self.posting["Операции"])]), "ПаузаМс"),
        ]
        for prof, marker in cases:
            with self.subTest(marker=marker):
                errors = validate_profile(prof)  # не падение — список
                self.assertTrue(errors)
                self.assertTrue(any(marker in e for e in errors), errors)
                snap = build_snapshot(prof)
                self.assertFalse(snap["Доступно"])
                self.assertEqual(snap["Шаги"], [])

    def test_validator_collects_all_errors_at_once(self):
        bad = mutated(self.posting, Масштаб=0, ОкноСекунд=0,
                      ЗапрошеноРаботников=0, ПределМасштаба=0)
        errors = validate_profile(bad)
        self.assertGreaterEqual(len(errors), 4)
        joined = " ".join(errors)
        for marker in ("Масштаб", "ОкноСекунд", "ЗапрошеноРаботников", "ПределМасштаба"):
            self.assertIn(marker, joined)

    def test_fast_single_never_creates_parallel_load(self):
        self.assertIs(self.fast["СоздаватьПараллельнуюНагрузку"], False)
        self.assertEqual(self.fast["ЗапрошеноРаботников"], 1)
        snap = build_snapshot(self.fast)
        self.assertTrue(snap["Доступно"])
        self.assertTrue(all(s["ЗапрошеноРаботников"] == 1 for s in snap["Шаги"]))
        # явный запрет: быстрый код с параллелью или несколько работников без неё
        bad1 = mutated(self.fast, СоздаватьПараллельнуюНагрузку=True)
        self.assertTrue(any("guest-fast-single" in e for e in validate_profile(bad1)))
        bad2 = mutated(self.posting, СоздаватьПараллельнуюНагрузку=False)
        self.assertTrue(any("параллельную" in e for e in validate_profile(bad2)))

    def test_heavy_without_isolated_ib_confirmation_rejected(self):
        # смешанный профиль как файл: тяжёлый, подтверждение выключено
        self.assertIs(self.mixed["РежимТяжёлый"], True)
        self.assertIs(self.mixed["ПодтвержденаИзолированнаяТестоваяИБ"], False)
        errors = validate_profile(self.mixed)
        self.assertTrue(any("изолированной тестовой ИБ" in e for e in errors))
        self.assertFalse(build_snapshot(self.mixed)["Доступно"])
        # явное подтверждение включает снимок (отдельный выбор оператора)
        ok = mutated(self.mixed, ПодтвержденаИзолированнаяТестоваяИБ=True)
        self.assertEqual(validate_profile(ok), [])
        self.assertTrue(build_snapshot(ok)["Доступно"])
        # лёгкий профиль без подтверждения допустим
        light = mutated(self.posting, ПодтвержденаИзолированнаяТестоваяИБ=False)
        self.assertEqual(validate_profile(light), [])


class Guest04ReviewRegressionTests(unittest.TestCase):
    """Регрессии независимого ревью (D1–D6, п.8): пробы ревьюера дословно."""

    def setUp(self):
        self.fast = load_profile("guest-fast-single.json")
        self.posting = load_profile("guest-posting.json")
        self.mixed = load_profile("guest-mixed.json")

    def _with_op(self, profile, index, **changes):
        p = copy.deepcopy(profile)
        op = dict(p["Операции"][index])
        for k, v in changes.items():
            if v is _DELETE:
                op.pop(k, None)
            else:
                op[k] = v
        p["Операции"][index] = op
        return p

    def test_d1_repeats_required_integer_at_least_one(self):
        for bad in (0, -5, "abc", 2.5, None, True):
            with self.subTest(ЧислоПовторов=bad):
                errors = validate_profile(self._with_op(self.posting, 0, ЧислоПовторов=bad))
                self.assertTrue(any("ЧислоПовторов" in e for e in errors), errors)
        with self.subTest(ЧислоПовторов="отсутствует"):
            errors = validate_profile(self._with_op(self.posting, 0, ЧислоПовторов=_DELETE))
            self.assertTrue(any("ЧислоПовторов обязательно" in e for e in errors), errors)
            self.assertFalse(build_snapshot(
                self._with_op(self.posting, 0, ЧислоПовторов=_DELETE))["Доступно"])

    def test_d2_budget_unit_whitelist_and_code_bindings(self):
        # проба ревьюера: 026 с «мг» отклоняется
        errors = validate_profile(self._with_op(self.fast, 0, ЕдиницаБюджета="мг"))
        self.assertTrue(any("ЕдиницаБюджета" in e for e in errors), errors)
        # привязки: 026->нс/итер, TX->мс, DB_POINT->мс
        cases = [
            (self.fast, 0, "мс"),                                  # 026 не мс
            (self.posting, 0, "нс/итер"),                          # TX не нс/итер
            (mutated(self.mixed, ПодтвержденаИзолированнаяТестоваяИБ=True), 1, "нс/итер"),  # DB_POINT
        ]
        for prof, idx, unit in cases:
            with self.subTest(unit=unit, code=prof["Операции"][idx]["КодОперации"]):
                errors = validate_profile(self._with_op(prof, idx, ЕдиницаБюджета=unit))
                self.assertTrue(any("ЕдиницаБюджета должна быть" in e for e in errors), errors)
        for bad_unit in ("", "   ", None, _DELETE):
            with self.subTest(ЕдиницаБюджета=bad_unit):
                errors = validate_profile(
                    self._with_op(self.posting, 0, ЕдиницаБюджета=bad_unit))
                self.assertTrue(any("whitelist" in e for e in errors), errors)

    def test_d3_key_mode_required_nonempty_case_insensitive(self):
        # "" у TX-операции -> ошибка; отсутствие поля -> ошибка
        for changes in ({"РежимКлючей": ""}, {"РежимКлючей": _DELETE}, {"РежимКлючей": "  "}):
            with self.subTest(changes=changes):
                errors = validate_profile(self._with_op(self.posting, 0, **changes))
                self.assertTrue(any("РежимКлючей" in e for e in errors), errors)
        # "Одинаковые" проходит как одинаковые (case-insensitive, как BSL ВРег)
        ok = self._with_op(self.posting, 0, РежимКлючей="Одинаковые")
        self.assertEqual(validate_profile(ok), [])

    def test_d4_d5_normalization_and_finite(self):
        # проба ревьюера: нижний регистр TX + бюджет 999 -> выводится 250/объём 15
        p = self._with_op(self.posting, 0, КодОперации="tx_split_commit", Бюджет=999)
        self.assertEqual(validate_profile(p), [])
        snap = build_snapshot(p)
        step = snap["Шаги"][0]
        self.assertEqual(step["Бюджет"], 250)
        self.assertEqual(step["ОбъёмДанныхЗаписей"], 15)
        self.assertEqual(snap["ФактическийОбъёмTXЗаписей"], 15)
        # проба ревьюера: верхний регистр кода быстрого профиля + параллель
        bad = mutated(self.fast, КодПрофиля="GUEST-FAST-SINGLE",
                      СоздаватьПараллельнуюНагрузку=True)
        self.assertTrue(any("guest-fast-single" in e for e in validate_profile(bad)))
        # КодПрофиля=123 отклоняется
        errors = validate_profile(mutated(self.posting, КодПрофиля=123))
        self.assertTrue(any("КодПрофиля должен быть непустой строкой" in e for e in errors))
        # NaN/inf не проходят как числа
        for field, val in (("Масштаб", float("nan")), ("ОкноСекунд", float("inf")),
                           ("МаксимальнаяДоляОшибок", float("nan"))):
            with self.subTest(field=field, val=val):
                errors = validate_profile(mutated(self.posting, **{field: val}))
                self.assertTrue(errors)

    def test_d6_pause_longer_than_window_rejected(self):
        # проба ревьюера: пауза 100000 при окне 60
        errors = validate_profile(self._with_op(self.posting, 0, ПаузаМс=100000))
        self.assertTrue(any("ПаузаМс превышает ОкноСекунд*1000" in e for e in errors), errors)
        ok = self._with_op(self.posting, 0, ПаузаМс=60000)  # ровно окно*1000 — допустимо
        self.assertEqual(validate_profile(ok), [])

    def test_p8_planned_observations_and_p95_limit_shown(self):
        snap = build_snapshot(self.posting)  # повторы 3 × работники 2 = 6 < 20
        for step in snap["Шаги"]:
            self.assertEqual(step["ПлановоеЧислоНаблюдений"], 6)
            self.assertEqual(step["ОграничениеВыборки"], P95_LIMIT_TEXT)
        fast = build_snapshot(self.fast)  # 7 × 1 = 7 < 20
        self.assertEqual(fast["Шаги"][0]["ПлановоеЧислоНаблюдений"], 7)
        self.assertEqual(fast["Шаги"][0]["ОграничениеВыборки"], P95_LIMIT_TEXT)
        mixed = build_snapshot(mutated(self.mixed, ПодтвержденаИзолированнаяТестоваяИБ=True))
        by_code = {s["КодОперации"]: s for s in mixed["Шаги"]}
        self.assertEqual(by_code["026"]["ПлановоеЧислоНаблюдений"], 28)  # 7×4 >= 20
        self.assertEqual(by_code["026"]["ОграничениеВыборки"], "")
        self.assertEqual(by_code["DB_POINT"]["ПлановоеЧислоНаблюдений"], 4)  # 1×4 < 20
        self.assertEqual(by_code["DB_POINT"]["ОграничениеВыборки"], P95_LIMIT_TEXT)

    def test_missing_fingerprint_fail_closed_reviewer_probe(self):
        # Проба ревьюера: удалён отпечаток + бюджеты=1 -> план НЕдоступен.
        snap = build_snapshot(self.posting)
        del snap["ОтпечатокПолейСравнения"]
        for step in snap["Шаги"]:
            step["Бюджет"] = 1
        plan = plan_from_snapshot(snap)
        self.assertFalse(plan["Доступно"])
        self.assertTrue(any("ОтпечатокПолейСравнения отсутствует" in e
                            for e in plan["Ошибки"]), plan["Ошибки"])
        empty = build_snapshot(self.posting)
        empty["ОтпечатокПолейСравнения"] = ""
        self.assertFalse(plan_from_snapshot(empty)["Доступно"])

    def test_old_version1_snapshot_rejected(self):
        snap = build_snapshot(self.posting)
        snap["ВерсияПрофилей"] = "guest-profiles/1"  # негативный тест истории /1
        plan = plan_from_snapshot(snap)
        self.assertFalse(plan["Доступно"])
        self.assertTrue(any("неподдерживаемая ВерсияПрофилей" in e for e in plan["Ошибки"]))

    def test_numeric_op_code_rejected_without_crash(self):
        p = self._with_op(self.posting, 0, КодОперации=123)
        errors = validate_profile(p)  # без падения
        self.assertTrue(any("КодОперации должен быть непустой строкой" in e for e in errors),
                        errors)
        snap = build_snapshot(p)  # join с int не должен ронять
        self.assertFalse(snap["Доступно"])

    def test_duplicate_detection_normalized_in_etalon(self):
        # Эталон (D4-логика): код upper/strip, режим lower. Граница: BSL
        # сравнивает напрямую — платформенная семантика дублей не верифицирована.
        p = copy.deepcopy(self.posting)
        p["Операции"][2]["КодОперации"] = "tx_split_commit"
        p["Операции"][2]["РежимКлючей"] = "ОДИНАКОВЫЕ"
        errors = validate_profile(p)
        self.assertTrue(any("Дублирующаяся операция" in e for e in errors), errors)

    def test_fingerprint_tamper_makes_snapshot_unavailable(self):
        snap = build_snapshot(self.posting)
        tampered = copy.deepcopy(snap)
        tampered["Шаги"][0]["ОбъёмДанныхЗаписей"] = 999  # проба ревьюера: старый отпечаток
        plan = plan_from_snapshot(tampered)
        self.assertFalse(plan["Доступно"])
        self.assertTrue(any("ОтпечатокПолейСравнения не совпадает" in e for e in plan["Ошибки"]))
        # согласованная подмена объёма в шаге и сверху тоже ловится отпечатком
        both = copy.deepcopy(snap)
        for s in both["Шаги"]:
            if s["КодОперации"] in TX_CODES:
                s["ОбъёмДанныхЗаписей"] = 999
        both["ФактическийОбъёмTXЗаписей"] = 999
        self.assertFalse(plan_from_snapshot(both)["Доступно"])


class _DeleteMarker:
    pass


_DELETE = _DeleteMarker()


class Guest04ScaleParallelismTests(unittest.TestCase):
    def setUp(self):
        self.posting = load_profile("guest-posting.json")

    def test_scale_and_parallelism_are_independent_parameters(self):
        # равный масштаб, разный параллелизм: шаги различны, объём TX равен
        a = build_snapshot(mutated(self.posting, ЗапрошеноРаботников=2))
        b = build_snapshot(mutated(self.posting, ЗапрошеноРаботников=4))
        self.assertTrue(a["Доступно"] and b["Доступно"])
        self.assertEqual(a["ФактическийОбъёмTXЗаписей"], b["ФактическийОбъёмTXЗаписей"])
        self.assertNotEqual(a["Шаги"], b["Шаги"])
        self.assertNotEqual(a["ОтпечатокПолейСравнения"], b["ОтпечатокПолейСравнения"])
        # равный параллелизм, разный масштаб: объём и бюджеты TX различны
        c = build_snapshot(mutated(self.posting, Масштаб=2))
        self.assertEqual(c["ФактическийОбъёмTXЗаписей"], 30)
        split = [s for s in c["Шаги"] if s["КодОперации"] == "TX_SPLIT_COMMIT"][0]
        self.assertEqual(split["Бюджет"], 500)  # Макс(20, 250*2)
        self.assertNotEqual(a["Шаги"], c["Шаги"])
        # масштаб 1 при 4 работниках — допустимо: масштаб НЕ равен числу работников/сеансов
        mixed = load_profile("guest-mixed.json")
        m = build_snapshot(mutated(mixed, ПодтвержденаИзолированнаяТестоваяИБ=True))
        self.assertEqual((m["Масштаб"], m["ЗапрошеноРаботников"]), (1, 4))


class Guest04SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.posting = load_profile("guest-posting.json")

    def test_snapshot_reproducibility_roundtrip(self):
        snap = build_snapshot(self.posting)
        self.assertTrue(snap["Доступно"])
        plan1 = plan_from_snapshot(snap)
        plan2 = plan_from_snapshot(copy.deepcopy(snap))
        self.assertTrue(plan1["Доступно"])
        self.assertEqual(plan1["Шаги"], plan2["Шаги"])
        self.assertEqual(plan1["Шаги"], snap["Шаги"])
        self.assertEqual(plan1["ОтпечатокПолейСравнения"],
                         snap["ОтпечатокПолейСравнения"])
        # перестройка из того же профиля даёт тот же снимок/план детерминированно
        self.assertEqual(build_snapshot(self.posting), snap)

    def test_saved_fixture_matches_rebuilt_snapshot(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        rebuilt = build_snapshot(mutated(self.posting, Масштаб=2))
        self.assertEqual(fixture, rebuilt)

    def test_t3_saved_volume_survives_formula_change(self):
        snap = build_snapshot(mutated(self.posting, Масштаб=2))
        self.assertEqual(snap["ФактическийОбъёмTXЗаписей"], 30)  # work_records A
        global TX_RECORDS_PER_SCALE
        old = TX_RECORDS_PER_SCALE
        try:
            TX_RECORDS_PER_SCALE = 1000  # «формула объёма» изменилась после снимка
            plan = plan_from_snapshot(snap)
            self.assertTrue(plan["Доступно"])
            self.assertEqual(plan["ФактическийОбъёмTXЗаписей"], 30)
            self.assertTrue(all(s["ОбъёмДанныхЗаписей"] == 30
                                for s in plan["Шаги"] if s["КодОперации"] in TX_CODES))
            # а свежий снимок по новой формуле дал бы другое — и это видно, не молчит
            fresh = build_snapshot(mutated(self.posting, Масштаб=2))
            self.assertNotEqual(fresh["ФактическийОбъёмTXЗаписей"], 30)
        finally:
            TX_RECORDS_PER_SCALE = old

    def test_t3_missing_saved_volume_is_error_not_recalculation(self):
        snap = build_snapshot(self.posting)
        del snap["ФактическийОбъёмTXЗаписей"]
        plan = plan_from_snapshot(snap)
        self.assertFalse(plan["Доступно"])
        self.assertTrue(any("пересчёт по формуле запрещён" in e for e in plan["Ошибки"]))

    def test_snapshot_key_registry_is_closed(self):
        snap = build_snapshot(self.posting)
        self.assertLessEqual(set(snap), set(SNAPSHOT_KEYS))
        for step in snap["Шаги"]:
            self.assertLessEqual(set(step), set(STEP_KEYS))
        self.assertEqual(snap["ВерсияКонтракта"], "guest/1")
        self.assertEqual(snap["ВерсияПрофилей"], "guest-profiles/2")


class Guest04StaticContractTests(unittest.TestCase):
    def test_tx_numbers_match_runner_and_storage_statically(self):
        runner = RUNNER_PATH.read_text(encoding="utf-8")
        storage = STORAGE_PATH.read_text(encoding="utf-8")
        bsl = BSL_PATH.read_text(encoding="utf-8")
        # раннер: объём и бюджеты адресной пары
        self.assertIn("Макс(2, Цел(15 * Масштаб))", runner)
        self.assertIn("Макс(20, 250 * Масштаб)", runner)
        self.assertIn("Макс(15, 150 * Масштаб)", runner)
        # хранилище: тот же объём пишется в work_records точки плана
        self.assertIn("Макс(2, Цел(15 * Масштаб))", storage)
        self.assertIn("work_records=", storage)
        # модуль 04: константы с явной ссылкой на владельца-раннер (C3)
        for marker in ('"ЗаписейНаЕдиницуМасштаба", 15', '"МинимумЗаписейTX", 2',
                       '"БюджетSplitНаЕдиницуМасштабаМс", 250',
                       '"МинимумБюджетаSplitМс", 20',
                       '"БюджетBatchНаЕдиницуМасштабаМс", 150',
                       '"МинимумБюджетаBatchМс", 15', '"ВладелецЧисел", "БенчмаркРаннер"'):
            self.assertIn(marker, bsl)

    def test_bsl_declares_versions_guarantees_and_no_launch(self):
        src = BSL_PATH.read_text(encoding="utf-8")
        self.assertIn('Возврат "guest/1"', src)
        self.assertIn('Возврат "guest-profiles/2"', src)
        for marker in ("Функция ПолучитьПрофиль", "Функция ПроверитьПрофиль",
                       "Функция СформироватьСнимокПлана", "Функция ПланИзСнимка",
                       "Функция РеестрКлючейСнимка", "Функция КонстантыTX",
                       "guest-fast-single", "guest-posting", "guest-mixed",
                       "ФактическийОбъёмTXЗаписей", "work_records точки плана A",
                       "СоздаватьПараллельнуюНагрузку = Ложь",
                       "Тяжёлый режим требует подтверждения изолированной тестовой ИБ",
                       # D/D6/п.8/п.3 ревью — маркеры обеих реализаций в шапке/коде
                       "ЧислоПовторов обязательно", "whitelist {мс, нс/итер}",
                       "ЕдиницаБюджета должна быть", "ПаузаМс превышает ОкноСекунд*1000",
                       "ПлановоеЧислоНаблюдений", "ОграничениеВыборки",
                       "ниже минимума P95 (guest-stats/2)",
                       "аттестация оператора, НЕ верификация",
                       "ОпределитьРежимИБ", "паспорт 01",
                       "ОтпечатокПолейСравнения не совпадает"):
            self.assertIn(marker, src)
        # захват «масштаб = сеансы» недопустим ни в тексте модуля
        self.assertNotIn("Масштаб = ЗапрошеноРаботников", src)
        # профиль сам ничего не запускает: нет вызовов фоновых заданий/исполнителя
        self.assertNotIn("ФоновыеЗадания", src)
        self.assertNotIn("БенчмаркИсполнительНагрузки", src)

    def test_core_helpers_delegated_no_local_copies(self):
        # simplify-миграция: тела ПолеСтруктуры/ЭтоЧисло/ЭтоЦелоеЧисло живут
        # только в БенчмаркЯдро (экспорты ЗначениеПоляСтруктуры/ЭтоЧисло/
        # ЭтоЦелоеЧисло); локальных определений и голых вызовов быть не
        # должно, каждый прежний вызов обязан делегировать в Ядро.
        # СоединитьСтроки НЕ мигрирует: это локальная платформенная тема
        # (СтрСоединить), определение и вызовы остаются как были.
        src = BSL_PATH.read_text(encoding="utf-8")
        for marker in ("Функция ПолеСтруктуры(", "Функция ЭтоЧисло(",
                       "Функция ЭтоЦелоеЧисло("):
            self.assertNotIn(marker, src, marker)
        for fn, expected in (("ЗначениеПоляСтруктуры", 74), ("ЭтоЧисло", 14),
                             ("ЭтоЦелоеЧисло", 3)):
            self.assertEqual(
                src.count(f"БенчмаркЯдро.{fn}("), expected, fn)
        for bare in ("ПолеСтруктуры", "ЭтоЧисло", "ЭтоЦелоеЧисло"):
            self.assertIsNone(
                re.search(r"(?<![\w.])" + bare + r"\s*\(", src), bare)
        self.assertIn("Функция СоединитьСтроки(", src)
        self.assertNotIn("БенчмаркЯдро.СоединитьСтроки(", src)

    def test_no_abs_call_validate_clean_idiom(self):
        # Регрессия validate-11qa (б): «Абс» побайтно было корректным
        # кириллическим U+0410 U+0431 U+0441, но EDT этой сборки функцию
        # «Абс» не определяет (единственная empty-checkId находка модуля
        # 04). Замена на идиом принятого модуля 02 — Макс(x, -x) —
        # семантически тождественна и validate-чиста.
        src = BSL_PATH.read_text(encoding="utf-8")
        self.assertNotIn("Абс(", src)
        self.assertIn("Макс(СуммаДолей - 1, 1 - СуммаДолей) > 0.000001", src)

    @staticmethod
    def _parse_bsl_number(tok):
        tok = tok.strip()
        return int(float(tok)) if float(tok) == int(float(tok)) else float(tok)

    def test_bsl_builtin_profiles_match_json_field_by_field(self):
        """Полный mirror: встроенные профили BSL vs JSON, поле-в-поле.

        Разбор: НовыйПрофиль(...) и НоваяОперация(...) литералы секции
        ПолучитьПрофиль в Module.bsl сравниваются с JSON-профилем.
        Граница: парсер понимает только литеральные вызовы в текущем стиле
        (строки в кавычках, числа, Истина/Ложь) — живого BSL не исполняет.
        """
        src = BSL_PATH.read_text(encoding="utf-8")
        files = {"GUEST-FAST-SINGLE": "guest-fast-single.json",
                 "GUEST-POSTING": "guest-posting.json",
                 "GUEST-MIXED": "guest-mixed.json"}
        for bsl_code, fname in files.items():
            with self.subTest(profile=fname):
                doc = load_profile(fname)
                section_start = src.index(f'Если Код = "{bsl_code}"')
                rest = src[section_start:]
                end = rest.find('Возврат Профиль;')
                section = rest[:end]
                m = re.search(
                    r'НовыйПрофиль\("[^"]+",\s*([\d.]+),\s*([\d.]+),\s*(Истина|Ложь),'
                    r'\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),'
                    r'\s*([\d.]+)\)', section)
                self.assertIsNotNone(m, f"НовыйПрофиль не найден: {fname}")
                (scale, workers, parallel, window, job_limit, scale_limit,
                 data_limit, time_limit, err_share) = m.groups()
                expect = {
                    "Масштаб": self._parse_bsl_number(scale),
                    "ЗапрошеноРаботников": self._parse_bsl_number(workers),
                    "СоздаватьПараллельнуюНагрузку": parallel == "Истина",
                    "ОкноСекунд": self._parse_bsl_number(window),
                    "ПределЧислаЗаданийПрофиля": self._parse_bsl_number(job_limit),
                    "ПределМасштаба": self._parse_bsl_number(scale_limit),
                    "ПределОбъёмаДанных": self._parse_bsl_number(data_limit),
                    "ПределВремениСекунд": self._parse_bsl_number(time_limit),
                    "МаксимальнаяДоляОшибок": float(err_share),
                }
                for field, value in expect.items():
                    self.assertEqual(doc[field], value, f"{fname}.{field}")
                heavy = ("Профиль.РежимТяжёлый = Истина" in section)
                self.assertEqual(doc["РежимТяжёлый"], heavy, f"{fname}.РежимТяжёлый")
                self.assertIs(doc["ПодтвержденаИзолированнаяТестоваяИБ"], False)
                ops = re.findall(
                    r'НоваяОперация\("([^"]+)",\s*([\d.]+),\s*"([^"]+)",\s*([\d.]+),'
                    r'\s*([\d.]+),\s*"([^"]+)",\s*([\d.]+)\)', section)
                self.assertEqual(len(ops), len(doc["Операции"]), fname)
                for got, want in zip(ops, doc["Операции"]):
                    code_op, share, mode, pause, budget, unit, repeats = got
                    self.assertEqual(code_op, want["КодОперации"])
                    self.assertAlmostEqual(float(share), want["ДоляСмеси"])
                    self.assertEqual(mode, want["РежимКлючей"])
                    self.assertEqual(self._parse_bsl_number(pause), want["ПаузаМс"])
                    self.assertEqual(self._parse_bsl_number(budget), want["Бюджет"])
                    self.assertEqual(unit, want["ЕдиницаБюджета"])
                    self.assertEqual(self._parse_bsl_number(repeats),
                                     want["ЧислоПовторов"])


if __name__ == "__main__":
    unittest.main()
