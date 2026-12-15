"""UI01: эталонные входы маршрута (route-ui) как данные.

Ожидания зафиксированы автором UI01 ДО реализации маршрута (UI02/UI03)
по docs/guest-diagnostics/route-ui/contract.md и acceptance.md.
Тест проверяет только внутреннюю непротиворечивость фикстур как данных:
составной ключ измерения, разрешимость ссылок (кроме специально битых
кейсов), наличие секретов-маркеров во входе, числовую самосогласованность
сравнений B03/B05. Он НЕ вызывает будущий код маршрута и не пинит
имена его функций.
"""

import json
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[2] / "benchmarks" / "fixtures" / "route-ui"

ALL_IDS = {f"A{i:02d}" for i in range(1, 13)} | {f"B{i:02d}" for i in range(1, 9)}
# Живые прогоны не покрываются синтетическими данными; их владелец — UI07.
LIVE_ONLY = {"A02", "A06", "A11"}

EXPECTED_REGISTRY = {
    "01-empty-no-block.json": {"A01"},
    "02-normal-7-of-7.json": {"A03", "A09"},
    "03-two-deviations-bsl-tx.json": {"A04", "A05"},
    "04-incomplete-6-of-7.json": {"A10"},
    "05-corrupted-block.json": {"A10"},
    "06-legacy-no-new-fields.json": {"A10", "B06"},
    "07-duplicate-probe-code.json": {"A10"},
    "08-secret-markers.json": {"A12", "B07"},
    "09-shared-measurement-two-branches.json": {"B01"},
    "10-cycle-and-lost-parent.json": {"B02"},
    "11-compare-026-a-b.json": {"B03", "A08"},
    "12-compare-026-mean-vs-p95.json": {"B04"},
    "13-compare-026-different-volume.json": {"B04"},
    "14-compare-026-different-ib-mode.json": {"B04"},
    "15-compare-026-unconfirmed-parallelism.json": {"B04"},
    "16-compare-026-missing-methodology.json": {"B04"},
    "17-unknown-vm-cpu-separate-dbms.json": {"B05"},
    "18-reimport-package.json": {"B06", "B08"},
    "19-control-only-slow-stand.json": {"B08"},
    "20a-tx-pair-batch-wins.json": {"A07"},
    "20b-tx-pair-reverse.json": {"A07"},
    "20c-tx-pair-noise.json": {"A07"},
    "21-repeat-c-linked-to-a.json": {"A08"},
}

MEASUREMENT_LIST_KEYS = {"ИзмеренияМаршрута", "Измерения", "ИзмеренияПары"}
ALLOWED_KEY_TYPES = {"Попытка", "Агрегат", "ПовторTX", "ПлоскаяСтрока"}


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def load_all():
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(FIXTURES.glob("*.json"))}


def walk(node):
    """Все вложенные dict/list входa (включая списки измерений и пары)."""
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from walk(item)


def measurement_lists(vhod):
    """Списки измерений и одиночные измерения из любой ветки Входа."""
    lists = []
    for node in walk(vhod):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in MEASUREMENT_LIST_KEYS and isinstance(value, list):
                    lists.append(value)
                if key == "Измерение" and isinstance(value, dict):
                    lists.append([value])
    return lists


def all_measurements(vhod):
    return [m for lst in measurement_lists(vhod) for m in lst if isinstance(m, dict)]


def composite(m):
    return (f"{m['ИдентификаторПрогона']}|{m['ИдентификаторТочки']}|"
            f"{m['НомерПовтора']}|{m['НомерПопытки']}")


class RouteUiFixturesTest(unittest.TestCase):
    def test_registry_and_coverage(self):
        fixtures = load_all()
        self.assertEqual(set(fixtures), set(EXPECTED_REGISTRY))
        covered = set()
        for name, doc in fixtures.items():
            with self.subTest(fixture=name):
                self.assertEqual(set(doc["ПокрытиеПриёмки"]), EXPECTED_REGISTRY[name])
                self.assertTrue(set(doc["ПокрытиеПриёмки"]) <= ALL_IDS)
                self.assertTrue(doc["ТестовыйСтенд"])
                self.assertIn("Синтетика", doc["Происхождение"])
                for key in ("Сценарий", "Вход", "ОжидаемыйРезультат"):
                    self.assertIn(key, doc)
            covered |= set(doc["ПокрытиеПриёмки"])
        # Все A/B покрыты данными, кроме живых A02/A06/A11 (UI07).
        self.assertEqual(covered, ALL_IDS - LIVE_ONLY)

    def test_composite_keys_unique_and_consistent(self):
        for name, doc in load_all().items():
            for lst in measurement_lists(doc["Вход"]):
                keys = [composite(m) for m in lst if "ИдентификаторТочки" in m]
                with self.subTest(fixture=name):
                    self.assertEqual(len(keys), len(set(keys)), "дубль составного ключа в одном списке")
                for m in lst:
                    if "ИдентификаторТочки" not in m:
                        continue
                    with self.subTest(fixture=name, measurement=composite(m)):
                        if "ИдентификаторИзмерения" in m:
                            self.assertEqual(m["ИдентификаторИзмерения"], composite(m))
                        self.assertIn(m["ВидКлюча"], ALLOWED_KEY_TYPES)
                        self.assertIsInstance(m["НомерПовтора"], int)
                        self.assertIsInstance(m["НомерПопытки"], int)
                        self.assertGreaterEqual(m["НомерПовтора"], 0)
                        self.assertGreaterEqual(m["НомерПопытки"], 0)
                        if m["ВидКлюча"] in ("Агрегат", "ПлоскаяСтрока"):
                            self.assertEqual((m["НомерПовтора"], m["НомерПопытки"]), (0, 0))

    def test_references_resolvable_except_declared_broken(self):
        for name, doc in load_all().items():
            vhod = doc["Вход"]
            declared = set(doc["ОжидаемыйРезультат"].get("ОжидаемыеНеразрешённыеСсылки", []))
            known_obs = set()
            for node in walk(vhod):
                if isinstance(node, dict) and "Наблюдения" in node and isinstance(node["Наблюдения"], list):
                    known_obs |= {o.get("Идентификатор") for o in node["Наблюдения"] if isinstance(o, dict)}
            known_obs |= {m.get("ИдентификаторНаблюденияГостя") for m in all_measurements(vhod)}
            known_ids = {x for x in known_obs if x} | {composite(m) for m in all_measurements(vhod)} | declared
            with self.subTest(fixture=name):
                for node in walk(vhod):
                    if isinstance(node, dict) and isinstance(node.get("СсылкиНаФакты"), list):
                        self.assertTrue(set(node["СсылкиНаФакты"]) <= known_ids,
                                        f"неразрешённые СсылкиНаФакты: {set(node['СсылкиНаФакты']) - known_ids}")
                    if isinstance(node, dict) and isinstance(node.get("СвязиВетвей"), list):
                        node_ids = {n.get("ИдентификаторУзла") for n in node["СвязиВетвей"]}
                        for n in node["СвязиВетвей"]:
                            parent = n.get("ИдентификаторРодителя") or ""
                            if parent:
                                self.assertIn(parent, node_ids | declared)
                            ref = n.get("ИдентификаторИзмерения")
                            if ref:
                                self.assertIn(ref, known_ids)

    def test_secret_markers_present_in_input(self):
        doc = load("08-secret-markers.json")
        markers = doc["ОжидаемыйРезультат"]["ОжидаемыйПакет"]["МаркерыДляИсключенияИзПакета"]
        self.assertGreaterEqual(len(set(markers)), 5)
        serialized = json.dumps(doc["Вход"], ensure_ascii=False)
        for marker in markers:
            with self.subTest(marker=marker):
                self.assertTrue(marker.startswith("SECRET_MARKER_"))
                self.assertIn(marker, serialized)

    def test_corrupted_block_string_is_unparseable(self):
        doc = load("05-corrupted-block.json")
        with self.assertRaises(json.JSONDecodeError):
            json.loads(doc["Вход"]["ДиагностикаГостяСтрока"])

    def test_b03_percent_recomputed_from_inputs(self):
        doc = load("11-compare-026-a-b.json")
        sides = doc["Вход"]["ПараСравнения"]
        va = sides["A"]["Измерение"]["Значение"]
        vb = sides["B"]["Измерение"]["Значение"]
        self.assertEqual((va, vb), (600, 500))
        expected = doc["ОжидаемыйРезультат"]
        self.assertEqual(expected["ОтносительнаяРазницаПроцентов"], (va - vb) / vb * 100)
        self.assertEqual(expected["АбсолютнаяРазница"], va - vb)
        self.assertEqual(expected["Решение"], "Сопоставимо")
        # Условия одинаковы, кроме видимого CPU гостя в снимках.
        ma, mb = sides["A"]["Измерение"], sides["B"]["Измерение"]
        for field in ("КодМетрики", "Единица", "Статистика", "ФактическийОбъём", "РазмерВыборки"):
            self.assertEqual(ma[field], mb[field], field)
        self.assertEqual(sides["A"]["Паспорт"]["ВерсияМетодики"],
                         sides["B"]["Паспорт"]["ВерсияМетодики"])
        self.assertEqual(sides["A"]["Паспорт"]["РежимИБ"], sides["B"]["Паспорт"]["РежимИБ"])

    def test_b04_variants_have_reason_and_no_percent(self):
        for name in ("12-compare-026-mean-vs-p95.json", "13-compare-026-different-volume.json",
                     "14-compare-026-different-ib-mode.json",
                     "15-compare-026-unconfirmed-parallelism.json",
                     "16-compare-026-missing-methodology.json"):
            with self.subTest(fixture=name):
                expected = load(name)["ОжидаемыйРезультат"]
                self.assertNotEqual(expected["Решение"], "Сопоставимо")
                self.assertIsNone(expected["Процент"])
                self.assertIsNone(expected["Победитель"])
                self.assertTrue(expected["ПричиныНесопоставимости"])
                self.assertTrue(all(r.get("Код") for r in expected["ПричиныНесопоставимости"]))
                # D4: каждое различающее поле причины присутствует во входе со значениями сторон из ожидания.
                sides = load(name)["Вход"]["ПараСравнения"]
                for reason in expected["ПричиныНесопоставимости"]:
                    field = reason["Поле"]
                    for side_key, expected_key in (("A", "ЗначениеA"), ("B", "ЗначениеB")):
                        side = sides[side_key]
                        actual = side["Измерение"].get(field, side["Паспорт"].get(field, "<отсутствует>"))
                        self.assertEqual(actual, reason[expected_key],
                                         f"{name}/{side_key}/{field}")
        # 15: значения причины должны быть представлены во входе (A подтверждено, B — нет).
        doc15 = load("15-compare-026-unconfirmed-parallelism.json")
        meas_a = doc15["Вход"]["ПараСравнения"]["A"]["Измерение"]
        meas_b = doc15["Вход"]["ПараСравнения"]["B"]["Измерение"]
        self.assertIs(meas_a["ПодтвержденоПерекрытие"], True)
        self.assertEqual(meas_a["ЗапрошеноПараллелизм"], 4)
        self.assertIs(meas_b["ПодтвержденоПерекрытие"], False)
        self.assertEqual(meas_b["ЗапрошеноПараллелизм"], 4)

    def test_b05_zero_base_and_unknown_snapshot_sources(self):
        doc = load("17-unknown-vm-cpu-separate-dbms.json")
        expected = doc["ОжидаемыйРезультат"]
        self.assertIsNone(expected["Процент"])
        self.assertEqual(expected["ПричинаОтсутствияПроцента"], "НулеваяБаза")
        # D4: нулевая база и направление оп./с берутся из входов, а не только из ожидания.
        meas = {k: doc["Вход"]["ПараСравнения"][k]["Измерение"] for k in ("A", "B")}
        self.assertEqual(meas["B"]["Значение"], 0)
        self.assertGreater(meas["A"]["Значение"], 0)
        self.assertEqual(meas["A"]["Единица"], meas["B"]["Единица"])
        self.assertEqual(meas["A"]["НаправлениеМетрики"], "большеЛучше")
        self.assertEqual(meas["B"]["НаправлениеМетрики"], expected["НаправлениеМетрики"])
        for side_name in ("A", "B"):
            roles = doc["Вход"]["ПараСравнения"][side_name]["СнимокСтенда"]["Роли"]
            with self.subTest(side=side_name):
                self.assertEqual(roles["СУБД"]["ВидимаяМодельCPU"]["ИсточникДанных"], "Неизвестно")
                self.assertEqual(roles["Сервер1С"]["ВидимаяМодельCPU"]["ИсточникДанных"], "Неизвестно")
                # ТипСреды отдельной СУБД не наблюдался: значение и источник согласованы.
                self.assertEqual(roles["СУБД"]["ТипСреды"],
                                 {"Значение": "Неизвестно", "ИсточникДанных": "Неизвестно"})

    def test_b01_shared_measurement_single_inclusion(self):
        doc = load("09-shared-measurement-two-branches.json")
        meas = doc["Вход"]["ИзмеренияМаршрута"]
        first_id = meas[0]["ИдентификаторИзмерения"]
        self.assertEqual([m["ИдентификаторИзмерения"] for m in meas].count(first_id), 1)
        self.assertNotEqual(first_id, meas[1]["ИдентификаторИзмерения"])
        links = [n for n in doc["Вход"]["СвязиВетвей"] if n.get("ИдентификаторИзмерения") == first_id]
        self.assertEqual(len(links), 2)

    def test_b02_cycle_and_missing_parent_declared(self):
        doc = load("10-cycle-and-lost-parent.json")
        parents = {n["ИдентификаторУзла"]: n["ИдентификаторРодителя"] for n in doc["Вход"]["СвязиВетвей"]}
        self.assertEqual(parents["node-a"], "node-b")
        self.assertEqual(parents["node-b"], "node-a")
        self.assertEqual(doc["ОжидаемыйРезультат"]["ОжидаемыеНеразрешённыеСсылки"],
                         ["node-missing-parent"])

    def test_expectations_grounded_in_inputs_06_07_21(self):
        # 06 legacy: во входе нет блока и снимка; ВидКлюча/источник — как в ожидании.
        doc06 = load("06-legacy-no-new-fields.json")
        self.assertEqual(doc06["Вход"]["СхемаОбмена"], "BenchmarkRun/1")
        self.assertNotIn("Блок", doc06["Вход"])
        self.assertNotIn("СнимокСтенда", doc06["Вход"])
        exp06 = doc06["ОжидаемыйРезультат"]
        self.assertEqual(exp06["ОжидаемыйВидКлюча"], "ПлоскаяСтрока")
        self.assertEqual(exp06["ОжидаемыйИсточникСнимка"], "Неизвестно")
        # 07 дубль: ровно два различных составных ключа одного кода пробы.
        doc07 = load("07-duplicate-probe-code.json")
        dup = [m for m in doc07["Вход"]["ИзмеренияМаршрута"]
               if m["ИдентификаторТочки"] == "TX_SPLIT_COMMIT"]
        self.assertEqual(len(dup), 2)
        self.assertEqual(len({composite(m) for m in dup}), 2)
        self.assertEqual(doc07["ОжидаемыйРезультат"]["КоличествоСтрокСКодом"], 2)
        # 21: явная связь ПовторПосле ведёт на A и совпадает с блоком Сравнение и ожиданием.
        doc21 = load("21-repeat-c-linked-to-a.json")
        link = doc21["Вход"]["СвязьПовтора"]
        self.assertEqual(link["ТипСвязи"], "ПовторПосле")
        self.assertEqual(link["ИсходныйИдентификаторПрогона"],
                         doc21["ОжидаемыйРезультат"]["ИсходныйID"])
        self.assertEqual(link["ИсходныйИдентификаторПрогона"],
                         doc21["Вход"]["Блок"]["Сравнение"]["ИсходныйID"])
        self.assertEqual(link["КодОперации"], doc21["Вход"]["Блок"]["Сравнение"]["КодОперации"])

    def test_reimport_same_package_key(self):
        doc = load("18-reimport-package.json")
        first = doc["Вход"]["ПакетИмпорта"]
        second = doc["Вход"]["ПовторныйИмпортТогоЖеПакета"]
        self.assertEqual(first["КлючПовторнойПодачиПакета"], second["КлючПовторнойПодачиПакета"])
        self.assertEqual(first["ПубличныйИдентификаторПакета"],
                         second["ПубличныйИдентификаторПакета"])
        self.assertEqual(doc["ОжидаемыйРезультат"]["ИзмеренийПослеДвухИмпортов"],
                         len(first["Измерения"]))


if __name__ == "__main__":
    unittest.main()
