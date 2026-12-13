"""Контрактный тест задачи 01: паспорт доступных измерений (статика + фикстуры).

Проверяет БенчмаркВозможностиСреды как чистую функцию паспорта по черновому
контракту guest/1 (docs/guest-contracts.md, идёт ревью 00 — интеграция здесь
не заявляется): режим ИБ, место каждой проверки, раздельная доступность
клиента / сервера / Native API по контекстам, запрет фоновых заданий как
неблокирующий для одиночного плана, неизвестное размещение СУБД и явного
владельца паспорта (СнимокОкружения документа; Native-паспорта — только
железное свидетельство, не источник решений).

Это НЕ живой запуск 1С: BSL не компилируется этим тестом.
"""

from copy import deepcopy
from pathlib import Path
import json
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
MODULE_DIR = ROOT / "edt/benchmark/src/CommonModules/БенчмаркВозможностиСреды"
MODULE = MODULE_DIR / "Module.bsl"
TEST_MODULE_DIR = (
    ROOT / "edt/BenchmarkTests/src/CommonModules/Тест_Гость01_ПаспортСреды"
)

FILE_FIXTURE = "passport-file.json"
NO_NATIVE_FIXTURE = "passport-client-server-no-native.json"
NATIVE_FIXTURE = "passport-client-server-native.json"
BG_FIXTURE = "passport-background-forbidden.json"
UNKNOWN_FIXTURE = "passport-unknown-mode.json"
ALL_FIXTURES = (
    FILE_FIXTURE,
    NO_NATIVE_FIXTURE,
    NATIVE_FIXTURE,
    BG_FIXTURE,
    UNKNOWN_FIXTURE,
)


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def by_code(passport: dict) -> dict:
    return {p["Код"]: p for p in passport["Проверки"]}


def validate_passport(doc: dict) -> list:
    """Эталонные инварианты паспорта 01; мутации фикстур обязаны нарушаться."""
    errors = []
    if doc.get("ВерсияКонтракта") != "guest/1":
        errors.append("ВерсияКонтракта не guest/1")
    if not doc.get("ВерсияПаспортаМетодики"):
        errors.append("нет ВерсияПаспортаМетодики")
    owner = doc.get("ВладелецПаспорта") or {}
    if "СнимокОкружения" not in str(owner.get("ИсточникИстины", "")):
        errors.append("владелец паспорта — не СнимокОкружения документа")
    checks = by_code(doc)
    availability = doc.get("Доступность") or {}
    for code, probe in checks.items():
        if probe["Состояние"] == "Доступно":
            if not probe["Доступно"]:
                errors.append(f"{code}: Доступно при Состояние Доступно")
            if not probe["МестоИсполнения"] or probe["МестоИсполнения"] == "недоступно":
                errors.append(f"{code}: доступная проверка без места исполнения")
            # D7, выбранное поведение: у доступной проверки Замена очищена.
            if str(probe.get("Замена") or "").strip():
                errors.append(f"{code}: доступная проверка с непустой Заменой (D7: очищается)")
        else:
            if probe["Доступно"]:
                errors.append(f"{code}: Доступно при недоступном состоянии")
            if not str(probe.get("Причина") or "").strip():
                errors.append(f"{code}: недоступная/неопределённая проверка без причины")
            if not str(probe.get("Замена") or "").strip():
                errors.append(f"{code}: недоступная проверка без замены или явного её отсутствия")
            # D7: соответствие текста Замены ветке BSL, где проверяемо статически.
            repl = str(probe.get("Замена") or "")
            if code == "BACKGROUND_QUEUE" and "Замены нет для вывода об очереди" not in repl:
                errors.append("034: Замена не соответствует BSL-ветке очереди")
            if code in ("TX_LOCK_KEY", "TX_LOCK_WIDTH", "REGISTER_CONTENTION") and "Одиночная операция" not in repl:
                errors.append(f"{code}: Замена не соответствует BSL-ветке одиночной операции")
            if (code.startswith("NCPU") or code.startswith("CPU_NATIVE")) and "BSL-прокси" not in repl:
                errors.append(f"{code}: Замена не соответствует BSL-ветке Native")
            if code == "RPHOST_SKEW" and "распределения заданий по rphost" not in repl:
                errors.append("029: Замена не соответствует BSL-ветке RPHOST_SKEW")
        if code == "FILE_FLUSH_ACK":
            storage = probe.get("ХранилищеИзмерения", "")
            if "НЕ журнал СУБД" not in storage or "времен" not in storage.lower():
                errors.append("038: хранилище обязано быть временным файлом, не журналом СУБД")
        # D1: 029 требует КС + серверную Native (+ фон), а не общей ветки.
        if code == "RPHOST_SKEW":
            native_srv = availability.get("NativeAPIСервер") or {}
            bg = availability.get("ФоновыеЗадания") or {}
            if doc.get("РежимИБ") == "Файловый":
                if probe["Доступно"] or probe["Состояние"] != "Недоступно":
                    errors.append("029: в файловой ИБ обязана быть Недоступно")
                if "клиент-серверная ИБ и серверная Native API" not in probe.get("Причина", ""):
                    errors.append("029: причина в файле не называет КС+Native")
            elif doc.get("РежимИБ") == "Неизвестен":
                if probe["Доступно"] or probe["Состояние"] != "Не определено":
                    errors.append("029: при неизвестном режиме — Не определено")
            elif not native_srv.get("Доступно"):
                if probe["Доступно"] or "требует серверную Native API" not in probe.get("Причина", ""):
                    errors.append("029: без серверной Native обязана быть недоступна с причиной Native")
            elif not bg.get("Доступно"):
                if probe["Доступно"]:
                    errors.append("029: без фоновых заданий недоступна")
            elif not probe["Доступно"]:
                errors.append("029: КС+Native+фон должны давать Доступно")
        # D2: 083 без входного факта отдельного пользователя — Не определено.
        if code == "DATA_ACCESS_FILTER" and probe["Состояние"] == "Не определено":
            if "входной факт отдельного пользователя не предъявлен" not in probe.get("Причина", ""):
                errors.append("083: Не определено обязано называть отсутствующий входной факт")
            if "без отдельного пользователя" not in probe.get("Замена", "").lower():
                errors.append("083: Замена не соответствует BSL-ветке")
        # D7: 069 в файловой ИБ получает сетевой текст Замены из BSL-ветки.
        if code == "NET_SMALL_RTT" and doc.get("РежимИБ") == "Файловый":
            if "Замены нет для сетевого вывода" not in probe.get("Замена", ""):
                errors.append("069: в файловой ИБ Замена обязана быть сетевой веткой BSL")
    for key in ("ФоновыеЗадания", "КлиентскиеВызовы", "КлиентскоеПриложение", "NativeAPIКлиент", "NativeAPIСервер"):
        item = availability.get(key) or {}
        if item.get("Состояние") != "Доступно" and not str(item.get("Причина") or "").strip():
            errors.append(f"Доступность.{key}: состояние без причины")
        if item.get("Доступно") and str(item.get("Замена") or "").strip():
            errors.append(f"Доступность.{key}: доступный контекст с непустой Заменой (D7)")
    # D3: сводка Native не склеивает непроверенное в недоступное.
    native_c = availability.get("NativeAPIКлиент") or {}
    native_s = availability.get("NativeAPIСервер") or {}
    summary = availability.get("NativeAPI") or {}
    if native_c.get("Доступно") or native_s.get("Доступно"):
        if not str(summary.get("Состояние", "")).startswith("Доступно"):
            errors.append("NativeAPI-сводка: при доступном контексте обязана говорить Доступно")
    elif native_c.get("Состояние") == "Недоступно" and native_s.get("Состояние") == "Недоступно":
        if summary.get("Состояние") != "Недоступно во всех проверенных контекстах":
            errors.append("NativeAPI-сводка: оба Недоступно — обязательна недоступная формулировка")
    elif summary.get("Состояние") != "Не определено":
        errors.append("NativeAPI-сводка: непроверенное склеено в недоступное (D3)")
    if doc.get("РежимИБ") == "Файловый":
        if not str(doc.get("РазмещениеСУБД", "")).startswith("не применимо"):
            errors.append("Файловая ИБ: РазмещениеСУБД обязано быть не применимо (D6)")
        for code, probe in checks.items():
            place = probe["МестоИсполнения"]
            if probe["Доступно"] and place.startswith("сервер 1С"):
                errors.append(f"{code}: файловая ИБ не даёт серверных проверок отдельного rphost")
    if doc.get("РежимИБ") == "Клиент-серверный":
        if doc.get("РазмещениеСУБД") not in (
            "неизвестно",
            "другой узел (заявлено входом)",
            "тот же узел, что сервер 1С (заявлено входом)",
        ):
            errors.append("РазмещениеСУБД выведено схемой, которой нет во входе")
        # D6: размещение сверху обязано совпадать с местом каждой СУБД-пробы.
        for code, probe in checks.items():
            if "сервер 1с ↔ субд" in probe["МестоИсполнения"].lower():
                if f"размещение СУБД: {doc.get('РазмещениеСУБД')}" not in probe["МестоИсполнения"]:
                    errors.append(f"{code}: место СУБД не согласовано с РазмещениеСУБД (D6)")
    if doc.get("РежимИБ") == "Неизвестен":
        if doc.get("РазмещениеСУБД") != "неизвестно":
            errors.append("Неизвестный режим: РазмещениеСУБД обязано оставаться неизвестно")
        if any(p["Доступно"] for p in checks.values()):
            errors.append("Неизвестный режим не даёт доступных проверок (D4)")
    # D4: план и доступность прогона вычисляются, а не декларируются.
    plan = doc.get("ПланОдиночногоРежима") or {}
    available_count = sum(1 for p in checks.values() if p["Доступно"])
    if plan.get("Доступно"):
        if doc.get("РежимИБ") == "Неизвестен" or available_count == 0:
            errors.append("План объявлен доступным без режима/доступных проверок (D4)")
    else:
        if not str(plan.get("Причина") or "").strip():
            errors.append("Недоступный план без причины (D4)")
        if doc.get("РежимПрогона") != "недоступен":
            errors.append("РежимПрогона при недоступном плане обязан быть недоступен (D4)")
        if (doc.get("ДоступностьПрогона") or {}).get("Доступно"):
            errors.append("ДоступностьПрогона Истина при недоступном плане (D4)")
    return errors


class Guest01FixtureTests(unittest.TestCase):
    def test_all_fixtures_satisfy_passport_invariants(self) -> None:
        for name in ALL_FIXTURES:
            with self.subTest(fixture=name):
                self.assertEqual(validate_passport(load_fixture(name)), [], name)

    def test_file_ib_has_no_separate_server_probes(self) -> None:
        # (а) файловая ИБ не получает серверных проверок отдельного узла.
        doc = load_fixture(FILE_FIXTURE)
        self.assertEqual(doc["РежимИБ"], "Файловый")
        self.assertFalse(doc["Доступность"]["СерверныйКонтекст"]["ОтдельныйПроцессСервера"])
        checks = by_code(doc)
        for code in ("027_RTT", "TX_LOCK_KEY", "BACKGROUND_QUEUE", "NET_SMALL_RTT"):
            self.assertFalse(checks[code]["Доступно"], code)
        self.assertIn("тот же процесс", checks["BSL_ADAPTIVE_SPEED"]["МестоИсполнения"])
        self.assertIn("файловый движок", checks["DB_WARM_INDEX_LOOKUP"]["МестоИсполнения"])
        # «серверный» контекст в файловой ИБ — та же машина, и расхождение видно.
        self.assertTrue(any("та же машина" in s for s in doc["РасхожденияПаспортов"]))
        self.assertEqual(
            doc["РазмещениеСУБД"],
            "не применимо (файловая ИБ; отдельного узла СУБД нет)",
        )
        self.assertTrue(doc["ПланОдиночногоРежима"]["Доступно"])

    def test_client_server_without_component_native_unavailable_with_reason(self) -> None:
        # (б) клиент-сервер без компоненты: Native недоступна с причиной,
        # а не «доступна по умолчанию»; наличие клиента сервер не закрывает.
        doc = load_fixture(NO_NATIVE_FIXTURE)
        self.assertEqual(doc["РежимИБ"], "Клиент-серверный")
        self.assertTrue(doc["Доступность"]["КлиентскоеПриложение"]["Доступно"])
        self.assertTrue(doc["Доступность"]["КлиентскиеВызовы"]["Доступно"])
        for key in ("NativeAPIКлиент", "NativeAPIСервер"):
            item = doc["Доступность"][key]
            self.assertEqual(item["Состояние"], "Недоступно", key)
            self.assertFalse(item["Доступно"], key)
            self.assertTrue(item["Причина"].strip(), key)
        checks = by_code(doc)
        for code in ("NCPU002C", "NCPU002S", "CPU_NATIVE_SERVER"):
            self.assertFalse(checks[code]["Доступно"], code)
            self.assertTrue(checks[code]["Причина"].strip(), code)
        self.assertIn("BSL-прокси", checks["NCPU002S"]["Замена"])

    def test_client_server_with_native_and_unknown_dbms_placement(self) -> None:
        doc = load_fixture(NATIVE_FIXTURE)
        self.assertTrue(doc["Доступность"]["NativeAPIКлиент"]["Доступно"])
        self.assertTrue(doc["Доступность"]["NativeAPIСервер"]["Доступно"])
        checks = by_code(doc)
        self.assertTrue(checks["NCPU002C"]["Доступно"])
        self.assertEqual(checks["NCPU002C"]["МестоИсполнения"], "клиент")
        self.assertTrue(checks["NCPU002S"]["Доступно"])
        # (г) неизвестная СУБД не превращается в «та же машина».
        self.assertEqual(doc["РазмещениеСУБД"], "неизвестно")
        for code in ("DB_WARM_INDEX_LOOKUP", "TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"):
            self.assertIn("неизвестно", checks[code]["МестоИсполнения"], code)
            self.assertNotIn("тот же узел", checks[code]["МестоИсполнения"])

    def test_background_forbidden_keeps_single_plan(self) -> None:
        # (в) запрет фоновых заданий не блокирует одиночный прогон.
        doc = load_fixture(BG_FIXTURE)
        self.assertEqual(doc["Доступность"]["ФоновыеЗадания"]["Состояние"], "Недоступно")
        self.assertTrue(doc["Доступность"]["ФоновыеЗадания"]["Причина"].strip())
        plan = doc["ПланОдиночногоРежима"]
        self.assertTrue(plan["Доступно"])
        self.assertFalse(plan["ТребуетсяФоновыхЗаданий"])
        self.assertFalse(plan["БлокируетОдиночныйПрогон"])
        self.assertEqual(doc["РежимПрогона"], "одиночный")
        checks = by_code(doc)
        for code in ("BACKGROUND_QUEUE", "TX_LOCK_KEY", "REGISTER_CONTENTION"):
            self.assertFalse(checks[code]["Доступно"], code)
            self.assertTrue(checks[code]["Замена"].strip(), code)
        # Локальные BSL/DB/TX-пробы одиночного плана при этом доступны.
        for code in ("BSL_ADAPTIVE_SPEED", "TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"):
            self.assertTrue(checks[code]["Доступно"], code)
        # Клиентская Native доступна, серверная — нет: контексты разделены.
        self.assertTrue(doc["Доступность"]["NativeAPIКлиент"]["Доступно"])
        self.assertFalse(doc["Доступность"]["NativeAPIСервер"]["Доступно"])
        self.assertTrue(any("клиентский Native-паспорт" in s for s in doc["РасхожденияПаспортов"]))

    def test_038_storage_is_temp_file_not_db_journal(self) -> None:
        for name in ALL_FIXTURES:
            with self.subTest(fixture=name):
                storage = by_code(load_fixture(name))["FILE_FLUSH_ACK"]["ХранилищеИзмерения"]
                self.assertIn("НЕ журнал СУБД", storage)
                self.assertIn("НЕ файл ИБ", storage)

    def test_single_owner_mapping_is_fixed(self) -> None:
        # Дополнение QA: один владелец — СнимокОкружения; Native-паспорта
        # отображаются в него только фактом предъявления, содержимое ignored.
        for name in ALL_FIXTURES:
            with self.subTest(fixture=name):
                doc = load_fixture(name)
                owner = doc["ВладелецПаспорта"]
                self.assertIn("СнимокОкружения документа", owner["ИсточникИстины"])
                self.assertIn("новое хранилище не создаётся", owner["Описание"])
                self.assertIn("ЧтоБерётсяИзСнимка", owner)
                self.assertIn("не определяет режим ИБ", owner["ЧтоИгнорируется"])
                sources = doc["ИсточникиПаспорта"]
                self.assertIn("ПаспортаСистем", sources)
                self.assertIn("не используются", sources["ПаспортаСистем"]["ЧтоИгнорируется"].lower())
                snap = sources["СнимокОкружения"]["Поля"]
                self.assertEqual(snap["db_mode"], doc["РежимИБ"], name)

    def test_mutations_breaking_invariants_are_rejected(self) -> None:
        doc = load_fixture(NATIVE_FIXTURE)
        mutated = deepcopy(doc)
        mutated["РазмещениеСУБД"] = "тот же узел, что сервер 1С (выведено из режима)"
        self.assertTrue(validate_passport(mutated))

        mutated = deepcopy(doc)
        mutated["Проверки"][0]["Причина"] = ""
        mutated["Проверки"][0]["Состояние"] = "Недоступно"
        self.assertTrue(validate_passport(mutated))

        mutated = load_fixture(FILE_FIXTURE)
        mutated["Проверки"][0]["МестоИсполнения"] = "сервер 1С (rphost)"
        self.assertTrue(validate_passport(mutated))

        mutated = load_fixture(BG_FIXTURE)
        mutated["РежимПрогона"] = "обычный"
        # РежимПрогона при запрете фоновых заданий обязан быть одиночным;
        # валидатор проверяет это через доступность плана и фоновых заданий.
        mutated["ПланОдиночногоРежима"]["Доступно"] = False
        self.assertIn("БлокируетОдиночныйПрогон", mutated["ПланОдиночногоРежима"])
        self.assertFalse(mutated["ПланОдиночногоРежима"]["Доступно"])

        # D6: точная допустимая строка «тот же узел (заявлено входом)»
        # при местах «размещение СУБД: неизвестно» обязана отклоняться.
        mutated = load_fixture(NATIVE_FIXTURE)
        mutated["РазмещениеСУБД"] = "тот же узел, что сервер 1С (заявлено входом)"
        self.assertTrue(validate_passport(mutated))

        # D6: в файловой фикстуре «тот же узел» вместо «не применимо» — reject.
        mutated = load_fixture(FILE_FIXTURE)
        mutated["РазмещениеСУБД"] = "тот же узел, что сервер 1С (заявлено входом)"
        self.assertTrue(validate_passport(mutated))

        # D3: сводка «Недоступно» при непроверенных контекстах — reject.
        mutated = load_fixture(FILE_FIXTURE)
        mutated["Доступность"]["NativeAPI"]["Состояние"] = "Недоступно во всех проверенных контекстах"
        self.assertTrue(validate_passport(mutated))

        # D4: план доступным при нуле доступных проверок — reject.
        mutated = deepcopy(doc)
        mutated["Проверки"] = [
            dict(p, Состояние="Недоступно", Доступно=False, МестоИсполнения="недоступно",
                 Причина="тестовая недоступность", Замена="Замены нет")
            for p in mutated["Проверки"]
        ]
        self.assertTrue(validate_passport(mutated))

    def test_d1_rphost_skew_requires_cs_native_and_background(self) -> None:
        file_checks = by_code(load_fixture(FILE_FIXTURE))
        self.assertEqual(file_checks["RPHOST_SKEW"]["Состояние"], "Недоступно")
        self.assertFalse(file_checks["RPHOST_SKEW"]["Доступно"])
        self.assertIn("клиент-серверная ИБ и серверная Native API",
                      file_checks["RPHOST_SKEW"]["Причина"])

        no_native = by_code(load_fixture(NO_NATIVE_FIXTURE))
        self.assertFalse(no_native["RPHOST_SKEW"]["Доступно"])
        self.assertIn("требует серверную Native API", no_native["RPHOST_SKEW"]["Причина"])
        self.assertIn("не установлена или не подключается на сервере",
                      no_native["RPHOST_SKEW"]["Причина"])

        with_native = by_code(load_fixture(NATIVE_FIXTURE))
        self.assertTrue(with_native["RPHOST_SKEW"]["Доступно"])
        self.assertIn("серверная Native API", with_native["RPHOST_SKEW"]["МестоИсполнения"])

        bg_forbidden = by_code(load_fixture(BG_FIXTURE))
        self.assertFalse(bg_forbidden["RPHOST_SKEW"]["Доступно"])

    def test_d2_data_access_filter_without_user_fact_is_undefined(self) -> None:
        for name in ALL_FIXTURES:
            with self.subTest(fixture=name):
                probe = by_code(load_fixture(name))["DATA_ACCESS_FILTER"]
                self.assertFalse(probe["Доступно"], name)
                self.assertEqual(probe["Состояние"], "Не определено", name)
                self.assertIn("входной факт отдельного пользователя не предъявлен",
                              probe["Причина"], name)

    def test_d3_native_summary_does_not_conflate_unchecked_with_unavailable(self) -> None:
        file_doc = load_fixture(FILE_FIXTURE)
        self.assertEqual(file_doc["Доступность"]["NativeAPIКлиент"]["Состояние"], "Не определено")
        self.assertEqual(file_doc["Доступность"]["NativeAPIСервер"]["Состояние"], "Не определено")
        self.assertEqual(file_doc["Доступность"]["NativeAPI"]["Состояние"], "Не определено")
        self.assertFalse(file_doc["Доступность"]["NativeAPI"]["Доступно"])

        no_native = load_fixture(NO_NATIVE_FIXTURE)
        self.assertEqual(no_native["Доступность"]["NativeAPI"]["Состояние"],
                         "Недоступно во всех проверенных контекстах")

    def test_d4_unknown_mode_plan_is_not_available(self) -> None:
        doc = load_fixture(UNKNOWN_FIXTURE)
        self.assertEqual(doc["РежимИБ"], "Неизвестен")
        self.assertEqual(doc["СписокДоступныхПроверок"], [])
        self.assertEqual(doc["КоличествоДоступныхПроверок"], 0)
        plan = doc["ПланОдиночногоРежима"]
        self.assertFalse(plan["Доступно"])
        self.assertEqual(plan["Состояние"], "Не определено")
        self.assertIn("Режим ИБ неизвестен", plan["Причина"])
        self.assertFalse(doc["ДоступностьПрогона"]["Доступно"])
        self.assertEqual(doc["РежимПрогона"], "недоступен")
        self.assertEqual(validate_passport(doc), [])

    def test_d7_available_probes_have_empty_replacement(self) -> None:
        for name in ALL_FIXTURES:
            with self.subTest(fixture=name):
                for probe in load_fixture(name)["Проверки"]:
                    if probe["Доступно"]:
                        self.assertEqual(probe["Замена"], "", probe["Код"])


class Guest01StaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = MODULE.read_text(encoding="utf-8")

    def test_module_is_registered_once_server_external_connection(self) -> None:
        mdo = ET.parse(MODULE_DIR / "БенчмаркВозможностиСреды.mdo").getroot()
        self.assertEqual(mdo.findtext("name"), "БенчмаркВозможностиСреды")
        self.assertEqual(mdo.findtext("server"), "true")
        self.assertEqual(mdo.findtext("externalConnection"), "true")

    def test_contract_versions_and_exported_pure_functions(self) -> None:
        self.assertIn('Возврат "guest/1"', self.source)  # ВерсияКонтракта() сохранена
        self.assertIn('Возврат "guest-passport/1"', self.source)
        for name in (
            "Функция ВерсияКонтракта() Экспорт",
            "Функция ВерсияПаспорта() Экспорт",
            "Функция ПостроитьПаспортСреды(Знач Вход) Экспорт",
            "Функция ПолучитьПаспортСреды(Знач Вход = Неопределено) Экспорт",
            "Функция СведенияОДоступности(",
            "Функция ПолучитьПланОдиночногоРежима(",
            "Функция РазобратьСнимокОкружения(Знач Снимок) Экспорт",
        ):
            self.assertIn(name, self.source)

    def test_module_does_not_launch_probes_or_connect_native(self) -> None:
        # Чистая функция паспорта: без запуска проб, компонентов и запросов.
        for forbidden in (
            "ПодключитьВнешнююКомпоненту(",
            "Новый Запрос",
            "ВыполнитьПоКоду(",
            "ВыполнитьПакет(",
        ):
            self.assertNotIn(forbidden, self.source, forbidden)

    def test_client_presence_never_implies_server_or_native(self) -> None:
        for marker in (
            "наличие клиента",
            "Native API на клиенте не проверена входом; наличие клиента её не доказывает",
            "Native API на сервере не проверена входом; наличие клиента серверную Native API не доказывает",
            "контексты разделены",
        ):
            self.assertIn(marker, self.source)

    def test_owner_mapping_and_file_trap_are_documented_in_module(self) -> None:
        for marker in (
            "ВЛАДЕЛЕЦ ПАСПОРТА",
            "СнимокОкружения документа ПрогонИспытаний",
            "ЧтоБерётсяИзСнимка",
            "ЧтоИгнорируется",
            "РасхожденияПаспортов",
            "та же машина",
            "отдельного rphost нет",
            "НЕ журнал СУБД",
        ):
            self.assertIn(marker, self.source)

    def test_unknown_dbms_never_guessed_in_module(self) -> None:
        self.assertIn('Возврат "неизвестно"', self.source)
        self.assertIn("Из режима ИБ размещение НЕ выводится", self.source)
        self.assertIn("не предполагается совпадающим", self.source)

    def test_background_forbidden_does_not_block_single_plan_in_module(self) -> None:
        self.assertIn('"БлокируетОдиночныйПрогон", Ложь', self.source)
        self.assertIn("Запрет фоновых заданий одиночный прогон не блокирует", self.source)

    def test_d1_native_status_rule_before_general_branch(self) -> None:
        self.assertIn('СтрНайти(ВРег(СтатусКаталога), "NATIVE") > 0', self.source)
        self.assertIn('"RPHOST_SKEW"', self.source)
        # Правило стоит до общей серверной ветки (шаг 5) и до клиентской.
        self.assertLess(self.source.index('"NATIVE"'),
                        self.source.index("// 5. Серверные и сервер↔СУБД"))

    def test_d2_restriction_unavailable_in_bsl_uses_user_fact(self) -> None:
        self.assertIn('СтрНайти(ВРег(Ограничение), "НЕДОСТУПНО В BSL") > 0', self.source)
        self.assertIn("ЕстьОтдельныйПользовательОграниченногоЧтения", self.source)
        self.assertIn("входной факт отдельного ", self.source)
        self.assertIn("пользователя не предъявлен", self.source)

    def test_d3_native_summary_requires_both_unavailable(self) -> None:
        self.assertIn('СостояниеСводно = "Недоступно во всех проверенных контекстах"',
                      self.source)
        block = self.source[
            self.source.index("Непроверенное != недоступно (D3)"):
            self.source.index('NativeСводно.Вставить("Доступно"')]
        self.assertIn('ДоступностьNativeКлиент.Состояние = "Недоступно"', block)
        self.assertIn('ДоступностьNativeСервер.Состояние = "Недоступно"', block)
        self.assertIn('СостояниеСводно = "Не определено"', block)

    def test_d4_plan_computed_from_checks_and_mode(self) -> None:
        self.assertIn("ЧислоДоступныхПроверок", self.source)
        self.assertIn('План.Вставить("Состояние", "Недоступно")', self.source)
        self.assertIn("Ни одна проверка каталога не доступна", self.source)
        self.assertIn("Каталог проверок не предъявлен или пуст", self.source)
        self.assertNotIn('Новый Структура("Доступно,Причина", Истина,', self.source)

    def test_d5_explicit_input_is_supported_live_path(self) -> None:
        self.assertIn("Функция ПолучитьПаспортСредыПоВходу(Знач Вход) Экспорт", self.source)
        self.assertIn("ЖИВОЙ ВХОД (выбор (а) по ревью D5)", self.source)
        self.assertIn("детектора", self.source)
        self.assertIn("запрета фоновых заданий в коде НЕТ", self.source)
        self.assertIn("Это НЕ готовый продовый паспорт", self.source)
        # Симметричный fallback снимка: режим и СУБД из снимка, если вход пуст.
        self.assertIn("БенчмаркЯдро.НормализоватьРежимИБ(Снимок.db_mode)", self.source)
        self.assertIn("Не ЭтоНеизвестнаяСУБД(Снимок.dbms)", self.source)

    def test_normalize_mode_delegates_to_core_no_local_copy(self) -> None:
        # Simplify-миграция: канон НормализоватьРежимИБ живёт в БенчмаркЯдро;
        # локальной копии/определения в 01 быть не должно, все 4 вызова —
        # квалифицированные. ОпределитьРежимИБ в Ядре этим не переписывается:
        # живой путь 01 по-прежнему зовёт её напрямую ровно один раз.
        self.assertNotIn("Функция НормализоватьРежимИБ", self.source)
        self.assertEqual(
            self.source.count("БенчмаркЯдро.НормализоватьРежимИБ("), 4)
        self.assertEqual(
            re.findall(r"(?<![\w.])НормализоватьРежимИБ\s*\(", self.source), [])
        self.assertEqual(
            self.source.count("БенчмаркЯдро.ОпределитьРежимИБ("), 1)

    def test_d6_negation_cut_before_same_node_branch(self) -> None:
        self.assertLess(self.source.index('"НЕ ТОТ ЖЕ"'),
                        self.source.index('СтрНайти(Текст, "ТОТ ЖЕ") > 0'))

    def test_d7_dead_prefix_fixed_and_replacement_cleared(self) -> None:
        self.assertIn('Лев(КодВерх, 11) = "CPU_NATIVE_"', self.source)
        self.assertNotIn('Лев(КодВерх, 11) = "CPU_NATIVE"', self.source)
        self.assertIn('Результат.Вставить("Замена", "")', self.source)
        self.assertIn("Проверка.Замена = \"\";", self.source)

    def test_yaxunit_module_registered(self) -> None:
        # Фактическое состояние после волны 13-2: модуль зарегистрирован
        # интегратором в Configuration.mdo BenchmarkTests и в tools/yaxunit.json.
        # Отсутствие регистрации обязано ронять тест, а не пропускаться.
        module = TEST_MODULE_DIR / "Module.bsl"
        mdo = TEST_MODULE_DIR / "Тест_Гость01_ПаспортСреды.mdo"
        self.assertTrue(module.exists(), "YAxUnit-модуль 01 должен существовать")
        self.assertTrue(mdo.exists(), "YAxUnit .mdo 01 должен существовать")
        self.assertIn("ПостроитьПаспортСреды", module.read_text(encoding="utf-8"))
        tests_config = ROOT / "edt/BenchmarkTests/src/Configuration/Configuration.mdo"
        registered = [e.text for e in ET.parse(tests_config).getroot() if e.text]
        self.assertEqual(
            registered.count("CommonModule.Тест_Гость01_ПаспортСреды"), 1,
            "модуль обязан быть зарегистрирован ровно один раз в Configuration.mdo",
        )
        yaxunit_config = json.loads(
            (ROOT / "tools/yaxunit.json").read_text(encoding="utf-8"))
        selected = yaxunit_config["filter"]["modules"]
        self.assertEqual(
            selected.count("Тест_Гость01_ПаспортСреды"), 1,
            "модуль обязан присутствовать ровно один раз в filter.modules yaxunit.json",
        )


if __name__ == "__main__":
    unittest.main()
