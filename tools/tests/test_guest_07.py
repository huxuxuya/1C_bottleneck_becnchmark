"""Граница допустимой нагрузки (задача 07, черновик по контрактам).

Python зеркалит ЧИСТУЮ логику модуля БенчмаркПределНагрузки: план лестницы,
половинное уточнение, классификацию повтора раздельно (бюджет P95 / ошибки /
насыщение по серии), подтверждение ступени повторами и медианой повторов.

ЧЕСТНО: живой предел НЕ проверялся и тестом НЕ заявляется. В среде нет
подтверждённой изолированной клиент-серверной тестовой ИБ и выделенного
ведущим окна; синтетические кривые limit-*.json доказывают только логику.
Исполнителя 06 зеркало не вызывает: запуск ступеней — координатор 06
вызывающим раннером (граница зафиксирована в шапке BSL). Приёмка 06 на
момент работы в исправлении у параллельной сессии: вход 07 сверен с диском
(guest-profiles/2 у 04; ОдновременноРаботало = Неопределено при пустом
общем пересечении у 06 на диске). Готовую интеграцию тест не объявляет.
"""

import json
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
LIMIT_BSL = (ROOT / "edt/benchmark/src/CommonModules"
             / "БенчмаркПределНагрузки/Module.bsl")

EXPECTED_FIXTURES = {
    "limit-stable-growth.json",
    "limit-plateau.json",
    "limit-outlier-spike.json",
    "limit-violation-step1.json",
    "limit-not-reached.json",
    "limit-queue.json",
    "limit-recovery-failed.json",
    "limit-single-violation.json",
}


# --------------------------------------------------------------------------
# Зеркало чистой логики BSL
# --------------------------------------------------------------------------

def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(float(v))


def is_int(v):
    return is_number(v) and float(v) == int(float(v))


def median(values):
    vals = sorted(v for v in (values or []) if is_number(v))
    if not vals:
        return None
    n = len(vals)
    if n % 2 == 1:
        return vals[(n - 1) // 2]
    return (vals[n // 2 - 1] + vals[n // 2]) / 2


def ladder_plan(snap, params=None):
    """Зеркало СформироватьПланЛестницы."""
    errors, limits = [], []
    result = {"Доступно": False, "Ошибки": errors, "Ограничения": limits,
              "Ступени": [], "ШагСтупенейРаботников": None, "ИсточникШага": "",
              "ПределЧислаЗаданийПрофиля": None, "ЧислоУточненийМаксимум": None,
              "МинимумПовторовПограничнойСтупени": None}
    if not isinstance(snap, dict):
        errors.append("Снимок профиля не передан или не является структурой.")
        return result
    if snap.get("ВерсияПрофилей") is None:
        errors.append("Снимок: ВерсияПрофилей не указана; требуется guest-profiles/2.")
    elif str(snap["ВерсияПрофилей"]).strip() != "guest-profiles/2":
        errors.append("Снимок: неподдерживаемая ВерсияПрофилей.")
    limit = snap.get("ПределЧислаЗаданийПрофиля")
    if not is_int(limit) or limit < 1:
        errors.append("Снимок: ПределЧислаЗаданийПрофиля должен быть целым числом не меньше одного.")
    else:
        result["ПределЧислаЗаданийПрофиля"] = int(limit)
    params = params if isinstance(params, dict) else {}
    step = params.get("ШагСтупенейРаботников")
    source = "параметр входа 07 (ШагСтупенейРаботников)" if step is not None else ""
    if step is None:
        step = snap.get("ШагСтупенейРаботников", snap.get("ШагЛестницы"))
        if step is not None:
            source = "снимок профиля"
    if step is None:
        step = 1
        source = "умолчание задачи 07: 1 работник (в снимке 04 поля шага нет)"
        limits.append("Шаг ступеней не задан ни в снимке 04, ни во входе 07:"
                      " применено умолчание 1 работник.")
    elif not is_int(step) or step < 1:
        errors.append("ШагСтупенейРаботников должен быть целым числом не меньше одного.")
        step = None
    result["ШагСтупенейРаботников"] = step
    result["ИсточникШага"] = source
    refinements = params.get("ЧислоУточнений", 3)
    if not is_int(refinements) or refinements < 0:
        errors.append("ЧислоУточнений должно быть целым числом не меньше нуля.")
    else:
        result["ЧислоУточненийМаксимум"] = int(refinements)
    min_repeats = params.get("МинимумПовторовПограничнойСтупени", 2)
    if not is_int(min_repeats) or min_repeats < 2:
        errors.append("МинимумПовторовПограничнойСтупени должен быть целым числом не меньше двух"
                      " (семантика guest-limit/1).")
    else:
        result["МинимумПовторовПограничнойСтупени"] = int(min_repeats)
    if errors:
        return result
    steps, current, number = [], 1, 0
    while current <= limit:
        number += 1
        steps.append({"НомерСтупени": number, "ЗапрошеноРаботников": current})
        current += step
    if not steps or steps[-1]["ЗапрошеноРаботников"] != limit:
        number += 1
        steps.append({"НомерСтупени": number, "ЗапрошеноРаботников": limit})
        limits.append("Лимит профиля не кратен шагу: финальная ступень добавлена на лимит профиля.")
    result["Ступени"] = steps
    result["Доступно"] = True
    return result


def refinement_point(last_ok, first_bad):
    """Зеркало РассчитатьТочкуУточнения: половинное деление, строго между."""
    if not is_int(last_ok) or not is_int(first_bad):
        return None
    if first_bad <= last_ok + 1:
        return None
    point = int((last_ok + first_bad) / 2)
    if point <= last_ok:
        point = int(last_ok) + 1
    if point >= first_bad:
        return None
    return point


def _step02_of(rep):
    if not isinstance(rep, dict):
        return None
    nested = rep.get("Ступень")
    if isinstance(nested, dict):
        return nested
    if rep.get("ПризнакПригодности") is not None or rep.get("P95Мс") is not None:
        return rep
    return None


def _error_share(step):
    if not isinstance(step, dict):
        return None
    errors = step.get("ЧислоОшибок")
    timeouts = step.get("ЧислоТаймАутов")
    if not is_int(errors) and not is_int(timeouts):
        return None
    total_bad = (int(errors) if is_int(errors) else 0) \
        + (int(timeouts) if is_int(timeouts) else 0)
    attempts = step.get("ЧислоПопытокИзмерения")
    if not is_int(attempts) or attempts <= 0:
        attempts = 0
        for name in ("ЧислоУспешных", "ЧислоОшибок", "ЧислоТаймАутов",
                     "ЧислоНедействительных"):
            v = step.get(name)
            if is_int(v) and v >= 0:
                attempts += int(v)
    if not is_int(attempts) or attempts <= 0:
        return None
    return total_bad / attempts


def _pick_budget(snap, params, rep):
    code = ""
    if isinstance(params, dict):
        code = str(params.get("КодОперации") or "").strip()
    if not code and isinstance(rep, dict):
        code = str(rep.get("КодОперации") or "").strip()
    steps = snap.get("Шаги") if isinstance(snap, dict) else None
    if not isinstance(steps, list) or not steps:
        return None
    chosen = None
    if not code:
        if len(steps) == 1:
            chosen = steps[0]
    else:
        for st in steps:
            if isinstance(st, dict) and str(st.get("КодОперации") or "").strip() == code:
                chosen = st
                break
    if chosen is None:
        return None
    budget = chosen.get("Бюджет", chosen.get("БюджетМс"))
    return {"КодОперации": chosen.get("КодОперации"),
            "Бюджет": budget if is_number(budget) and budget > 0 else None}


def classify_repeat(rep, snap, params=None):
    """Зеркало КлассифицироватьПовторСтупени."""
    result = {
        "Доступно": False, "ЗапрошеноРаботников": None,
        "ОдновременноРаботало": None, "ПараллелизмПодтверждён": False,
        "Очередь": False, "ПризнакПригодности02": None, "ПригоднаПо02": False,
        "Причина02": "",
        "КодОперации": None, "Бюджет": None, "P95Мс": None,
        "ДоступенP95": False, "НарушениеP95": None, "ДоляОшибокФакт": None,
        "ПорогДолиОшибок": None, "НарушениеОшибок": None, "Нарушение": None,
        "НасыщениеНаПовторе": False, "ПропускнаяСпособность": None,
        "ГоденДляГраницы": False, "ИдентификаторыНаблюдений": [],
        "Ограничения": [],
    }
    if not isinstance(rep, dict) or not isinstance(snap, dict):
        return result
    lim = result["Ограничения"]
    requested = rep.get("ЗапрошеноРаботников")
    if is_int(requested) and requested >= 1:
        result["ЗапрошеноРаботников"] = int(requested)
    else:
        lim.append("ЗапрошеноРаботников повтора не является целым числом >= 1.")
    limit = snap.get("ПределЧислаЗаданийПрофиля")
    over_limit = bool(is_int(limit) and limit >= 1 and is_int(requested)
                      and requested > limit)
    if over_limit:
        lim.append("ЗапрошеноРаботников превышает ПределЧислаЗаданийПрофиля.")
    sim = rep.get("ОдновременноРаботало")
    result["ОдновременноРаботало"] = sim
    parallel_ok = False
    if sim is None:
        result["Очередь"] = True
        lim.append("ОдновременноРаботало не определено (очередь/неподтверждённый параллелизм).")
    elif is_int(sim) and sim >= 1:
        if is_int(requested) and sim == requested:
            parallel_ok = True
        elif is_int(requested) and sim < requested:
            lim.append("Фактический параллелизм меньше запрошенного.")
        else:
            lim.append("ОдновременноРаботало больше запрошенного: противоречие данных.")
    else:
        lim.append("ОдновременноРаботало не является целым числом >= 1.")
    result["ПараллелизмПодтверждён"] = parallel_ok

    step = _step02_of(rep)
    if step:
        result["Причина02"] = str(step.get("Причина") or "").strip()
    grade = str(step.get("ПризнакПригодности") or "").strip() if step else ""
    if grade in ("Пригодна", "Ограниченно пригодна"):
        result["ПризнакПригодности02"] = grade
        result["ПригоднаПо02"] = True
    elif grade:
        result["ПризнакПригодности02"] = grade
        lim.append(f"Ступень не пригодна/неизвестна по 02 («{grade}»): исключена.")
    else:
        lim.append("ПризнакПригодности ступени 02 отсутствует: повтор исключён.")

    pick = _pick_budget(snap, params, rep)
    if pick:
        result["КодОперации"] = pick["КодОперации"]
        result["Бюджет"] = pick["Бюджет"]
    if not pick or pick["Бюджет"] is None:
        lim.append("Бюджет операции не определён: критерий P95 недоступен.")

    p95 = step.get("P95Мс") if step else None
    n_ok = step.get("ЧислоУспешных") if step else None
    # D4: флаг строго Истина; кросс-чек ЧислоУспешных < 20 не даёт P95.
    p95_ok = is_number(p95) and p95 >= 0 and bool(step) \
        and step.get("ДоступенP95") is True \
        and not (is_int(n_ok) and n_ok < 20)
    if p95_ok:
        result["P95Мс"] = p95
        result["ДоступенP95"] = True
        if pick and is_number(pick["Бюджет"]):
            result["НарушениеP95"] = p95 > pick["Бюджет"]
    else:
        lim.append("P95 недоступен (guest-stats/2: n_ok >= 20).")

    threshold = snap.get("МаксимальнаяДоляОшибок")
    if is_number(threshold) and 0 <= threshold <= 1:
        result["ПорогДолиОшибок"] = threshold
    else:
        lim.append("МаксимальнаяДоляОшибок профиля не задана.")
    share = _error_share(step)
    if share is not None:
        result["ДоляОшибокФакт"] = share
        if result["ПорогДолиОшибок"] is not None:
            result["НарушениеОшибок"] = share > result["ПорогДолиОшибок"]
    else:
        lim.append("Доля ошибок/тайм-аутов неизмерима.")

    if result["НарушениеP95"] is True or result["НарушениеОшибок"] is True:
        result["Нарушение"] = True
    elif result["НарушениеP95"] is False and result["НарушениеОшибок"] is False:
        result["Нарушение"] = False

    ops = step.get("ПропускнаяСпособность") if step else None
    if is_number(ops) and ops >= 0:
        result["ПропускнаяСпособность"] = ops
    ids = rep.get("ИдентификаторыНаблюдений")
    if isinstance(ids, list):
        result["ИдентификаторыНаблюдений"] = [str(i) for i in ids]
    elif rep.get("ИдентификаторНаблюдения") is not None:
        result["ИдентификаторыНаблюдений"] = [str(rep["ИдентификаторНаблюдения"])]
    result["ГоденДляГраницы"] = bool(
        result["ПригоднаПо02"] and parallel_ok and not over_limit
        and result["НарушениеP95"] is not None
        and result["НарушениеОшибок"] is not None)
    result["Доступно"] = True
    return result


def _rung_summary(key, repeats, min_repeats):
    usable = [r for r in repeats if r["ГоденДляГраницы"]]
    sim_values = [r["ОдновременноРаботало"] for r in repeats
                  if is_int(r["ОдновременноРаботало"]) and r["ОдновременноРаботало"] >= 1]
    summary = {
        "ЗапрошеноРаботников": key,
        "ОдновременноРаботало": key if usable else None,
        "ОдновременноФактПоПовторам": max(sim_values) if sim_values else None,
        "ЧислоПовторовВсего": len(repeats),
        "ЧислоПовторовКлассифицировано": sum(1 for r in repeats if r["Доступно"]),
        "ЧислоПовторовГодныхДляГраницы": len(usable),
        "P95МедианаПовторов": median([r["P95Мс"] for r in usable]),
        "ДоляОшибокМедиана": median([r["ДоляОшибокФакт"] for r in usable]),
        "ПропускнаяСпособностьМедиана": median(
            [r["ПропускнаяСпособность"] for r in usable
             if r["ПропускнаяСпособность"] is not None]),
        "ЧислоПовторовНарушениеP95": sum(1 for r in usable if r["НарушениеP95"] is True),
        "ЧислоПовторовНарушениеОшибок": sum(1 for r in usable if r["НарушениеОшибок"] is True),
        "НарушениеP95медианой": False, "НарушениеОшибокМедианой": False,
        "Статус": "Неподтверждена", "ПодтвержденаДляГраницы": False,
        "ИдентификаторыНаблюдений": [
            i for r in repeats for i in r["ИдентификаторыНаблюдений"]],
        "Ограничения": [],
    }
    excl_unfit = sum(1 for r in repeats
                     if not r["ГоденДляГраницы"] and not r["ПригоднаПо02"])
    excl_queue = sum(1 for r in repeats
                     if not r["ГоденДляГраницы"] and r["ПригоднаПо02"]
                     and (r["Очередь"] or not r["ПараллелизмПодтверждён"]))
    excl_other = len(repeats) - len(usable) - excl_unfit - excl_queue
    if excl_unfit:
        summary["Ограничения"].append(
            f"исключено непригодных повторов по 02: {excl_unfit}.")
    if excl_queue:
        summary["Ограничения"].append(
            f"исключено повторов (очередь/неподтверждённый параллелизм): {excl_queue}.")
    if excl_other > 0:
        summary["Ограничения"].append(
            f"исключено повторов по прочим причинам: {excl_other}.")
    seen_reasons = []
    for r in repeats:
        if r["ПризнакПригодности02"] == "Ограниченно пригодна" and r["Причина02"]:
            text = f"ступень 02 ограниченно пригодна: {r['Причина02']}"
            if text not in seen_reasons:
                seen_reasons.append(text)
                summary["Ограничения"].append(text)
    if not usable:
        return summary
    if is_number(usable[0]["Бюджет"]) and summary["P95МедианаПовторов"] is not None:
        summary["НарушениеP95медианой"] = summary["P95МедианаПовторов"] > usable[0]["Бюджет"]
    if is_number(usable[0]["ПорогДолиОшибок"]) and summary["ДоляОшибокМедиана"] is not None:
        summary["НарушениеОшибокМедианой"] = summary["ДоляОшибокМедиана"] > usable[0]["ПорогДолиОшибок"]
    bad_p95 = summary["ЧислоПовторовНарушениеP95"]
    bad_err = summary["ЧислоПовторовНарушениеОшибок"]
    n = len(usable)
    if (bad_p95 >= 2 and bad_p95 * 2 > n) or (bad_err >= 2 and bad_err * 2 > n):
        summary["Статус"] = "Нарушена"
    elif n >= 2 and (n - bad_p95) * 2 > n and (n - bad_err) * 2 > n:
        summary["Статус"] = "ВБюджете"
    elif n == 1 and bad_p95 == 0 and bad_err == 0:
        summary["Статус"] = "ВБюджете"
        summary["Ограничения"].append("один годный повтор: нужен ещё повтор.")
    else:
        summary["Статус"] = "Смешанная"
        summary["Ограничения"].append("Смешанная ступень: нужен ещё повтор.")
    if summary["Статус"] in ("ВБюджете", "Нарушена") and n >= min_repeats:
        summary["ПодтвержденаДляГраницы"] = True
    return summary


def _saturation(rungs, threshold, min_sat=3):
    # D2+D3: только подтверждённые ступени, каждая с >= min_sat годными.
    empty = {"Признак": False, "Ступень": None, "ПредыдущаяСтупень": None,
             "ПриростПропускнойСпособностиДоля": None, "ПорогПрироста": threshold,
             "МинимумПовторовГодных": min_sat}
    for idx, cur in enumerate(rungs):
        if not cur["ПодтвержденаДляГраницы"] \
                or cur["ЧислоПовторовГодныхДляГраницы"] < min_sat \
                or cur["ПропускнаяСпособностьМедиана"] is None \
                or cur["ЗапрошеноРаботников"] < 2:
            continue
        base = None
        for cand in rungs[:idx]:
            if cand["ПодтвержденаДляГраницы"] \
                    and cand["ЧислоПовторовГодныхДляГраницы"] >= min_sat \
                    and cand["ПропускнаяСпособностьМедиана"] is not None \
                    and cand["ОдновременноРаботало"] is not None \
                    and cand["ОдновременноРаботало"] * 2 <= cur["ЗапрошеноРаботников"]:
                if base is None or cand["ЗапрошеноРаботников"] > base["ЗапрошеноРаботников"]:
                    base = cand
        if base is None or not base["ПропускнаяСпособностьМедиана"] > 0:
            continue
        growth = (cur["ПропускнаяСпособностьМедиана"]
                  - base["ПропускнаяСпособностьМедиана"]) \
            / base["ПропускнаяСпособностьМедиана"]
        if growth < threshold:
            return {"Признак": True, "Ступень": cur, "ПредыдущаяСтупень": base,
                    "ПриростПропускнойСпособностиДоля": growth,
                    "ПорогПрироста": threshold, "МинимумПовторовГодных": min_sat}
    return empty


def _recovery(after, snap, params):
    if after is None:
        return {"Статус": "Непроверено", "Ступень": None}
    cls = classify_repeat(after, snap, params)
    if not cls["Доступно"] or cls["НарушениеP95"] is None \
            or cls["НарушениеОшибок"] is None or not cls["ПригоднаПо02"] \
            or not cls["ГоденДляГраницы"]:
        return {"Статус": "Непроверено", "Ступень": cls}
    if cls["Нарушение"] is True:
        return {"Статус": "НеВБюджете", "Ступень": cls}
    return {"Статус": "ВБюджете", "Ступень": cls}


def find_boundary(snap, series, after=None, params=None):
    """Зеркало НайтиГраницуНагрузки."""
    result = {"Доступно": False, "Ошибки": [], "Ограничения": [],
              "КлассификацииСтупеней": [], "ПоследняяПодтверждённаяСтупень": None,
              "ПерваяНарушеннаяСтупень": None, "ГраницаПодтверждена": False,
              "НижняяГраницаЕслиНеДостигнута": None,
              "Насыщение": _saturation([], 0.10),
              "Восстановление": {"Статус": "Непроверено", "Ступень": None},
              "ФактическийОбъём": None,
              "МинимумПовторовПограничнойСтупени": 2,
              "МинимумПовторовНасыщения": 3}
    if not isinstance(snap, dict):
        result["Ошибки"].append("Снимок профиля не передан.")
        return result
    if snap.get("ВерсияПрофилей") is None:
        result["Ошибки"].append("Снимок: ВерсияПрофилей не указана; требуется guest-profiles/2.")
    elif str(snap["ВерсияПрофилей"]).strip() != "guest-profiles/2":
        result["Ошибки"].append("Снимок: неподдерживаемая ВерсияПрофилей.")
    if not isinstance(series, list) or not series:
        result["Ошибки"].append("Ряд ступеней пуст: граница не выводится.")
    if result["Ошибки"]:
        return result
    params = params if isinstance(params, dict) else {}
    min_repeats = 2
    if params.get("МинимумПовторовПограничнойСтупени") is not None:
        # D6(4): эхо всегда; < 2 — fail-closed ошибка валидации.
        result["МинимумПовторовПограничнойСтупени"] = \
            params["МинимумПовторовПограничнойСтупени"]
        value = params["МинимумПовторовПограничнойСтупени"]
        if not is_int(value) or value < 2:
            result["Ошибки"].append(
                "МинимумПовторовПограничнойСтупени должен быть целым числом не меньше двух"
                " (семантика guest-limit/1).")
            return result
        min_repeats = int(value)
    min_sat = params.get("МинимумПовторовНасыщения", 3)
    if not is_int(min_sat) or min_sat < 1:
        result["Ограничения"].append("МинимумПовторовНасыщения некорректен: применено умолчание 3.")
        min_sat = 3
    else:
        min_sat = int(min_sat)
        result["МинимумПовторовНасыщения"] = min_sat
    threshold = params.get("ПорогНасыщенияПрироста", 0.10)
    if not is_number(threshold) or threshold < 0:
        threshold = 0.10
    volume = params.get("ФактическийОбъём", snap.get("ФактическийОбъёмTXЗаписей"))
    result["ФактическийОбъём"] = volume

    plan = ladder_plan(snap, params)
    result["Ограничения"].extend(plan["Ограничения"])

    groups = {}
    order = []
    for rep in series:
        cls = classify_repeat(rep, snap, params)
        key = cls["ЗапрошеноРаботников"] if cls["ЗапрошеноРаботников"] is not None else 0
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(cls)
    rungs = [_rung_summary(k, groups[k], int(min_repeats)) for k in sorted(groups)]
    result["КлассификацииСтупеней"] = rungs
    # D5: ни одной классифицированной ступени — отказ, не успех.
    if sum(r["ЧислоПовторовКлассифицировано"] for r in rungs) == 0:
        text = ("Ни одной классифицированной ступени в ряде: все повторы"
                " не разобраны как структуры ступеней; граница не выводится.")
        result["Ошибки"].append(text)
        result["Ограничения"].append(text)
        return result
    for rung in rungs:
        for text in rung["Ограничения"]:
            if any(mark in text for mark in ("исключ", "очередь", "Смешанная",
                                             "нужен ещё повтор")):
                result["Ограничения"].append(
                    f"Ступень {rung['ЗапрошеноРаботников']}: {text}")

    first_bad = None
    for r in rungs:
        if r["Статус"] == "Нарушена" and r["ПодтвержденаДляГраницы"]:
            if first_bad is None or r["ЗапрошеноРаботников"] < first_bad["ЗапрошеноРаботников"]:
                first_bad = r
    last_ok = None
    for r in rungs:
        if r["Статус"] == "ВБюджете" and r["ПодтвержденаДляГраницы"] \
                and (first_bad is None
                     or r["ЗапрошеноРаботников"] < first_bad["ЗапрошеноРаботников"]):
            if last_ok is None or r["ЗапрошеноРаботников"] > last_ok["ЗапрошеноРаботников"]:
                last_ok = r

    nonmono = False
    if first_bad is not None:
        for r in rungs:
            if r["Статус"] == "ВБюджете" and r["ПодтвержденаДляГраницы"] \
                    and r["ЗапрошеноРаботников"] > first_bad["ЗапрошеноРаботников"]:
                nonmono = True
                result["Ограничения"].append("Немонотонность серии.")
    blocks = False
    if last_ok is not None and first_bad is not None:
        for r in rungs:
            if last_ok["ЗапрошеноРаботников"] < r["ЗапрошеноРаботников"] < first_bad["ЗапрошеноРаботников"] \
                    and not r["ПодтвержденаДляГраницы"]:
                blocks = True
                result["Ограничения"].append(
                    f"Между подтверждённой и нарушенной есть неподтверждённая ступень "
                    f"{r['ЗапрошеноРаботников']} ({r['Статус']}): нужен ещё повтор.")
        if plan["Доступно"]:
            present = {r["ЗапрошеноРаботников"] for r in rungs}
            for point in plan["Ступени"]:
                w = point["ЗапрошеноРаботников"]
                if last_ok["ЗапрошеноРаботников"] < w < first_bad["ЗапрошеноРаботников"] \
                        and w not in present:
                    blocks = True
                    result["Ограничения"].append(
                        f"По плану лестницы пропущена ступень {w}: интервал не уточнён.")

    recovery = _recovery(after, snap, params)
    result["Восстановление"] = recovery
    if recovery["Статус"] == "Непроверено":
        result["Ограничения"].append("Восстановление не проверено: ступень «после снятия» обязательна.")
    elif recovery["Статус"] == "НеВБюджете":
        result["Ограничения"].append("Восстановление не подтверждено: ограничение на всю серию.")

    result["ГраницаПодтверждена"] = bool(
        last_ok is not None and first_bad is not None
        and not blocks and not nonmono and recovery["Статус"] == "ВБюджете")
    result["ПоследняяПодтверждённаяСтупень"] = last_ok
    result["ПерваяНарушеннаяСтупень"] = first_bad
    if first_bad is None and last_ok is not None:
        lower = dict(last_ok)
        lower["Текст"] = ("Предел не достигнут: подтверждено в бюджете до запрошено "
                          f"{last_ok['ЗапрошеноРаботников']}; только нижняя граница "
                          "испытанного профиля, экстраполяции нет.")
        result["НижняяГраницаЕслиНеДостигнута"] = lower
    result["Насыщение"] = _saturation(rungs, threshold, min_sat)
    result["Ограничения"].append(
        "Экстраполяция запрещена: только испытанные ступени этого профиля.")
    result["Доступно"] = True
    return result


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def segment(src, start_marker, end_marker):
    start = src.index(start_marker)
    end = src.index(end_marker, start)
    return src[start:end]


# --------------------------------------------------------------------------
# Фикстуры синтетических кривых
# --------------------------------------------------------------------------

class Guest07FixtureTests(unittest.TestCase):

    def test_fixture_set_is_complete(self):
        names = {p.name for p in FIXTURES.glob("limit-*.json")}
        self.assertEqual(names, EXPECTED_FIXTURES)
        for name in sorted(EXPECTED_FIXTURES):
            with self.subTest(fixture=name):
                fx = load_fixture(name)
                self.assertEqual(fx["ВерсияПредела"], "guest-limit/1")
                self.assertEqual(fx["ВерсияПрофилей"], "guest-profiles/2")
                self.assertTrue(fx["РядСтупеней"])

    def _run(self, name):
        fx = load_fixture(name)
        got = find_boundary(fx["Профиль"], fx["РядСтупеней"],
                            fx.get("СтупеньПослеСнятия"), fx.get("ПараметрыАнализа"))
        self.assertTrue(got["Доступно"], got["Ошибки"])
        exp = fx["Ожидание"]
        self.assertEqual(got["ГраницаПодтверждена"], exp["ГраницаПодтверждена"], name)
        last = got["ПоследняяПодтверждённаяСтупень"]
        self.assertEqual(last["ЗапрошеноРаботников"] if last else None,
                         exp["ПоследняяПодтверждённаяЗапрошено"], name)
        first = got["ПерваяНарушеннаяСтупень"]
        self.assertEqual(first["ЗапрошеноРаботников"] if first else None,
                         exp["ПерваяНарушеннаяЗапрошено"], name)
        lower = got["НижняяГраницаЕслиНеДостигнута"]
        self.assertEqual(lower["ЗапрошеноРаботников"] if lower else None,
                         exp["НижняяГраницаЗапрошено"], name)
        self.assertEqual(got["Насыщение"]["Признак"], exp["НасыщениеПризнак"], name)
        sat = got["Насыщение"]["Ступень"]
        self.assertEqual(sat["ЗапрошеноРаботников"] if sat else None,
                         exp["НасыщениеЗапрошено"], name)
        self.assertEqual(got["Восстановление"]["Статус"], exp["ВосстановлениеСтатус"], name)
        return fx, got

    def test_stable_growth_boundary_in_middle(self):
        fx, got = self._run("limit-stable-growth.json")
        exp = fx["Ожидание"]
        self.assertEqual(got["ПоследняяПодтверждённаяСтупень"]["P95МедианаПовторов"],
                         exp["P95МедианаПоследнейПодтверждённой"])
        self.assertEqual(got["ПерваяНарушеннаяСтупень"]["P95МедианаПовторов"],
                         exp["P95МедианаПервойНарушенной"])
        self.assertEqual(got["ПоследняяПодтверждённаяСтупень"]["ОдновременноРаботало"], 4)
        self.assertEqual(got["ПерваяНарушеннаяСтупень"]["ОдновременноРаботало"], 5)
        self.assertTrue(got["ПоследняяПодтверждённаяСтупень"]["ИдентификаторыНаблюдений"])

    def test_plateau_saturation_without_budget_violation(self):
        _, got = self._run("limit-plateau.json")
        self.assertFalse(got["Насыщение"]["Признак"] is False)
        growth = got["Насыщение"]["ПриростПропускнойСпособностиДоля"]
        self.assertAlmostEqual(growth, (20 - 19) / 19, places=9)
        self.assertLess(growth, 0.10)
        self.assertEqual(got["Насыщение"]["ПредыдущаяСтупень"]["ЗапрошеноРаботников"], 2)
        self.assertIsNone(got["ПерваяНарушеннаяСтупень"])
        self.assertIn("Предел не достигнут",
                      got["НижняяГраницаЕслиНеДостигнута"]["Текст"])

    def test_outlier_spike_does_not_move_boundary(self):
        _, got = self._run("limit-outlier-spike.json")
        rung5 = [r for r in got["КлассификацииСтупеней"]
                 if r["ЗапрошеноРаботников"] == 5][0]
        self.assertEqual(rung5["P95МедианаПовторов"], 44.0)  # медиана 300/40/44
        self.assertEqual(rung5["ЧислоПовторовНарушениеP95"], 1)
        self.assertEqual(rung5["Статус"], "ВБюджете")
        self.assertTrue(rung5["ПодтвержденаДляГраницы"])

    def test_violation_at_first_step(self):
        _, got = self._run("limit-violation-step1.json")
        self.assertIsNone(got["ПоследняяПодтверждённаяСтупень"])
        self.assertIsNone(got["НижняяГраницаЕслиНеДостигнута"])
        rung1 = got["КлассификацииСтупеней"][0]
        self.assertEqual(rung1["Статус"], "Нарушена")
        self.assertEqual(rung1["ЧислоПовторовГодныхДляГраницы"], 2)

    def test_limit_not_reached_lower_bound_only(self):
        _, got = self._run("limit-not-reached.json")
        self.assertEqual(got["НижняяГраницаЕслиНеДостигнута"]["ЗапрошеноРаботников"], 8)
        self.assertIn("Предел не достигнут: подтверждено в бюджете до запрошено 8",
                      got["НижняяГраницаЕслиНеДостигнута"]["Текст"])
        self.assertIn("экстраполяции нет",
                      got["НижняяГраницаЕслиНеДостигнута"]["Текст"])
        self.assertFalse(got["Насыщение"]["Признак"])

    def test_queue_undefined_parallelism_not_confirmed(self):
        _, got = self._run("limit-queue.json")
        by_rung = {r["ЗапрошеноРаботников"]: r for r in got["КлассификацииСтупеней"]}
        for w in (3, 4):
            self.assertIsNone(by_rung[w]["ОдновременноРаботало"])
            self.assertEqual(by_rung[w]["ЧислоПовторовГодныхДляГраницы"], 0)
            self.assertEqual(by_rung[w]["Статус"], "Неподтверждена")
        self.assertIsNone(got["ПерваяНарушеннаяСтупень"])
        joined = " ".join(got["Ограничения"])
        self.assertIn("очередь/неподтверждённый параллелизм", joined)

    def test_recovery_failed_limits_whole_series(self):
        _, got = self._run("limit-recovery-failed.json")
        self.assertEqual(got["ПоследняяПодтверждённаяСтупень"]["ЗапрошеноРаботников"], 4)
        self.assertEqual(got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 5)
        self.assertFalse(got["ГраницаПодтверждена"])  # сброшена невосстановлением
        self.assertIn("ограничение на всю серию", " ".join(got["Ограничения"]))

    def test_single_violation_not_confirmed(self):
        fx, got = self._run("limit-single-violation.json")
        rung4 = [r for r in got["КлассификацииСтупеней"]
                 if r["ЗапрошеноРаботников"] == 4][0]
        self.assertEqual(rung4["Статус"], fx["Ожидание"]["СтатусСтупени4"])
        self.assertEqual(rung4["ЧислоПовторовНарушениеP95"], 1)
        self.assertFalse(rung4["ПодтвержденаДляГраницы"])
        self.assertIn("нужен ещё повтор", " ".join(got["Ограничения"]))
        # единичный плохой повтор ступень 4 границей не сделал: первая = 5
        self.assertEqual(got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 5)


# --------------------------------------------------------------------------
# Синтетические граничные случаи (inline)
# --------------------------------------------------------------------------

def base_profile(limit=8, budget=100, max_err=0.10, **extra):
    profile = {
        "ВерсияКонтракта": "guest/1", "ВерсияПрофилей": "guest-profiles/2",
        "Доступно": True, "КодПрофиля": "guest-posting",
        "ПределЧислаЗаданийПрофиля": limit, "ПределВремениСекунд": 120,
        "МаксимальнаяДоляОшибок": max_err, "ФактическийОбъёмTXЗаписей": 30,
        "Шаги": [{"КодОперации": "TX_SPLIT_COMMIT", "Бюджет": budget,
                  "ЕдиницаБюджета": "мс"}],
    }
    profile.update(extra)
    return profile


def rep(rung, p95, ops=10, sim="same", grade="Пригодна", ok=40, errs=0,
        tos=0, p95_flag=True):
    if sim == "same":
        sim = rung
    return {
        "ЗапрошеноРаботников": rung, "ОдновременноРаботало": sim,
        "Ступень": {"ПризнакПригодности": grade, "Причина": "",
                    "P50Мс": p95 / 2, "P95Мс": p95, "P99Мс": None,
                    "ДоступенP95": p95_flag, "ЧислоУспешных": ok,
                    "ЧислоОшибок": errs, "ЧислоТаймАутов": tos,
                    "ЧислоНедействительных": 0,
                    "ЧислоПопытокИзмерения": ok + errs + tos,
                    "ПропускнаяСпособность": ops},
        "ИдентификаторыНаблюдений": [f"obs-w{rung}-{p95}-{errs}"],
    }


class Guest07SyntheticTests(unittest.TestCase):

    def test_ladder_plan_default_step_and_source_marked(self):
        plan = ladder_plan(base_profile(limit=4), {})
        self.assertTrue(plan["Доступно"], plan["Ошибки"])
        self.assertEqual([s["ЗапрошеноРаботников"] for s in plan["Ступени"]],
                         [1, 2, 3, 4])
        self.assertIn("умолчание задачи 07", plan["ИсточникШага"])
        self.assertTrue(any("шаг" in t.lower() for t in plan["Ограничения"]))

    def test_ladder_plan_step_two_includes_limit(self):
        plan = ladder_plan(base_profile(limit=8),
                           {"ШагСтупенейРаботников": 2})
        self.assertEqual([s["ЗапрошеноРаботников"] for s in plan["Ступени"]],
                         [1, 3, 5, 7, 8])
        self.assertEqual(plan["ИсточникШага"], "параметр входа 07 (ШагСтупенейРаботников)")

    def test_ladder_plan_refuses_garbage_without_crashing(self):
        for bad in (None, "строка", [], {"ПределЧислаЗаданийПрофиля": 0}):
            with self.subTest(bad=repr(bad)):
                plan = ladder_plan(bad, {})
                self.assertFalse(plan["Доступно"])
                self.assertTrue(plan["Ошибки"])

    def test_refinement_halving_and_adjacent(self):
        self.assertEqual(refinement_point(2, 5), 3)
        self.assertEqual(refinement_point(2, 6), 4)
        self.assertIsNone(refinement_point(4, 5))
        self.assertIsNone(refinement_point(5, 5))
        self.assertIsNone(refinement_point(None, 5))

    def test_error_criterion_violates_without_p95(self):
        # P95 в бюджете, но доля ошибок+тайм-аутов 12/50=0.24 > 0.10 профиля:
        # два повтора — подтверждённое нарушение по критерию (б) отдельно.
        series = [rep(1, 30)] * 0 + [rep(1, 30, errs=6, tos=6, ok=38),
                                     rep(1, 32, errs=6, tos=6, ok=38),
                                     rep(2, 150), rep(2, 150)]
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        rung1 = got["КлассификацииСтупеней"][0]
        self.assertEqual(rung1["Статус"], "Нарушена")
        self.assertEqual(rung1["ЧислоПовторовНарушениеОшибок"], 2)
        self.assertEqual(rung1["ЧислоПовторовНарушениеP95"], 0)
        self.assertEqual(got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 1)

    def test_unfit_and_small_sample_repeats_excluded(self):
        series = [rep(1, 20), rep(1, 21),
                  rep(2, 500, grade="Непригодна"), rep(2, 500, grade="Непригодна"),
                  rep(3, 500, p95_flag=False), rep(3, 500, p95_flag=False)]
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        self.assertIsNone(got["ПерваяНарушеннаяСтупень"])
        self.assertEqual(got["НижняяГраницаЕслиНеДостигнута"]["ЗапрошеноРаботников"], 1)
        by_rung = {r["ЗапрошеноРаботников"]: r for r in got["КлассификацииСтупеней"]}
        self.assertEqual(by_rung[2]["Статус"], "Неподтверждена")
        self.assertEqual(by_rung[3]["Статус"], "Неподтверждена")

    def test_partial_parallelism_below_requested_not_confirmed(self):
        series = [rep(4, 500, sim=2), rep(4, 500, sim=2)]
        got = find_boundary(base_profile(), series, None, {})
        self.assertIsNone(got["ПоследняяПодтверждённаяСтупень"])
        self.assertIsNone(got["ПерваяНарушеннаяСтупень"])
        cls = classify_repeat(series[0], base_profile(), {})
        self.assertFalse(cls["ПараллелизмПодтверждён"])
        self.assertFalse(cls["Очередь"])  # число есть, но меньше запрошенного

    def test_single_ok_repeat_not_confirmed_for_boundary(self):
        got = find_boundary(base_profile(), [rep(1, 20)], rep(1, 18), {})
        rung = got["КлассификацииСтупеней"][0]
        self.assertEqual(rung["Статус"], "ВБюджете")
        self.assertFalse(rung["ПодтвержденаДляГраницы"])
        self.assertIsNone(got["НижняяГраницаЕслиНеДостигнута"])

    def test_garbage_series_fails_closed(self):
        for snap, series in ((None, []), (base_profile(), None),
                             (base_profile(), "мусор")):
            with self.subTest(repr(series)):
                got = find_boundary(snap, series, None, {})
                self.assertFalse(got["Доступно"])
                self.assertTrue(got["Ошибки"])

    def test_no_users_extrapolation_in_output_keys(self):
        fx = load_fixture("limit-stable-growth.json")
        got = find_boundary(fx["Профиль"], fx["РядСтупеней"],
                            fx["СтупеньПослеСнятия"], fx["ПараметрыАнализа"])

        def keys(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    yield k
                    yield from keys(v)
            elif isinstance(obj, list):
                for v in obj:
                    yield from keys(v)

        for key in keys(got):
            self.assertNotIn("Пользовател", key)
            self.assertNotIn("Сеанс", key)
        self.assertIn("Экстраполяция запрещена", " ".join(got["Ограничения"]))


# --------------------------------------------------------------------------
# Регрессии независимого ревью (D1–D6) и недостающие сценарии рецензента
# --------------------------------------------------------------------------

def _ops_series(spec):
    """spec: {запрошено: [оп/с повторов]} — все P95 в бюджете (30 мс)."""
    out = []
    for rung in sorted(spec):
        for ops in spec[rung]:
            out.append(rep(rung, 30, ops=ops))
    return out


class Guest07ReviewRegressionTests(unittest.TestCase):

    # D1: ГраницаПодтверждена требует Восстановление = "ВБюджете" СТРОГО.
    def test_d1_boundary_requires_strictly_recovered(self):
        fx = load_fixture("limit-stable-growth.json")
        for label, after in (
                ("after_missing", None),
                ("after_p95_unavailable", {**rep(1, 20),
                                            "Ступень": {**rep(1, 20)["Ступень"],
                                                        "ДоступенP95": False}})):
            with self.subTest(label=label):
                got = find_boundary(fx["Профиль"], fx["РядСтупеней"], after,
                                    fx["ПараметрыАнализа"])
                self.assertEqual(got["Восстановление"]["Статус"], "Непроверено")
                self.assertFalse(got["ГраницаПодтверждена"])
                # скобка остаётся фактом; гейтится только ГраницаПодтверждена
                self.assertEqual(got["ПоследняяПодтверждённаяСтупень"]["ЗапрошеноРаботников"], 4)
                self.assertEqual(got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 5)

    # D6: восстановление засчитывается только по ГОДНОЙ после-ступени
    # (пригодность 02 + подтверждённый параллелизм + измеримые критерии).
    # Очередь после снятия (Одновременно=Неопределено) при P95 в бюджете
    # раньше давала «ВБюджете» и подтверждённую границу — теперь «Непроверено».
    def test_d6_recovery_requires_boundary_grade_after_rung(self):
        fx = load_fixture("limit-stable-growth.json")
        queue_after = rep(1, 20, sim=None)  # ОдновременноРаботало = Неопределено
        cls_q = classify_repeat(queue_after, fx["Профиль"],
                                fx["ПараметрыАнализа"])
        self.assertTrue(cls_q["Очередь"])
        self.assertTrue(cls_q["ПригоднаПо02"])
        self.assertFalse(cls_q["ПараллелизмПодтверждён"])
        self.assertFalse(cls_q["ГоденДляГраницы"])
        self.assertIs(cls_q["Нарушение"], False)  # в бюджете, но не годна
        for label, after, status, boundary in (
                ("after_queue_not_graded", queue_after, "Непроверено", False),
                ("after_good_control", rep(1, 20), "ВБюджете", True),
                ("after_good_but_violating", rep(1, 150), "НеВБюджете", False)):
            with self.subTest(label=label):
                got = find_boundary(fx["Профиль"], fx["РядСтупеней"], after,
                                    fx["ПараметрыАнализа"])
                self.assertEqual(got["Восстановление"]["Статус"], status)
                self.assertEqual(got["ГраницаПодтверждена"], boundary)
                # скобка стабильной серии остаётся фактом во всех ветках
                self.assertEqual(
                    got["ПоследняяПодтверждённаяСтупень"]["ЗапрошеноРаботников"], 4)
                self.assertEqual(
                    got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 5)
        got = find_boundary(fx["Профиль"], fx["РядСтупеней"], queue_after,
                            fx["ПараметрыАнализа"])
        self.assertFalse(got["Восстановление"]["Ступень"]["ГоденДляГраницы"])
        self.assertIn("Восстановление не проверено", " ".join(got["Ограничения"]))

    # D2/D3-2d: по 1 годному повтору — насыщения нет.
    def test_d2_saturation_2d_single_usable_repeats_no_saturation(self):
        series = _ops_series({1: [10], 2: [19], 4: [20]})
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        self.assertFalse(got["Насыщение"]["Признак"])

    # D2/D3-2e: смешанная ступень не участвует в насыщении.
    def test_d2_saturation_2e_mixed_rung_no_saturation(self):
        series = _ops_series({1: [10, 10, 10], 2: [19, 19, 19]})
        series += [rep(4, 150, ops=20), rep(4, 150, ops=20),
                   rep(4, 60, ops=20), rep(4, 60, ops=20)]
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        rung4 = [r for r in got["КлассификацииСтупеней"]
                 if r["ЗапрошеноРаботников"] == 4][0]
        self.assertEqual(rung4["Статус"], "Смешанная")
        self.assertFalse(got["Насыщение"]["Признак"])

    # D2/D3: чётная медиана [38,1] одного выброса не даёт насыщения (<3 повторов).
    def test_d2_saturation_even_median_outlier_no_saturation(self):
        series = _ops_series({1: [10, 10, 10], 2: [19, 19, 19],
                              4: [38, 1], 8: [30, 30, 30]})
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        rung4 = [r for r in got["КлассификацииСтупеней"]
                 if r["ЗапрошеноРаботников"] == 4][0]
        self.assertEqual(rung4["ПропускнаяСпособностьМедиана"], 19.5)  # мутация видна
        self.assertEqual(rung4["ЧислоПовторовГодныхДляГраницы"], 2)
        self.assertFalse(got["Насыщение"]["Признак"])
        self.assertEqual(got["Насыщение"]["МинимумПовторовГодных"], 3)

    def test_saturation_exactly_ten_percent_is_not_saturation(self):
        series = _ops_series({1: [10, 10, 10], 2: [20, 20, 20],
                              4: [22, 22, 22], 8: [40, 40, 40]})
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        # прирост 2->4 ровно 10.0%: критерий строгий (<10%), насыщения нет
        self.assertAlmostEqual((22 - 20) / 20, 0.10)
        self.assertFalse(got["Насыщение"]["Признак"])

    # D4: флаг ДоступенP95 строго Истина + кросс-чек ЧислоУспешных < 20.
    def test_d4_p95_flag_absent_is_unavailable(self):
        r = rep(2, 500)
        del r["Ступень"]["ДоступенP95"]           # флага нет вовсе
        cls = classify_repeat(r, base_profile(), {})
        self.assertFalse(cls["ДоступенP95"])
        self.assertIsNone(cls["НарушениеP95"])
        self.assertFalse(cls["ГоденДляГраницы"])

    def test_d4_p95_flag_true_with_small_sample_is_unavailable(self):
        r = rep(2, 500, ok=5)                      # флаг Истина, но n_ok = 5
        self.assertIs(r["Ступень"]["ДоступенP95"], True)
        cls = classify_repeat(r, base_profile(), {})
        self.assertFalse(cls["ДоступенP95"])
        self.assertFalse(cls["ГоденДляГраницы"])
        series = [rep(1, 20), rep(1, 21), rep(2, 500, ok=5), rep(2, 500, ok=5)]
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        self.assertIsNone(got["ПерваяНарушеннаяСтупень"])
        self.assertEqual(got["НижняяГраницаЕслиНеДостигнута"]["ЗапрошеноРаботников"], 1)

    # D5: полностью мусорный ряд — Доступно=Ложь с записью в Ошибки.
    def test_d5_fully_garbage_series_is_not_available(self):
        got = find_boundary(base_profile(), [None, "мусор", 42], None, {})
        self.assertFalse(got["Доступно"])
        self.assertTrue(any("Ни одной классифицированной" in e for e in got["Ошибки"]),
                        got["Ошибки"])

    # D6(1): приоритет Статус над медианным флагом [150,150,60,60].
    def test_d6_status_has_priority_over_median_flag(self):
        series = [rep(1, 20), rep(1, 21)] \
            + [rep(4, p) for p in (150, 150, 60, 60)] \
            + [rep(5, 160), rep(5, 164)]
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        rung4 = [r for r in got["КлассификацииСтупеней"]
                 if r["ЗапрошеноРаботников"] == 4][0]
        self.assertEqual(rung4["P95МедианаПовторов"], 105.0)
        self.assertIs(rung4["НарушениеP95медианой"], True)   # описательный флаг
        self.assertEqual(rung4["Статус"], "Смешанная")       # вердикт — Статус
        self.assertFalse(rung4["ПодтвержденаДляГраницы"])
        self.assertEqual(got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 5)

    # D6(2): факт частичного параллелизма в сводке, гейт не меняется.
    def test_d6_partial_parallelism_fact_in_summary(self):
        series = [rep(4, 500, sim=2), rep(4, 500, sim=2)]
        got = find_boundary(base_profile(), series, None, {})
        rung = got["КлассификацииСтупеней"][0]
        self.assertEqual(rung["ОдновременноФактПоПовторам"], 2)
        self.assertIsNone(rung["ОдновременноРаботало"])
        self.assertEqual(rung["Статус"], "Неподтверждена")
        self.assertFalse(rung["ПодтвержденаДляГраницы"])

    # D6(3): Причина «Ограниченно пригодна» ступени 02 — в сводку/ограничения.
    def test_d6_limited_grade_reason_propagates_to_summary(self):
        series = []
        for _ in range(2):
            r = rep(1, 25, grade="Ограниченно пригодна")
            r["Ступень"]["Причина"] = "медиана на уровне разрешения таймера"
            series.append(r)
        cls = classify_repeat(series[0], base_profile(), {})
        self.assertEqual(cls["Причина02"], "медиана на уровне разрешения таймера")
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        rung = got["КлассификацииСтупеней"][0]
        self.assertTrue(any("медиана на уровне разрешения таймера" in t
                            for t in rung["Ограничения"]), rung["Ограничения"])
        self.assertEqual(rung["Статус"], "ВБюджете")

    # D6(4): МинимумПовторовПограничнойСтупени — эхо всегда; <2 fail-closed.
    def test_d6_min_boundary_repeats_echo_and_below_two_fails(self):
        got = find_boundary(base_profile(), [rep(1, 20), rep(1, 21)],
                            rep(1, 18), {})
        self.assertEqual(got["МинимумПовторовПограничнойСтупени"], 2)
        got = find_boundary(base_profile(), [rep(1, 20), rep(1, 21)],
                            rep(1, 18), {"МинимумПовторовПограничнойСтупени": 1})
        self.assertFalse(got["Доступно"])
        self.assertEqual(got["МинимумПовторовПограничнойСтупени"], 1)
        self.assertTrue(any("не меньше двух" in e for e in got["Ошибки"]))
        plan = ladder_plan(base_profile(), {"МинимумПовторовПограничнойСтупени": 1})
        self.assertFalse(plan["Доступно"])

    # Рецензент: большинство 2/2 и 2/3 — подтверждённое нарушение.
    def test_majority_two_of_two_and_two_of_three_violate(self):
        for label, rung2_p95 in (("2/2", [150, 155]), ("2/3", [150, 155, 60])):
            with self.subTest(majority=label):
                series = [rep(1, 20), rep(1, 21)] + [rep(2, p) for p in rung2_p95]
                got = find_boundary(base_profile(), series, rep(1, 18), {})
                rung2 = [r for r in got["КлассификацииСтупеней"]
                         if r["ЗапрошеноРаботников"] == 2][0]
                self.assertEqual(rung2["Статус"], "Нарушена")
                self.assertIs(rung2["ПодтвержденаДляГраницы"], True)
                self.assertEqual(
                    got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 2)

    # Рецензент: немонотонность (плохая 4 -> хорошая 5) ломает границу.
    def test_nonmonotonic_series_boundary_not_confirmed(self):
        series = ([rep(3, 50), rep(3, 51)]
                  + [rep(4, 150), rep(4, 155)]
                  + [rep(5, 40), rep(5, 42)])
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        self.assertEqual(got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 4)
        self.assertEqual(got["ПоследняяПодтверждённаяСтупень"]["ЗапрошеноРаботников"], 3)
        self.assertFalse(got["ГраницаПодтверждена"])
        self.assertIn("Немонотонность", " ".join(got["Ограничения"]))

    # Рецензент: отсутствующая ступень в интервале — граница не подтверждена.
    def test_missing_rung_inside_interval_not_confirmed(self):
        series = [rep(2, 40), rep(2, 42), rep(5, 160), rep(5, 164)]
        got = find_boundary(base_profile(), series, rep(1, 20), {})
        self.assertEqual(got["ПоследняяПодтверждённаяСтупень"]["ЗапрошеноРаботников"], 2)
        self.assertEqual(got["ПерваяНарушеннаяСтупень"]["ЗапрошеноРаботников"], 5)
        self.assertFalse(got["ГраницаПодтверждена"])
        joined = " ".join(got["Ограничения"])
        self.assertIn("пропущена ступень 3", joined)
        self.assertIn("пропущена ступень 4", joined)


# --------------------------------------------------------------------------
# Статика BSL
# --------------------------------------------------------------------------

class Guest07StaticBslTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.src = LIMIT_BSL.read_text(encoding="utf-8")

    def test_versions_and_exports_present(self):
        self.assertIn('Возврат "guest/1"', self.src)
        self.assertIn('Возврат "guest-limit/1"', self.src)
        for marker in ("Функция ВерсияПредела",
                       "Функция СформироватьПланЛестницы",
                       "Функция РассчитатьТочкуУточнения",
                       "Функция КлассифицироватьПовторСтупени",
                       "Функция НайтиГраницуНагрузки"):
            self.assertIn(marker, self.src)

    def test_module_is_pure_analysis_and_does_not_launch(self):
        # граница в шапке: ступени запускает координатор 06 вызывающим раннером
        self.assertIn("ЧИСТЫЙ АНАЛИЗ", self.src)
        self.assertIn("координатор", self.src)
        self.assertIn("вызывающим раннером", self.src)
        self.assertNotIn("ФоновыеЗадания.", self.src)
        self.assertNotIn("БенчмаркИсполнительНагрузки.", self.src)
        self.assertNotIn("ЗапуститьСтупень", self.src)

    def test_separate_criteria_and_confirmation_rule_markers(self):
        seg = segment(self.src, "Функция КлассифицироватьПовторСтупени",
                      "Функция НайтиГраницуНагрузки")
        for marker in ('Вставить("НарушениеP95"', 'Вставить("НарушениеОшибок"',
                       'Вставить("Нарушение", Истина)',
                       'Вставить("НасыщениеНаПовторе", Ложь)',
                       'Вставить("Очередь", Истина)'):
            self.assertIn(marker, seg, marker)
        self.assertIn("ПорогНасыщенияПрироста", self.src)
        self.assertIn("0.10", self.src)
        # D1/D4/D6 статика: строгий гейт восстановления и флага P95
        self.assertIn('Восстановление.Статус = "ВБюджете"', self.src)
        self.assertIn("Не Классификация.ГоденДляГраницы", self.src)
        self.assertIn("ФлагP95 = Истина", self.src)
        self.assertIn("МинимумПовторовНасыщения", self.src)
        self.assertIn('Вставить("ОдновременноФактПоПовторам"', self.src)
        self.assertIn("Функция МедианаЧисел", self.src)
        self.assertIn("нужен ещё повтор", self.src)
        self.assertIn("Экстраполяция запрещена", self.src)

    def test_no_invalid_step_loop_construction(self):
        # QA EDT: «Для ... По 1 Шаг -1 Цикл» — недопустимая лексема «Шаг»;
        # обратные проходы сортировок идут через Пока с уменьшением индекса.
        self.assertNotIn("Шаг -", self.src)
        self.assertIsNone(re.search(r"По\s+1\s+Шаг\b", self.src))
        self.assertEqual(self.src.count("Пока ИндексВнутр > 1 Цикл"), 2)

    def test_core_helpers_delegated_no_local_copies(self):
        # simplify-миграция: тела ПолеСтруктуры/ЭтоЧисло/ЭтоЦелоеЧисло/
        # ОбъединитьСтроки живут только в БенчмаркЯдро (экспорты Значение-
        # ПоляСтруктуры/ЭтоЧисло/ЭтоЦелоеЧисло/ОбъединитьСтроки); локальных
        # определений и голых вызовов быть не должно, каждый прежний вызов
        # обязан делегировать в Ядро. ЭтоЦелоеЧисло модуля было с обратными
        # операндами («Значение = Цел(Значение)») — принята каноническая
        # форма Ядра («Цел(Значение) = Значение»), семантически тождественна.
        for marker in ("Функция ПолеСтруктуры(", "Функция ОбъединитьСтроки(",
                       "Функция ЭтоЧисло(", "Функция ЭтоЦелоеЧисло(",
                       "Локальный хелпер"):
            self.assertNotIn(marker, self.src, marker)
        for fn, expected in (("ЗначениеПоляСтруктуры", 41), ("ЭтоЧисло", 9),
                             ("ЭтоЦелоеЧисло", 23), ("ОбъединитьСтроки", 10)):
            self.assertEqual(
                self.src.count(f"БенчмаркЯдро.{fn}("), expected, fn)
        for bare in ("ПолеСтруктуры", "ЭтоЧисло", "ЭтоЦелоеЧисло",
                     "ОбъединитьСтроки"):
            self.assertIsNone(
                re.search(r"(?<![\w.])" + bare + r"\s*\(", self.src), bare)
        calls = [ln for ln in self.src.splitlines()
                 if "БенчмаркЯдро.ОбъединитьСтроки(" in ln]
        self.assertEqual(len(calls), 10)
        for ln in calls:
            self.assertIn('"; "', ln)

    def test_no_stub_left_and_no_users_field(self):
        self.assertNotIn("не реализован (задача 07, каркас 00)", self.src)
        # слова «пользователи» допустимы только в запретах шапки/ограничений
        for line in self.src.splitlines():
            if "Вставить(" in line:
                self.assertNotIn("Пользовател", line, line)

    def test_bsL_uses_guest_profiles_2_and_stats_grade(self):
        self.assertIn("guest-profiles/2", self.src)
        self.assertIn("ПризнакПригодности", self.src)
        self.assertIn("ДоступенP95", self.src)
        self.assertIsNone(re.search(r'Вставить\("ВерсияПредела",\s*"guest-limit/2"', self.src))


if __name__ == "__main__":
    unittest.main()
