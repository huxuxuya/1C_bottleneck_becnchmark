"""Хранение и сравнение результатов гостевой диагностики (задача 05).

Python-эталон спецификации задачи 05 (docs/guest-diagnostics/tasks/05.md,
docs/guest-contracts.md, docs/guest-statistics.md guest-stats/2):
явная пара A→C без fallback «последний прогон» (C6), полная валидация
ступени (приёмка 00, D1), блок гостя не в строке Детали (C1), ключи снимка
плана до plan_fingerprint (C2), объём из сохранённой точки плана A (T3),
семантика индекса к бюджету сохранена.

ЧЕСТНО: тест доказывает эталон и согласованность фикстур/текстов BSL.
Живое исполнение BSL (импорт в ИБ, запись реквизита ДиагностикаГостяJSON)
тестом НЕ доказано: реквизит регистрирует интегратор, вызов из раннера —
тоже его точка подключения.
"""

from copy import deepcopy
from datetime import datetime
from pathlib import Path
import importlib.util
import json
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
HISTORY_MODULE = ROOT / (
    "edt/benchmark/src/CommonModules/БенчмаркИсторияНагрузки/Module.bsl"
)
STORAGE_MODULE = ROOT / (
    "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
)
COMPARE_MODULE = ROOT / (
    "edt/benchmark/src/CommonModules/БенчмаркСравнениеЭкспериментов/Module.bsl"
)
RUNNER_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"


def _load_contracts_module():
    path = ROOT / "tools/tests/test_guest_contracts.py"
    spec = importlib.util.spec_from_file_location("test_guest_contracts_05", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CONTRACTS = _load_contracts_module()


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- эталон D1

ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")


def _parse_utc_strict(value):
    if not isinstance(value, str) or not ISO_UTC.match(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def _valid_offset(value):
    if not isinstance(value, str):
        return False
    match = re.match(r"^([+-])(\d{2}):(\d{2})$", value)
    if not match:
        return False
    return int(match.group(2)) <= 14 and int(match.group(3)) <= 59


def _is_int_nonnegative(value):
    # BSL: Число 3.0 целочисленно; эталон зеркалит BSL (D-c).
    return (_is_number(value) and value >= 0 and float(value).is_integer())


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_step(step):
    """Зеркало БенчмаркИсторияНагрузки.ВалидироватьСтупень (D1)."""
    errors = []
    if not isinstance(step, dict):
        return ["Ступень не является объектом."]
    ident = step.get("Идентификатор")
    if not isinstance(ident, str) or not ident.strip():
        errors.append("У ступени не задан непустой идентификатор.")
    begin = _parse_utc_strict(step.get("ОкноНачалоUtc"))
    if begin is None:
        errors.append("ОкноНачалоUtc не календарная дата в строгой форме")
    end = _parse_utc_strict(step.get("ОкноКонецUtc"))
    if end is None:
        errors.append("ОкноКонецUtc не календарная дата в строгой форме")
    if begin is not None and end is not None and end < begin:
        errors.append("ОкноКонецUtc раньше ОкноНачалоUtc")
    if not _valid_offset(step.get("СмещениеЧасовогоПояса")):
        errors.append("СмещениеЧасовогоПояса не по шаблону +ЧЧ:ММ")
    for key in ("ЗапрошеноРаботников", "ОдновременноРаботало", "Выборка", "ЧислоОшибок"):
        if not _is_int_nonnegative(step.get(key)):
            errors.append(f"Счётчик {key} отсутствует или не целое неотрицательное")
    for key in ("ЧислоТаймАутов", "ЧислоУспешных", "ЧислоНедействительных",
                "ЧислоПотерянных", "ЧислоПрогреваИсключено"):
        if key in step and step[key] is not None and not _is_int_nonnegative(step[key]):
            errors.append(f"Счётчик {key} не целое неотрицательное")
    throughput = step.get("ПропускнаяСпособность")
    if throughput is not None and (not _is_number(throughput) or throughput < 0):
        errors.append("ПропускнаяСпособность не число >= 0")
    percentiles = step.get("ПроцентилиMs")
    if percentiles is not None:
        if not isinstance(percentiles, dict):
            errors.append("ПроцентилиMs не объект")
        else:
            for key in ("p50", "p95", "p99"):
                if key in percentiles and percentiles[key] is not None:
                    if not _is_number(percentiles[key]) or percentiles[key] < 0:
                        errors.append(f"Процентиль {key} не число >= 0")
    # D-c(a): Пригодность/Причина не-строки -> invalid (как BSL).
    for key in ("Пригодность", "Причина"):
        if key in step and step[key] is not None and not isinstance(step[key], str):
            errors.append(f"{key} ступени не строка")
    # D-c(c): присутствующие поля рассчитанной ступени (02) по типам.
    window = step.get("ОкноСекунд")
    if window is not None and (not _is_number(window) or window <= 0):
        errors.append("ОкноСекунд ступени не положительное число")
    for key in ("Квартиль1Мс", "Квартиль3Мс"):
        if key in step and step[key] is not None:
            if not _is_number(step[key]) or step[key] < 0:
                errors.append(f"{key} не число >= 0")
    for key in ("ДоляОшибок", "ДоляТаймАутов", "ДоляНедействительных", "ДоляПотерянных"):
        if key in step and step[key] is not None:
            if not _is_number(step[key]) or not (0 <= step[key] <= 1):
                errors.append(f"{key} не в диапазоне [0, 1]")
    suitability = step.get("ПризнакПригодности")
    if suitability is not None and suitability not in ("Пригодна", "Ограниченно пригодна", "Непригодна"):
        errors.append("ПризнакПригодности не из словаря 02")
    return errors


def classify05(doc):
    """Эталон 00 + полная проверка ступеней (D1 имеет приоритет)."""
    if isinstance(doc, dict) and isinstance(doc.get("ДиагностикаГостя"), dict):
        for step in doc["ДиагностикаГостя"].get("Ступени") or []:
            if validate_step(step):
                return "invalid"
    return CONTRACTS.classify_guest_run(doc)


# ------------------------------------------------------------ эталон плана

# Все семь служебных ключей после отпечатка: 3 хранилища + 4 раннера (D-a).
SERVICE_KEYS = ("source_run_id", "source_probe_code", "change",
                "work_records", "repeats", "statistic", "volume_unit")


def extract_fingerprint(snapshot):
    if not isinstance(snapshot, str) or "plan_fingerprint=" not in snapshot:
        return ""
    value = snapshot.split("plan_fingerprint=", 1)[1]
    end = len(value)
    for key in SERVICE_KEYS:
        marker = ";" + key + "="
        pos = value.find(marker)
        if 0 < pos < end:
            end = pos
    return value[:end]


def parse_params(params):
    result = {}
    for fragment in str(params or "").split(";"):
        if "=" in fragment:
            key, val = fragment.split("=", 1)
            result[key.strip()] = val.strip()
    return result


def volume_from_point(point):
    """T3: work_records читается как сохранено, формулой от масштаба — нет."""
    if not isinstance(point, dict):
        return None
    raw = parse_params(point.get("Параметры", "")).get("work_records", "")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def parse_tx_details(details):
    details = str(details or "")
    parsed = {"repeats": [], "work_records": None}
    match = re.search(r"work_records=(\d+)", details)
    if match:
        parsed["work_records"] = int(match.group(1))
    match = re.search(r"tx_repeat_data=([^;]*)", details)
    if match and match.group(1):
        try:
            parsed["repeats"] = [
                int(part.split(":")[1]) for part in match.group(1).split("|") if part
            ]
        except (ValueError, IndexError):
            parsed["repeats"] = []
    if parsed["repeats"]:
        parsed["min"] = min(parsed["repeats"])
        parsed["max"] = max(parsed["repeats"])
    return parsed


# ------------------------------------------------------- эталон сравнения

def guest_compare(side_a, side_c, code, stats_error=None):
    """Зеркало БенчмаркСравнениеЭкспериментов.СформироватьСравнениеГостевыхПрогонов."""
    reasons = []
    result = {
        "Состояние": "Несопоставимо",
        "Сравнимо": False,
        "Причины": reasons,
        "Ограничения": [],
        "БазаСравнения": {
            "ИсходныйID": side_a.get("ИдентификаторПрогона", ""),
            "ПовторныйID": side_c.get("ИдентификаторПрогона", ""),
            "КодОперации": code,
            "НамеренноеИзменение": side_c.get("НамеренноеИзменение", ""),
        },
        "До": None,
        "После": None,
        "ВПределахШума": False,
    }
    id_a = side_a.get("ИдентификаторПрогона", "")
    id_c = side_c.get("ИдентификаторПрогона", "")
    link = side_c.get("ИсходныйПрогонДляСравнения", "")
    if not link:
        reasons.append("В повторном прогоне нет явной ссылки на исходный прогон; автоматическая база не подбиралась.")
    elif link != id_a:
        reasons.append(f"Явная ссылка указывает на «{link}», а не на переданный исходный «{id_a}»")
    if side_c.get("КодОперацииДляСравнения", "") != code:
        reasons.append("Код операции не совпадает с сохранённым в явной паре")
    if not str(side_c.get("НамеренноеИзменение", "")).strip():
        reasons.append("Не записано одно намеренное изменение")
    guest_cmp = (side_c.get("ДиагностикаГостя") or {}).get("Сравнение") or {}
    if isinstance(guest_cmp, dict) and guest_cmp:
        if guest_cmp.get("ИсходныйID") and guest_cmp["ИсходныйID"] != id_a:
            reasons.append("Гостевой блок ссылается на другой исходный прогон")
        if guest_cmp.get("КодОперации") and guest_cmp["КодОперации"] != code:
            reasons.append("Код операции в гостевом блоке не совпадает с явной парой")
    for label, side in (("A", side_a), ("C", side_c)):
        block_error = side.get("ДиагностикаГостяОшибка")
        if block_error:
            result["Ограничения"].append(
                f"Гостевой блок стороны {label} не использован ({block_error}); "
                "сравнение базовых строк продолжено без гостевых свидетельств этой стороны.")
    if code not in ("TX_SPLIT_COMMIT", "TX_BATCH_COMMIT"):
        reasons.append("Операция не поддерживается для сравнения с повторами")
        result["Состояние"] = "Неподдерживаемая операция"
        return _fill_values(result, side_a, side_c, code, reasons)
    if side_a.get("СтатусПрогона") != "Завершён" or side_c.get("СтатусПрогона") != "Завершён":
        reasons.append("Для сравнения нужны два завершённых прогона")
    if side_a.get("ВерсияМетодики") != side_c.get("ВерсияМетодики"):
        reasons.append("Версия методики различается")
    if side_a.get("МасштабНагрузки") != side_c.get("МасштабНагрузки"):
        reasons.append(
            f"Масштаб нагрузки различается: {side_a.get('МасштабНагрузки')} → {side_c.get('МасштабНагрузки')}")
    fp_a = extract_fingerprint(side_a.get("СнимокПлана", ""))
    fp_c = extract_fingerprint(side_c.get("СнимокПлана", ""))
    if not fp_a or not fp_c:
        reasons.append("Не сохранён полный отпечаток плана (plan_fingerprint): старая запись "
                       "до-ТочкиПлана не подтверждает состав методики; вердикт не выносится")
    elif fp_a != fp_c:
        reasons.append("Отпечаток плана различается между сторонами")
    points = {}
    for label, side in (("A", side_a), ("C", side_c)):
        rows = [p for p in side.get("ТочкиПлана") or []
                if p.get("ИдентификаторТочки") == code]
        if len(rows) != 1:
            reasons.append(f"Точки плана отсутствуют или неоднозначны на стороне {label} (запись до-ТочкиПлана)")
        else:
            points[label] = rows[0]
    if "A" in points and "C" in points:
        for field in ("КодПробы", "ВерсияМетодики", "ИдентификаторРеализации",
                      "Вариант", "ЕдиницаИзмерения", "ЧислоПовторов"):
            if points["A"].get(field) != points["C"].get(field):
                reasons.append(f"Поле точки плана «{field}» различается")
        if points["A"].get("ЗаданноеЗначение") != points["C"].get("ЗаданноеЗначение"):
            reasons.append("Бюджет операции в точках плана не совпадает")
    volume_a = volume_c = None
    if "A" in points and "C" in points:
        volume_a = volume_from_point(points["A"])
        volume_c = volume_from_point(points["C"])
        details_a = {r.get("КодПробы"): r for r in side_a.get("Результаты") or []}
        details_c = {r.get("КодПробы"): r for r in side_c.get("Результаты") or []}
        for label, rows_map, point in (("A", details_a, points["A"]), ("C", details_c, points["C"])):
            row_budget = (rows_map.get(code) or {}).get("ЦелевоеЗначение")
            point_budget = point.get("ЗаданноеЗначение")
            if row_budget != point_budget:
                reasons.append(f"Бюджет в сохранённой строке результата не совпадает с бюджетом "
                               f"точки плана на стороне {label}: строка={row_budget}, точка плана={point_budget}")
        tx_a = parse_tx_details((details_a.get(code) or {}).get("Детали", ""))
        tx_c = parse_tx_details((details_c.get(code) or {}).get("Детали", ""))
        if volume_a is None:
            volume_a = tx_a["work_records"]
        if volume_c is None:
            volume_c = tx_c["work_records"]
        if not volume_a or not volume_c:
            reasons.append("Объём полезной работы не сохранён положительным числом")
        elif volume_a != volume_c:
            reasons.append(f"Объём полезной работы различается: A={volume_a} "
                           f"(сохранённая точка плана A), C={volume_c}")
        result["ОбъёмРаботы"] = volume_a
        result["ЕдиницаОбъёма"] = parse_params(points["A"].get("Параметры", "")).get("work_unit", "")
        result["_tx"] = (tx_a, tx_c)
    _fill_values(result, side_a, side_c, code, reasons)
    if reasons:
        result.pop("_tx", None)
        return result
    # шум: диапазоны повторов + парные направления (зеркало BSL)
    tx_a, tx_c = result.pop("_tx", ({}, {}))
    if tx_a.get("repeats") and tx_c.get("repeats"):
        overlap = not (tx_a["max"] < tx_c["min"] or tx_c["max"] < tx_a["min"])
        deltas = [c - a for a, c in zip(tx_a["repeats"], tx_c["repeats"])]
        same_sign = all(d > 0 for d in deltas) or all(d < 0 for d in deltas)
        separated = not overlap and same_sign
    else:
        separated = False
    if stats_error is not None:
        result["Ограничения"].append(
            f"Статистика ступени недоступна: {stats_error}; направление по откату "
            "к разбросу повторов не подтверждается.")
        separated = False
    result["Сравнимо"] = True
    if separated:
        result["Состояние"] = "Сопоставимо"
        result["Направление"] = ("Измеренное время снизилось, диапазоны не перекрываются"
                                 if result["АбсолютнаяРазница"] < 0 else
                                 "Измеренное время выросло, диапазоны не перекрываются")
    else:
        result["Состояние"] = "Сопоставимо с ограничениями"
        result["ВПределахШума"] = True
        result["Направление"] = ("Направление не подтверждено: разница в пределах "
                                 "разброса повторов или точности")
    return result


def _fill_values(result, side_a, side_c, code, reasons):
    rows = {}
    for label, side in (("A", side_a), ("C", side_c)):
        matches = [r for r in side.get("Результаты") or [] if r.get("КодПробы") == code]
        if len(matches) != 1:
            reasons.append(f"Нет единственной строки результата операции на стороне {label}")
        else:
            rows[label] = matches[0]
    if "A" in rows and "C" in rows:
        def side_view(row):
            value = row.get("ЗначениеМетрики")
            budget = row.get("ЦелевоеЗначение")
            index = round(100 * budget / value, 1) if _is_number(value) and _is_number(budget) and value > 0 and budget > 0 else None
            return {"Значение": value, "Единица": row.get("ЕдиницаИзмерения"),
                    "Бюджет": budget, "ИндексКБюджету": index, "Статус": row.get("Статус")}
        result["До"] = side_view(rows["A"])
        result["После"] = side_view(rows["C"])
        result["ЕдиницаИзмерения"] = rows["A"].get("ЕдиницаИзмерения")
        va, vc = rows["A"].get("ЗначениеМетрики"), rows["C"].get("ЗначениеМетрики")
        if _is_number(va) and _is_number(vc) and va > 0 and vc > 0:
            result["ДоЗначение"] = va
            result["ПослеЗначение"] = vc
            result["АбсолютнаяРазница"] = vc - va
            result["ОтносительнаяРазницаПроцентов"] = round((vc / va - 1) * 100, 1)
            result["Ускорение"] = round(va / vc, 2)
            result["ИндексКБюджетуДо"] = result["До"]["ИндексКБюджету"]
            result["ИндексКБюджетуПосле"] = result["После"]["ИндексКБюджету"]
        if rows["A"].get("ЕдиницаИзмерения") != rows["C"].get("ЕдиницаИзмерения"):
            reasons.append("Единица измерения различается")
    return result


# ------------------------------------------------------------- хранилище

class StorageSim:
    """Симуляция хранилища 05: импорт -> сохранение блока -> чтение."""

    def __init__(self, limit=1048576, metadata_registered=True):
        self.docs = {}
        self.limit = limit
        self.metadata_registered = metadata_registered

    def import_document(self, doc):
        guest = doc.get("ДиагностикаГостя")
        if guest is None:
            self.docs[doc["ИдентификаторПрогона"]] = deepcopy(doc)
            return {"Доступно": True, "Сохранено": False,
                    "Классификация": "legacy_no_new_evidence",
                    "ПодлежитОтклонениюПриИмпорте": False,
                    "Причина": "Гостевой блок отсутствует: новых свидетельств нет"}
        classification = classify05(doc)
        if classification == "invalid":
            return {"Доступно": False, "Сохранено": False,
                    "Классификация": "invalid",
                    "ПодлежитОтклонениюПриИмпорте": True,
                    "Причина": "Импорт отклонён для гостевого блока: "
                               + "; ".join(validate_step((guest.get("Ступени") or [{}])[0]))}
        block_json = json.dumps(guest, ensure_ascii=False)
        if len(block_json) > self.limit:
            return {"Доступно": False, "Сохранено": False,
                    "Классификация": classification,
                    "ПодлежитОтклонениюПриИмпорте": True,
                    "Причина": "Гостевой блок превышает лимит и не сохранён; обрезка запрещена"}
        if not self.metadata_registered:
            return {"Доступно": False, "Сохранено": False,
                    "Классификация": classification,
                    "ПодлежитОтклонениюПриИмпорте": True,
                    "Причина": "Реквизит ДиагностикаГостяJSON не зарегистрирован "
                               "(интегратор); блок не сохранён"}
        stored = deepcopy(doc)
        stored["_Сохранённый JSONБлока"] = block_json
        self.docs[doc["ИдентификаторПрогона"]] = stored
        return {"Доступно": True, "Сохранено": True,
                "Классификация": classification,
                "ПодлежитОтклонениюПриИмпорте": False, "Причина": ""}

    def read(self, run_id):
        stored = self.docs.get(run_id)
        if stored is None or "_Сохранённый JSONБлока" not in stored:
            return {"ЕстьГостевойБлок": False, "Классификация": "legacy_no_new_evidence",
                    "Блок": None, "Причина": "новых свидетельств нет"}
        block = json.loads(stored["_Сохранённый JSONБлока"])
        doc = {k: v for k, v in stored.items() if not k.startswith("_")}
        doc["ДиагностикаГостя"] = block
        return {"ЕстьГостевойБлок": True, "Классификация": classify05(doc),
                "Блок": block, "Причина": "", "Документ": doc}


def history_page(total_available, requested, limit=100):
    """Зеркало БенчмаркИсторияНагрузки.ПолучитьИсториюПрогонов (D-f)."""
    truncated = requested > limit
    returned_limit = limit if truncated else requested
    return {"Запрошено": requested, "Лимит": limit,
            "Возвращено": min(total_available, returned_limit),
            "ОбрезаноПоЛимиту": truncated, "ВсегоДоступно": total_available}


def bundle_runs(name):
    bundle = load_fixture(name)
    return bundle, {r["ИдентификаторПрогона"]: r for r in bundle["Прогоны"]}


def escape_json_mirror(text):
    """Зеркало ЭкранироватьСтрокуДляJSON (порядок замен как в BSL)."""
    result = str(text).replace("\\", "\\\\")
    result = result.replace('"', '\\"')
    result = result.replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")
    return result


class QuoteEscapeRegressionTests(unittest.TestCase):
    """Регрессия validate-edt: литерал кавычки в ЭкранироватьСтрокуДляJSON."""

    def test_bsl_literal_is_verbatim_correct(self):
        history = HISTORY_MODULE.read_text(encoding="utf-8")
        correct = '\tРезультат = СтрЗаменить(Результат, """", "\\""");'
        self.assertIn(correct, history)
        broken = '\tРезультат = СтрЗаменить(Результат, """", "\\"");'
        self.assertNotIn(broken, history)

    def test_escape_semantics_on_data_string(self):
        source = 'a"b\\c\td\ne\rf'
        self.assertEqual(escape_json_mirror(source), 'a\\"b\\\\c\\td\\ne\\rf')
        self.assertEqual(escape_json_mirror('без спецсимволов'), 'без спецсимволов')


class StepD1Tests(unittest.TestCase):
    def setUp(self):
        self.full = load_fixture("full.json")

    def test_valid_step_passes(self):
        step = self.full["ДиагностикаГостя"]["Ступени"][0]
        self.assertEqual(validate_step(step), [])
        self.assertEqual(classify05(self.full), "complete")

    def test_garbage_window_start_is_invalid_but_old_etalon_said_complete(self):
        doc = deepcopy(self.full)
        doc["ДиагностикаГостя"]["Ступени"][0]["ОкноНачалоUtc"] = "garbage"
        # D1: эталон 00 ступень не проверял и называл это complete.
        self.assertEqual(CONTRACTS.classify_guest_run(doc), "complete")
        self.assertEqual(classify05(doc), "invalid")
        self.assertTrue(any("ОкноНачалоUtc" in e for e in validate_step(
            doc["ДиагностикаГостя"]["Ступени"][0])))

    def test_window_end_before_begin_and_bad_calendar(self):
        for label, mutate in (
            ("end<begin", lambda s: s.update(
                {"ОкноНачалоUtc": "2026-12-13T10:02:30", "ОкноКонецUtc": "2026-12-13T10:01:50"})),
            ("feb29-2026", lambda s: s.update({"ОкноНачалоUtc": "2026-02-29T10:00:00"})),
            ("month13", lambda s: s.update({"ОкноКонецUtc": "2026-13-01T10:00:00"})),
            ("hour24", lambda s: s.update({"ОкноНачалоUtc": "2026-12-13T24:00:00"})),
            ("suffix-z", lambda s: s.update({"ОкноНачалоUtc": "2026-12-13T10:01:50Z"})),
            ("empty", lambda s: s.update({"ОкноНачалоUtc": ""})),
        ):
            with self.subTest(label=label):
                doc = deepcopy(self.full)
                mutate(doc["ДиагностикаГостя"]["Ступени"][0])
                self.assertEqual(classify05(doc), "invalid", label)

    def test_leap_day_valid(self):
        doc = deepcopy(self.full)
        step = doc["ДиагностикаГостя"]["Ступени"][0]
        step["ОкноНачалоUtc"] = "2024-02-29T10:00:00"
        step["ОкноКонецUtc"] = "2024-02-29T10:01:00"
        self.assertEqual(classify05(doc), "complete")

    def test_offset_template(self):
        for bad in ("+3:00", "03:00", "+15:00", "+03:60", "+03-00", "", 3, None):
            with self.subTest(offset=bad):
                doc = deepcopy(self.full)
                doc["ДиагностикаГостя"]["Ступени"][0]["СмещениеЧасовогоПояса"] = bad
                self.assertEqual(classify05(doc), "invalid")
        for good in ("+03:00", "-05:30", "+14:00", "+00:00"):
            with self.subTest(offset=good):
                doc = deepcopy(self.full)
                doc["ДиагностикаГостя"]["Ступени"][0]["СмещениеЧасовогоПояса"] = good
                self.assertEqual(classify05(doc), "complete")

    def test_numeric_counters(self):
        for label, mutate in (
            ("Выборка строка", lambda s: s.update({"Выборка": "3"})),
            ("ЧислоОшибок минус", lambda s: s.update({"ЧислоОшибок": -1})),
            ("нет Выборка", lambda s: s.pop("Выборка")),
            ("работники дробь", lambda s: s.update({"ЗапрошеноРаботников": 1.5})),
            ("булево", lambda s: s.update({"ОдновременноРаботало": True})),
            ("p50 строка", lambda s: s["ПроцентилиMs"].update({"p50": "42"})),
            ("пропускная строка", lambda s: s.update({"ПропускнаяСпособность": "быстро"})),
        ):
            with self.subTest(label=label):
                doc = deepcopy(self.full)
                mutate(doc["ДиагностикаГостя"]["Ступени"][0])
                self.assertEqual(classify05(doc), "invalid", label)


class ExplicitPairTests(unittest.TestCase):
    def test_a_through_stranger_b_to_c_compares_a_and_c(self):
        bundle, runs = bundle_runs("history-explicit-abc.json")
        a, b, c = (runs["history-run-a-001"], runs["history-run-b-001"],
                   runs["history-run-c-001"])
        self.assertGreater(b["НачалоUtc"], a["НачалоUtc"])  # B новее A
        result = guest_compare(a, c, "TX_SPLIT_COMMIT")
        expected = bundle["ОжидаемыйРезультат"]
        self.assertEqual(result["Состояние"], expected["Состояние"], result["Причины"])
        self.assertEqual(result["БазаСравнения"]["ИсходныйID"], "history-run-a-001")
        self.assertNotEqual(result["БазаСравнения"]["ИсходныйID"], b["ИдентификаторПрогона"])
        self.assertEqual(result["ДоЗначение"], expected["До"])
        self.assertEqual(result["ПослеЗначение"], expected["После"])
        self.assertEqual(result["АбсолютнаяРазница"], expected["АбсолютнаяРазница"])
        self.assertEqual(result["ОтносительнаяРазницаПроцентов"],
                         expected["ОтносительнаяРазницаПроцентов"])
        self.assertEqual(result["Ускорение"], expected["Ускорение"])
        self.assertEqual(result["ОбъёмРаботы"], 15)
        # Индекс к бюджету: действующая семантика 100*бюджет/значение (scoring.md)
        self.assertAlmostEqual(result["ИндексКБюджетуДо"], 100 * 250 / 60, places=1)
        self.assertAlmostEqual(result["ИндексКБюджетуПосле"], 100 * 250 / 40, places=1)
        self.assertFalse(result["ВПределахШума"])

    def test_latest_cannot_substitute_explicit_base(self):
        _, runs = bundle_runs("history-explicit-abc.json")
        result = guest_compare(runs["history-run-b-001"], runs["history-run-c-001"],
                               "TX_SPLIT_COMMIT")
        self.assertFalse(result["Сравнимо"])
        self.assertTrue(any("Явная ссылка" in r for r in result["Причины"]))

    def test_missing_link_is_not_fallback(self):
        _, runs = bundle_runs("history-explicit-abc.json")
        c_without_link = deepcopy(runs["history-run-c-001"])
        c_without_link["ИсходныйПрогонДляСравнения"] = ""
        result = guest_compare(runs["history-run-a-001"], c_without_link, "TX_SPLIT_COMMIT")
        self.assertFalse(result["Сравнимо"])
        self.assertTrue(any("автоматическая база не подбиралась" in r
                            for r in result["Причины"]))


class IncompatibleTests(unittest.TestCase):
    def test_scale_volume_fingerprint_explained_in_text(self):
        bundle, runs = bundle_runs("history-incompatible.json")
        result = guest_compare(runs["history-run-a2-001"], runs["history-run-c2-001"],
                               "TX_SPLIT_COMMIT")
        self.assertEqual(result["Состояние"], "Несопоставимо")
        self.assertFalse(result["Сравнимо"])
        joined = " ".join(result["Причины"])
        for needle in bundle["ОжидаемыйРезультат"]["ПричиныСодержат"]:
            self.assertIn(needle.lower(), joined.lower())
        self.assertNotIn("Направление", result)


class NoiseTests(unittest.TestCase):
    def test_difference_within_scatter_is_explained(self):
        bundle, runs = bundle_runs("history-noise.json")
        result = guest_compare(runs["history-run-a3-001"], runs["history-run-c3-001"],
                               "TX_SPLIT_COMMIT")
        expected = bundle["ОжидаемыйРезультат"]
        self.assertTrue(result["Сравнимо"])
        self.assertEqual(result["Состояние"], expected["Состояние"])
        self.assertTrue(result["ВПределахШума"])
        self.assertIn("не подтверждено", result["Направление"])
        self.assertEqual(result["До"], {"Значение": 60, "Единица": "мс", "Бюджет": 250,
                                        "ИндексКБюджету": round(100 * 250 / 60, 1), "Статус": "ОК"})


class LegacyTests(unittest.TestCase):
    def test_old_history_without_fingerprint_is_incomparable_with_reason(self):
        bundle, runs = bundle_runs("history-legacy-old.json")
        result = guest_compare(runs["history-run-old-001"], runs["history-run-old-002"],
                               "TX_SPLIT_COMMIT")
        self.assertEqual(result["Состояние"], "Несопоставимо")
        self.assertFalse(result["Сравнимо"])
        joined = " ".join(result["Причины"])
        self.assertIn("отпечаток", joined)
        self.assertIn("до-ТочкиПлана", joined)

    def test_seven_direct_indices_read_in_old_run(self):
        bundle, runs = bundle_runs("history-legacy-old.json")
        codes = [r["КодПробы"] for r in runs["history-run-old-001"]["Результаты"]]
        self.assertEqual(codes, bundle["ОжидаемыйРезультат"]["СемьПрямыхИндексовВСтаромПрогоне"])
        for row in runs["history-run-old-001"]["Результаты"]:
            self.assertTrue(CONTRACTS._is_number(row["Индекс"]))

    def test_legacy_json_from_00_reads_without_guest_block(self):
        doc = load_fixture("legacy.json")
        self.assertEqual(classify05(doc), "legacy_no_new_evidence")
        self.assertNotIn("ДиагностикаГостя", doc)
        codes = {r["КодПробы"] for r in doc["Результаты"]}
        self.assertEqual(codes, {"TX_SPLIT_COMMIT", "TX_BATCH_COMMIT"})
        tx = parse_tx_details(doc["Результаты"][0]["Детали"])
        self.assertEqual(tx["repeats"], [55, 50, 60])
        self.assertEqual(tx["work_records"], 15)


class ImportRoundtripTests(unittest.TestCase):
    def test_full_fixture_import_store_read_without_loss(self):
        doc = load_fixture("full.json")
        sim = StorageSim()
        outcome = sim.import_document(doc)
        self.assertTrue(outcome["Сохранено"], outcome)
        read = sim.read(doc["ИдентификаторПрогона"])
        self.assertEqual(read["Блок"], doc["ДиагностикаГостя"])
        self.assertEqual(read["Классификация"], "complete")

    def test_invalid_block_is_explicitly_rejected_not_dropped(self):
        doc = load_fixture("full.json")
        doc["ДиагностикаГостя"]["Ступени"][0]["ОкноНачалоUtc"] = "garbage"
        sim = StorageSim()
        outcome = sim.import_document(doc)
        self.assertTrue(outcome["ПодлежитОтклонениюПриИмпорте"])
        self.assertFalse(outcome["Сохранено"])
        self.assertIn("ОкноНачалоUtc", outcome["Причина"])
        self.assertNotIn(doc["ИдентификаторПрогона"], sim.docs)

    def test_explicit_pair_through_storage_reproduces_conclusion(self):
        _, runs = bundle_runs("history-explicit-abc.json")
        sim = StorageSim()
        direct = guest_compare(runs["history-run-a-001"], runs["history-run-c-001"],
                               "TX_SPLIT_COMMIT")
        for run in (runs["history-run-a-001"], runs["history-run-c-001"]):
            self.assertTrue(sim.import_document(run)["Сохранено"])
        read_a = sim.read("history-run-a-001")["Документ"]
        read_c = sim.read("history-run-c-001")["Документ"]
        first = guest_compare(read_a, read_c, "TX_SPLIT_COMMIT")
        second = guest_compare(read_a, read_c, "TX_SPLIT_COMMIT")
        self.assertEqual(first, second)
        self.assertEqual(first, direct)

    def test_reopen_reproduces_original_conclusion(self):
        bundle = load_fixture("history-explicit-abc.json")
        runs1 = {r["ИдентификаторПрогона"]: r for r in bundle["Прогоны"]}
        bundle2 = load_fixture("history-explicit-abc.json")
        runs2 = {r["ИдентификаторПрогона"]: r for r in bundle2["Прогоны"]}
        self.assertEqual(
            guest_compare(runs1["history-run-a-001"], runs1["history-run-c-001"], "TX_SPLIT_COMMIT"),
            guest_compare(runs2["history-run-a-001"], runs2["history-run-c-001"], "TX_SPLIT_COMMIT"))

    def test_oversized_block_rejected_explicitly_not_truncated(self):
        doc = load_fixture("full.json")
        doc["ДиагностикаГостя"]["Ступени"][0]["Причина"] = "х" * 200
        sim = StorageSim(limit=1024)
        outcome = sim.import_document(doc)
        self.assertTrue(outcome["ПодлежитОтклонениюПриИмпорте"])
        self.assertIn("превышает лимит", outcome["Причина"])


class FingerprintAndVolumeTests(unittest.TestCase):
    def test_new_key_before_fingerprint_does_not_break_cutter(self):
        snapshot = ("schema=1.0;method=0.0.3;profile=baseline;scale=1;"
                    "guest_contract=guest/1;plan_fingerprint=FP123|p;"
                    "source_run_id=A;source_probe_code=TX_SPLIT_COMMIT;change=x")
        self.assertEqual(extract_fingerprint(snapshot), "FP123|p")

    def test_missing_fingerprint_is_empty(self):
        self.assertEqual(
            extract_fingerprint("schema=1.0;method=0.0.3;profile=baseline;scale=1"), "")

    def test_volume_taken_from_saved_point_not_scale_formula(self):
        point = {"Параметры": "масштаб=99;metric=db.transaction.split_ms; work_records=15; work_unit=records_per_repeat"}
        self.assertEqual(volume_from_point(point), 15)
        self.assertNotEqual(volume_from_point(point), max(2, int(15 * 99)))


class BslStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = HISTORY_MODULE.read_text(encoding="utf-8")
        cls.storage = STORAGE_MODULE.read_text(encoding="utf-8")
        cls.compare = COMPARE_MODULE.read_text(encoding="utf-8")
        cls.runner = RUNNER_MODULE.read_text(encoding="utf-8")

    def test_history_module_full_step_validation_and_limits(self):
        for needle in ("ВалидироватьСтупень", "ОкноНачалоUtc", "МаксДеньМесяца",
                       "КорректноеСмещение", "КомпактнаяСсылкаНаСтупень",
                       "ДиагностикаГостяJSON", "ПодлежитОтклонениюПриИмпорте",
                       "legacy_no_new_evidence", "СериализоватьЗначениеВJSON"):
            self.assertIn(needle, self.history)
        self.assertIn("МаксимальноеЧислоПрогоновВВыборе\", 100", self.history)
        self.assertIn("МаксимальнаяДлинаJSONБлока\", 1048576", self.history)
        self.assertIn("ВЫБРАТЬ ПЕРВЫЕ ", self.history)

    def test_field_helper_delegates_to_core_no_local_copy(self):
        # Simplify-миграция: локальная ПолеСтруктуры (48 вызовов + 1
        # определение, все с двумя аргументами — умолчание Неопределено)
        # -> БенчмаркЯдро.ЗначениеПоляСтруктуры с параметром Умолчание
        # по умолчанию Неопределено; семантика отсутствует/не-структура
        # -> Неопределено сохранена ядром дословно. Сериализатор и
        # валидаторы Истории simplify-миграцией не затронуты.
        self.assertNotIn("Функция ПолеСтруктуры", self.history)
        self.assertEqual(
            self.history.count("БенчмаркЯдро.ЗначениеПоляСтруктуры("), 48)
        self.assertEqual(self.history.count("ЗначениеПоляСтруктуры("), 48)
        self.assertEqual(
            re.findall(r"(?<![\w.])ПолеСтруктуры\s*\(", self.history), [])
        # Сигнатуры без третьего аргумента: умолчание Неопределено, как раньше.
        self.assertIsNone(re.search(
            r"БенчмаркЯдро\.ЗначениеПоляСтруктуры\([^()]*,[^()]*,[^()]*\)",
            self.history))
        self.assertIn("Функция СериализоватьЗначениеВJSON", self.history)

    def test_no_last_run_fallback_anywhere_in_new_code(self):
        joined = self.history + self.compare
        self.assertNotIn("ПолучитьСводкуПоследнегоПолногоПрогона", joined)
        self.assertNotIn("ПоследнийСопоставимыйПрогон", joined)
        self.assertIn("автоматическая база не подбиралась", self.compare)
        self.assertIn("автоматический выбор прогона не выполняется", self.history)

    def test_storage_registry_single_owner_and_volume(self):
        for needle in ("РеестрКлючейСнимкаПлана", "plan_fingerprint=",
                       "ИзвлечьОтпечатокПланаИзСнимка", "ОбъёмРаботыТочкиПлана",
                       "work_records", "СохранитьДиагностикуГостяИзОбмена",
                       "только до ;plan_fingerprint="):
            self.assertIn(needle, self.storage)

    def test_compare_guest_contract_and_budget_semantics(self):
        for needle in ("СформироватьСравнениеГостевыхПрогонов",
                       "СформироватьСравнениеГостевыхПрогоновПоID",
                       "ИндексКБюджету", "ВПределахШума", "БазаСравнения",
                       "100 * Бюджет / Значение",
                       "БенчмаркСтатистикаНагрузки.СравнитьСтупени",
                       "явной пары", "не пересчёт формулой"):
            self.assertIn(needle, self.compare)

    def test_review_fix_markers_present(self):
        # D-a: семь служебных ключей в реестре и обоих резчиках
        for key in ("work_records", "repeats", "statistic", "volume_unit"):
            self.assertIn(f'ПослеОтпечатка.Добавить("{key}")', self.storage)
            self.assertIn(f'";{key}="', self.compare)
        self.assertIn("БенчмаркРаннер", self.storage)
        # D-b: флаг только при сохранении
        self.assertIn("Не РезультатСохранения.Сохранено", self.storage)
        # D-c: присутствующие поля ступени в BSL
        for needle in ("ОкноСекунд", "Квартиль1Мс", "ДоляОшибок", "ПризнакПригодности"):
            self.assertIn(needle, self.history)
        # D-d: сверка бюджета строки с точкой
        self.assertIn("Гость05ПроверитьБюджетСтроки", self.compare)
        self.assertIn("Бюджет в сохранённой строке результата не совпадает", self.compare)
        # D-e: блок и статистика не глотаются молча
        self.assertIn("ДиагностикаГостяОшибка", self.compare)
        self.assertIn("Статистика ступени недоступна", self.compare)
        # D-f: признаки обрезки истории
        for needle in ("ОбрезаноПоЛимиту", "ВсегоДоступно", "Возвращено"):
            self.assertIn(needle, self.history)

    def test_step_is_not_carried_by_details_line(self):
        self.assertIn("не пишется в строку", self.history.lower())
        self.assertIn("step=", self.history)  # компактная ссылка-указатель

    def test_runner_guest_block_wiring_present(self):
        # Волна 13-1 интегратора подключила блок в раннер: тест фиксирует
        # фактическую проводку и обязан падать при её удалении (не вакуумный).
        # Хуки после прогона — в двух точках (штатная и прерванная финализации).
        self.assertIn("Процедура ЗафиксироватьДиагностикуГостяПослеПрогона", self.runner)
        self.assertGreaterEqual(
            self.runner.count("ЗафиксироватьДиагностикуГостяПослеПрогона(Итог, СсылкаНаПрогон,"), 2)
        # Экспорт: поле пишется только при доступном валидном блоке.
        self.assertIn("БенчмаркХранилищеПрогонов.ПрочитатьДиагностикуГостяПрогона(", self.runner)
        self.assertIn('ДокументОбмена.Вставить("ДиагностикаГостя", ЧтениеГостя.Блок)', self.runner)
        # Импорт: разбор до записи, отклонение целиком по ПодлежитОтклонению.
        self.assertIn("БенчмаркИсторияНагрузки.РазобратьДиагностикуГостяИзОбмена(", self.runner)
        self.assertIn("РазборГостяИмпорта.ПодлежитОтклонениюПриИмпорте", self.runner)
        self.assertIn("БенчмаркХранилищеПрогонов.СохранитьДиагностикуГостяИзОбмена(", self.runner)
        self.assertIn("СохранениеГостяИмпорта.ПодлежитОтклонениюПриИмпорте", self.runner)
        self.assertIn("ОткатитьИмпортПрогона(", self.runner)



class StepD1ConsistencyTests(unittest.TestCase):
    """D-c: эталон зеркалит BSL по присутствующим полям ступени."""

    def setUp(self):
        self.full = load_fixture("full.json")

    def test_non_string_suitability_is_invalid(self):
        for label, mutate in (
            ("Пригодность=123", lambda s: s.update({"Пригодность": 123})),
            ("Причина=123", lambda s: s.update({"Причина": 123})),
        ):
            with self.subTest(label=label):
                doc = deepcopy(self.full)
                mutate(doc["ДиагностикаГостя"]["Ступени"][0])
                self.assertEqual(classify05(doc), "invalid", label)

    def test_float_integral_counter_is_valid_like_bsl(self):
        doc = deepcopy(self.full)
        doc["ДиагностикаГостя"]["Ступени"][0]["Выборка"] = 3.0
        self.assertEqual(classify05(doc), "complete")

    def test_present_calculated_fields_validated(self):
        for label, mutate in (
            ("ОкноСекунд=0", lambda s: s.update({"ОкноСекунд": 0})),
            ("ОкноСекунд строка", lambda s: s.update({"ОкноСекунд": "10"})),
            ("Квартиль1Мс=-1", lambda s: s.update({"Квартиль1Мс": -1})),
            ("Квартиль3Мс строка", lambda s: s.update({"Квартиль3Мс": "x"})),
            ("ДоляОшибок>1", lambda s: s.update({"ДоляОшибок": 1.5})),
            ("ДоляТаймАутов<0", lambda s: s.update({"ДоляТаймАутов": -0.1})),
            ("Признак вне словаря", lambda s: s.update({"ПризнакПригодности": "Хороша"})),
            ("Признак=123", lambda s: s.update({"ПризнакПригодности": 123})),
        ):
            with self.subTest(label=label):
                doc = deepcopy(self.full)
                mutate(doc["ДиагностикаГостя"]["Ступени"][0])
                self.assertEqual(classify05(doc), "invalid", label)

    def test_present_calculated_fields_valid_values_pass(self):
        doc = deepcopy(self.full)
        step = doc["ДиагностикаГостя"]["Ступени"][0]
        step.update({"ОкноСекунд": 40, "Квартиль1Мс": 39.0, "Квартиль3Мс": 46,
                     "ДоляОшибок": 0.0, "ДоляТаймАутов": 0.05,
                     "ПризнакПригодности": "Пригодна"})
        self.assertEqual(classify05(doc), "complete")


class FingerprintSuffixTests(unittest.TestCase):
    """D-a: суффикс раннера после отпечатка не протекает в отпечаток."""

    def test_runner_suffix_without_source_marks_is_cut(self):
        snapshot = ("schema=1.0;method=0.0.3;profile=baseline;scale=1;"
                    "plan_fingerprint=FP-TX|059|15;"
                    "work_records=15;repeats=3;statistic=median;volume_unit=документов на повтор")
        self.assertEqual(extract_fingerprint(snapshot), "FP-TX|059|15")

    def test_pair_with_runner_suffix_is_not_false_incomparable(self):
        _, runs = bundle_runs("history-explicit-abc.json")
        a = deepcopy(runs["history-run-a-001"])
        c = runs["history-run-c-001"]
        a["СнимокПлана"] += (";work_records=15;repeats=3;statistic=median;"
                             "volume_unit=документов на повтор")
        result = guest_compare(a, c, "TX_SPLIT_COMMIT")
        self.assertEqual(result["Состояние"], "Сопоставимо", result["Причины"])


class ImportFlagTests(unittest.TestCase):
    """D-b: ПодлежитОтклонениюПриИмпорте только при успешном сохранении."""

    def test_unregistered_metadata_rejects_with_flag(self):
        doc = load_fixture("full.json")
        sim = StorageSim(metadata_registered=False)
        outcome = sim.import_document(doc)
        self.assertTrue(outcome["ПодлежитОтклонениюПриИмпорте"])
        self.assertFalse(outcome["Сохранено"])
        self.assertIn("ДиагностикаГостяJSON", outcome["Причина"])
        self.assertNotIn(doc["ИдентификаторПрогона"], sim.docs)

    def test_success_clears_flag_only_when_saved(self):
        doc = load_fixture("full.json")
        sim = StorageSim()
        outcome = sim.import_document(doc)
        self.assertTrue(outcome["Сохранено"])
        self.assertFalse(outcome["ПодлежитОтклонениюПриИмпорте"])


class BudgetIntegrityTests(unittest.TestCase):
    """D-d: бюджет, испорченный только в строке результата."""

    def test_corrupted_row_budget_is_incomparable(self):
        _, runs = bundle_runs("history-explicit-abc.json")
        c = deepcopy(runs["history-run-c-001"])
        c["Результаты"][0]["ЦелевоеЗначение"] = 999
        result = guest_compare(runs["history-run-a-001"], c, "TX_SPLIT_COMMIT")
        self.assertEqual(result["Состояние"], "Несопоставимо")
        self.assertFalse(result["Сравнимо"])
        joined = " ".join(result["Причины"])
        self.assertIn("Бюджет в сохранённой строке результата", joined)
        self.assertIn("точки плана на стороне C", joined)


class SilentSwallowTests(unittest.TestCase):
    """D-e: блок и статистика не глотаются молча."""

    def test_block_error_becomes_limitation_not_silent_drop(self):
        _, runs = bundle_runs("history-explicit-abc.json")
        c = deepcopy(runs["history-run-c-001"])
        c["ДиагностикаГостяОшибка"] = "invalid: ОкноНачалоUtc не календарная дата"
        result = guest_compare(runs["history-run-a-001"], c, "TX_SPLIT_COMMIT")
        self.assertTrue(result["Сравнимо"])
        self.assertTrue(any("Гостевой блок стороны C не использован" in x
                            for x in result["Ограничения"]))

    def test_stats_exception_limits_and_blocks_direction(self):
        _, runs = bundle_runs("history-explicit-abc.json")
        result = guest_compare(runs["history-run-a-001"], runs["history-run-c-001"],
                               "TX_SPLIT_COMMIT", stats_error="модуль статистики недоступен")
        self.assertTrue(result["ВПределахШума"])
        self.assertIn("не подтверждено", result["Направление"])
        self.assertTrue(any("Статистика ступени недоступна" in x
                            for x in result["Ограничения"]))


class HistoryLimitTests(unittest.TestCase):
    """D-f: обрезка истории видна в результате, не молча."""

    def test_request_101_over_101_available(self):
        page = history_page(total_available=101, requested=101)
        self.assertEqual(page["Запрошено"], 101)
        self.assertEqual(page["Возвращено"], 100)
        self.assertTrue(page["ОбрезаноПоЛимиту"])
        self.assertEqual(page["ВсегоДоступно"], 101)

    def test_request_within_limit_not_truncated(self):
        page = history_page(total_available=101, requested=50)
        self.assertEqual(page["Возвращено"], 50)
        self.assertFalse(page["ОбрезаноПоЛимиту"])
        self.assertEqual(page["ВсегоДоступно"], 101)

    def test_request_over_limit_but_few_available(self):
        page = history_page(total_available=50, requested=101)
        self.assertEqual(page["Возвращено"], 50)
        self.assertTrue(page["ОбрезаноПоЛимиту"])
        self.assertEqual(page["ВсегоДоступно"], 50)

if __name__ == "__main__":
    unittest.main()
