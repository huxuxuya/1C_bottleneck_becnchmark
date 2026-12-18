"""Статистика ступени и критерии пригодности (задача 02).

Проверяется только текст реальных артефактов репозитория:
- edt/benchmark/src/CommonModules/БенчмаркСтатистикаНагрузки/Module.bsl;
- docs/guest-statistics.md.

Зеркальные Python-модели логики и фикстурные прогоны удалены: они проверяли
собственную копию логики, а не BSL, и не могли поймать расхождение с кодом 1С.
Оставлены:
- чистые функции, которые импортирует test_guest_13.py
  (calculate_step, compare_steps и их зависимости);
- статические guard'ы по версиям, порогам и структуре BSL/docs.

Живой запуск 1С этим файлом не выполняется.
"""

import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BSL_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркСтатистикаНагрузки/Module.bsl"
DOC_PATH = ROOT / "docs/guest-statistics.md"

VERSION = "guest-stats/2"
MIN_P95 = 20
MIN_P99 = 100
MIN_OUTLIER = 4
MAX_SHARE = 0.10
MIN_EFFECT = 0.10
RANK = {2: "Пригодна", 1: "Ограниченно пригодна", 0: "Непригодна"}


# --------------------------------------------------------------------------
# Чистые функции эталона для test_guest_13.py (собственными зеркальными
# тестами этого файла не покрываются)
# --------------------------------------------------------------------------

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
