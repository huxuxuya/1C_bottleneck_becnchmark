"""Пакет route-package/1 (UI05): канонизация, ключ повторной подачи,
белый список и экран секретов B06/B07, дедуп повторного импорта B08.

ЧЕСТНО: тест доказывает эталон канонизации/ключа зеркалом и
согласованность текстов BSL. Живое исполнение BSL в ИБ тестом НЕ
доказано (UI07/CS). Пакет никуда не отправляется: сетевого кода в
построителе нет (статический пин).
"""

import json
import re
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks" / "fixtures" / "route-ui"
LINKS_BSL = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркСвязиМаршрута"
             / "Module.bsl")
STORAGE_BSL = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов"
               / "Module.bsl")
RUNNER_BSL = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер"
              / "Module.bsl")
ROUTE_BSL = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркМаршрутДиагностики"
             / "Module.bsl")

ROLE_FIELDS = [
    "ТипСреды", "ВидимаяМодельCPU", "АрхитектураCPU",
    "ЛогическиеПроцессорыДоступны", "ДоступнаяПамять", "ОС", "ВерсииПО",
    "КлассХранения", "РазмещениеОтносительноРолей",
]
ROLE_NAMES = ["Клиент", "Сервер1С", "СУБД"]
MEAS_FIELDS = [
    "ИдентификаторИзмерения", "ИдентификаторТочки", "КодПробыМетодики",
    "КодМетрики", "ВерсияМетодики", "ВерсияРеализации", "Профиль",
    "РежимИБ", "Вариант", "НомерПовтора", "НомерПопытки", "ВидКлюча",
    "Значение", "Единица", "Бюджет", "Статус", "Статистика",
    "РазмерВыборки", "ФактическийОбъём", "ЕдиницаОбъёма",
    "НаправлениеМетрики", "МестоИсполнения", "ФактическийПараллелизм",
    "ПерекрытиеПодтверждено",
]
SECRET_MARKERS = ("SECRET_MARKER", "PASSWORD", "PWD=", "HOST=", "SERVER=",
                  "DATABASE=", "://", ":/", ":\\")


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _ip_like(token):
    parts = token.split(".")
    if len(parts) != 4:
        return False
    return all(p.isdigit() and 1 <= len(p) <= 3 for p in parts)


CONN_KEYS = {"SERVER", "DATABASE", "HOST", "PWD", "PASSWORD", "UID",
             "USER", "USERID", "DB"}
TRIM_CHARS = ".;,()[]\"'"
CANDIDATE_DELIMITERS = ";,()[]\"'="


def _trim_token(token):
    return token.strip().strip(TRIM_CHARS)


def _candidates(v):
    text = v
    for d in CANDIDATE_DELIMITERS:
        text = text.replace(d, " ")
    out = []
    for part in text.split(" "):
        cand = _trim_token(part)
        if cand:
            out.append(cand)
    return out


def _candidate_secret(cand):
    head = cand
    if ":" in cand:
        left, right = cand.split(":", 1)
        if right and right.isdigit():
            head = left
    if _ip_like(head.strip()):
        return True
    if head.startswith("\\\\"):
        return True
    if head.startswith("/") and head.count("/") >= 2:
        return True
    return False


def clean(v):
    if not isinstance(v, str):
        return v
    upper = v.upper()
    if any(m in upper for m in SECRET_MARKERS):
        return ""
    tokens = v.split(" ")
    for i, tok in enumerate(tokens):
        token_upper = _trim_token(tok).upper()
        if "=" in token_upper and \
                token_upper.split("=", 1)[0] in CONN_KEYS:
            return ""
        if token_upper in CONN_KEYS and i + 1 < len(tokens) \
                and tokens[i + 1].strip().startswith("="):
            return ""
    if any(_candidate_secret(c) for c in _candidates(v)):
        return ""
    return v


def _num(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int) or (isinstance(v, float) and v.is_integer()):
        return str(int(v))
    text = f"{v:.9f}".rstrip("0").rstrip(".")
    return text


def _canon_value(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if _is_number(v):
        return _num(v)
    if isinstance(v, str):
        return clean(v)
    return str(v)


def _seg(s):
    return f"{len(s)}:{s};"


def _field(name, value):
    return _seg(name) + _seg(_canon_value(value))


def _empty_role():
    return {f: {"Значение": "", "ИсточникДанных": "Неизвестно"}
            for f in ROLE_FIELDS}


def build_package(measurements, snapshot=None, run_id="", revision="",
                  links=None):
    """Зеркало БенчмаркСвязиМаршрута.СформироватьПакет (белый список)."""
    roles = {r: _empty_role() for r in ROLE_NAMES}
    stand_id = version = ""
    test_stand = False
    source_roles = None
    if isinstance(snapshot, dict):
        source_roles = snapshot.get("Роли")
        stand_id = clean(str(
            snapshot.get("ПубличныйИдентификаторСтенда", "") or ""))
        version = clean(str(snapshot.get("ВерсияСнимкаСтенда", "") or ""))
        test_stand = snapshot.get("ТестовыйСтенд") is True
    if not isinstance(source_roles, dict) and measurements:
        source_roles = measurements[0].get("Паспорт")
    if isinstance(source_roles, dict):
        for role in ROLE_NAMES:
            src_role = source_roles.get(role)
            if not isinstance(src_role, dict):
                continue
            for f in ROLE_FIELDS:
                src = src_role.get(f)
                if isinstance(src, dict):
                    val = src.get("Значение")
                    if isinstance(val, (str, int, float, bool)):
                        roles[role][f] = {
                            "Значение": clean(val),
                            "ИсточникДанных": clean(str(
                                src.get("ИсточникДанных", "") or "")),
                        }
                elif isinstance(src, (str, int, float)):
                    roles[role][f] = {"Значение": clean(src),
                                      "ИсточникДанных": "Неизвестно"}
    meas_out = []
    seen = set()
    excluded = 0
    for m in measurements or []:
        if not isinstance(m, dict):
            continue
        item = {}
        for f in MEAS_FIELDS:
            val = m.get(f)
            if isinstance(val, (str, int, float, bool)) or val is None:
                item[f] = clean(val)
            else:
                item[f] = None
        mid = str(item.get("ИдентификаторИзмерения") or "")
        if mid:
            dup_key = "id:" + mid
        else:
            # D4(б): без ID дедуп по полному канону содержимого измерения.
            dup_key = "content:" + "".join(
                _field(f, item.get(f)) for f in MEAS_FIELDS)
        if dup_key in seen:
            excluded += 1
            continue
        seen.add(dup_key)
        meas_out.append(item)
    run = str(run_id or "")
    if not run and measurements:
        run = str(measurements[0].get("ИдентификаторПрогона", "") or "")
    profile = ""
    for m in measurements or []:
        p = m.get("Профиль") if isinstance(m, dict) else None
        if isinstance(p, str) and p.strip():
            profile = p.strip()
            break
    links_out = []
    for link in links or []:
        if isinstance(link, dict):
            links_out.append({
                "ТипСвязи": clean(str(link.get("ТипСвязи", "") or "")),
                "ИдентификаторИзмеренияИсточника": clean(str(
                    link.get("ИдентификаторИзмеренияИсточника", "") or "")),
                "ИдентификаторИзмеренияЦели": clean(str(
                    link.get("ИдентификаторИзмеренияЦели", "") or "")),
            })
    # D3: канонический порядок связей в самом пакете.
    links_out.sort(key=lambda link: (
        link["ТипСвязи"], link["ИдентификаторИзмеренияИсточника"],
        link["ИдентификаторИзмеренияЦели"]))
    package = {
        "ВерсияПакета": "route-package/1",
        "ПубличныйИдентификаторПакета": "mirror-packet-id",
        "Ревизия": clean(str(revision or "")),
        "КлючПовторнойПодачиПакета": "",
        "Прогон": {
            "ПубличныйИдентификаторПрогона": clean(run),
            "ВерсияКонфигурации": "",
            "Профиль": clean(profile),
            "Статус": "",
        },
        "Стенд": {
            "ПубличныйИдентификаторСтенда": stand_id,
            "ВерсияСнимкаСтенда": version,
            "ТестовыйСтенд": test_stand,
            "Роли": roles,
        },
        "Измерения": meas_out,
        "ИсключеноДублейИзмерений": excluded,
        "Связи": links_out,
        "Доступно": True,
        "Причина": "",
    }
    package["КлючПовторнойПодачиПакета"] = key_of(package)
    return package


def canonical(package):
    text = _field("ВерсияПакета", package.get("ВерсияПакета", ""))
    text += _field("Ревизия", package.get("Ревизия", ""))
    run = package.get("Прогон") or {}
    text += _field("Прогон.Идентификатор",
                   run.get("ПубличныйИдентификаторПрогона", ""))
    text += _field("Прогон.ВерсияКонфигурации",
                   run.get("ВерсияКонфигурации", ""))
    text += _field("Прогон.Профиль", run.get("Профиль", ""))
    text += _field("Прогон.Статус", run.get("Статус", ""))
    stand = package.get("Стенд") or {}
    text += _field("Стенд.Идентификатор",
                   stand.get("ПубличныйИдентификаторСтенда", ""))
    text += _field("Стенд.ВерсияСнимка", stand.get("ВерсияСнимкаСтенда", ""))
    text += _field("Стенд.Тестовый", stand.get("ТестовыйСтенд", False))
    roles = stand.get("Роли") or {}
    for role in ROLE_NAMES:
        role_obj = roles.get(role)
        if not isinstance(role_obj, dict):
            continue
        for f in ROLE_FIELDS:
            harm = role_obj.get(f)
            if isinstance(harm, dict):
                text += _field(f"Стенд.{role}.{f}", harm.get("Значение", ""))
                text += _field(f"Стенд.{role}.{f}.Источник",
                               harm.get("ИсточникДанных", ""))
    meas = sorted(package.get("Измерения") or [],
                  key=lambda m: str(m.get("ИдентификаторИзмерения", "") or ""))
    for m in meas:
        for f in MEAS_FIELDS:
            text += _field(f, m.get(f))
    links_sorted = sorted(
        package.get("Связи") or [],
        key=lambda link: (
            str(link.get("ТипСвязи", "") or ""),
            str(link.get("ИдентификаторИзмеренияИсточника", "") or ""),
            str(link.get("ИдентификаторИзмеренияЦели", "") or "")))
    for link in links_sorted:
        text += _field("Связь.Тип", link.get("ТипСвязи", ""))
        text += _field("Связь.Источник",
                       link.get("ИдентификаторИзмеренияИсточника", ""))
        text += _field("Связь.Цель",
                       link.get("ИдентификаторИзмеренияЦели", ""))
    return text


# Та же литеральная строка, что АлфавитКанона в BSL: печатные
# ASCII 32-126 + кириллица а-яА-ЯёЁ. Пин равенства — в
# PackageStaticBslTests (извлекает литерал из BSL).
ALPHABET_CANON = (
    " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~"
    "ёЁабвгдежзийклмнопрстуфхцчшщъыьэюя"
    "АБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ")


def _canon_code(ch):
    pos = ALPHABET_CANON.find(ch)
    return pos + 1 if pos >= 0 else 0


def key_of(package):
    text = canonical(package)
    h1 = h2 = 0
    # Зеркало BSL: код символа — позиция (с 1) в алфавите канона,
    # вне алфавита — 0. Бинарные данные и СтрКодСимвола в BSL
    # недоступны на сервере (два живых падения M5 + EDT).
    for ch in text:
        code = _canon_code(ch)
        h1 = (h1 * 31 + code) % 1000000007
        h2 = (h2 * 131 + code) % 1000000009
    return f"k1-{h1}-{h2}-l{len(text)}"


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class PackageB06Tests(unittest.TestCase):
    def test_same_content_same_key_regardless_input_order(self):
        fixture = load_fixture("18-reimport-package.json")
        measurements = fixture["Вход"]["ПакетИмпорта"]["Измерения"]
        snapshot = fixture["Вход"]["ПакетИмпорта"]["СнимокСтенда"]
        first = build_package(measurements, snapshot,
                              run_id="run-ui01-reimport")
        second = build_package(list(reversed(measurements)), snapshot,
                               run_id="run-ui01-reimport")
        self.assertEqual(first["КлючПовторнойПодачиПакета"],
                         second["КлючПовторнойПодачиПакета"])
        self.assertEqual(canonical(first), canonical(second))

    def test_concrete_symbol_hash_keys(self):
        # Числа пересчитаны для алфавитного хэша (код = позиция
        # символа в ALPHABET_CANON, вне алфавита — 0): алгоритм
        # и канон зафиксированы этими значениями.
        empty = build_package([])
        self.assertEqual(empty["КлючПовторнойПодачиПакета"],
                         "k1-555409100-896154855-l2627")
        one = build_package([{"ИдентификаторИзмерения": "r|X|0|0",
                              "Значение": 5}])
        self.assertEqual(one["КлючПовторнойПодачиПакета"],
                         "k1-537560269-991703057-l3100")

    def test_changed_value_changes_key(self):
        one = build_package([{"ИдентификаторИзмерения": "r|X|0|0",
                              "Значение": 400}])
        other = build_package([{"ИдентификаторИзмерения": "r|X|0|0",
                                "Значение": 401}])
        self.assertNotEqual(one["КлючПовторнойПодачиПакета"],
                            other["КлючПовторнойПодачиПакета"])

    def test_old_run_without_passport_roles_stay_unknown_gaps(self):
        package = build_package([{"ИдентификаторИзмерения": "r|X|0|0",
                                  "Значение": 5}])
        for role in ROLE_NAMES:
            for f in ROLE_FIELDS:
                harm = package["Стенд"]["Роли"][role][f]
                self.assertEqual(harm["Значение"], "")
                self.assertEqual(harm["ИсточникДанных"], "Неизвестно")
        self.assertTrue(package["КлючПовторнойПодачиПакета"])


class PackageB07Tests(unittest.TestCase):
    def test_fixture08_markers_absent_at_all_levels(self):
        fixture = load_fixture("08-secret-markers.json")
        measurements = deepcopy(fixture["Вход"]["ИзмеренияМаршрута"])
        snapshot = deepcopy(fixture["Вход"]["СнимокСтенда"])
        # Маркеры во вложенных неизвестных полях — не должны попасть.
        measurements[0]["ВложенныйСекрет"] = {
            "x": "SECRET_MARKER_UNKNOWN_FIELD_07"}
        snapshot["Роли"]["Клиент"]["ТокенПодключения"] = {
            "Значение": "SECRET_MARKER_CONNSTRING_01"}
        links = [{"ТипСвязи": "КонтрольДля",
                  "ИдентификаторИзмеренияИсточника":
                      measurements[0]["ИдентификаторИзмерения"],
                  "ИдентификаторИзмеренияЦели":
                      measurements[1]["ИдентификаторИзмерения"]}]
        package = build_package(
            measurements, snapshot,
            run_id=fixture["Вход"]["ИдентификаторПрогона"], links=links)
        dump = json.dumps(package, ensure_ascii=False)
        expected = fixture["ОжидаемыйРезультат"]["ОжидаемыйПакет"][
            "МаркерыДляИсключенияИзПакета"]
        self.assertTrue(expected)
        for marker in expected:
            self.assertNotIn(marker, dump, marker)
            self.assertNotIn(marker, canonical(package), marker)
        # Публичные связи целы.
        self.assertEqual(package["Связи"], links)
        self.assertIn(measurements[0]["ИдентификаторИзмерения"],
                      canonical(package))
        # Маркер внутри разрешённого поля ОС снимка отсечён экраном.
        os_value = package["Стенд"]["Роли"]["Клиент"]["ОС"]["Значение"]
        self.assertEqual(os_value, "")


class PackageB08Tests(unittest.TestCase):
    def test_reimport_zero_duplicates_same_key(self):
        fixture = load_fixture("18-reimport-package.json")
        measurements = fixture["Вход"]["ПакетИмпорта"]["Измерения"]
        snapshot = fixture["Вход"]["ПакетИмпорта"]["СнимокСтенда"]
        single = build_package(measurements, snapshot)
        doubled = build_package(measurements + measurements, snapshot)
        self.assertEqual(len(doubled["Измерения"]), len(measurements))
        self.assertEqual(doubled["ИсключеноДублейИзмерений"],
                         len(measurements))
        self.assertEqual(single["КлючПовторнойПодачиПакета"],
                         doubled["КлючПовторнойПодачиПакета"])

    def test_empty_group_no_substituted_measurements(self):
        package = build_package([])
        self.assertEqual(package["Измерения"], [])
        again = build_package([])
        self.assertEqual(package["КлючПовторнойПодачиПакета"],
                         again["КлючПовторнойПодачиПакета"])
        # Неудачная попытка (значение отсутствует) не подменяется нулём.
        failed = build_package([{"ИдентификаторИзмерения": "r|X|1|1",
                                 "Значение": None, "Статус": "Ошибка"}])
        self.assertIsNone(failed["Измерения"][0]["Значение"])


PROBE = "SECRET_MARKER_PROBE_X"


def _probe_snapshot():
    roles = {}
    for role in ROLE_NAMES:
        roles[role] = {
            f: {"Значение": "ok", "ИсточникДанных": PROBE}
            for f in ROLE_FIELDS
        }
    return {
        "ПубличныйИдентификаторСтенда": PROBE,
        "ВерсияСнимкаСтенда": PROBE,
        "ТестовыйСтенд": False,
        "Роли": roles,
    }


class PackageD1AllSlotsScreenTests(unittest.TestCase):
    def test_probe_marker_cleared_in_every_package_slot(self):
        measurements = [{
            "ИдентификаторИзмерения": "m1",
            "ИдентификаторПрогона": PROBE,
            "Профиль": PROBE,
            "Статус": PROBE,
            "Единица": "нс/итер",
        }]
        links = [{
            "ТипСвязи": PROBE,
            "ИдентификаторИзмеренияИсточника": PROBE,
            "ИдентификаторИзмеренияЦели": PROBE,
        }]
        package = build_package(
            measurements, _probe_snapshot(), run_id=PROBE,
            revision=PROBE, links=links)
        self.assertEqual(package["Ревизия"], "")
        self.assertEqual(
            package["Прогон"]["ПубличныйИдентификаторПрогона"], "")
        self.assertEqual(package["Прогон"]["Профиль"], "")
        self.assertEqual(
            package["Стенд"]["ПубличныйИдентификаторСтенда"], "")
        self.assertEqual(package["Стенд"]["ВерсияСнимкаСтенда"], "")
        for role in ROLE_NAMES:
            for f in ROLE_FIELDS:
                harm = package["Стенд"]["Роли"][role][f]
                self.assertEqual(harm["ИсточникДанных"], "", f"{role}.{f}")
        self.assertEqual(package["Измерения"][0]["Статус"], "")
        self.assertEqual(package["Измерения"][0]["Профиль"], "")
        for field in ("ТипСвязи", "ИдентификаторИзмеренияИсточника",
                      "ИдентификаторИзмеренияЦели"):
            self.assertEqual(package["Связи"][0][field], "", field)
        self.assertNotIn(PROBE, json.dumps(package, ensure_ascii=False))
        self.assertNotIn(PROBE, canonical(package))

    def test_run_id_fallback_from_measurement_also_screened(self):
        package = build_package([{
            "ИдентификаторИзмерения": "m1",
            "ИдентификаторПрогона": PROBE,
            "Профиль": "guest-fast-single",
        }])
        self.assertEqual(
            package["Прогон"]["ПубличныйИдентификаторПрогона"], "")
        self.assertEqual(package["Прогон"]["Профиль"], "guest-fast-single")


class PackageD2TokenFormTests(unittest.TestCase):
    REVIEW_FORMS = (
        "host 10.0.0.5;",
        "(10.0.0.5)",
        "10.0.0.5:8080",
        "Server = srv; Database = db",
        "pwd = x;",
        "/home/user/secret",
    )
    LEGIT_VALUES = (
        "baseline",
        "клиент-серверный",
        "медиана",
        "Отклонение",
        "Неопределено",
        "8.5.1.1529",
        "1/2",
    )

    def test_review_bypass_forms_screened(self):
        for form in self.REVIEW_FORMS:
            with self.subTest(form=form):
                self.assertEqual(clean(form), "")
                package = build_package([{
                    "ИдентификаторИзмерения": "m1",
                    "Статус": form,
                }])
                self.assertEqual(package["Измерения"][0]["Статус"], "")

    def test_windows_and_unc_paths_screened(self):
        self.assertEqual(clean("C:\\secret\\share"), "")
        self.assertEqual(clean("\\\\server\\share\\x"), "")

    def test_legit_enum_and_codes_survive(self):
        for value in self.LEGIT_VALUES:
            with self.subTest(value=value):
                self.assertEqual(clean(value), value)
        package = build_package([{
            "ИдентификаторИзмерения": "m1",
            "Статус": "клиент-серверный",
            "Единица": "нс/итер",
            "Вариант": "медиана",
            "РежимИБ": "baseline",
        }])
        meas = package["Измерения"][0]
        self.assertEqual(meas["Статус"], "клиент-серверный")
        self.assertEqual(meas["Единица"], "нс/итер")
        self.assertEqual(meas["Вариант"], "медиана")
        self.assertEqual(meas["РежимИБ"], "baseline")


class PackageD3LinksOrderTests(unittest.TestCase):
    LINKS = [
        {"ТипСвязи": "Б", "ИдентификаторИзмеренияИсточника": "m2",
         "ИдентификаторИзмеренияЦели": "m3"},
        {"ТипСвязи": "А", "ИдентификаторИзмеренияИсточника": "m9",
         "ИдентификаторИзмеренияЦели": "m1"},
        {"ТипСвязи": "А", "ИдентификаторИзмеренияИсточника": "m1",
         "ИдентификаторИзмеренияЦели": "m5"},
    ]

    def test_link_permutation_same_key_and_sorted_package(self):
        meas = [{"ИдентификаторИзмерения": "m1", "Значение": 1}]
        first = build_package(meas, links=self.LINKS)
        second = build_package(meas, links=list(reversed(self.LINKS)))
        self.assertEqual(first["КлючПовторнойПодачиПакета"],
                         second["КлючПовторнойПодачиПакета"])
        self.assertEqual(first["Связи"], [
            {"ТипСвязи": "А", "ИдентификаторИзмеренияИсточника": "m1",
             "ИдентификаторИзмеренияЦели": "m5"},
            {"ТипСвязи": "А", "ИдентификаторИзмеренияИсточника": "m9",
             "ИдентификаторИзмеренияЦели": "m1"},
            {"ТипСвязи": "Б", "ИдентификаторИзмеренияИсточника": "m2",
             "ИдентификаторИзмеренияЦели": "m3"},
        ])


class PackageD4CanonAndDedupTests(unittest.TestCase):
    def test_canonical_does_not_mutate_caller_order(self):
        package = build_package([
            {"ИдентификаторИзмерения": "m3", "Значение": 3},
            {"ИдентификаторИзмерения": "m1", "Значение": 1},
            {"ИдентификаторИзмерения": "m2", "Значение": 2},
        ])
        before = [m["ИдентификаторИзмерения"]
                  for m in package["Измерения"]]
        canonical(package)
        after = [m["ИдентификаторИзмерения"]
                 for m in package["Измерения"]]
        self.assertEqual(before, after)

    def test_no_id_measurements_dedup_by_full_content(self):
        identical = {"Значение": 7, "Статус": "Отклонение"}
        package = build_package([dict(identical), dict(identical)])
        self.assertEqual(len(package["Измерения"]), 1)
        self.assertEqual(package["ИсключеноДублейИзмерений"], 1)
        differing = build_package([
            dict(identical),
            {"Значение": 8, "Статус": "Отклонение"},
        ])
        self.assertEqual(len(differing["Измерения"]), 2)
        self.assertEqual(differing["ИсключеноДублейИзмерений"], 0)


class PackageStaticBslTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.links = LINKS_BSL.read_text(encoding="utf-8")
        cls.storage = STORAGE_BSL.read_text(encoding="utf-8")
        cls.runner = RUNNER_BSL.read_text(encoding="utf-8")
        cls.route = ROUTE_BSL.read_text(encoding="utf-8")

    def _code_only(self, text):
        return "\n".join(
            line for line in text.splitlines()
            if not line.lstrip().startswith("//"))

    def test_package_builder_and_canonical_pinned(self):
        for needle in (
            "Функция СформироватьПакет(",
            "Функция КлючПовторнойПодачиПакета(",
            'Возврат "route-package/1"',
            "1000000007",
            "1000000009",
            "Хэш1 * 31",
            "Хэш2 * 131",
            "ОчиститьЗначениеПакета",
            "SECRET_MARKER",
            # D1: все строковые слоты пакета экранируются.
            "ОчиститьЗначениеПакета(ИдСтендаПакета)",
            "ОчиститьЗначениеПакета(ВерсияСнимкаПакета)",
            "ОчиститьЗначениеПакета(ИдПрогонаПакета)",
            "ОчиститьЗначениеПакета(ПрофильПакета)",
            'Вставить("Ревизия", ОчиститьЗначениеПакета(',
            # D2: токенизация экрана.
            "КандидатСекретныйПакета",
            "КлючСтрокиПодключенияПакета",
            "ОбрезатьТокенПакета",
            # D3/D4а: канонический порядок связей, рабочие копии канона.
            "СвязьПакетаМеньше",
            "ИзмеренияКанон",
            "СвязиКанон",
            # D4б: дедуп без ID по содержимому.
            '"content:"',
        ):
            self.assertIn(needle, self.links, needle)
        self.assertNotIn("HTTP", self._code_only(self.links))

    def test_alphabet_hash_without_binary_or_charcode_pinned(self):
        # Живые падения M5 + EDT: бинарный путь
        # (ПолучитьДвоичныеДанныеИзСтроки/ПолучитьБайт) и
        # СтрКодСимвола на сервере этого модуля недоступны.
        # Хэш — по позициям в фиксированном алфавите (СтрНайти);
        # литерал алфавита в BSL обязан совпадать с зеркалом.
        code = self._code_only(self.links)
        self.assertNotIn("ПолучитьДвоичныеДанныеИзСтроки", code)
        self.assertNotIn("ПолучитьБайт", code)
        self.assertNotIn("СтрКодСимвола", code)
        self.assertNotIn("БайтыКанона", code)
        for needle in (
            "СтрНайти(АлфавитКанона, Сред(ТекстКанона, ПозицияСимвола, 1))",
            'Пакет.Вставить("Доступно", Ложь)',
            'Пакет.Вставить("Причина", '
            '"КлючПовторнойПодачиПакета не рассчитан "',
        ):
            self.assertIn(needle, self.links, needle)
        match = re.search(r'АлфавитКанона = "((?:[^"]|"")*)";', code)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1).replace('""', '"'),
                         ALPHABET_CANON)

    def test_package_availability_initialized_before_key(self):
        # Живой M4F5: на успешном пути в Пакет не было поля
        # Доступно — форма читала отсутствие как Ложь с пустой
        # причиной («пакет недоступен: адаптер не указал причину»).
        # Инициализация Истина/"" обязана стоять ДО Попытка
        # расчёта ключа; ветка исключения переопределяет в Ложь.
        code = self.links
        init_ok = code.index('Пакет.Вставить("Доступно", Истина)')
        init_reason = code.index('Пакет.Вставить("Причина", "")')
        try_key = code.index("Пакет.КлючПовторнойПодачиПакета = КанонХэшСтроки(")
        self.assertLess(init_ok, try_key)
        self.assertLess(init_reason, try_key)
        self.assertIn('Пакет.Вставить("Доступно", Ложь)', code)
        package = build_package([])
        self.assertIs(package["Доступно"], True)
        self.assertEqual(package["Причина"], "")

    def test_attempt_reader_connected(self):
        self.assertIn("Функция ПолучитьПоказательПопыткиПоКлючу(",
                      self.storage)
        self.assertIn("ПоказателиПопыток.НомерПовтора", self.storage)
        self.assertIn("ПолучитьПоказательПопыткиПоКлючу(", self.links)
        self.assertIn('"Попытка"', self.links)
        self.assertIn('"ПовторTX"', self.links)

    def test_pair_spread_and_guard_pinned(self):
        self.assertIn("Функция ПроверитьДоступностьАдреснойПарыФиксации(",
                      self.runner)
        self.assertIn("ПараУжеВыполнена", self.runner)
        self.assertIn('"ВПределахРазброса"', self.runner)
        self.assertIn("РазбросИсточник", self.runner)
        self.assertIn("СтупениИСравнениеTXПарыИзНаблюдений(",
                      self.runner)
        # Связь UI03 берёт разброс из результата пары, не выдумывает.
        self.assertIn('"ВПределахРазброса"', self.links)

    def test_pair_form_triage_sides_and_status_token(self):
        self.assertIn("Функция СформироватьВходПары059060(", self.links)
        self.assertIn('ТочкаДиаг <> "TX_TRIAGE_SINGLE"', self.links)
        self.assertIn('ТочкаДиаг <> "TX_TRIAGE_BATCH"', self.links)
        self.assertIn("Элемент.СтатусSingle", self.links)
        self.assertIn("Элемент.Статус = СокрЛП(Элемент.СтатусSingle",
                      self.links)

    def test_main_node_key_both_names(self):
        self.assertIn('Вставить("ЭтоГлавноеОтклонение"', self.route)
        self.assertIn("Узел.ПризнакГлавногоОтклонения = "
                      "(Узел.СостояниеУзла = \"Отклонение\")", self.route)


if __name__ == "__main__":
    unittest.main()
