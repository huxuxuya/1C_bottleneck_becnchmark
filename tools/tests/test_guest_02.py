"""Статистика ступени и критерии пригодности (задача 02).

Python-эталон спецификации docs/guest-statistics.md (guest-stats/2):
перцентили linear_type7 только успешных включённых наблюдений, тайм-ауты/
ошибки/недействительные отдельно, пропускная способность за общее окно,
пороги пригодности и правило различимости T1.

ЧЕСТНО: этот тест доказывает эталон спецификации и согласованность фикстур
и текстов BSL/docs. Живое исполнение BSL-модуля тестом НЕ доказано
(нет платформы 1С/YAxUnit в этом окружении) — для него нужен модуль
Тест_Гость02_Статистика, регистрация которого запрашивается у интегратора.
"""

import json
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
BSL_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркСтатистикаНагрузки/Module.bsl"
DOC_PATH = ROOT / "docs/guest-statistics.md"

VERSION = "guest-stats/2"
MIN_P95 = 20
MIN_P99 = 100
MIN_OUTLIER = 4
MAX_SHARE = 0.10
MIN_EFFECT = 0.10
RANK = {2: "Пригодна", 1: "Ограниченно пригодна", 0: "Непригодна"}


def percentile(sorted_x, p):
    """linear_type7: позиция p*(n-1) с линейной интерполяцией."""
    n = len(sorted_x)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_x[0])
    pos = p * (n - 1)
    lo = math.floor(pos)
    frac = pos - lo
    if lo >= n - 1:
        return float(sorted_x[-1])
    if frac == 0:
        return float(sorted_x[lo])
    return sorted_x[lo] + frac * (sorted_x[lo + 1] - sorted_x[lo])


def _finite_number(x):
    """Гард домена BSL-Число: Python float/int конечные, без bool (Д6)."""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


def _bsl_string(value):
    """Зеркало Строка() BSL для домена cleanup (Д6): Неопределено->"",
    Булево->Да/Нет, Число->строка числа, иначе str()."""
    if value is None:
        return ""
    if value is True:
        return "Да"
    if value is False:
        return "Нет"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _assess(s):
    """Зеркало РассчитатьПризнакПоПолям в BSL. Возвращает (rank, reasons)."""
    rank, reasons = 2, []
    if _bsl_string(s.get("ОшибкаОчисткиСерии")).strip():
        rank = 0
        reasons.append("Ошибка очистки серии: серия непригодна для сильного вердикта.")
    n = s.get("ЧислоУспешных") if _finite_number(s.get("ЧислоУспешных")) else None
    if n is None or n <= 0:
        rank = 0
        reasons.append("Нет включённых успешных наблюдений.")
    elif n < MIN_P95:
        rank = min(rank, 1)
        reasons.append("Малая выборка: P95 и P99 запрещены.")
    # Д4: доля проверяется независимо от счётчика; противоречие — ограничение.
    for count_key, share_key, label in (
        ("ЧислоТаймАутов", "ДоляТаймАутов", "тайм-аутов"),
        ("ЧислоОшибок", "ДоляОшибок", "ошибок"),
        ("ЧислоНедействительных", "ДоляНедействительных", "недействительных"),
    ):
        cnt, share = s.get(count_key), s.get(share_key)
        cnt_pos = _finite_number(cnt) and cnt > 0
        share_pos = _finite_number(share) and share > 0
        if cnt_pos or share_pos:
            rank = min(rank, 1)
            reasons.append(f"{label.capitalize()}: {cnt if _finite_number(cnt) else 'не указано'}"
                           f" (доля {share if _finite_number(share) else 'не определена'}).")
        if _finite_number(share) and share > MAX_SHARE:
            rank = 0
            reasons.append(f"Доля {label} выше порога {MAX_SHARE}.")
        if _finite_number(cnt) and _finite_number(share) and cnt_pos != share_pos:
            rank = min(rank, 1)
            reasons.append(f"Счётчик и доля {label} противоречат друг другу.")
    planned = s.get("ЗапланированоОпераций")
    lost, lost_share = s.get("ПотеряноВыборок"), s.get("ДоляПотерянных")
    if planned is None:
        rank = min(rank, 1)
        reasons.append("Плановый объём не передан: потери проверить нельзя.")
    elif _finite_number(planned):
        lost_pos = _finite_number(lost) and lost > 0
        share_pos = _finite_number(lost_share) and lost_share > 0
        if lost_pos or share_pos:
            rank = min(rank, 1)
            reasons.append(f"Потеряно выборок: {lost if _finite_number(lost) else 'не указано'}"
                           f" из {planned} запланированных.")
        if _finite_number(lost_share) and lost_share > MAX_SHARE:
            rank = 0
            reasons.append("Доля потерянных выше порога.")
        if _finite_number(lost) and _finite_number(lost_share) and lost_pos != share_pos:
            rank = min(rank, 1)
            reasons.append("Счётчик потерянных и их доля противоречат друг другу.")
    if s.get("НесоответствиеПлановогоОбъёма"):
        rank = min(rank, 1)
        reasons.append("Плановый объём противоречит ряду.")
    window = s.get("ОкноСекунд")
    if not _finite_number(window) or window <= 0:
        rank = min(rank, 1)
        reasons.append("Общее окно не задано.")
    par, req = s.get("ОдновременноРаботало"), s.get("ЗапрошеноРаботников")
    if not _finite_number(par) or par <= 0 or not _finite_number(req) or req <= 0:
        rank = min(rank, 1)
        reasons.append("Фактический параллелизм не подтверждён.")
    elif par > req:
        rank = min(rank, 1)
        reasons.append("Параллелизм больше запрошенного.")
    # Д1: невалидное/неподтверждённое разрешение не отключает проверку молча.
    if s.get("РазрешениеТаймераКорректно") is not True:
        rank = min(rank, 1)
        reasons.append("Разрешение таймера не подтверждено числом больше нуля.")
    if s.get("НижеРазрешенияТаймера"):
        rank = min(rank, 1)
        reasons.append("Медиана на уровне или ниже разрешения таймера.")
    reps = s.get("ЧислоПовторов")
    if s.get("НулевойРазброс") and not (_finite_number(reps) and reps >= 2):
        rank = min(rank, 1)
        reasons.append("Нулевой разброс без повторов не доказывает стабильность.")
    # Д3 (информационно): масштаб исключённого прогрева виден потребителю.
    warm = s.get("ЧислоПрогреваИсключено")
    if _finite_number(warm) and warm > 0:
        reasons.append(
            f"Прогрев исключён вызывающим: {warm} наблюд."
            " (разметка вызывающего; модуль её верность не проверяет).")
    # Д5 (информационно): выбросы видны и в причине, ранг не понижается.
    outliers = s.get("ЧислоВыбросов")
    if _finite_number(outliers) and outliers > 0:
        reasons.append(
            f"Выбросов по Тьюки: {outliers}; основной ряд не очищен,"
            " вердикт по полному ряду, очищенные перцентили — только чувствительность.")
    return rank, reasons


def calculate_step(observations, requested=None, actual=None, window=None,
                   resolution=1, repeats=1, planned=None, identifier="",
                   cleanup="", **_ignored_metadata):
    """Эталон РассчитатьСтупень. **_ignored_metadata — T4: агрегаты вида
    verified_repeats сюда не принимаются по контракту и игнорируются эталоном,
    пригодность считается только по переданным наблюдениям."""
    ok, err, tout, inv, warm, below = [], 0, 0, 0, 0, 0
    resolution_valid = _finite_number(resolution) and resolution > 0  # Д1/Д6
    for o in observations or []:
        if not isinstance(o, dict):
            inv += 1
            continue
        if str(o.get("Фаза", "")).strip().upper() == "ПРОГРЕВ":
            warm += 1
            continue
        st = str(o.get("Статус", "") or "").strip().upper()
        d = o.get("ДлительностьМс")
        if "ТАЙМ" in st or "TIMEOUT" in st:
            tout += 1
        elif st in ("ОК", "OK", "УСПЕШНО") or st.startswith("ЗАВЕРШЕН"):
            if not _finite_number(d) or d <= 0:  # Д6: NaN/inf — не BSL-Число
                inv += 1
            else:
                ok.append(float(d))
                if resolution_valid and d <= resolution:
                    below += 1
        elif st == "":
            inv += 1
        else:
            err += 1
    ok_s = sorted(ok)
    n = len(ok_s)
    attempted = n + err + tout + inv

    def share(x):
        return x / attempted if attempted else None

    p50 = percentile(ok_s, 0.5)
    p95 = percentile(ok_s, 0.95) if n >= MIN_P95 else None
    p99 = percentile(ok_s, 0.99) if n >= MIN_P99 else None
    q1, q3 = percentile(ok_s, 0.25), percentile(ok_s, 0.75)
    nout, without = None, {"p50": None, "p95": None, "p99": None}
    if n >= MIN_OUTLIER and q1 is not None:
        iqr = q3 - q1
        lo_b, hi_b = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        clean = [x for x in ok_s if lo_b <= x <= hi_b]
        nout = n - len(clean)
        without = {
            "p50": percentile(clean, 0.5),
            "p95": percentile(clean, 0.95) if len(clean) >= MIN_P95 else None,
            "p99": percentile(clean, 0.99) if len(clean) >= MIN_P99 else None,
        }
    if _finite_number(planned) and planned > 0:
        lost = max(planned - attempted, 0)
        lost_share = lost / planned
        mismatch = planned < attempted
    else:
        lost, lost_share = None, None
        mismatch = planned is not None
    window_ok = _finite_number(window) and window > 0
    below_res = bool(resolution_valid and p50 is not None and p50 <= resolution)
    step = {
        "ВерсияКонтракта": "guest/1",
        "ВерсияМетодикиСтатистики": VERSION,
        "Идентификатор": identifier,
        "ЗапрошеноРаботников": requested,
        "ОдновременноРаботало": actual,
        "ОкноСекунд": window if window_ok else None,
        "РазрешениеТаймераМс": resolution,
        "РазрешениеТаймераКорректно": resolution_valid,
        "ЧислоПовторов": repeats,
        "ЗапланированоОпераций": planned,
        "ЧислоВсегоНаблюдений": len(observations or []),
        "ЧислоПрогреваИсключено": warm,
        "ЧислоПопытокИзмерения": attempted,
        "ЧислоУспешных": n,
        "Выборка": n,
        "ЧислоОшибок": err,
        "ЧислоТаймАутов": tout,
        "ЧислоНедействительных": inv,
        "ДоляОшибок": share(err),
        "ДоляТаймАутов": share(tout),
        "ДоляНедействительных": share(inv),
        "ДоляПотерянных": lost_share,
        "ПотеряноВыборок": lost,
        "НесоответствиеПлановогоОбъёма": mismatch,
        "P50Мс": p50,
        "P95Мс": p95,
        "P99Мс": p99,
        "МедианаМс": p50,
        "Квартиль1Мс": q1,
        "Квартиль3Мс": q3,
        "ДоступенP95": n >= MIN_P95,
        "ДоступенP99": n >= MIN_P99,
        "МинимумМс": ok_s[0] if n else None,
        "МаксимумМс": ok_s[-1] if n else None,
        "РазмахМс": (ok_s[-1] - ok_s[0]) if n else None,
        "НулевойРазброс": bool(n >= 2 and ok_s[-1] - ok_s[0] == 0),
        "НижеРазрешенияТаймера": below_res,
        "ЧислоНижеРазрешенияТаймера": below,
        "ЧислоВыбросов": nout,
        "ПроцентилиБезВыбросовMs": without,
        "ПропускнаяСпособность": n / window if window_ok else None,
        "ПричинаПропускнойСпособности": "" if window_ok else "Окно не задано.",
        "ОшибкаОчисткиСерии": _bsl_string(cleanup).strip(),
    }
    rank, reasons = _assess(step)
    step["Доступно"] = n > 0
    step["ПризнакПригодности"] = RANK[rank]
    step["_rank"] = rank
    step["Причина"] = "; ".join(reasons)
    step["Ограничения"] = reasons
    return step


def compare_steps(a, b, resolution=1):
    """Зеркало СравнитьСтупени: направление запрещено при перекрытии
    квартилей, медиане <= разрешения или эффекте < 10% — независимо от Δ."""
    out = {"Различимы": False, "Вывод": "недостаточно данных для сравнения",
           "Причина": "", "РазницаМедианМс": None, "АбсолютнаяРазницаМедианМс": None,
           "ОтносительнаяРазница": None, "ИнтервалыПерекрываются": None,
           "ВерсияМетодикиСтатистики": VERSION}
    if not isinstance(a, dict) or not isinstance(b, dict):
        out["Причина"] = "Не переданы обе ступени."
        return out
    ma = a.get("P50Мс") if a.get("P50Мс") is not None else a.get("МедианаМс")
    mb = b.get("P50Мс") if b.get("P50Мс") is not None else b.get("МедианаМс")
    q1a, q3a, q1b, q3b = a.get("Квартиль1Мс"), a.get("Квартиль3Мс"), b.get("Квартиль1Мс"), b.get("Квартиль3Мс")
    na = a.get("ЧислоУспешных", a.get("Выборка"))
    nb = b.get("ЧислоУспешных", b.get("Выборка"))
    reasons, blocking, insufficient = [], False, False

    def _step_resolution_ok(s):
        field = s.get("РазрешениеТаймераКорректно")
        if field is None:
            v = s.get("РазрешениеТаймераМс")
            field = _finite_number(v) and v > 0
        return field is True

    # Д1: разрешение параметра и ступеней — число > 0, иначе недостаточно данных.
    # Д2: неизвестный/отсутствующий признак пригодности — недостаточно данных.
    known_fit = ("Пригодна", "Ограниченно пригодна", "Непригодна")
    resolution_ok = (_finite_number(resolution) and resolution > 0
                     and _step_resolution_ok(a) and _step_resolution_ok(b))
    fit_known = a.get("ПризнакПригодности") in known_fit and b.get("ПризнакПригодности") in known_fit
    if None in (ma, mb, q1a, q3a, q1b, q3b):
        reasons.append("Нет медианы или квартилей.")
        insufficient = True
    elif not resolution_ok:
        reasons.append("Разрешение таймера не подтверждено числом больше нуля.")
        insufficient = True
    elif not fit_known:
        reasons.append("Признак пригодности не задан или неизвестен:"
                       " отсутствие поля пригодностью не трактуется.")
        insufficient = True
    elif not _finite_number(na) or not _finite_number(nb) or na is None or nb is None or na < MIN_P95 or nb < MIN_P95:
        reasons.append("Выборка меньше минимума квартильного сравнения.")
        insufficient = True
    else:
        diff = mb - ma
        out["РазницаМедианМс"] = diff
        out["АбсолютнаяРазницаМедианМс"] = abs(diff)
        if ma > 0:
            out["ОтносительнаяРазница"] = diff / ma
        overlap = not (q3a < q1b or q3b < q1a)
        out["ИнтервалыПерекрываются"] = overlap
        if a.get("ПризнакПригодности") == "Непригодна" or b.get("ПризнакПригодности") == "Непригодна":
            reasons.append("Одна из ступеней непригодна.")
            blocking = True
        if ma <= 0:
            reasons.append("Нулевая база: относительный эффект не определён.")
            blocking = True
        if a.get("НижеРазрешенияТаймера") or b.get("НижеРазрешенияТаймера") or ma <= resolution or mb <= resolution:
            reasons.append("Медиана на уровне или ниже разрешения таймера.")
            blocking = True
        if overlap:
            reasons.append("Квартильные интервалы перекрываются.")
            blocking = True
        if abs(diff) <= resolution:
            reasons.append("Разница не превышает разрешение таймера.")
            blocking = True
        if ma > 0 and abs(diff) < MIN_EFFECT * ma:
            reasons.append("Эффект меньше минимального (10% базы).")
            blocking = True
    if insufficient:
        out["Вывод"] = "недостаточно данных для сравнения"
    elif blocking:
        out["Вывод"] = "не различимы в пределах разброса"
    else:
        out["Различимы"] = True
        out["Вывод"] = "различимы"
    out["Причина"] = "; ".join(reasons) if reasons else "Интервалы не перекрываются, эффект достаточен."
    return out


def compact_reference(step):
    """C1: компактная ссылка в Детали (≤1024) — не носитель ступени."""
    return (f"step={step.get('Идентификатор','')};stats={VERSION};"
            f"n_ok={step.get('ЧислоУспешных')};p50={step.get('P50Мс')}")


def ok_obs(values):
    return [{"Статус": "ОК", "ДлительностьМс": v, "Фаза": "Измерение"} for v in values]


def assert_subset(case, actual, expected, path=""):
    for key, exp in expected.items():
        case.assertIn(key, actual, f"{path}{key} отсутствует в эталоне")
        act = actual[key]
        if isinstance(exp, dict):
            assert_subset(case, act, exp, f"{path}{key}.")
        elif isinstance(exp, bool) or exp is None or isinstance(exp, str):
            case.assertEqual(act, exp, f"{path}{key}")
        elif isinstance(exp, (int, float)):
            case.assertAlmostEqual(float(act), float(exp), places=6, msg=f"{path}{key}")
        else:
            case.assertEqual(act, exp, f"{path}{key}")


class Guest02FixtureTests(unittest.TestCase):
    def test_all_fixtures_match_independent_expectations(self):
        names = ["statistics-normal.json", "statistics-outliers.json",
                 "statistics-identical.json", "statistics-small.json",
                 "statistics-timeouts.json", "statistics-timer-resolution.json"]
        for name in names:
            with self.subTest(fixture=name):
                doc = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
                self.assertEqual(doc["ВерсияМетодикиСтатистики"], VERSION)
                inp = doc["Вход"]
                got = calculate_step(
                    inp["Наблюдения"],
                    requested=inp.get("ЗапрошеноРаботников"),
                    actual=inp.get("ОдновременноРаботало"),
                    window=inp.get("ОкноСекунд"),
                    resolution=inp.get("РазрешениеТаймераМс", 1),
                    repeats=inp.get("ЧислоПовторов", 1),
                    planned=inp.get("ЗапланированоОпераций"),
                    cleanup=inp.get("ОшибкаОчисткиСерии", ""))
                assert_subset(self, got, doc["ОжидаемыйРезультат"])

    def test_manual_percentiles_for_1_to_100(self):
        # Ручной пересчёт: P95 позиция 94.05 -> 95.05; P99 98.01 -> 99.01.
        s = calculate_step(ok_obs(list(range(1, 101))), requested=4, actual=4,
                           window=10, repeats=2, planned=100)
        self.assertAlmostEqual(s["P50Мс"], 50.5)
        self.assertAlmostEqual(s["P95Мс"], 95.05)
        self.assertAlmostEqual(s["P99Мс"], 99.01)
        self.assertAlmostEqual(s["Квартиль1Мс"], 25.75)
        self.assertAlmostEqual(s["Квартиль3Мс"], 75.25)
        self.assertEqual(s["ПризнакПригодности"], "Пригодна")


class Guest02NegativeTests(unittest.TestCase):
    def test_lost_timeouts_do_not_improve_verdict(self):
        clean = calculate_step(ok_obs([10] * 100), requested=1, actual=1,
                               window=10, repeats=2, planned=100)
        lost_obs = ok_obs([10] * 90) + [{"Статус": "Тайм-аут", "ДлительностьМс": 5000}] * 10
        lost = calculate_step(lost_obs, requested=1, actual=1, window=10,
                              repeats=2, planned=100)
        # P50 выживших одинаков — вердикт обязан различаться именно счётчиками.
        self.assertEqual(clean["P50Мс"], lost["P50Мс"])
        self.assertEqual(lost["ЧислоТаймАутов"], 10)
        self.assertAlmostEqual(lost["ПропускнаяСпособность"], 9.0)
        self.assertAlmostEqual(clean["ПропускнаяСпособность"], 10.0)
        self.assertEqual(clean["ПризнакПригодности"], "Пригодна")
        self.assertNotEqual(lost["ПризнакПригодности"], "Пригодна")
        self.assertLess(lost["_rank"], clean["_rank"])

    def test_small_sample_has_no_false_p99_or_p95(self):
        s5 = calculate_step(ok_obs([10, 12, 11, 13, 12]), requested=1, actual=1,
                            window=2, planned=5)
        self.assertIsNone(s5["P95Мс"])
        self.assertIsNone(s5["P99Мс"])
        self.assertFalse(s5["ДоступенP95"])
        self.assertFalse(s5["ДоступенP99"])
        for n, p95_is_none, p99_is_none in ((19, True, True), (20, False, True), (99, False, True), (100, False, False)):
            with self.subTest(n=n):
                s = calculate_step(ok_obs(list(range(1, n + 1))), requested=1, actual=1,
                                   window=10, repeats=2, planned=n)
                self.assertEqual(s["P95Мс"] is None, p95_is_none)
                self.assertEqual(s["P99Мс"] is None, p99_is_none)

    def test_cleanup_error_makes_step_unfit_t2(self):
        # 3 успешных + ошибка очистки -> непригодно (QA T2), и достаточная выборка тоже.
        small = calculate_step(ok_obs([10, 11, 12]), requested=1, actual=1, window=5,
                               repeats=3, planned=3, cleanup="очистка ключей не завершена")
        self.assertEqual(small["ПризнакПригодности"], "Непригодна")
        self.assertIn("очистки", small["Причина"])
        big = calculate_step(ok_obs(list(range(1, 101))), requested=4, actual=4, window=10,
                             repeats=2, planned=100, cleanup="остались тестовые ключи")
        self.assertEqual(big["ПризнакПригодности"], "Непригодна")

    def test_verified_aggregates_are_not_suitability_t4(self):
        # Агрегат verified_repeats=30 при 3 включённых успешных не повышает пригодность.
        s = calculate_step(ok_obs([10, 11, 12]), requested=1, actual=1, window=5,
                           repeats=1, planned=3, verified_repeats=30, successful_repeats=30)
        self.assertEqual(s["ЧислоУспешных"], 3)
        self.assertIsNone(s["P95Мс"])
        self.assertNotEqual(s["ПризнакПригодности"], "Пригодна")

    def test_below_timer_resolution(self):
        s = calculate_step(ok_obs([1] * 30), requested=2, actual=2, window=3,
                           resolution=1, repeats=2, planned=30)
        self.assertTrue(s["НижеРазрешенияТаймера"])
        self.assertEqual(s["P50Мс"], 1.0)
        self.assertNotEqual(s["ПризнакПригодности"], "Пригодна")

    def test_zero_window_and_zero_attempts_never_zero_faked(self):
        s0 = calculate_step(ok_obs([10] * 30), requested=1, actual=1, window=0, planned=30)
        self.assertIsNone(s0["ПропускнаяСпособность"])
        self.assertTrue(s0["ПричинаПропускнойСпособности"])
        empty = calculate_step([], requested=1, actual=1, window=10, planned=0)
        # planned=0 невалиден как план: эталон помечает несоответствие, успешных нет.
        self.assertEqual(empty["ЧислоУспешных"], 0)
        self.assertIsNone(empty["ДоляТаймАутов"])
        self.assertEqual(empty["ПризнакПригодности"], "Непригодна")
        self.assertFalse(empty["Доступно"])

    def test_loss_and_unmeasured_parallelism_limit(self):
        lost = calculate_step(ok_obs([10] * 100), requested=4, actual=4, window=10,
                              repeats=2, planned=120)
        self.assertEqual(lost["ПотеряноВыборок"], 20)
        self.assertEqual(lost["ПризнакПригодности"], "Непригодна")  # 20/120 > 0.10
        unmeasured = calculate_step(ok_obs([10] * 100), requested=4, actual=None,
                                    window=10, repeats=2, planned=100)
        self.assertEqual(unmeasured["ПризнакПригодности"], "Ограниченно пригодна")

    def test_warmup_excluded_and_outliers_not_silently_removed(self):
        obs = ok_obs([20] * 98 + [1000, 1000]) + [{"Статус": "ОК", "ДлительностьМс": 999, "Фаза": "Прогрев"}] * 3
        s = calculate_step(obs, requested=2, actual=2, window=5, repeats=3, planned=100)
        self.assertEqual(s["ЧислоПрогреваИсключено"], 3)
        self.assertEqual(s["ЧислоУспешных"], 100)
        self.assertEqual(s["P99Мс"], 1000.0)  # основной ряд полный
        # Только чувствительность, и по тому же минимуму очищенного ряда:
        # очищенных 98 < 100, поэтому очищенный P99 не публикуется.
        self.assertEqual(s["ПроцентилиБезВыбросовMs"]["p50"], 20.0)
        self.assertIsNone(s["ПроцентилиБезВыбросовMs"]["p99"])
        self.assertEqual(s["ЧислоВыбросов"], 2)


class Guest02ComparisonTests(unittest.TestCase):
    @staticmethod
    def fake_step(p50, q1, q3, n=100, fit="Пригодна", below=False):
        return {"P50Мс": p50, "Квартиль1Мс": q1, "Квартиль3Мс": q3, "ЧислоУспешных": n,
                "ПризнакПригодности": fit, "НижеРазрешенияТаймера": below,
                "РазрешениеТаймераКорректно": True}

    def test_overlapping_quartiles_forbid_direction_despite_positive_median_delta_t1(self):
        a = self.fake_step(10, 8, 12)
        b = self.fake_step(11, 9, 13)  # Δмедиан = +1 > 0 и = 10% базы, но квартили перекрыты
        r = compare_steps(a, b, resolution=0.5)
        self.assertEqual(r["РазницаМедианМс"], 1)
        self.assertTrue(r["ИнтервалыПерекрываются"])
        self.assertFalse(r["Различимы"])
        self.assertIn("перекрываются", r["Причина"])

    def test_below_resolution_forbids_direction_t1(self):
        a = self.fake_step(1, 1, 1)
        b = self.fake_step(2, 2, 2)  # непересекающиеся интервалы и +100%, но медиана A на разрешении
        r = compare_steps(a, b, resolution=1)
        self.assertFalse(r["Различимы"])
        self.assertIn("разрешения таймера", r["Причина"])

    def test_distinguishable_only_when_all_conditions_hold(self):
        a = self.fake_step(10, 8, 12)
        b = self.fake_step(13, 12.5, 14)
        r = compare_steps(a, b, resolution=1)
        self.assertTrue(r["Различимы"])
        self.assertAlmostEqual(r["ОтносительнаяРазница"], 0.3)

    def test_zero_base_and_small_sample_are_not_distinguishable(self):
        a = self.fake_step(0, 0, 0)
        b = self.fake_step(5, 4, 6)
        self.assertFalse(compare_steps(a, b, resolution=1)["Различимы"])
        small = self.fake_step(10, 9, 11, n=5)
        big = self.fake_step(20, 19, 21, n=100)
        r = compare_steps(small, big, resolution=1)
        self.assertFalse(r["Различимы"])
        self.assertEqual(r["Вывод"], "недостаточно данных для сравнения")


class Guest02ReviewRegressionTests(unittest.TestCase):
    """Регрессии независимого ревью (Д1-Д6); каждый тест падал на старом эталоне."""

    def test_d1_invalid_resolution_limits_step_old_was_fit(self):
        for bad in (None, 0, -1, "1", float("nan")):
            with self.subTest(resolution=repr(bad)):
                s = calculate_step(ok_obs([1] * 30), requested=2, actual=2, window=3,
                                   resolution=bad, repeats=2, planned=30)
                self.assertFalse(s["РазрешениеТаймераКорректно"])
                self.assertEqual(s["ПризнакПригодности"], "Ограниченно пригодна")
                self.assertIn("Разрешение таймера не подтверждено", s["Причина"])

    def test_d1_invalid_resolution_blocks_comparison_old_was_distinguishable(self):
        a = calculate_step(ok_obs([1] * 30), requested=1, actual=1, window=3,
                           resolution=None, repeats=2, planned=30)
        b = calculate_step(ok_obs([2] * 30), requested=1, actual=1, window=3,
                           resolution=None, repeats=2, planned=30)
        for res in (None, 0, 1):
            with self.subTest(compare_resolution=res):
                r = compare_steps(a, b, resolution=res)
                self.assertFalse(r["Различимы"])
                self.assertEqual(r["Вывод"], "недостаточно данных для сравнения")

    def test_d2_missing_or_unknown_fitness_blocks_comparison(self):
        a = Guest02ComparisonTests.fake_step(10, 8, 12)
        b = Guest02ComparisonTests.fake_step(13, 12.5, 14)
        del a["ПризнакПригодности"]  # поддельная ступень без поля (Д2)
        r = compare_steps(a, b, resolution=1)
        self.assertFalse(r["Различимы"])
        self.assertEqual(r["Вывод"], "недостаточно данных для сравнения")
        self.assertIn("Признак пригодности", r["Причина"])
        a2 = Guest02ComparisonTests.fake_step(10, 8, 12, fit="пригодно")  # значение 03, не 02
        r2 = compare_steps(a2, b, resolution=1)
        self.assertFalse(r2["Различимы"])
        self.assertEqual(r2["Вывод"], "недостаточно данных для сравнения")

    def test_d3_timeouts_marked_as_warmup_are_visible_not_silent(self):
        obs = ok_obs([10] * 100) + [{"Статус": "Тайм-аут", "ДлительностьМс": 5000,
                                     "Фаза": "Прогрев"}] * 10
        s = calculate_step(obs, requested=1, actual=1, window=10, repeats=2, planned=100)
        self.assertEqual(s["ЧислоПрогреваИсключено"], 10)
        self.assertEqual(s["ЧислоТаймАутов"], 0)  # внутри разметки честно 0
        self.assertIn("Прогрев исключён вызывающим: 10", s["Причина"])
        self.assertTrue(s["Ограничения"])
        doc = DOC_PATH.read_text(encoding="utf-8")
        self.assertIn("не детектирует", doc)
        self.assertIn("ложную", doc)
        self.assertIn("ошибочно отмеченные", doc)

    def test_d4_share_without_counter_limits_and_over_threshold_unfits(self):
        base = calculate_step(ok_obs(list(range(1, 101))), requested=4, actual=4,
                              window=10, repeats=2, planned=100)
        tampered = dict(base, ЧислоТаймАутов=0, ДоляТаймАутов=0.5)
        rank, reasons = _assess(tampered)
        self.assertEqual(rank, 0)
        self.assertTrue(any("выше порога" in r for r in reasons))
        moderate = dict(base, ЧислоТаймАутов=0, ДоляТаймАутов=0.05)
        rank2, reasons2 = _assess(moderate)
        self.assertEqual(rank2, 1)
        self.assertTrue(any("противоречат" in r for r in reasons2))

    def test_d5_outliers_visible_in_reason_without_rank_drop(self):
        doc = json.loads((FIXTURES / "statistics-outliers.json").read_text(encoding="utf-8"))
        inp = doc["Вход"]
        s = calculate_step(inp["Наблюдения"], requested=inp["ЗапрошеноРаботников"],
                           actual=inp["ОдновременноРаботало"], window=inp["ОкноСекунд"],
                           resolution=inp["РазрешениеТаймераМс"], repeats=inp["ЧислоПовторов"],
                           planned=inp["ЗапланированоОпераций"])
        self.assertEqual(s["ЧислоВыбросов"], 2)
        self.assertEqual(s["ПризнакПригодности"], "Пригодна")  # ранг не понижен
        self.assertIn("Выбросов по Тьюки: 2", s["Причина"])  # но причина не пуста
        self.assertTrue(s["Ограничения"])

    def test_d6_repeats_type_guard_no_typeerror(self):
        s = calculate_step(ok_obs([42] * 50), requested=1, actual=1, window=5,
                           repeats="2", planned=50)
        self.assertEqual(s["ПризнакПригодности"], "Ограниченно пригодна")
        self.assertIn("Нулевой разброс", s["Причина"])

    def test_d6_cleanup_bsl_string_semantics(self):
        for bad_cleanup in (0, False):
            with self.subTest(cleanup=repr(bad_cleanup)):
                s = calculate_step(ok_obs(list(range(1, 101))), requested=4, actual=4,
                                   window=10, repeats=2, planned=100, cleanup=bad_cleanup)
                self.assertEqual(s["ПризнакПригодности"], "Непригодна")

    def test_d6_nan_duration_is_invalid_not_success(self):
        obs = ok_obs([10] * 99) + [{"Статус": "ОК", "ДлительностьМс": float("nan")}]
        s = calculate_step(obs, requested=1, actual=1, window=10, repeats=2, planned=100)
        self.assertEqual(s["ЧислоУспешных"], 99)
        self.assertEqual(s["ЧислоНедействительных"], 1)
        self.assertTrue(math.isfinite(s["P50Мс"]))


class Guest02StaticContractTests(unittest.TestCase):
    def test_bsl_declares_versions_thresholds_and_no_details_carrier(self):
        src = BSL_PATH.read_text(encoding="utf-8")
        self.assertIn('Возврат "guest/1"', src)
        self.assertIn('Возврат "guest-stats/2"', src)
        self.assertNotIn("guest-stats/1", src)
        for marker in ("Функция РассчитатьСтупень", "Функция ОценитьПригодность",
                       "Функция СравнитьСтупени", "Функция ПорогиМетодики",
                       '"МинимумДляP95", 20', '"МинимумДляP99", 100',
                       "МаксимальнаяДоляТаймАутов", "МинимальныйОтносительныйЭффект"):
            self.assertIn(marker, src)
        # C1: ступень не пишется в Детали; T4: verified-агрегат не поле результата.
        self.assertNotIn('Вставить("Детали"', src)
        self.assertNotIn('Вставить("verified', src)
        self.assertNotIn('Вставить("ЧислоПодтверждённых', src)
        self.assertIn('Вставить("Доступно", Ложь)', src)  # недействительный вход ОценитьПригодность

    def test_docs_pin_t1_t2_t4_c1_and_budget_separation(self):
        doc = DOC_PATH.read_text(encoding="utf-8")
        for marker in ("guest-stats/2", "T1", "T2", "T4", "C1", "1024",
                       "направление", "перекрывающихся квартильных",
                       "независимо от", "verified_repeats",
                       "нарушение бюджета", "насыщение",
                       # Д1-Д5 и таблица соответствия с 03:
                       "РазрешениеТаймераКорректно", "Д1", "Д2", "Д4", "Д5",
                       "ПризнакРазличимостиTX", "ГрупповаяБыстрее",
                       "РаздельнаяБыстрее", "ЭффектНеОбнаружен"):
            self.assertIn(marker, doc)
        # Поля 03 модуль 02 сам не отдаёт (адаптер интегратора, не переименование):
        self.assertNotIn('Вставить("ПризнакРазличимостиTX"', BSL_PATH.read_text(encoding="utf-8"))

    def test_bsl_delegates_helpers_to_core_without_local_copies(self):
        # Simplify-миграция на БенчмаркЯдро: локальных копий хелперов нет,
        # каждый вызов бывшего локального помощника идёт через Ядро.
        # До миграции: ПолеСтруктуры — 47 вызовов + 1 определение,
        # СоединитьСтроки — 2 вызова + 1 определение; ЭтоЧисло/
        # ЭтоЦелоеЧисло/ОбъединитьСтроки/НормализоватьРежимИБ по именам в
        # модуле отсутствовали (0 вызовов, 0 определений).
        # СоединитьСтроки (разделитель между элементами безусловно) заменён
        # на платформенный СтрСоединить — семантика безусловного разделителя
        # сохранена дословно (не ОбъединитьСтроки ядра: там разделитель
        # только после непустого накопленного — другое семейство).
        src = BSL_PATH.read_text(encoding="utf-8")
        self.assertEqual(src.count("БенчмаркЯдро.ЗначениеПоляСтруктуры("), 47)
        self.assertEqual(src.count("ЗначениеПоляСтруктуры("), 47)  # все — через Ядро
        self.assertEqual(src.count("СтрСоединить(Причины"), 1)
        self.assertEqual(src.count("СтрСоединить(Ограничения"), 1)
        self.assertNotIn("ОбъединитьСтроки(", src)
        for local_def in ("Функция ПолеСтруктуры", "Функция СоединитьСтроки",
                          "Функция ЭтоЧисло", "Функция ЭтоЦелоеЧисло",
                          "Функция ОбъединитьСтроки", "Функция ЗначениеПоляСтруктуры",
                          "Функция НормализоватьРежимИБ"):
            self.assertNotIn(local_def, src)
        for bare in ("ПолеСтруктуры", "СоединитьСтроки"):
            self.assertIsNone(
                re.search(rf"(?<![\w.]){bare}\s*\(", src),
                f"остался неквалифицированный вызов {bare}(")
        # Сигнатуры без третьего аргумента: умолчание Неопределено, как раньше.
        self.assertIsNone(re.search(
            r"БенчмаркЯдро\.ЗначениеПоляСтруктуры\([^()]*,[^()]*,[^()]*\)", src))

    def test_compact_reference_fits_details_limit(self):
        s = calculate_step(ok_obs([10] * 100), requested=1, actual=1, window=10,
                           repeats=2, planned=100, identifier="step-001")
        self.assertLessEqual(len(compact_reference(s)), 1024)


if __name__ == "__main__":
    unittest.main()
