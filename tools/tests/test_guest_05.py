"""Статические проверки хранения и сравнения гостевой диагностики (задача 05).

Проверяется только текст модулей BSL:
- БенчмаркИсторияНагрузки/Module.bsl (валидация ступени, импорт, лимиты);
- БенчмаркХранилищеПрогонов/Module.bsl (ключи снимка плана, объём работы);
- БенчмаркСравнениеЭкспериментов/Module.bsl (явная пара A→C, бюджет);
- БенчмаркРаннер/Module.bsl (проводка блока гостя).

Зеркальные Python-модели логики (валидация ступени, классификация, симулятор
хранилища, обрезка истории, экранирование JSON) и фикстурные прогоны удалены:
они проверяли собственную копию логики, а не BSL, и не могли поймать
расхождение с кодом 1С. Оставлены:
- чистые функции, которые импортирует test_route_ui_links.py
  (load_fixture и guest_compare с зависимостями);
- статические guard'ы по маркерам, порядку и структуре BSL.

Живое исполнение BSL (импорт в ИБ, запись реквизита ДиагностикаГостяJSON)
этим файлом не выполняется.
"""

import json
import re
import unittest
from pathlib import Path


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


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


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
# guest_compare и его зависимости оставлены как опорная реализация для
# test_route_ui_links.py; этот файл их не тестирует.


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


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

    def test_quote_escape_literal_in_bsl_is_verbatim_correct(self):
        # Регрессия validate-edt: литерал кавычки в ЭкранироватьСтрокуДляJSON.
        history = self.history
        correct = '\tРезультат = СтрЗаменить(Результат, """", "\\""");'
        self.assertIn(correct, history)
        broken = '\tРезультат = СтрЗаменить(Результат, """", "\\"");'
        self.assertNotIn(broken, history)


if __name__ == "__main__":
    unittest.main()
