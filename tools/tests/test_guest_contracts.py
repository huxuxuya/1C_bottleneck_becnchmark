"""Схемы фикстур гостевой диагностики (задача 00).

Проверяет, что примеры в benchmarks/fixtures/guest/ соответствуют
docs/guest-contracts.md: базовая схема BenchmarkRun/1 не изменена,
гостевой блок «ДиагностикаГостя» аддитивен, старая запись без блока
читается как «нет новых свидетельств», а запись, выданная за содержащую
новые свидетельства без паспорта/наблюдений, отклоняется.

Классификатор classify_guest_run — эталонный валидатор контракта на Python;
BSL-реализация той же проверки — задача 05. Этот тест не доказывает живую
работу BSL-модулей: каркасы лишь честно возвращают Доступно=Ложь.
"""

from copy import deepcopy
from datetime import datetime
from pathlib import Path
import json
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
CONTRACT_PATH = ROOT / "docs/guest-contracts.md"
BENCH_CONFIG = ROOT / "edt/benchmark/src/Configuration/Configuration.mdo"
TESTS_CONFIG = ROOT / "edt/BenchmarkTests/src/Configuration/Configuration.mdo"
COMMON_MODULES = ROOT / "edt/benchmark/src/CommonModules"

# Модули, уже реализованные владельцами своих задач (не каркасы 00).
# Каждый такой модуль исключается из проверки заглушечности ЯВНО и с
# причиной; список обязано обновлять обнаружение маркёра каркаса (тест ниже).
IMPLEMENTED_GUEST_MODULES = {
    "БенчмаркВозможностиСреды": "задача 01 реализована автором probes: паспорт доступных измерений гостевой среды",
    "БенчмаркСтатистикаНагрузки": "задача 02 реализована автором statistics: статистика и критерии пригодности ступеней (guest-stats/2)",
    # Обнаружен реализованным при исправлении 00 по ревью (параллельная
    # работа triage): в исходном поручении на фикс его не было.
    "БенчмаркПравилаДиагностики": "задача 03 реализована автором triage параллельно: диагностические правила и маршруты по фактам",
    "БенчмаркПрофилиНагрузки": "задача 04 реализована автором load: профили и пределы эксперимента, валидатор до старта, снимок плана",
    "БенчмаркИсторияНагрузки": "задача 05 реализована автором comparison: хранение/чтение гостевого блока, валидация ступени, ограниченная история, гостевое сравнение явной пары",
    "БенчмаркИсполнительНагрузки": "задача 06 реализована автором load: координатор фоновых заданий, барьер старта, перекрытие окон, отмена и очистка (черновик по контрактам, живой запуск не проверялся)",
    "БенчмаркРаботникНагрузки": "задача 06 реализована автором load: одна роль нагрузки в фоновом задании, фазы подготовка/прогрев/барьер/измерение/очистка (черновик по контрактам)",
    "БенчмаркПределНагрузки": "задача 07 реализована автором load: граница нагрузки по выполненным ступеням (бюджет P95, ошибки, пропускная способность, восстановление)",
    "БенчмаркВлияниеНагрузок": "задача 08 реализована автором probes: матрица взаимного влияния по готовым сериям при подтверждённом перекрытии окон",
    "БенчмаркПланДиагностики": "задача 09 реализована автором triage: планировщик выбора различающих проверок по выводам задачи 03",
    "БенчмаркЗаключение": "задача 10 реализована автором triage: единая модель заключения для формы и экспорта, передача администратору",
}

GUEST_MODULES = (
    "БенчмаркВозможностиСреды",
    "БенчмаркСтатистикаНагрузки",
    "БенчмаркПравилаДиагностики",
    "БенчмаркПрофилиНагрузки",
    "БенчмаркИсполнительНагрузки",
    "БенчмаркРаботникНагрузки",
    "БенчмаркИсторияНагрузки",
    "БенчмаркПределНагрузки",
    "БенчмаркВлияниеНагрузок",
    "БенчмаркПланДиагностики",
    "БенчмаркЗаключение",
)

ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
RESULT_LIMITS = {
    "КодПробы": 20,
    "НаименованиеПробы": 150,
    "ЕдиницаИзмерения": 20,
    "Статус": 50,
    "Детали": 1024,
}
INTERRUPTED_STATUSES = {"Частично завершён", "Остановлен пользователем"}


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _parse_utc(value):
    """Строгая форма экспорта + реальная календарная проверка."""
    if not isinstance(value, str) or not ISO_UTC.match(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def _valid_utc(value) -> bool:
    return _parse_utc(value) is not None


def _valid_offset(value) -> bool:
    if not isinstance(value, str):
        return False
    match = re.match(r"^([+-])(\d{2}):(\d{2})$", value)
    if not match:
        return False
    hours, minutes = int(match.group(2)), int(match.group(3))
    return hours <= 14 and minutes <= 59


def _norm(value) -> str:
    return value.strip().casefold() if isinstance(value, str) else ""


CONFIDENCE_WHITELIST = {"высокая", "средняя", "низкая", "не определена"}

PASSPORT_STRING_KEYS = (
    "ИдентификаторПрогона", "ВерсияМетодики", "ВерсияСхемы", "СхемаОбмена",
    "РежимПрогона", "РежимИБ", "ТипКлиента", "ТипСУБД", "УзелИсполнения",
)
OBSERVATION_STRING_KEYS = (
    "Идентификатор", "ИдентификаторТочки", "КодПробы", "КодМетодики",
    "Операция", "Единица", "Вариант", "Статус",
)
CONCLUSION_STRING_KEYS = (
    "Идентификатор", "Участок", "Влияние", "СтатусВнешнейГипотезы",
    "СледующаяПроверка", "Адресат",
)


def validate_base_run(doc: dict) -> list:
    """Повторяет существенные проверки существующего BenchmarkRun/1.

    Паритет с БенчмаркРаннер.ЗагрузитьПрогонИзJSON: непустые Результаты,
    непустые текстовые поля в пределах длин регистра, даты НачалоUtc/
    КонецUtc в строгой UTC-форме экспорта (без суффиксов Z/+03:00),
    паспорта не длиннее 1024 символов.
    """
    errors = []
    if not isinstance(doc, dict):
        return ["Документ не объект"]
    if doc.get("СхемаОбмена") != "BenchmarkRun/1":
        errors.append("СхемаОбмена не BenchmarkRun/1")
    if not isinstance(doc.get("ИдентификаторПрогона"), str) or not doc["ИдентификаторПрогона"].strip():
        errors.append("ИдентификаторПрогона пуст или не строка")
    for field in ("НачалоUtc", "КонецUtc"):
        if field in doc:
            value = doc[field]
            if not isinstance(value, str):
                errors.append(f"{field} не строка")
            elif value and not _valid_utc(value):
                errors.append(f"{field} не в строгой UTC-форме экспорта или не календарная дата")
    passports = doc.get("ПаспортаСистем")
    if "ПаспортаСистем" in doc:
        if not isinstance(passports, dict):
            errors.append("ПаспортаСистем не объект")
        else:
            for context in ("Клиент", "Сервер"):
                if context in passports:
                    value = passports[context]
                    if not isinstance(value, str) or len(value) > 1024:
                        errors.append(f"ПаспортаСистем.{context} не строка или длиннее 1024")
    results = doc.get("Результаты")
    if not isinstance(results, list) or not results:
        errors.append("Результаты пусты или не массив")
        return errors
    for i, row in enumerate(results):
        if not isinstance(row, dict):
            errors.append(f"Результаты[{i}] не объект")
            continue
        for field, limit in RESULT_LIMITS.items():
            value = row.get(field)
            if not isinstance(value, str) or value == "" or len(value) > limit:
                errors.append(f"Результаты[{i}].{field} отсутствует, пусто, не строка или длиннее {limit}")
        for field in ("ЗначениеМетрики", "ЦелевоеЗначение", "Баллы", "Индекс", "КонтрольнаяСумма"):
            if not _is_number(row.get(field)):
                errors.append(f"Результаты[{i}].{field} отсутствует или не число")
        if not _valid_utc(row.get("ДатаПрогона")):
            errors.append(f"Результаты[{i}].ДатаПрогона не в строгой UTC-форме или не календарная дата")
    return errors


def _passport_is_valid(passport, run_id) -> bool:
    if not isinstance(passport, dict):
        return False
    for key in PASSPORT_STRING_KEYS:
        value = passport.get(key)
        if not isinstance(value, str) or not value.strip():
            return False
    if passport["ИдентификаторПрогона"] != run_id:
        return False
    if passport["СхемаОбмена"] != "BenchmarkRun/1":
        return False
    profile = passport.get("Профиль")
    if not isinstance(profile, dict):
        return False
    if not isinstance(profile.get("Код"), str) or not profile["Код"].strip():
        return False
    if not _is_number(profile.get("МасштабНагрузки")) or profile["МасштабНагрузки"] <= 0:
        return False
    keys = passport.get("КлючиДанных")
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k.strip() for k in keys):
        return False
    budgets = passport.get("Бюджеты")
    if not isinstance(budgets, dict) or not budgets:
        return False
    if not all(_is_number(v) and v > 0 for v in budgets.values()):
        return False
    limits = passport.get("Пределы")
    if not isinstance(limits, dict) or not limits:
        return False
    availability = passport.get("Доступность")
    if not isinstance(availability, dict):
        return False
    for area in ("ФоновыеЗадания", "NativeAPI", "КлиентскиеВызовы"):
        entry = availability.get(area)
        if not isinstance(entry, dict):
            return False
        if not isinstance(entry.get("Доступно"), bool) or not isinstance(entry.get("Причина"), str):
            return False
    run_availability = passport.get("ДоступностьПрогона")
    if not isinstance(run_availability, dict):
        return False
    if not isinstance(run_availability.get("Доступно"), bool):
        return False
    if not isinstance(run_availability.get("Причина"), str):
        return False
    return True


def _observation_is_valid(obs, run_id, result_rows) -> bool:
    if not isinstance(obs, dict):
        return False
    for key in OBSERVATION_STRING_KEYS:
        value = obs.get(key)
        if not isinstance(value, str) or not value.strip():
            return False
    if obs.get("ИдентификаторПрогона") != run_id:
        return False
    for key in ("НомерПовтора", "НомерПопытки"):
        value = obs.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            return False
    if not isinstance(obs.get("Ошибки"), str):
        return False
    if not _is_number(obs.get("Значение")):
        return False
    volume = obs.get("ФактическийОбъём")
    if not _is_number(volume) or volume <= 0:
        return False
    if not isinstance(obs.get("ЕдиницаОбъёма"), str) or not obs["ЕдиницаОбъёма"].strip():
        return False
    begin, end = _parse_utc(obs.get("НачалоUtc")), _parse_utc(obs.get("КонецUtc"))
    if begin is None or end is None or end < begin:
        return False
    if not _valid_offset(obs.get("СмещениеЧасовогоПояса")):
        return False
    # Код наблюдения обязан существовать среди строк Результаты,
    # а Значение/Единица — совпадать со строкой-источником.
    row = result_rows.get(obs["КодПробы"])
    if row is None:
        return False
    if obs["Единица"] != row.get("ЕдиницаИзмерения"):
        return False
    if obs["Значение"] != row.get("ЗначениеМетрики"):
        return False
    duration_ms = obs.get("ДлительностьМс")
    if obs["Единица"] == "мс":
        if not _is_number(duration_ms) or duration_ms != obs["Значение"]:
            return False
    elif duration_ms is not None:
        return False
    return True


def classify_guest_run(doc: dict) -> str:
    """Классификация по docs/guest-contracts.md §2, §6, §7.

    Возвращает: legacy_no_new_evidence | invalid | unavailable |
    interrupted | complete. Никогда не бросает: любая порча типов,
    календаря или ссылок даёт invalid.
    """
    if not isinstance(doc, dict):
        return "invalid"
    if "ДиагностикаГостя" not in doc:
        return "legacy_no_new_evidence"
    guest = doc.get("ДиагностикаГостя")
    if not isinstance(guest, dict):
        return "invalid"
    if guest.get("ВерсияКонтракта") != "guest/1":
        return "invalid"
    for key in ("Паспорт", "Наблюдения", "Ступени", "Контроли", "Выводы"):
        if key not in guest:
            return "invalid"
    if "Сравнение" in guest and guest["Сравнение"] is not None and not isinstance(guest["Сравнение"], dict):
        return "invalid"
    passport = guest["Паспорт"]
    observations = guest["Наблюдения"]
    steps = guest["Ступени"]
    controls = guest["Контроли"]
    conclusions = guest["Выводы"]
    if not isinstance(observations, list) or not isinstance(steps, list):
        return "invalid"
    if not isinstance(controls, list) or not isinstance(conclusions, list):
        return "invalid"
    run_id = doc.get("ИдентификаторПрогона")
    if not _passport_is_valid(passport, run_id):
        return "invalid"
    availability = passport["ДоступностьПрогона"]
    # §7.2: недоступный прогон — пустые наблюдения И пустые выводы
    # с явной причиной; любое содержимое делает запись противоречивой.
    if availability["Доступно"] is False:
        if not availability["Причина"].strip():
            return "invalid"
        if observations or conclusions:
            return "invalid"
        return "unavailable"
    if availability["Доступно"] is not True:
        return "invalid"
    results = doc.get("Результаты")
    if not isinstance(results, list):
        return "invalid"
    result_rows = {}
    for row in results:
        if isinstance(row, dict) and isinstance(row.get("КодПробы"), str):
            result_rows.setdefault(row["КодПробы"], row)
    ids = []
    for obs in observations:
        if not _observation_is_valid(obs, run_id, result_rows):
            return "invalid"
        ids.append(obs["Идентификатор"])
    if len(ids) != len(set(ids)):
        return "invalid"
    known_refs = set(ids)
    for step in steps:
        if not isinstance(step, dict) or not isinstance(step.get("Идентификатор"), str) or not step["Идентификатор"].strip():
            return "invalid"
        known_refs.add(step["Идентификатор"])
    for control in controls:
        if not isinstance(control, dict):
            return "invalid"
        if not isinstance(control.get("Идентификатор"), str) or not control["Идентификатор"].strip():
            return "invalid"
        refs = control.get("СсылкиНаНаблюдения")
        if not isinstance(refs, list) or not refs:
            return "invalid"
        if any(ref not in ids for ref in refs):
            return "invalid"
        known_refs.add(control["Идентификатор"])
    for conclusion in conclusions:
        if not isinstance(conclusion, dict):
            return "invalid"
        for key in CONCLUSION_STRING_KEYS:
            value = conclusion.get(key)
            if not isinstance(value, str) or not value.strip():
                return "invalid"
        for key in ("Противоречия", "Альтернативы"):
            if not isinstance(conclusion.get(key), list):
                return "invalid"
        refs = conclusion.get("СсылкиНаФакты")
        if not isinstance(refs, list) or not refs:
            return "invalid"
        if any(ref not in known_refs for ref in refs):
            return "invalid"
        if _norm(conclusion.get("УверенностьЛокализации")) not in CONFIDENCE_WHITELIST:
            return "invalid"
    status = doc.get("СтатусПрогона")
    if status in INTERRUPTED_STATUSES:
        for conclusion in conclusions:
            limits = conclusion.get("Ограничения")
            if not isinstance(limits, list) or not limits or not all(
                isinstance(item, str) and item.strip() for item in limits
            ):
                return "invalid"
            if _norm(conclusion["УверенностьЛокализации"]) == "высокая":
                return "invalid"
        return "interrupted"
    if status != "Завершён":
        return "invalid"
    # Завершён + гостевой блок без наблюдений ≠ успешный полный прогон.
    if not observations:
        return "invalid"
    return "complete"


class GuestFixtureSchemaTests(unittest.TestCase):
    def test_all_fixtures_pass_base_benchmark_run_1_schema(self) -> None:
        for name in ("full.json", "interrupted.json", "legacy.json", "unavailable.json"):
            with self.subTest(fixture=name):
                doc = load_fixture(name)
                self.assertEqual(validate_base_run(doc), [], name)

    def test_full_fixture_is_complete_and_tx_pair_is_end_to_end(self) -> None:
        doc = load_fixture("full.json")
        self.assertEqual(classify_guest_run(doc), "complete")
        codes = {row["КодПробы"] for row in doc["Результаты"]}
        self.assertIn("TX_SPLIT_COMMIT", codes)
        self.assertIn("TX_BATCH_COMMIT", codes)
        # Миграционный ключ хранилища: 059/060 и коды метрик.
        observations = doc["ДиагностикаГостя"]["Наблюдения"]
        by_code = {o["КодПробы"]: o for o in observations}
        self.assertEqual(by_code["TX_SPLIT_COMMIT"]["КодМетодики"], "059")
        self.assertEqual(by_code["TX_SPLIT_COMMIT"]["Операция"], "db.transaction.split_ms")
        self.assertEqual(by_code["TX_BATCH_COMMIT"]["КодМетодики"], "060")
        self.assertEqual(by_code["TX_BATCH_COMMIT"]["Операция"], "db.transaction.batch_ms")
        # Компактные детали существующего TX-формата не обрезаны на 1024.
        for row in doc["Результаты"]:
            if row["КодПробы"].startswith("TX_"):
                self.assertIn("tx_repeat_data=", row["Детали"])
                self.assertIn("planned_repeats=3", row["Детали"])
                self.assertLess(len(row["Детали"]), 1024)
        # Явная пара сравнения A→C, а не «последний прогон».
        comparison = doc["ДиагностикаГостя"]["Сравнение"]
        self.assertNotEqual(comparison["ИсходныйID"], comparison["ПовторныйID"])
        self.assertEqual(comparison["ПовторныйID"], doc["ИдентификаторПрогона"])

    def test_interrupted_fixture_is_not_complete(self) -> None:
        doc = load_fixture("interrupted.json")
        self.assertEqual(classify_guest_run(doc), "interrupted")
        self.assertIn(doc["СтатусПрогона"], INTERRUPTED_STATUSES)
        for conclusion in doc["ДиагностикаГостя"]["Выводы"]:
            self.assertNotEqual(conclusion["УверенностьЛокализации"], "Высокая")
            self.assertTrue(conclusion.get("Ограничения"))

    def test_legacy_fixture_reads_as_no_new_evidence(self) -> None:
        doc = load_fixture("legacy.json")
        self.assertNotIn("ДиагностикаГостя", doc)
        self.assertEqual(classify_guest_run(doc), "legacy_no_new_evidence")

    def test_unavailable_fixture_is_not_empty_success(self) -> None:
        doc = load_fixture("unavailable.json")
        self.assertEqual(classify_guest_run(doc), "unavailable")
        guest = doc["ДиагностикаГостя"]
        self.assertEqual(guest["Наблюдения"], [])
        self.assertEqual(guest["Выводы"], [])
        availability = guest["Паспорт"]["ДоступностьПрогона"]
        self.assertFalse(availability["Доступно"])
        self.assertTrue(availability["Причина"].strip())
        # Строка пробы честно помечена Недоступно, а не нулевым успехом.
        self.assertEqual(doc["Результаты"][0]["Статус"], "Недоступно")


class GuestNegativeScenarioTests(unittest.TestCase):
    def test_old_record_presented_as_new_evidence_is_rejected(self) -> None:
        # Обязательный отрицательный сценарий: старая запись + блок с выводом,
        # но без паспорта и наблюдений.
        doc = deepcopy(load_fixture("legacy.json"))
        doc["ДиагностикаГостя"] = {
            "ВерсияКонтракта": "guest/1",
            "Выводы": [{
                "Идентификатор": "fake-conclusion",
                "УверенностьЛокализации": "Высокая",
                "СсылкиНаФакты": [],
            }],
        }
        self.assertEqual(classify_guest_run(doc), "invalid")

    def test_unknown_contract_version_is_rejected(self) -> None:
        doc = deepcopy(load_fixture("full.json"))
        doc["ДиагностикаГостя"]["ВерсияКонтракта"] = "guest/99"
        self.assertEqual(classify_guest_run(doc), "invalid")

    def test_completed_claim_without_observations_is_rejected(self) -> None:
        doc = deepcopy(load_fixture("full.json"))
        doc["ДиагностикаГостя"]["Наблюдения"] = []
        doc["ДиагностикаГостя"]["Выводы"] = []
        self.assertEqual(classify_guest_run(doc), "invalid")

    def test_unavailable_cannot_be_relabelled_as_available_success(self) -> None:
        doc = deepcopy(load_fixture("unavailable.json"))
        doc["ДиагностикаГостя"]["Паспорт"]["ДоступностьПрогона"] = {"Доступно": True, "Причина": ""}
        doc["СтатусПрогона"] = "Завершён"
        self.assertEqual(classify_guest_run(doc), "invalid")

    def test_dangling_conclusion_reference_is_rejected(self) -> None:
        doc = deepcopy(load_fixture("full.json"))
        doc["ДиагностикаГостя"]["Выводы"][0]["СсылкиНаФакты"] = ["obs-missing"]
        self.assertEqual(classify_guest_run(doc), "invalid")

    def test_interrupted_cannot_claim_high_confidence(self) -> None:
        doc = deepcopy(load_fixture("interrupted.json"))
        doc["ДиагностикаГостя"]["Выводы"][0]["УверенностьЛокализации"] = "Высокая"
        self.assertEqual(classify_guest_run(doc), "invalid")



class GuestForgeRegressionTests(unittest.TestCase):
    """Регрессии по независимому ревью задачи 00 (benchmark-comparison)."""

    def test_forge_legacy_as_new_evidence_is_rejected(self) -> None:
        # FORGE: минимально собранный блок поверх старой записи не complete.
        doc = deepcopy(load_fixture("legacy.json"))
        doc["ДиагностикаГостя"] = {
            "ВерсияКонтракта": "guest/1",
            "Паспорт": {"ДоступностьПрогона": {"Доступно": True, "Причина": ""}},
            "Наблюдения": [{
                "Идентификатор": "x1",
                "ИдентификаторПрогона": doc["ИдентификаторПрогона"],
                "НачалоUtc": "2026-12-01T09:01:00",
                "КонецUtc": "2026-12-01T09:01:01",
            }],
            "Ступени": [],
            "Контроли": [],
            "Выводы": [{
                "Идентификатор": "forge-1",
                "Участок": "подделанный участок",
                "Влияние": "подделанное влияние",
                "СсылкиНаФакты": [],
                "Противоречия": [],
                "Альтернативы": [],
                "УверенностьЛокализации": "Высокая",
                "СтатусВнешнейГипотезы": "Не подтверждена",
                "СледующаяПроверка": "нет",
                "Адресат": "DBA",
            }],
            "Сравнение": None,
        }
        self.assertEqual(classify_guest_run(doc), "invalid")

    def test_confidence_case_bypass_at_interrupted_is_rejected(self) -> None:
        for variant in ("высокая", "Высокая ", " ВЫСОКАЯ"):
            with self.subTest(confidence=variant):
                doc = deepcopy(load_fixture("interrupted.json"))
                doc["ДиагностикаГостя"]["Выводы"][0]["УверенностьЛокализации"] = variant
                self.assertEqual(classify_guest_run(doc), "invalid")

    def test_invalid_calendar_date_in_observation_is_rejected(self) -> None:
        doc = deepcopy(load_fixture("full.json"))
        doc["ДиагностикаГостя"]["Наблюдения"][0]["НачалоUtc"] = "2026-99-99T10:01:50"
        self.assertEqual(classify_guest_run(doc), "invalid")

    def test_type_corruption_is_invalid_not_crash(self) -> None:
        mutations = {
            "ДоступностьПрогона bool вместо объекта": lambda d: d["ДиагностикаГостя"]["Паспорт"].update({"ДоступностьПрогона": True}),
            "Ступени строка": lambda d: d["ДиагностикаГостя"].update({"Ступени": "строка"}),
            "Наблюдения строка": lambda d: d["ДиагностикаГостя"].update({"Наблюдения": "строка"}),
            "Паспорт список": lambda d: d["ДиагностикаГостя"].update({"Паспорт": []}),
            "Выводы объект": lambda d: d["ДиагностикаГостя"].update({"Выводы": {}}),
            "СсылкиНаФакты строка": lambda d: d["ДиагностикаГостя"]["Выводы"][0].update({"СсылкиНаФакты": "obs-059-1"}),
            "Наблюдение не объект": lambda d: d["ДиагностикаГостя"].update({"Наблюдения": ["x"]}),
        }
        for label, mutate in mutations.items():
            with self.subTest(mutation=label):
                doc = deepcopy(load_fixture("full.json"))
                mutate(doc)
                self.assertEqual(classify_guest_run(doc), "invalid", label)

    def test_unavailable_with_content_is_rejected(self) -> None:
        with_obs = deepcopy(load_fixture("unavailable.json"))
        with_obs["ДиагностикаГостя"]["Наблюдения"] = [{
            "Идентификатор": "should-not-exist",
            "ИдентификаторПрогона": with_obs["ИдентификаторПрогона"],
        }]
        self.assertEqual(classify_guest_run(with_obs), "invalid")
        with_conclusion = deepcopy(load_fixture("unavailable.json"))
        with_conclusion["ДиагностикаГостя"]["Выводы"] = [{"Идентификатор": "nope"}]
        self.assertEqual(classify_guest_run(with_conclusion), "invalid")

    def test_interrupted_conclusion_without_limitations_is_rejected(self) -> None:
        doc = deepcopy(load_fixture("interrupted.json"))
        doc["ДиагностикаГостя"]["Выводы"][0]["Ограничения"] = []
        self.assertEqual(classify_guest_run(doc), "invalid")
        doc2 = deepcopy(load_fixture("interrupted.json"))
        del doc2["ДиагностикаГостя"]["Выводы"][0]["Ограничения"]
        self.assertEqual(classify_guest_run(doc2), "invalid")

    def test_utc_offset_format_is_validated(self) -> None:
        for bad in ("UTC+3", "+3:00", "+99:00", "03:00", ""):
            with self.subTest(offset=bad):
                doc = deepcopy(load_fixture("full.json"))
                doc["ДиагностикаГостя"]["Наблюдения"][0]["СмещениеЧасовогоПояса"] = bad
                self.assertEqual(classify_guest_run(doc), "invalid")

    def test_base_schema_parity_with_bsl_import(self) -> None:
        cases = {}
        doc = deepcopy(load_fixture("full.json"))
        doc["ПаспортаСистем"]["Сервер"] = "я" * 1025
        cases["паспорт длиннее 1024"] = doc
        doc = deepcopy(load_fixture("full.json"))
        doc["НачалоUtc"] = "2026-12-13T10:00:00Z"
        cases["суффикс Z в НачалоUtc"] = doc
        doc = deepcopy(load_fixture("full.json"))
        doc["КонецUtc"] = "2026-12-13T10:05:00+03:00"
        cases["суффикс +03:00 в КонецUtc"] = doc
        doc = deepcopy(load_fixture("full.json"))
        doc["НачалоUtc"] = "2026-99-99T10:00:00"
        cases["некалендарная НачалоUtc"] = doc
        doc = deepcopy(load_fixture("full.json"))
        doc["Результаты"][0]["КодПробы"] = ""
        cases["пустой КодПробы"] = doc
        doc = deepcopy(load_fixture("full.json"))
        doc["Результаты"] = []
        cases["пустые Результаты"] = doc
        for label, mutated in cases.items():
            with self.subTest(case=label):
                self.assertNotEqual(validate_base_run(mutated), [], label)


class GuestFixtureBudgetTests(unittest.TestCase):
    """Фикстуры не врут: бюджеты и единицы — как в БенчмаркРаннер."""

    def test_runner_budgets_at_scale_1(self) -> None:
        doc = load_fixture("full.json")
        rows = {r["КодПробы"]: r for r in doc["Результаты"]}
        # БенчмаркРаннер: TX Макс(20,250*Масштаб) / Макс(15,150*Масштаб),
        # 026 цель 500 нс/итер. Масштаб фикстуры = 1.
        self.assertEqual(rows["TX_SPLIT_COMMIT"]["ЦелевоеЗначение"], 250)
        self.assertEqual(rows["TX_BATCH_COMMIT"]["ЦелевоеЗначение"], 150)
        self.assertEqual(rows["BSL_ADAPTIVE_SPEED"]["ЦелевоеЗначение"], 500)
        for row in rows.values():
            expected_index = row["ЦелевоеЗначение"] / row["ЗначениеМетрики"] * 100
            self.assertAlmostEqual(row["Индекс"], expected_index, places=3)
            self.assertAlmostEqual(row["Баллы"], round(expected_index, 1), places=1)
        budgets = doc["ДиагностикаГостя"]["Паспорт"]["Бюджеты"]
        self.assertEqual(budgets["TX_SPLIT_COMMIT"], 250)
        self.assertEqual(budgets["TX_BATCH_COMMIT"], 150)
        self.assertEqual(doc["ДиагностикаГостя"]["Паспорт"]["ТипСУБД"], "Не определён средствами BSL")

    def test_026_observation_unit_agrees_with_result_row(self) -> None:
        doc = load_fixture("full.json")
        row = next(r for r in doc["Результаты"] if r["КодПробы"] == "BSL_ADAPTIVE_SPEED")
        obs = next(o for o in doc["ДиагностикаГостя"]["Наблюдения"] if o["КодПробы"] == "BSL_ADAPTIVE_SPEED")
        self.assertEqual(obs["Операция"], "bsl.iteration.mean_ns")
        self.assertEqual(row["ЕдиницаИзмерения"], "нс/итер")
        self.assertEqual(obs["Единица"], row["ЕдиницаИзмерения"])
        self.assertEqual(obs["Значение"], row["ЗначениеМетрики"])
        self.assertIsNone(obs["ДлительностьМс"])

    def test_comparison_field_name_matches_code(self) -> None:
        comparison = load_fixture("full.json")["ДиагностикаГостя"]["Сравнение"]
        self.assertIn("АбсолютнаяРазница", comparison)
        self.assertNotIn("АбсолютнаяРазницаМс", comparison)
        # До=60, После=42: -18 и -30% от исходного значения.
        self.assertEqual(comparison["АбсолютнаяРазница"], -18)
        self.assertAlmostEqual(comparison["ОтносительнаяРазницаПроцентов"], -30.0)


class GuestModuleRegistrationTests(unittest.TestCase):
    def test_contract_document_exists_and_pins_key_migrations(self) -> None:
        text = CONTRACT_PATH.read_text(encoding="utf-8")
        for marker in ("BenchmarkRun/1", "guest/1", "TX_SPLIT_COMMIT",
                       "TX_BATCH_COMMIT", "059", "060", "старая запись"):
            self.assertIn(marker, text)

    def test_both_configurations_are_valid_xml(self) -> None:
        for path in (BENCH_CONFIG, TESTS_CONFIG):
            with self.subTest(config=str(path)):
                ET.parse(path)

    def test_guest_modules_registered_once_in_benchmark_only(self) -> None:
        bench = [e.text for e in ET.parse(BENCH_CONFIG).getroot() if e.text]
        tests = [e.text for e in ET.parse(TESTS_CONFIG).getroot() if e.text]
        for name in GUEST_MODULES:
            with self.subTest(module=name):
                self.assertEqual(bench.count(f"CommonModule.{name}"), 1)
                # BenchmarkTests — 102 модуля Тест_* + 1 служебная утилита (+ Гость01/
                # продуктивных общих модулей там не живёт.
                self.assertNotIn(f"CommonModule.{name}", tests)

    def test_guest_module_files_are_honest_stubs(self) -> None:
        uuids = []
        for name in GUEST_MODULES:
            with self.subTest(module=name):
                module_dir = COMMON_MODULES / name
                source = (module_dir / "Module.bsl").read_text(encoding="utf-8")
                if name in IMPLEMENTED_GUEST_MODULES:
                    # Явное исключение с причиной; маркёр каркаса обязан
                    # отсутствовать, иначе список врёт и его надо обновить.
                    self.assertNotIn("КАРКАС задачи 00", source, IMPLEMENTED_GUEST_MODULES[name])
                else:
                    # Нереализованные модули: проверка честности заглушки
                    # не ослаблена — маркёр каркаса и Доступно=Ложь обязательны.
                    self.assertIn("КАРКАС задачи 00", source, name)
                    self.assertIn('Вставить("Доступно", Ложь)', source)
                    self.assertIn("не реализован", source)
                self.assertNotIn("ИлиЕсли", source)
                mdo = ET.parse(module_dir / f"{name}.mdo").getroot()
                self.assertEqual(mdo.findtext("name"), name)
                self.assertEqual(mdo.findtext("server"), "true")
                self.assertEqual(mdo.findtext("externalConnection"), "true")
                uuid = mdo.get("uuid") or ""
                self.assertRegex(uuid, r"^60000000-0000-4000-8000-0000000006\d\d$")
                uuids.append(uuid)
        self.assertEqual(len(uuids), len(set(uuids)))


if __name__ == "__main__":
    unittest.main()
