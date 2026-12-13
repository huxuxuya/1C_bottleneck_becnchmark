"""Матрица взаимного влияния (задача 08, черновик чистой логики).

Python зеркалит чистый анализ БенчмаркВлияниеНагрузок: готовые серии
вызывающего (ступени guest-stats/2 ДО/ВО ВРЕМЯ/ПОСЛЕ + окна по 06) ->
ячейка вид нагрузки x контроль. Порог различимости НЕ дублируется:
эффект и невосстановление фона делегируются зеркалу СравнитьСтупени
задачи 02 (guest-stats/2).

ЧЕСТНО: живая матрица НЕ запускалась и тестом НЕ заявляется. Нет
изолированной клиент-серверной ИБ/окна запуска; исполнитель 06 принят
только по статике. Уровень проверки здесь — контракт + статически
тексты BSL + Python-зеркало на синтетических фикстурах influence-*.
Фикстуры — синтетика с вручную посчитанными ожиданиями, не живые замеры;
запуск нагрузки на рабочей базе не выполнялся и не требуется.
"""

import copy
import json
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
MODULE = (ROOT / "edt/benchmark/src/CommonModules"
          / "БенчмаркВлияниеНагрузок/Module.bsl")

EXPECTED_FIXTURES = {
    "influence-effect.json",
    "influence-noise.json",
    "influence-no-overlap.json",
    "influence-background-not-recovered.json",
    "influence-no-data.json",
    "influence-unfit-step.json",
    "influence-client-unavailable.json",
}
VERSION_STATS = "guest-stats/2"
MIN_P95 = 20
MIN_EFFECT = 0.10


def is_number(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(float(v)))


def is_number_or_none(v):
    return v is None or is_number(v)


# --------------------------------------------------------------------------
# Зеркало СравнитьСтупени (guest-stats/2, задача 02) — только поля,
# нужные матрице; порог здесь — владелец 02, матрица его не вводит.
# --------------------------------------------------------------------------

def compare_steps(a, b, resolution=1):
    out = {"Различимы": False,
           "Вывод": "недостаточно данных для сравнения",
           "Причина": "", "РазницаМедианМс": None,
           "ОтносительнаяРазница": None, "ИнтервалыПерекрываются": None,
           "ВерсияМетодикиСтатистики": VERSION_STATS}
    if not isinstance(a, dict) or not isinstance(b, dict):
        out["Причина"] = "Не переданы обе ступени."
        return out
    ma = a.get("P50Мс") if a.get("P50Мс") is not None else a.get("МедианаМс")
    mb = b.get("P50Мс") if b.get("P50Мс") is not None else b.get("МедианаМс")
    q1a, q3a = a.get("Квартиль1Мс"), a.get("Квартиль3Мс")
    q1b, q3b = b.get("Квартиль1Мс"), b.get("Квартиль3Мс")
    na = a.get("ЧислоУспешных", a.get("Выборка"))
    nb = b.get("ЧислоУспешных", b.get("Выборка"))

    def _res_ok(s):
        field = s.get("РазрешениеТаймераКорректно")
        if field is None:
            v = s.get("РазрешениеТаймераМс")
            field = is_number(v) and v > 0
        return field is True

    reasons, blocking, insufficient = [], False, False
    resolution_ok = (is_number(resolution) and resolution > 0
                     and _res_ok(a) and _res_ok(b))
    known = ("Пригодна", "Ограниченно пригодна", "Непригодна")
    fit_known = (a.get("ПризнакПригодности") in known
                 and b.get("ПризнакПригодности") in known)
    if None in (ma, mb, q1a, q3a, q1b, q3b):
        reasons.append("Нет медианы или квартилей.")
        insufficient = True
    elif not resolution_ok:
        reasons.append("Разрешение таймера не подтверждено числом больше нуля.")
        insufficient = True
    elif not fit_known:
        reasons.append("Признак пригодности не задан или неизвестен.")
        insufficient = True
    elif not is_number(na) or not is_number(nb) or na < MIN_P95 or nb < MIN_P95:
        reasons.append("Выборка меньше минимума квартильного сравнения.")
        insufficient = True
    else:
        diff = mb - ma
        out["РазницаМедианМс"] = diff
        if ma > 0:
            out["ОтносительнаяРазница"] = diff / ma
        overlap = not (q3a < q1b or q3b < q1a)
        out["ИнтервалыПерекрываются"] = overlap
        if (a.get("ПризнакПригодности") == "Непригодна"
                or b.get("ПризнакПригодности") == "Непригодна"):
            reasons.append("Одна из ступеней непригодна.")
            blocking = True
        if ma <= 0:
            reasons.append("Нулевая база: относительный эффект не определён.")
            blocking = True
        if (a.get("НижеРазрешенияТаймера") or b.get("НижеРазрешенияТаймера")
                or ma <= resolution or mb <= resolution):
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


# --------------------------------------------------------------------------
# Зеркало модуля 08
# --------------------------------------------------------------------------

def median_of(step):
    if not isinstance(step, dict):
        return None
    v = step.get("P50Мс")
    return v if v is not None else step.get("МедианаМс")


def step_fit_ok(step):
    if not isinstance(step, dict):
        return False
    if step.get("ПризнакПригодности") not in ("Пригодна", "Ограниченно пригодна"):
        return False
    ver = step.get("ВерсияМетодикиСтатистики")
    return ver is None or str(ver).strip() == VERSION_STATS


def volumes_incomparable(a, b):
    va, vb = a.get("ФактическийОбъём"), b.get("ФактическийОбъём")
    if is_number(va) and is_number(vb) and va != vb:
        return True
    ua = str(a.get("ЕдиницаОбъёма") or "").strip()
    ub = str(b.get("ЕдиницаОбъёма") or "").strip()
    return bool(ua and ub and ua != ub)


def _insufficient(cmp02):
    """D8: детект insufficient по Вывод+Причина сравнения 02 (текстовый стык)."""
    text = (str(cmp02.get("Вывод") or "") + " " + str(cmp02.get("Причина") or "")).upper()
    return "НЕДОСТАТОЧНО ДАННЫХ" in text


SRVR_TOKEN = re.compile(r"(?<![A-Z0-9_])SRVR")


def client_skip_reason(matrix_in):
    passport = None
    if isinstance(matrix_in, dict):
        passport = matrix_in.get("ПаспортКлиентскогоКонтроля")
        if not isinstance(passport, dict):
            avail = matrix_in.get("Доступность")
            if isinstance(avail, dict):
                passport = avail.get("КлиентскиеВызовы")
    if not isinstance(passport, dict):
        return ("Клиентский контроль пропущен: паспорт клиентских вызовов"
                " (01) не предъявлен. Требуется клиентский маршрут SRVR"
                " (проба 027 из клиентской формы); серверная имитация клиента"
                " запрещена.")
    if passport.get("Доступно") is not True:
        reason = str(passport.get("Причина") or "").strip()
        return ("Клиентский контроль пропущен: клиентские вызовы недоступны"
                f" по паспорту 01 ({reason}). Требуется клиентский маршрут SRVR"
                " (проба 027 из клиентской формы); серверная имитация клиента"
                " запрещена.")
    if passport.get("КлиентскиеВызовыДоступны") is not True:
        return ("Клиентский контроль пропущен: явное подтверждение"
                " КлиентскиеВызовыДоступны = Истина в паспорте 01 отсутствует;"
                " одного Доступно и маршрута недостаточно (fail-closed)."
                " Серверная имитация клиента запрещена.")
    route = str(passport.get("Маршрут") or "").strip().upper()
    if not SRVR_TOKEN.search(route):
        return ("Клиентский контроль пропущен: маршрут SRVR не предъявлен"
                " (проба 027 требует SRVR-маршрут из клиентской формы,"
                " docs/scoring.md). Серверная имитация клиента запрещена.")
    return ""


def _num_or_none(step, key):
    return step.get(key) if isinstance(step, dict) else None


def evaluate_cell(op, matrix_in, resolution=1):
    """Зеркало ОценитьЯчейкуМатрицы (приоритеты вывода — как в BSL)."""
    cell = {
        "Идентификатор": "", "КодКонтрольнойОперации": "",
        "Вывод": "НетДанных", "Причина": "",
        "ЭффектРазличим": None, "НаправлениеЭффекта": None,
        "ОтношениеКБазе": None, "РазницаМедианМс": None,
        "МедианаДоМс": None, "МедианаВоВремяМс": None, "МедианаПослеМс": None,
        "P95ДоМс": None, "P95ВоВремяМс": None, "P95ПослеМс": None,
        "ЧислоУспешныхДо": None, "ЧислоУспешныхВоВремя": None,
        "ЧислоУспешныхПосле": None,
        "ПерекрытиеПодтверждено": False,
        "НачалоПересеченияUtcМс": None, "КонецПересеченияUtcМс": None,
        "ФонНеВосстановился": False, "ВосстановлениеПроверено": False,
        "СерияСомнительна": False, "СтопСледующийСценарий": False,
        "ЭтоКлиентскийКонтроль": False, "НезависимыйКонтроль": False,
        "СсылкиНаНаблюдения": [], "СсылкиНаСтупени": [],
        "КонтролируетНаблюдения": [],
        "Ограничения": [],
    }
    if not isinstance(op, dict):
        cell["Причина"] = "Контрольная операция не передана."
        cell["Ограничения"].append(cell["Причина"])
        return cell
    cell["Идентификатор"] = str(op.get("Идентификатор") or "")
    cell["КодКонтрольнойОперации"] = str(op.get("КодКонтрольнойОперации") or "")
    cell["ЭтоКлиентскийКонтроль"] = op.get("ЭтоКлиентскийКонтроль") is True
    cell["НезависимыйКонтроль"] = op.get("НезависимыйКонтроль") is True
    if isinstance(op.get("СсылкиНаНаблюдения"), list):
        cell["СсылкиНаНаблюдения"] = list(op["СсылкиНаНаблюдения"])
    subject = op.get("СубъектНаблюдения")
    if not isinstance(subject, list) and isinstance(matrix_in, dict):
        subject = matrix_in.get("СубъектНаблюдения")
    if isinstance(subject, list):
        cell["КонтролируетНаблюдения"] = list(subject)

    steps = op.get("Ступени") if isinstance(op.get("Ступени"), dict) else {}
    before = steps.get("До") if isinstance(steps.get("До"), dict) else None
    during = steps.get("ВоВремя") if isinstance(steps.get("ВоВремя"), dict) else None
    after = steps.get("После") if isinstance(steps.get("После"), dict) else None
    cell["МедианаДоМс"] = median_of(before)
    cell["МедианаВоВремяМс"] = median_of(during)
    cell["МедианаПослеМс"] = median_of(after)
    cell["P95ДоМс"] = _num_or_none(before, "P95Мс")
    cell["P95ВоВремяМс"] = _num_or_none(during, "P95Мс")
    cell["P95ПослеМс"] = _num_or_none(after, "P95Мс")
    # D4: ссылки ступеней мержатся в ячейку как в BSL (порядок фаз,
    # без дублей), идентификаторы ступеней — в СсылкиНаСтупени.
    for st in (before, during, after):
        if not isinstance(st, dict):
            continue
        sid = str(st.get("Идентификатор") or "").strip()
        if sid and sid not in cell["СсылкиНаСтупени"]:
            cell["СсылкиНаСтупени"].append(sid)
        for ref in st.get("СсылкиНаНаблюдения") or []:
            if ref not in cell["СсылкиНаНаблюдения"]:
                cell["СсылкиНаНаблюдения"].append(ref)
    for key, st in (("До", before), ("ВоВремя", during), ("После", after)):
        n = None
        if isinstance(st, dict):
            n = st.get("ЧислоУспешных", st.get("Выборка"))
        cell["ЧислоУспешных" + key] = n

    # D7: CLIENT_CALL без клиентской ветки — пропуск (ветка обязательна).
    if (cell["КодКонтрольнойОперации"].strip().upper() == "CLIENT_CALL"
            and not cell["ЭтоКлиентскийКонтроль"]):
        cell["Вывод"] = "Пропуск"
        cell["Причина"] = ("Клиентский код CLIENT_CALL помечен серверным"
                           " (ЭтоКлиентскийКонтроль = Ложь): клиентская ветка"
                           " обязательна для клиентских кодов, серверная"
                           " имитация запрещена.")
        cell["Ограничения"].append(cell["Причина"])
        return cell
    # Клиент без SRVR — пропуск, серверные шаги не становятся клиентским RTT.
    if cell["ЭтоКлиентскийКонтроль"]:
        reason = client_skip_reason(matrix_in)
        if reason:
            cell["Вывод"] = "Пропуск"
            cell["Причина"] = reason
            cell["Ограничения"].append(reason)
            return cell

    # Перекрытие окон нагрузки (06) и фазы «во время» контроля; строгое.
    ln = matrix_in.get("ОкноНагрузкиНачалоUtcМс") if isinstance(matrix_in, dict) else None
    le = matrix_in.get("ОкноНагрузкиКонецUtcМс") if isinstance(matrix_in, dict) else None
    cn = op.get("ОкноВоВремяНачалоUtcМс")
    ce = op.get("ОкноВоВремяКонецUtcМс")
    windows_ok = (is_number(ln) and is_number(le) and is_number(cn)
                  and is_number(ce) and le > ln and ce > cn)
    overlap = False
    if windows_ok:
        start = max(ln, cn)
        end = min(le, ce)
        if start < end:
            overlap = True
            cell["НачалоПересеченияUtcМс"] = start
            cell["КонецПересеченияUtcМс"] = end
    simultaneously_explicit_none = (
        isinstance(matrix_in, dict)
        and "ОдновременноРаботало" in matrix_in
        and matrix_in.get("ОдновременноРаботало") is None)
    if isinstance(matrix_in, dict) and "ОдновременноРаботало" not in matrix_in:
        cell["Ограничения"].append(
            "Интенсивность не передана вызывающим: ОдновременноРаботало"
            " отсутствует на входе; окно допускается, но интенсивность"
            " неизвестна.")
    if simultaneously_explicit_none:
        overlap = False
        cell["НачалоПересеченияUtcМс"] = None
        cell["КонецПересеченияUtcМс"] = None
    cell["ПерекрытиеПодтверждено"] = overlap

    # Восстановление фона — независимо от вывода по эффекту.
    background_failed = False
    if after is None:
        cell["Ограничения"].append(
            "Фаза ПОСЛЕ отсутствует: восстановление фона не проверено.")
    elif not step_fit_ok(before) or not step_fit_ok(after):
        cell["Ограничения"].append(
            "Пригодность ступеней ДО/ПОСЛЕ неизвестна или «Непригодна»:"
            " восстановление фона не проверено.")
    else:
        ma, mp = median_of(before), median_of(after)
        if not is_number(ma) or ma <= 0 or not is_number(mp):
            cell["Ограничения"].append(
                "Медианы ДО/ПОСЛЕ неполны или база не больше нуля:"
                " восстановление фона не проверено.")
        elif volumes_incomparable(before, after):
            cell["Ограничения"].append(
                "Фактический объём или единица объёма фаз ДО и ПОСЛЕ"
                " различаются: восстановление не проверено"
                " (несопоставимое сравнение фон-вывода не даёт).")
        else:
            recovery_cmp = compare_steps(before, after, resolution)
            if _insufficient(recovery_cmp):
                cell["Ограничения"].append(
                    "Задача 02: недостаточно данных для сравнения ПОСЛЕ с ДО"
                    f" (не conclusive): восстановление не проверено: {recovery_cmp['Причина']}")
            else:
                cell["ВосстановлениеПроверено"] = True
                background_failed = recovery_cmp["Различимы"]
    if background_failed:
        cell["ФонНеВосстановился"] = True
        cell["СерияСомнительна"] = True
        cell["СтопСледующийСценарий"] = True

    if not overlap:
        cell["Вывод"] = "НетПерекрытия"
        if simultaneously_explicit_none:
            cell["Причина"] = ("ОдновременноРаботало явно передано как"
                               " Неопределено (06: пустое общее пересечение):"
                               " вывод запрещён независимо от номинального"
                               " окна нагрузки (fail-closed).")
            cell["Ограничения"].append(cell["Причина"])
            return cell
        cell["Причина"] = ("Окна контроля и нагрузки не перекрываются:"
                           " изменение времени нагрузкой не объясняется"
                           " (альтернатива — фон, прогрев или чужая активность);"
                           " различающее наблюдение — повтор с зафиксированным"
                           " непустым пересечением окон."
                           if windows_ok else
                           "Окна не зафиксированы: перекрытие не подтверждено,"
                           " вывод запрещён.")
        cell["Ограничения"].append(cell["Причина"])
        return cell

    md, mv = median_of(before), median_of(during)
    no_data = ""
    if before is None or during is None:
        no_data = "Отсутствует ступень ДО или ВО ВРЕМЯ: отношение не определено."
    elif not step_fit_ok(before):
        no_data = "Ступень ДО непригодна или пригодность/версия 02 неизвестна."
    elif not step_fit_ok(during):
        no_data = "Ступень ВО ВРЕМЯ непригодна или пригодность/версия 02 неизвестна."
    elif not is_number(md) or md <= 0:
        no_data = ("База отсутствует или не больше нуля: деление на ноль"
                   " запрещено, отношение не определено (не 0 и не бесконечность).")
    elif not is_number(mv):
        no_data = "Медиана ступени ВО ВРЕМЯ отсутствует."
    elif volumes_incomparable(before, during):
        no_data = "Фактический объём фаз ДО и ВО ВРЕМЯ различаются: несопоставимо."
    if no_data:
        cell["Вывод"] = "ФонНеВосстановился" if background_failed else "НетДанных"
        cell["Причина"] = no_data
        cell["Ограничения"].append(no_data)
        return cell

    cell["ОтношениеКБазе"] = mv * 1.0 / md
    cmp02 = compare_steps(before, during, resolution)
    cell["РазницаМедианМс"] = cmp02["РазницаМедианМс"]
    if cmp02["Различимы"]:
        cell["ЭффектРазличим"] = True
        diff = cmp02["РазницаМедианМс"]
        cell["НаправлениеЭффекта"] = ("Ускорение" if (diff is not None and diff < 0)
                                      else "Замедление")
        cell["Вывод"] = "ЭффектНаблюдён"
        cell["Причина"] = cmp02["Причина"]
    elif _insufficient(cmp02):
        cell["Вывод"] = "НетДанных"
        cell["Причина"] = ("Задача 02: недостаточно данных для сравнения"
                           f" (не шум): {cmp02['Причина']}")
        cell["Ограничения"].append(cell["Причина"])
    else:
        cell["ЭффектРазличим"] = False
        cell["Вывод"] = "Шум"
        cell["Причина"] = ("Не различимы в пределах разброса по guest-stats/2: "
                           + cmp02["Причина"])
    if background_failed:
        cell["Вывод"] = "ФонНеВосстановился"
        cell["Причина"] += (" Отдельно: фон после нагрузки не восстановился —"
                            " серия сомнительна, переход к следующему сценарию"
                            " остановлен.")
    return cell


def build_matrix(inp):
    """Зеркало СформироватьМатрицуВлияния."""
    result = {"Доступно": False, "Причина": "", "Ячейки": [],
              "СтопСледующийСценарий": False, "Ограничения": []}
    if not isinstance(inp, dict):
        result["Причина"] = ("Серии не переданы: матрица принимает готовые"
                             " серии от вызывающего и нагрузку сама не запускает.")
        return result
    ver = inp.get("ВерсияКонтракта")
    if ver is not None and str(ver).strip() != "guest/1":
        result["Причина"] = f"Неизвестная версия контракта «{ver}»."
        return result
    ops = inp.get("КонтрольныеОперации")
    if not isinstance(ops, list) or not ops:
        result["Причина"] = "Контрольные операции с сериями не переданы."
        return result
    result["ВидНагрузки"] = str(inp.get("ВидНагрузки") or "")
    result["ЗапрошеноРаботников"] = inp.get("ЗапрошеноРаботников")
    result["ОдновременноРаботало"] = inp.get("ОдновременноРаботало")
    if not result["ВидНагрузки"]:
        result["Ограничения"].append("ВидНагрузки не предъявлен вызывающим.")
    if (is_number(inp.get("ЗапрошеноРаботников"))
            and inp.get("ОдновременноРаботало") is None):
        result["Ограничения"].append(
            "Фактическая одновременность не подтверждена (Неопределено по 06).")
    resolution = inp.get("РазрешениеТаймераМс")
    if not is_number(resolution):
        resolution = 1
    stop = False
    for op in ops:
        c = evaluate_cell(op, inp, resolution)
        result["Ячейки"].append(c)
        stop = stop or c["СтопСледующийСценарий"]
    result["СтопСледующийСценарий"] = stop
    result["Доступно"] = True
    return result


def controls_for_03(matrix, subject=None):
    """Зеркало СформироватьКонтролиДляПравил03 (маппинг — предложение
    интегратору; 03 читает подстроки ПОВТОРЯЕТСЯ/ОТСУТСТВУЕТ)."""
    controls = []
    if not isinstance(matrix, dict):
        return controls
    for c in matrix.get("Ячейки") or []:
        subj = subject if isinstance(subject, list) else c.get("КонтролируетНаблюдения") or []
        if c.get("Вывод") == "ЭффектНаблюдён" and c.get("НаправлениеЭффекта") == "Замедление":
            res, indep = "ОтклонениеПовторяетсяВКонтроле", bool(c.get("НезависимыйКонтроль"))
        elif c.get("Вывод") == "Шум":
            res, indep = "ОтклонениеОтсутствуетВКонтроле", bool(c.get("НезависимыйКонтроль"))
        else:
            res, indep = "Не определён", False
        controls.append({
            "Идентификатор": "ctrl-08-" + (c.get("Идентификатор") or c.get("КодКонтрольнойОперации") or ""),
            "КонтрольнаяОперация": c.get("КодКонтрольнойОперации"),
            "СсылкиНаНаблюдения": c.get("СсылкиНаНаблюдения") or [],
            "КонтролируетНаблюдения": subj,
            "ПерекрытиеПодтверждено": c.get("ПерекрытиеПодтверждено") is True,
            "РезультатКонтроля": res,
            "НезависимыйКонтроль": indep,
            "ВыводЯчейки08": c.get("Вывод"),
            "ОтношениеКБазе08": c.get("ОтношениеКБазе"),
            "НаправлениеЭффекта08": c.get("НаправлениеЭффекта"),
        })
    return controls


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def one_cell(name):
    fx = load_fixture(name)
    m = build_matrix(fx["Вход"])
    assert m["Доступно"], m["Причина"]
    assert len(m["Ячейки"]) == 1
    return fx, m, m["Ячейки"][0]


def assert_subset(case, actual, expected, path=""):
    for key, exp in expected.items():
        case.assertIn(key, actual, f"{path}{key} отсутствует")
        act = actual[key]
        if isinstance(exp, bool) or exp is None or isinstance(exp, str):
            case.assertEqual(act, exp, f"{path}{key}")
        elif isinstance(exp, (int, float)):
            case.assertAlmostEqual(float(act), float(exp), places=6, msg=f"{path}{key}")
        else:
            case.assertEqual(act, exp, f"{path}{key}")


# --------------------------------------------------------------------------
# Фикстуры
# --------------------------------------------------------------------------

class Guest08FixtureTests(unittest.TestCase):
    def test_fixture_set_is_complete(self):
        names = {p.name for p in FIXTURES.glob("influence-*.json")}
        self.assertEqual(names, EXPECTED_FIXTURES)

    def test_all_fixtures_match_expectations(self):
        for name in sorted(EXPECTED_FIXTURES):
            with self.subTest(fixture=name):
                fx, m, cell = one_cell(name)
                exp = dict(fx["Ожидание"])
                result03 = exp.pop("РезультатКонтроля03")
                assert_subset(self, cell, exp)
                ctrls = controls_for_03(m)
                self.assertEqual(len(ctrls), 1)
                self.assertEqual(ctrls[0]["РезультатКонтроля"], result03, name)
                self.assertEqual(ctrls[0]["КонтролируетНаблюдения"],
                                 ["obs-subject-1"], name)
                # D4: ссылки наблюдений ступеней смержены в ячейку BSL-зеркалом
                steps = fx["Вход"]["КонтрольныеОперации"][0]["Ступени"]
                expected_refs = []
                for phase in ("До", "ВоВремя", "После"):
                    for ref in steps[phase].get("СсылкиНаНаблюдения") or []:
                        if ref not in expected_refs:
                            expected_refs.append(ref)
                self.assertEqual(ctrls[0]["СсылкиНаНаблюдения"], expected_refs, name)
                self.assertTrue(expected_refs, name)
                self.assertEqual(m["СтопСледующийСценарий"],
                                 cell["СтопСледующийСценарий"], name)

    def test_no_input_is_unavailable_with_reason_not_empty_success(self):
        for bad in (None, "строка", {}, {"КонтрольныеОперации": []},
                    {"ВерсияКонтракта": "guest/99",
                     "КонтрольныеОперации": [{}]}):
            with self.subTest(bad=repr(bad)):
                m = build_matrix(bad)
                self.assertFalse(m["Доступно"])
                self.assertTrue(m["Причина"])
                self.assertEqual(m["Ячейки"], [])

    def test_matrix_does_not_collapse_controls_into_one_cause(self):
        fx = load_fixture("influence-effect.json")
        inp = copy.deepcopy(fx["Вход"])
        noise = copy.deepcopy(inp["КонтрольныеОперации"][0])
        noise["Идентификатор"] = "cell-noise"
        noise["КодКонтрольнойОперации"] = "DB_POINT_READ"
        noise["Ступени"]["ВоВремя"].update(
            {"P50Мс": 11, "МедианаМс": 11, "Квартиль1Мс": 9, "Квартиль3Мс": 13})
        inp["КонтрольныеОперации"].append(noise)
        m = build_matrix(inp)
        self.assertEqual(len(m["Ячейки"]), 2)
        self.assertEqual({c["Вывод"] for c in m["Ячейки"]},
                         {"ЭффектНаблюдён", "Шум"})
        results = [c["РезультатКонтроля"] for c in controls_for_03(m)]
        self.assertEqual(len(set(results)), 2)


# --------------------------------------------------------------------------
# Мутации: эффект только при перекрытии, шум, ноль, фон, клиент, пригодность
# --------------------------------------------------------------------------

class Guest08MutationTests(unittest.TestCase):
    def _effect_input(self):
        return copy.deepcopy(load_fixture("influence-effect.json")["Вход"])

    def test_mutation_no_overlap_kills_effect_same_times(self):
        # Обязательная мутация: те же времена без перекрытия -> вывода нет.
        inp = self._effect_input()
        inp["КонтрольныеОперации"][0]["ОкноВоВремяНачалоUtcМс"] = 5000
        inp["КонтрольныеОперации"][0]["ОкноВоВремяКонецUtcМс"] = 6000
        # касание границ [5000,6000] с окном нагрузки [1000,5000] — не перекрытие
        m = build_matrix(inp)
        c = m["Ячейки"][0]
        self.assertEqual(c["Вывод"], "НетПерекрытия")
        self.assertIsNone(c["ОтношениеКБазе"])
        self.assertIsNone(c["ЭффектРазличим"])
        self.assertFalse(c["ПерекрытиеПодтверждено"])
        self.assertEqual(c["МедианаВоВремяМс"], 20)  # абсолютное время сохранено
        self.assertEqual(controls_for_03(m)[0]["РезультатКонтроля"], "Не определён")

    def test_mutation_missing_windows_forbid_conclusion(self):
        inp = self._effect_input()
        del inp["КонтрольныеОперации"][0]["ОкноВоВремяНачалоUtcМс"]
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "НетПерекрытия")
        self.assertIsNone(c["ОтношениеКБазе"])

    def test_mutation_overlapping_quartiles_become_noise_not_effect(self):
        inp = self._effect_input()
        inp["КонтрольныеОперации"][0]["Ступени"]["ВоВремя"].update(
            {"Квартиль1Мс": 9, "Квартиль3Мс": 22})
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "Шум")
        self.assertFalse(c["ЭффектРазличим"])
        self.assertAlmostEqual(c["ОтношениеКБазе"], 2.0)  # факт рядом, вердикта нет

    def test_mutation_zero_and_missing_base_never_divide(self):
        for mutate in (
                lambda s: s.update({"P50Мс": 0, "МедианаМс": 0}),
                lambda s: s.pop("P50Мс") and s.pop("МедианаМс")):
            with self.subTest(mutate=mutate):
                inp = self._effect_input()
                mutate(inp["КонтрольныеОперации"][0]["Ступени"]["До"])
                c = build_matrix(inp)["Ячейки"][0]
                self.assertEqual(c["Вывод"], "НетДанных")
                self.assertIsNone(c["ОтношениеКБазе"])

    def test_mutation_unfit_or_stale_or_unknown_step_blocks_cell(self):
        mutations = []
        stale = self._effect_input()
        stale["КонтрольныеОперации"][0]["Ступени"]["ВоВремя"][
            "ВерсияМетодикиСтатистики"] = "guest-stats/1"
        mutations.append(("устаревшая версия 02", stale))
        unknown = self._effect_input()
        del unknown["КонтрольныеОперации"][0]["Ступени"]["До"]["ПризнакПригодности"]
        mutations.append(("пригодность неизвестна", unknown))
        unfit = self._effect_input()
        unfit["КонтрольныеОперации"][0]["Ступени"]["До"][
            "ПризнакПригодности"] = "Непригодна"
        mutations.append(("непригодна ДО", unfit))
        for name, inp in mutations:
            with self.subTest(mutation=name):
                c = build_matrix(inp)["Ячейки"][0]
                self.assertEqual(c["Вывод"], "НетДанных", name)
                self.assertIsNone(c["ОтношениеКБазе"], name)

    def test_mutation_insufficient_sample_is_no_data_not_noise(self):
        inp = self._effect_input()
        inp["КонтрольныеОперации"][0]["Ступени"]["ВоВремя"]["ЧислоУспешных"] = 5
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "НетДанных")
        self.assertIn("недостаточно данных", c["Причина"])
        self.assertNotEqual(c["Вывод"], "Шум")

    def test_mutation_volume_mismatch_blocks_cell(self):
        inp = self._effect_input()
        st = inp["КонтрольныеОперации"][0]["Ступени"]
        st["До"]["ФактическийОбъём"] = 10
        st["ВоВремя"]["ФактическийОбъём"] = 20
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "НетДанных")
        self.assertIn("несопоставим", c["Причина"])

    def test_mutation_background_recovered_removes_stop(self):
        inp = load_fixture("influence-background-not-recovered.json")["Вход"]
        inp = copy.deepcopy(inp)
        inp["КонтрольныеОперации"][0]["Ступени"]["После"].update(
            {"P50Мс": 10.5, "МедианаМс": 10.5, "Квартиль1Мс": 9, "Квартиль3Мс": 12})
        m = build_matrix(inp)
        c = m["Ячейки"][0]
        self.assertEqual(c["Вывод"], "ЭффектНаблюдён")
        self.assertFalse(c["ФонНеВосстановился"])
        self.assertFalse(m["СтопСледующийСценарий"])

    def test_mutation_missing_after_limitation_not_false_recovery(self):
        inp = self._effect_input()
        del inp["КонтрольныеОперации"][0]["Ступени"]["После"]
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "ЭффектНаблюдён")
        self.assertFalse(c["ВосстановлениеПроверено"])
        self.assertTrue(any("ПОСЛЕ отсутствует" in t for t in c["Ограничения"]))

    def test_client_unavailable_is_skip_not_server_imitation(self):
        fx = load_fixture("influence-client-unavailable.json")
        _, m, c = one_cell("influence-client-unavailable.json")
        self.assertEqual(c["Вывод"], "Пропуск")
        self.assertIn("серверная имитация", c["Причина"].lower())
        self.assertIn("SRVR", c["Причина"])
        self.assertIsNone(c["ОтношениеКБазе"])
        self.assertEqual(controls_for_03(m)[0]["РезультатКонтроля"], "Не определён")

    def test_client_with_srvr_passport_is_evaluated_normally(self):
        inp = copy.deepcopy(
            load_fixture("influence-client-unavailable.json")["Вход"])
        inp["ПаспортКлиентскогоКонтроля"] = {
            "Доступно": True, "КлиентскиеВызовыДоступны": True,
            "Маршрут": "SRVR=server:1541", "Причина": ""}
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "ЭффектНаблюдён")
        # вложенный вариант паспорта 01 (Доступность.КлиентскиеВызовы)
        inp2 = copy.deepcopy(inp)
        del inp2["ПаспортКлиентскогоКонтроля"]
        inp2["Доступность"] = {"КлиентскиеВызовы": {
            "Доступно": True, "КлиентскиеВызовыДоступны": True,
            "Маршрут": "SRVR"}}
        c2 = build_matrix(inp2)["Ячейки"][0]
        self.assertEqual(c2["Вывод"], "ЭффектНаблюдён")

    def test_client_without_srvr_route_is_skip_even_if_available(self):
        inp = copy.deepcopy(
            load_fixture("influence-client-unavailable.json")["Вход"])
        inp["ПаспортКлиентскогоКонтроля"] = {
            "Доступно": True, "КлиентскиеВызовыДоступны": True,
            "Маршрут": "FILE", "Причина": ""}
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "Пропуск")
        self.assertIn("SRVR", c["Причина"])



# --------------------------------------------------------------------------
# Регрессии ревью D1-D8 (benchmark-statistics): статика BSL + мутации
# --------------------------------------------------------------------------

class Guest08ReviewRegressionTests(unittest.TestCase):
    def _effect_input(self):
        return copy.deepcopy(load_fixture("influence-effect.json")["Вход"])

    def _client_input(self):
        return copy.deepcopy(
            load_fixture("influence-client-unavailable.json")["Вход"])

    # D1: предпроверка пригодности НЕ инвертирована (зеркальные мутации;
    # BSL-строки ловятся статикой ниже в Guest08StaticTests).
    def test_d1_good_steps_pass_precheck_flawed_both_unfit_no_data(self):
        inp = self._effect_input()
        st = inp["КонтрольныеОперации"][0]["Ступени"]
        self.assertEqual(build_matrix(inp)["Ячейки"][0]["Вывод"],
                         "ЭффектНаблюдён")  # хорошие ступени проходят
        st["До"]["ПризнакПригодности"] = "Непригодна"
        st["ВоВремя"]["ПризнакПригодности"] = "Непригодна"
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "НетДанных")  # не Шум
        inp2 = self._effect_input()
        st2 = inp2["КонтрольныеОперации"][0]["Ступени"]
        st2["До"]["ВерсияМетодикиСтатистики"] = "guest-stats/1"
        st2["ВоВремя"]["ВерсияМетодикиСтатистики"] = "guest-stats/1"
        c2 = build_matrix(inp2)["Ячейки"][0]
        self.assertEqual(c2["Вывод"], "НетДанных")  # не Шум

    # D2: ПОСЛЕ не блокирует эффект; непригодная/устаревшая ПОСЛЕ или
    # объём ДО!=ПОСЛЕ -> восстановление НЕ проверено, не фон-не-восстановился.
    def test_d2_unfit_or_stale_after_keeps_effect_recovery_unchecked(self):
        for name, mutate in (
                ("ПОСЛЕ непригодна", lambda s: s.update(
                    {"ПризнакПригодности": "Непригодна"})),
                ("ПОСЛЕ guest-stats/1", lambda s: s.update(
                    {"ВерсияМетодикиСтатистики": "guest-stats/1"}))):
            with self.subTest(mutation=name):
                inp = self._effect_input()
                mutate(inp["КонтрольныеОперации"][0]["Ступени"]["После"])
                c = build_matrix(inp)["Ячейки"][0]
                self.assertEqual(c["Вывод"], "ЭффектНаблюдён")
                self.assertFalse(c["ВосстановлениеПроверено"])
                self.assertFalse(c["ФонНеВосстановился"])
                self.assertFalse(c["СтопСледующийСценарий"])

    def test_d2_volume_mismatch_after_blocks_background_conclusion(self):
        inp = self._effect_input()
        st = inp["КонтрольныеОперации"][0]["Ступени"]
        st["До"]["ФактическийОбъём"] = 10
        st["ВоВремя"]["ФактическийОбъём"] = 10
        st["После"].update({"P50Мс": 20, "МедианаМс": 20,
                            "Квартиль1Мс": 18, "Квартиль3Мс": 22,
                            "ФактическийОбъём": 20})
        c = build_matrix(inp)["Ячейки"][0]
        # медианы различимы, но объём ДО!=ПОСЛЕ: фон-вывода нет
        self.assertEqual(c["Вывод"], "ЭффектНаблюдён")
        self.assertFalse(c["ФонНеВосстановился"])
        self.assertFalse(c["ВосстановлениеПроверено"])
        self.assertTrue(any("различаются" in t for t in c["Ограничения"]))

    # D3: явное ОдновременноРаботало=None -> fail-closed НетПерекрытия;
    # поля нет совсем -> окно допускается с ограничением.
    def test_d3_explicit_undefined_simultaneity_forbids_despite_window(self):
        inp = self._effect_input()
        inp["ОдновременноРаботало"] = None
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "НетПерекрытия")
        self.assertIn("fail-closed", c["Причина"])
        self.assertIsNone(c["ОтношениеКБазе"])
        self.assertFalse(c["ПерекрытиеПодтверждено"])

    def test_d3_absent_simultaneity_field_allows_window_with_limitation(self):
        inp = self._effect_input()
        del inp["ОдновременноРаботало"]
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "ЭффектНаблюдён")
        self.assertTrue(c["ПерекрытиеПодтверждено"])
        self.assertTrue(any("Интенсивность не передана вызывающим" in t
                            for t in c["Ограничения"]))

    # D5: insufficient в ПОСЛЕ -> ВосстановлениеПроверено=Ложь.
    def test_d5_insufficient_after_is_not_checked_not_failed(self):
        inp = self._effect_input()
        after = inp["КонтрольныеОперации"][0]["Ступени"]["После"]
        after.update({"P50Мс": 20, "МедианаМс": 20, "Квартиль1Мс": 18,
                      "Квартиль3Мс": 22, "ЧислоУспешных": 5})
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "ЭффектНаблюдён")
        self.assertFalse(c["ВосстановлениеПроверено"])
        self.assertFalse(c["ФонНеВосстановился"])
        self.assertTrue(any("недостаточно данных" in t.lower()
                            for t in c["Ограничения"]))

    # D7: NOTSRVR не проходит; SRVR без булева не проходит;
    # ЭтоКлиентскийКонтроль=Ложь для CLIENT_CALL -> Пропуск.
    def test_d7_notsrvr_token_fails(self):
        inp = self._client_input()
        inp["ПаспортКлиентскогоКонтроля"] = {
            "Доступно": True, "КлиентскиеВызовыДоступны": True,
            "Маршрут": "NOTSRVR", "Причина": ""}
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "Пропуск")
        self.assertIn("SRVR", c["Причина"])

    def test_d7_srvr_without_boolean_passport_fails(self):
        inp = self._client_input()
        inp["ПаспортКлиентскогоКонтроля"] = {
            "Доступно": True, "Маршрут": "SRVR=server:1541", "Причина": ""}
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "Пропуск")
        self.assertIn("КлиентскиеВызовыДоступны", c["Причина"])

    def test_d7_client_call_marked_server_is_skip(self):
        inp = self._client_input()
        inp["ПаспортКлиентскогоКонтроля"] = {
            "Доступно": True, "КлиентскиеВызовыДоступны": True,
            "Маршрут": "SRVR=server:1541", "Причина": ""}
        inp["КонтрольныеОперации"][0]["ЭтоКлиентскийКонтроль"] = False
        c = build_matrix(inp)["Ячейки"][0]
        self.assertEqual(c["Вывод"], "Пропуск")
        self.assertIn("клиентская ветка обязательна", c["Причина"])

    # D8: insufficient находится и в Причине, не только в Выводе.
    def test_d8_insufficient_detected_from_reason_text(self):
        cmp02 = {"Различимы": False, "Вывод": "не различимы в пределах разброса",
                 "Причина": "семпл: недостаточно данных для сравнения"}
        self.assertTrue(_insufficient(cmp02))


# --------------------------------------------------------------------------
# Статика BSL и контракт 03
# --------------------------------------------------------------------------

def strip_comments(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))


class Guest08StaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = MODULE.read_text(encoding="utf-8")
        cls.code = strip_comments(cls.text)

    def test_exports_versions_and_no_stub_marker(self):
        self.assertNotIn("КАРКАС задачи 00", self.text)
        for needle in ('Возврат "guest/1"', '"guest-influence/1"',
                       "Функция СформироватьМатрицуВлияния",
                       "Функция ОценитьЯчейкуМатрицы(",
                       "Функция СформироватьКонтролиДляПравил03",
                       "СтупеньГодитсяДляВывода"):
            self.assertIn(needle, self.text)

    def test_pure_analysis_no_load_launch_and_boundary_with_06(self):
        self.assertNotIn("БенчмаркРаннер.", self.code)
        self.assertNotIn("ВыполнитьПоКоду", self.code)
        self.assertNotIn("ВыполнитьПолныйПрогон", self.code)
        self.assertNotIn("ЗапуститьСтупень", self.code)
        for needle in ("принимает ГОТОВЫЕ серии от вызывающего",
                       "Сам нагрузки не запускает",
                       "общее пересечение окон работников по 06",
                       "ОдновременноРаботало = Неопределено"):
            self.assertIn(needle, self.text)

    def test_threshold_delegated_to_02_not_duplicated(self):
        # минимум два вызова СравнитьСтупени: эффект и восстановление фона
        self.assertGreaterEqual(
            self.code.count("БенчмаркСтатистикаНагрузки.СравнитьСтупени"), 2)
        self.assertIn("guest-stats/2", self.text)
        self.assertNotIn("0.10", self.code)
        self.assertNotIn("МинимальныйОтносительныйЭффект", self.code)

    def test_client_and_overlap_honesty_markers(self):
        low = self.text.lower()
        self.assertIn("серверная имитация клиента запрещена", low)
        self.assertIn("srVR".lower(), low)
        self.assertIn("проба 027", low)
        for needle in ("НетПерекрытия", "ФонНеВосстановился",
                       "СтопСледующийСценарий", "СерияСомнительна",
                       "ПерекрытиеПодтверждено",
                       "ОтклонениеПовторяетсяВКонтроле",
                       "ОтклонениеОтсутствуетВКонтроле",
                       "КонтролируетНаблюдения", "НезависимыйКонтроль"):
            self.assertIn(needle, self.text)

    def test_d1_bsl_fitness_precheck_not_inverted_exact_lines(self):
        # Критическая инверсия ревью: без «Не» хорошие ступени шли в
        # НетДанных, а непригодные — в сравнение. Assert дословно по BSL.
        self.assertIn("ИначеЕсли Не СтупеньГодитсяДляВывода(СтупеньДо) Тогда",
                      self.code)
        self.assertIn("ИначеЕсли Не СтупеньГодитсяДляВывода(СтупеньВоВремя) Тогда",
                      self.code)
        self.assertNotIn("ИначеЕсли СтупеньГодитсяДляВывода(СтупеньДо)",
                         self.code)
        self.assertNotIn("ИначеЕсли СтупеньГодитсяДляВывода(СтупеньВоВремя)",
                         self.code)

    def test_d2_d3_d5_bsl_constructions_present(self):
        # D2: объём ДО/ПОСЛЕ в восстановлении; D5: insufficient-ветка
        # восстановления; D3: явное поле через Свойство (не значение).
        self.assertIn("ОбъёмыФазНеСопоставимы(СтупеньДо, СтупеньПосле)",
                      self.code)
        self.assertIn('Свойство("ОдновременноРаботало"', self.code)
        self.assertIn("ОдновременноЯвноНеопределено", self.code)
        self.assertIn("Интенсивность не передана вызывающим", self.text)

    def test_d6_header_priority_matches_code_exactly(self):
        self.assertIn("приоритет Вывод: Пропуск > НетПерекрытия (ярлык; флаги фона",
                      self.text)
        self.assertIn("сохраняются) > ФонНеВосстановился > НетДанных > conclusive",
                      self.text)

    def test_d7_d8_bsl_constructions_present(self):
        self.assertIn("КлиентскиеВызовыДоступны", self.code)
        self.assertIn("МаршрутСодержитТокенSRVR(Маршрут)", self.code)
        self.assertIn("Функция МаршрутСодержитТокенSRVR", self.text)
        self.assertIn('"CLIENT_CALL"', self.code)
        # D8: хелпер insufficient ищет в Вывод+Причина, используется >=2 раз
        self.assertIn('БенчмаркЯдро.ЗначениеПоляСтруктуры(Сравнение, "Вывод")', self.code)
        self.assertIn('БенчмаркЯдро.ЗначениеПоляСтруктуры(Сравнение, "Причина")', self.code)
        self.assertGreaterEqual(self.code.count("СравнениеНедостаточноДанных(Сравнение)"), 2)
        self.assertIn("Известная граница", self.text)

    def test_no_bare_vidnagruzka_identifier_typo(self):
        # Регрессия validate-edt (empty-checkId строка 171): голый
        # идентификатор ВидНагрузка вместо ВидНагрузки — в рантайме 1С
        # ошибка на любом структурном входе. Ищем точным токеном:
        # ВидНагрузки содержит подстроку ВидНагрузка, поэтому границы
        # слова обязательны с обеих сторон.
        bare = re.findall(r"(?<![\w])ВидНагрузка(?![\w])", self.text)
        self.assertEqual(bare, [])
        # присваивание и чтение — одно имя (строки СформироватьМатрицыВлияния)
        self.assertIn('ВидНагрузки = БенчмаркЯдро.ЗначениеПоляСтруктуры(Вход, "ВидНагрузки")',
                      self.code)
        self.assertIn('(ВидНагрузки = Неопределено, "", Строка(ВидНагрузки))',
                      self.code)

    def test_field_and_number_helpers_delegate_to_core_no_local_copies(self):
        # Simplify-миграция: ПолеСтруктуры -> БенчмаркЯдро.ЗначениеПоляСтруктуры,
        # ЭтоЧисло -> БенчмаркЯдро.ЭтоЧисло; локальных определений не осталось,
        # все вызовы квалифицированы (66 + 11 по инвентарю). МаршрутSRVR —
        # исключение: остаётся локальным экспортом, его зовёт форма.
        self.assertNotIn("Функция ПолеСтруктуры", self.text)
        self.assertNotIn("Функция ЭтоЧисло", self.text)
        self.assertEqual(
            self.code.count("БенчмаркЯдро.ЗначениеПоляСтруктуры("), 66)
        self.assertEqual(self.code.count("БенчмаркЯдро.ЭтоЧисло("), 11)
        self.assertEqual(
            re.findall(r"(?<![\w.])ПолеСтруктуры\s*\(", self.code), [])
        self.assertEqual(
            re.findall(r"(?<![\w.])ЭтоЧисло\s*\(", self.code), [])
        self.assertIn(
            "Функция МаршрутСодержитТокенSRVR(Знач МаршрутВРег) Экспорт",
            self.text)

    def test_no_array_constructor_with_elements(self):
        for line in self.code.splitlines():
            self.assertNotIn("Новый Массив(", line)

    def test_fixture_numbers_are_independent_not_copied_from_bsl(self):
        # Ожидание эффекта пересчитывается из медиан фикстуры вручную.
        fx = load_fixture("influence-effect.json")
        steps = fx["Вход"]["КонтрольныеОперации"][0]["Ступени"]
        self.assertAlmostEqual(
            fx["Ожидание"]["ОтношениеКБазе"],
            steps["ВоВремя"]["P50Мс"] / steps["До"]["P50Мс"])
        self.assertAlmostEqual(
            fx["Ожидание"]["РазницаМедианМс"],
            steps["ВоВремя"]["P50Мс"] - steps["До"]["P50Мс"])


if __name__ == "__main__":
    unittest.main()
