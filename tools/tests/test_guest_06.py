"""Исполнитель параллельной нагрузки (задача 06, черновик по контрактам).

Python зеркалит ЧИСТУЮ логику модулей БенчмаркИсполнительНагрузки и
БенчмаркРаботникНагрузки: допуск перед стартом (снимок 04 + паспорт 01),
расчёт фактического пересечения окон измерения, фильтр очистки только
собственных ключей, решение о самоостановке по дедлайну/флагу и обработку
фикстур состояний фоновых заданий координатором.

ЧЕСТНО: живой запуск НЕ выполнялся и тестом НЕ заявляется. В среде нет
подтверждённой изолированной клиент-серверной тестовой ИБ (docker
недоступен); платформа 1С/YAxUnit здесь автором не запускалась (живая
проверка Гость06 на файловой ИБ и волна CS — у интегратора). Доказано
статически по BSL (фазы, барьер, вызовы, ветки операций 026/DB_POINT,
явный отказ TX, живая очистка только своих записей Товары) и зеркалом
чистой логики и формулы контрольной суммы на синтетике. Сценарии 1/2/4
работников, очередь, потеря координатора на живом сервере — «требует стенда».

Входной контракт снимка (факт на диске после приёмки 04):
guest-profiles/2 модуля 04; ПлановоеЧислоНаблюдений шага и Доступно=Истина
обязательны (fail-closed, D1/D10), ПланИзСнимка 04 — живой гейт отпечатка.
Снимок /1 координатор отклоняет до ПланИзСнимка.
"""

import json
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
COORD_BSL = (ROOT / "edt/benchmark/src/CommonModules"
             / "БенчмаркИсполнительНагрузки/Module.bsl")
WORKER_BSL = (ROOT / "edt/benchmark/src/CommonModules"
              / "БенчмаркРаботникНагрузки/Module.bsl")

EXPECTED_FIXTURES = {
    "load-overlap-full.json",
    "load-overlap-partial.json",
    "load-overlap-empty-queue.json",
    "load-error-one.json",
    "load-coordinator-lost.json",
    "load-cancel.json",
    "load-error-before-barrier.json",
    "load-cleanup-unavailable.json",
    # Добавлена параллельной P0-работой приёмки (fixtures на диске);
    # специализированная проверка сценария — в test_guest_acceptance.
    "load-leaked-jobs.json",
    # Немаскированная ветка Очистка.Ошибка (зеркало Исполнитель:1011-1020).
    "load-cleanup-error.json",
}
SUCCESS_STATUSES = {"ОК", "OK", "УСПЕШНО"}


# --------------------------------------------------------------------------
# Зеркало чистой логики BSL
# --------------------------------------------------------------------------

def is_number(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(float(v)))


def is_int(v):
    return is_number(v) and float(v) == int(float(v))


def _norm_mode(mode):
    text = str(mode or "").strip().upper()
    if "FILE=" in text or "ФАЙЛ" in text:
        return "Файловый"
    if "SRVR=" in text or "КЛИЕНТ-СЕРВЕР" in text:
        return "Клиент-серверный"
    return "Неизвестен"


def admission(snap, passport=None):
    """Зеркало ПроверитьДопускЗапуска (без живых гейтов ПланИзСнимка/Ядро —
    они есть только в ЗапуститьСтупень и проверяются статически)."""
    errors = []
    if not isinstance(snap, dict):
        return False, ["Снимок профиля не передан или не является структурой."]
    if snap.get("ВерсияКонтракта") is None:
        errors.append("Снимок: ВерсияКонтракта не указана; требуется guest/1.")
    elif str(snap["ВерсияКонтракта"]).strip() != "guest/1":
        errors.append("Снимок: неподдерживаемая ВерсияКонтракта.")
    if snap.get("ВерсияПрофилей") is None:
        errors.append("Снимок: ВерсияПрофилей не указана; требуется guest-profiles/2"
                      " (допущение входа 06 о снимке задачи 04).")
    elif str(snap["ВерсияПрофилей"]).strip() != "guest-profiles/2":
        errors.append("Снимок: неподдерживаемая ВерсияПрофилей: "
                      + str(snap["ВерсияПрофилей"]) + " (требуется guest-profiles/2).")
    if snap.get("Доступно") is not True:
        errors.append("Снимок: поле Доступно обязано быть Истина"
                      " (отсутствует или Ложь): fail-closed, запуск запрещён.")

    code = str(snap.get("КодПрофиля") or "").strip().upper()
    workers = snap.get("ЗапрошеноРаботников")
    workers_ok = is_int(workers) and workers >= 1
    if not workers_ok:
        errors.append("Снимок: ЗапрошеноРаботников должно быть целым числом"
                      " не меньше одного.")
    limit = snap.get("ПределЧислаЗаданийПрофиля")
    if not is_int(limit) or limit < 1:
        errors.append("Снимок: ПределЧислаЗаданийПрофиля отсутствует или некорректен:"
                      " координатор не может ограничить число создаваемых заданий"
                      " и запуск запрещает (молча меньше не создаёт).")
    elif workers_ok and workers > limit:
        errors.append("Снимок: ЗапрошеноРаботников превышает"
                      " ПределЧислаЗаданийПрофиля.")

    parallel = snap.get("СоздаватьПараллельнуюНагрузку")
    if not isinstance(parallel, bool):
        errors.append("Снимок: СоздаватьПараллельнуюНагрузку должно быть"
                      " явно указано (Истина/Ложь).")
    elif parallel is False and workers_ok and workers != 1:
        errors.append("Снимок: СоздаватьПараллельнуюНагрузку = Ложь,"
                      " но ЗапрошеноРаботников <> 1: координатор перепроверяет гарантию"
                      " одиночного профиля и параллель не создаёт.")
    if code == "GUEST-FAST-SINGLE" and parallel is True:
        errors.append("Снимок: профиль guest-fast-single не должен создавать"
                      " параллельную нагрузку; координатор перепроверяет снимок 04.")
    if code == "GUEST-FAST-SINGLE" and workers_ok and workers != 1:
        errors.append("Снимок: профиль guest-fast-single обязан иметь"
                      " ЗапрошеноРаботников = 1.")

    window = snap.get("ОкноСекунд")
    window_ok = is_number(window) and window > 0
    if not window_ok:
        errors.append("Снимок: ОкноСекунд не задано или не больше нуля:"
                      " единое окно ступени обязательно.")
    tlimit = snap.get("ПределВремениСекунд")
    if not is_number(tlimit) or tlimit <= 0:
        errors.append("Снимок: ПределВремениСекунд должен быть числом больше нуля.")
    elif window_ok and window > tlimit:
        errors.append("Снимок: ОкноСекунд превышает ПределВремениСекунд.")

    steps = snap.get("Шаги")
    if not isinstance(steps, list) or not steps:
        errors.append("Снимок: Шаги отсутствуют; запускать нечего,"
                      " снимок ПланомИзСнимка (04) также будет отклонён.")
    else:
        for step in steps:
            planned = step.get("ПлановоеЧислоНаблюдений") \
                if isinstance(step, dict) else None
            if not is_int(planned) or planned < 1:
                errors.append("Снимок: ПлановоеЧислоНаблюдений шага обязательно"
                              " (целое не меньше одного, реестр guest-profiles/2);"
                              " пересчёт координатором не выполняется.")

    heavy = snap.get("РежимТяжёлый")
    confirmed = snap.get("ПодтвержденаИзолированнаяТестоваяИБ")
    if not isinstance(heavy, bool):
        errors.append("Снимок: РежимТяжёлый должно быть явно указано.")
    if not isinstance(confirmed, bool):
        errors.append("Снимок: ПодтвержденаИзолированнаяТестоваяИБ должно быть"
                      " явно указано.")

    passport_ok = isinstance(passport, dict)
    mode = _norm_mode(passport.get("РежимИБ")) if passport_ok else ""
    if heavy is True:
        if confirmed is not True:
            errors.append("Тяжёлый режим: ПодтвержденаИзолированнаяТестоваяИБ"
                          " профиля не равна Истина; запуск запрещён.")
        if not passport_ok:
            errors.append("Тяжёлый режим: паспорт среды 01 не передан;"
                          " независимая проверка режима ИБ невозможна, запуск запрещён.")
        elif mode != "Клиент-серверный":
            errors.append("Тяжёлый режим: паспорт среды не подтверждает"
                          " клиент-серверный режим (РежимИБ = "
                          + (mode or "не задан")
                          + "); файловая или неизвестная ИБ запрещена.")
        if passport_ok and passport.get("ПодтвержденаИзолированнаяТестоваяИБ") is False:
            errors.append("Тяжёлый режим: паспорт среды явно не подтверждает"
                          " изолированную тестовую ИБ.")

    if parallel is True:
        if not passport_ok:
            errors.append("Параллельная нагрузка запрошена, но паспорт среды"
                          " не передан: фоновые задания не создаются при неподтверждённых"
                          " режиме ИБ и доступности фона.")
        elif mode == "Файловый":
            errors.append("Файловая ИБ: параллельные фоновые задания"
                          " не создаются (нет отдельного rphost; фактическое перекрытие"
                          " подтвердить нельзя).")
        elif mode != "Клиент-серверный":
            errors.append("Параллельная нагрузка: режим ИБ не подтверждён"
                          " как клиент-серверный.")
        if passport_ok:
            bg = (passport.get("Доступность") or {}).get("ФоновыеЗадания")
            if not isinstance(bg, dict):
                errors.append("Паспорт: доступность фоновых заданий не предъявлена"
                              " (Доступность.ФоновыеЗадания паспорта 01): создание заданий"
                              " запрещено, заменять недоступность меньшим параллелизмом"
                              " нельзя.")
            elif bg.get("Доступно") is not True:
                errors.append("Паспорт: фоновые задания недоступны или"
                              " не подтверждены (состояние = "
                              + str(bg.get("Состояние"))
                              + "): создание заданий запрещено до явного факта вызывающего.")
    return (not errors), errors


def compute_overlap(windows, requested=None):
    """Зеркало РассчитатьПерекрытиеОкон: общее пересечение всех валидных
    окон — ОдновременноРаботало, скользящий максимум — отдельным полем."""
    result = {
        "Доступно": False,
        "ОдновременноРаботало": None,
        "МаксимумОдновременноПоОкнам": None,
        "ПересечениеНеПусто": False,
        "НачалоПересеченияUtcМс": None,
        "КонецПересеченияUtcМс": None,
        "ДлительностьПересеченияМс": None,
        "ЧислоВалидныхОкон": 0,
        "Ограничения": [],
    }
    if not isinstance(windows, list) or not windows:
        result["Ограничения"].append(
            "Окна измерения не зафиксированы: одновременность неизвестна;"
            " число созданных заданий вместо неё запрещено.")
        return result
    valid = []
    invalid = 0
    for w in windows:
        start = w.get("НачалоИзмеренияUtcМс") if isinstance(w, dict) else None
        end = w.get("КонецИзмеренияUtcМс") if isinstance(w, dict) else None
        if not (is_number(start) and is_number(end)) or end <= start:
            invalid += 1
            continue
        valid.append((start, end))
    result["ЧислоВалидныхОкон"] = len(valid)
    if valid:
        events = []
        for start, end in valid:
            events.append((start, 1, 1))    # начало: порядок 1
            events.append((end, 0, -1))     # конец раньше на общей метке
        events.sort(key=lambda e: (e[0], e[1]))
        active = 0
        maximum = 0
        for _, _, delta in events:
            active += delta
            maximum = max(maximum, active)
        result["МаксимумОдновременноПоОкнам"] = maximum
        result["НачалоПересеченияUtcМс"] = max(s for s, _ in valid)
        result["КонецПересеченияUtcМс"] = min(e for _, e in valid)
    if invalid:
        result["Ограничения"].append(
            "Не все окна измерения валидны: ОдновременноРаботало неизвестно"
            " (Неопределено), а не число созданных заданий.")
    else:
        result["Доступно"] = True
        if result["НачалоПересеченияUtcМс"] < result["КонецПересеченияUtcМс"]:
            result["ПересечениеНеПусто"] = True
            result["ДлительностьПересеченияМс"] = (
                result["КонецПересеченияUtcМс"] - result["НачалоПересеченияUtcМс"])
            result["ОдновременноРаботало"] = len(valid)
        else:
            result["ДлительностьПересеченияМс"] = 0
            # D3: остаётся Неопределено (None) — не 0 и не максимум.
            result["ОдновременноРаботало"] = None
            result["Ограничения"].append(
                "Общее пересечение всех окон пусто: созданные задания"
                " не работали одновременно все; ОдновременноРаботало ="
                " Неопределено (неизвестно; не 0 и не число созданных,"
                " не максимум по окнам).")
    if is_int(requested) and requested >= 1:
        if len(valid) != requested:
            result["Ограничения"].append(
                f"Запрошено работников: {requested}, валидных окон измерения: {len(valid)}.")
        maximum = result["МаксимумОдновременноПоОкнам"]
        if is_int(maximum) and maximum < requested:
            result["Ограничения"].append(
                f"Максимум одновременно по окнам ({maximum}) меньше запрошено"
                f" ({requested}): постановка или старт растянуты (очередь);"
                " это факт, а не маскируемый параллелизм.")
    return result


def sanitize(value):
    """Зеркало СанитизироватьИдентификатор: коды символов как в BSL."""
    text = "" if value is None else str(value)
    out = []
    for ch in text:
        o = ord(ch)
        if ((48 <= o <= 57) or (65 <= o <= 90) or (97 <= o <= 122)
                or (1040 <= o <= 1103) or o in (95, 1025, 1105)):
            out.append(ch)
        else:
            out.append("_")
    return "".join(out)


def data_prefix(run_id, worker_id):
    run_part = sanitize(run_id) or "X"
    worker_part = sanitize(worker_id) or "X"
    return f"BENCH06-{run_part}-{worker_part}"


def is_own(key, prefix):
    return isinstance(key, str) and key.startswith(prefix + "-")


def cleanup_own(keys, run_id, worker_id):
    """Зеркало ОчиститьТолькоСобственныеДанные (фильтр пространства имён)."""
    prefix = data_prefix(run_id, worker_id)
    deleted = [k for k in (keys or []) if is_own(k, prefix)]
    remained = [k for k in (keys or []) if not is_own(k, prefix)]
    return {"Префикс": prefix, "Удалено": deleted, "Осталось": remained}


def own_residue(keys, run_id, worker_id):
    prefix = data_prefix(run_id, worker_id)
    return [k for k in (keys or []) if is_own(k, prefix)]


def should_stop(now_ms, deadline_ms, flag=None):
    """Зеркало СледуетОстановиться работника."""
    if flag is True:
        return True, "флаг остановки запуска по ID работника"
    if is_number(now_ms) and is_number(deadline_ms) and now_ms >= deadline_ms:
        return True, "дедлайн работника"
    return False, ""


def keys_count(volume, repeats):
    """Зеркало ЧислоКлючейПоПараметрам (та же формула, что подготовка):
    ОбъёмДанныхЗаписей > 0, иначе ЧислоПовторов; некорректный объём — 0."""
    if is_number(volume) and volume > 0:
        return int(volume)
    if is_int(repeats) and repeats >= 1:
        return int(repeats)
    return 0


def operation_026_iterations(n_keys):
    """Зеркало объёма повтора 026: Макс(300000, Мин(ЧислоКлючей*2000, 5000000))."""
    return max(300000, min(n_keys * 2000, 5000000))


def _roll131(text, acc=0):
    for ch in text:
        acc = (acc * 131 + ord(ch)) % 1000003
    return acc


def operation_026_checksum(run_id, worker_id, repeat_no, n_keys):
    """Зеркало контрольной суммы 026: сид по «прогон|работник|повтор» и
    собственным ключам (СидПоКлючам), затем зависимая цепочка
    (state*1103515 + i*31 + повтор) % 1000003 — один детерминированный
    расчёт (без пересчётов на разрешение таймера, которых зеркало не знает)."""
    repeat_int = int(repeat_no) if is_int(repeat_no) else 0
    seed_text = f"{run_id or ''}|{worker_id or ''}|{repeat_no}"
    seed = _roll131(seed_text)
    prefix = data_prefix(run_id, worker_id)
    for n in range(1, n_keys + 1):
        seed = _roll131(f"{prefix}-{n:03d}", seed)
    state = (seed % 1000003) + 1
    for i in range(1, operation_026_iterations(n_keys) + 1):
        state = (state * 1103515 + i * 31 + repeat_int) % 1000003
    return state


def live_cleanup(records, keys, prefix):
    """Зеркало УдалитьСобственныеЗаписиИзИБ по записям Товары.

    records: {фактическое Наименование: число записей с этим именем}.
    Запрос BSL мог вернуть совпадение без учёта регистра, поэтому зеркало
    находит кандидатов без учёта регистра, а удаляет только точное
    равенство имени ключу и только ключи собственного префикса.
    Отсутствующая запись = уже очищено (не ошибка). Возвращает counts,
    список оставшихся своих ключей, текст ошибки и новый records."""
    remaining_records = dict(records)
    own_keys = [k for k in (keys or []) if is_own(k, prefix)]
    deleted = 0
    errors = []
    remained = []
    for key in own_keys:
        not_deleted = 0
        for name in [n for n in list(remaining_records)
                     if n.upper() == key.upper()]:
            if name == key:
                deleted += remaining_records.pop(name)
            else:
                not_deleted += 1
                errors.append(
                    f"Ключ {key}: запись {name} не равна собственному ключу точно")
        if not_deleted:
            remained.append(key)
    return {
        "ЧислоПопыткаУдалить": len(own_keys),
        "ЧислоУдалено": deleted,
        "Осталось": remained,
        "Ошибка": "; ".join(errors),
        "ЗаписиПосле": remaining_records,
    }


def _obs_is_success(obs):
    status = str(obs.get("Статус") or "").strip().upper()
    return status in SUCCESS_STATUSES or status.startswith("ЗАВЕРШЕН")


def coordinator_finish(fx):
    """Зеркало завершения ЗапуститьСтупень по фикстуре состояний:
    окна → перекрытие, ошибки работников, активные после лимита, очистка."""
    run_id = fx["ИдентификаторПрогона"]
    requested = fx["ЗапрошеноРаботников"]
    windows = [{
        "ИдентификаторРаботника": w["ИдентификаторРаботника"],
        "НачалоИзмеренияUtcМс": w.get("НачалоИзмеренияUtcМс"),
        "КонецИзмеренияUtcМс": w.get("КонецИзмеренияUtcМс"),
    } for w in fx["Работники"]]
    overlap = compute_overlap(windows, requested)
    errors = []
    for w in fx["Работники"]:
        has_error = bool(str(w.get("Ошибка") or "").strip())
        if not has_error:
            for obs in w.get("Наблюдения") or []:
                if obs.get("Фаза") == "Прогрев":
                    continue
                if not _obs_is_success(obs):
                    has_error = True
                    break
        if has_error:
            errors.append(w["ИдентификаторРаботника"])
    active_after = sum(1 for s in fx.get("СостоянияПослеЛимита") or []
                       if s == "Активно")
    remaining = [k for w in fx["Работники"] for k in (w.get("КлючиДанных") or [])]
    for w in fx["Работники"]:
        remaining = cleanup_own(remaining, run_id,
                                w["ИдентификаторРаботника"])["Осталось"]
    residue = sum(len(own_residue(remaining, run_id, w["ИдентификаторРаботника"]))
                  for w in fx["Работники"])
    second_deleted = sum(
        len(cleanup_own(remaining, run_id, w["ИдентификаторРаботника"])["Удалено"])
        for w in fx["Работники"])
    # D5: ранняя ошибка до барьера — финальная ошибка задания с ФазаОшибки
    # «ДоБарьера» при отсутствии окна измерения (опрос координатора).
    early = any(w.get("ФазаОшибки") == "ДоБарьера"
                and w.get("СостояниеЗадания") == "Ошибка"
                and w.get("НачалоИзмеренияUtcМс") is None
                for w in fx["Работники"])
    # D8 и ветка Очистка.Ошибка координатора (Исполнитель:983-1020):
    # склейка ТекстОчисткиСерии дословно по BSL — внутри цикла по
    # работникам сначала ветка ЖиваяОчисткаДоступна=Ложь при попытке
    # с ключами (с Причиной), затем непустая Очистка.Ошибка (СокрЛП);
    # части соединяются "; " перед каждой следующей, статус при этом
    # не «Выполнена» (приоритет активных — раньше в каскаде ниже).
    cleanup_text_parts = []
    for w in fx["Работники"]:
        cleanup = w.get("Очистка") or {}
        worker_no = w.get("НомерРаботника", w["ИдентификаторРаботника"])
        keys_attempt = cleanup.get("ЧислоКлючейПопыткиОчистки")
        if keys_attempt is None:
            keys_attempt = len(w.get("КлючиДанных") or [])
        if cleanup.get("ЖиваяОчисткаДоступна") is False and keys_attempt > 0:
            cleanup_text_parts.append(
                f"работник {worker_no}: живая очистка недоступна при"
                f" попытке очистить {keys_attempt} ключ(ей): "
                f"{str(cleanup.get('Причина') or '')}")
        cleanup_error = str(cleanup.get("Ошибка") or "").strip()
        if cleanup_error:
            cleanup_text_parts.append(
                f"работник {worker_no}: {cleanup_error}")
    cleanup_text = "; ".join(cleanup_text_parts)
    # D2: Выполнена только при тройном условии пересечения.
    overlap_confirmed = (overlap["Доступно"]
                         and overlap["ПересечениеНеПусто"]
                         and overlap["ОдновременноРаботало"] == requested
                         and overlap["ЧислоВалидныхОкон"] == requested)
    if early:
        status = "ОшибкаЗаданияДоБарьера"
    elif active_after > 0:
        status = "НеОстановленыПослеЛимита"
    elif errors:
        status = "ОшибкаОдногоИлиНесколькихРаботников"
    elif cleanup_text:
        status = "ОшибкаОчистки"
    elif not overlap_confirmed:
        status = "ПерекрытиеНеПодтверждено"
    else:
        status = "Выполнена"
    step_success = (status == "Выполнена" and residue == 0)
    return {
        "Перекрытие": overlap,
        "ОшибкиРаботников": errors,
        "АктивныхПослеЛимита": active_after,
        "ОстатокСобственныхКлючей": residue,
        "ПовторнаяОчисткаУдаляет": second_deleted,
        "РанняяОшибкаДоБарьера": early,
        "ТекстОчисткиСерии": cleanup_text,
        "СтатусСтупени": status,
        "СтупеньУспешна": step_success,
    }


def barrier_gate(reached, deadline_hit=False, flag_hit=False):
    """Зеркало веток после ОжиданиеБарьера в работнике (D4):
    не достигнут и не прерван дедлайном/флагом → стоп без измерения."""
    if deadline_hit or flag_hit:
        return "стоп-до-барьера"
    if not reached:
        return "стоп-барьер-не-достигнут"
    return "измерение"


def worker_admission(params):
    """Зеркало ПроверитьДопускРаботника (D6): явный Допуск координатора
    с совпадающими снимком/прогоном/работником/дедлайном обязателен."""
    errors = []
    if not isinstance(params, dict):
        return False, ["Параметры работы не переданы: допуск координатора"
                       " отсутствует, фазы не выполняются."]
    admission_block = params.get("Допуск")
    if not isinstance(admission_block, dict):
        return False, ["Отсутствует явная структура допуска координатора"
                       " (ПараметрыРаботы.Допуск): обход допуска/снимка"
                       " запрещён, фазы работника не выполняются."]
    if not str(admission_block.get("ИдентификаторСнимка") or "").strip():
        errors.append("Допуск: не задан ИдентификаторСнимка.")
    if (str(admission_block.get("ИдентификаторПрогона") or "").strip()
            != str(params.get("ИдентификаторПрогона") or "").strip()
            or not str(admission_block.get("ИдентификаторПрогона") or "").strip()):
        errors.append("Допуск: ИдентификаторПрогона не совпадает с параметрами работы.")
    if (str(admission_block.get("ИдентификаторРаботника") or "").strip()
            != str(params.get("ИдентификаторРаботника") or "").strip()
            or not str(admission_block.get("ИдентификаторРаботника") or "").strip()):
        errors.append("Допуск: ИдентификаторРаботника не совпадает с параметрами работы.")
    deadline_block = admission_block.get("ДедлайнUtcМс")
    deadline_params = params.get("ДедлайнUtcМс")
    if (not is_number(deadline_block) or deadline_block <= 0
            or not is_number(deadline_params)
            or deadline_block != deadline_params):
        errors.append("Допуск: ДедлайнUtcМс отсутствует или не совпадает"
                      " с параметрами работы.")
    return (not errors), errors


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def base_snapshot(**overrides):
    snap = {
        "ВерсияКонтракта": "guest/1",
        "ВерсияПрофилей": "guest-profiles/2",
        "Доступно": True,
        "КодПрофиля": "guest-posting",
        "ЗапрошеноРаботников": 2,
        "СоздаватьПараллельнуюНагрузку": True,
        "ОкноСекунд": 60,
        "ПределВремениСекунд": 120,
        "ПределЧислаЗаданийПрофиля": 4,
        "РежимТяжёлый": False,
        "ПодтвержденаИзолированнаяТестоваяИБ": False,
        "Шаги": [{
            "ИдентификаторШага": "S01:TX_SPLIT_COMMIT:независимые",
            "КодОперации": "TX_SPLIT_COMMIT",
            "ЧислоПовторов": 3,
            "ПлановоеЧислоНаблюдений": 6,
        }],
    }
    snap.update(overrides)
    return snap


def base_passport(mode="Клиент-серверный", bg=True, **extra):
    passport = {
        "РежимИБ": mode,
        "Доступность": {"ФоновыеЗадания": {
            "Доступно": bg,
            "Состояние": "Доступно" if bg else "Недоступно",
        }},
    }
    passport.update(extra)
    return passport


def segment(src, start_marker, end_marker):
    start = src.index(start_marker)
    end = src.index(end_marker, start)
    return src[start:end]


# --------------------------------------------------------------------------
# Допуск: тяжёлый профиль, файловая ИБ, одиночный, лимиты
# --------------------------------------------------------------------------

class Guest06AdmissionTests(unittest.TestCase):

    def test_light_parallel_on_client_server_with_background_is_admitted(self):
        ok, errors = admission(base_snapshot(), base_passport())
        self.assertTrue(ok, errors)

    def test_heavy_on_file_ib_refused_despite_profile_boolean(self):
        # boolean профиля сам запуск НЕ разрешает: паспорт говорит «Файловый».
        snap = base_snapshot(РежимТяжёлый=True,
                             ПодтвержденаИзолированнаяТестоваяИБ=True)
        ok, errors = admission(snap, base_passport(mode="Файловый"))
        self.assertFalse(ok)
        self.assertTrue(any("файловая или неизвестная ИБ запрещена" in e
                            for e in errors), errors)

    def test_heavy_without_profile_confirmation_refused(self):
        snap = base_snapshot(РежимТяжёлый=True,
                             ПодтвержденаИзолированнаяТестоваяИБ=False)
        ok, errors = admission(snap, base_passport())
        self.assertFalse(ok)
        self.assertTrue(any("не равна Истина" in e for e in errors), errors)

    def test_heavy_without_passport_refused(self):
        snap = base_snapshot(РежимТяжёлый=True,
                             ПодтвержденаИзолированнаяТестоваяИБ=True)
        ok, errors = admission(snap, None)
        self.assertFalse(ok)
        self.assertTrue(any("паспорт среды 01 не передан" in e for e in errors), errors)

    def test_heavy_confirmed_client_server_admitted(self):
        snap = base_snapshot(РежимТяжёлый=True,
                             ПодтвержденаИзолированнаяТестоваяИБ=True)
        ok, errors = admission(snap, base_passport())
        self.assertTrue(ok, errors)

    def test_parallel_on_file_ib_or_without_passport_or_background_refused(self):
        ok, errors = admission(base_snapshot(), base_passport(mode="Файловый"))
        self.assertFalse(ok)
        self.assertTrue(any("Файловая ИБ: параллельные фоновые задания" in e
                            for e in errors), errors)

        ok, errors = admission(base_snapshot(), None)
        self.assertFalse(ok)
        self.assertTrue(any("паспорт среды не передан" in e for e in errors), errors)

        ok, errors = admission(base_snapshot(), base_passport(bg=False))
        self.assertFalse(ok)
        self.assertTrue(any("фоновые задания недоступны или" in e
                            for e in errors), errors)

        # фоновая доступность не предъявлена вовсе — тоже отказ, а не умолчание
        passport = {"РежимИБ": "Клиент-серверный"}
        ok, errors = admission(base_snapshot(), passport)
        self.assertFalse(ok)
        self.assertTrue(any("доступность фоновых заданий не предъявлена" in e
                            for e in errors), errors)

    def test_fast_single_creates_no_parallel_and_needs_no_passport(self):
        snap = base_snapshot(КодПрофиля="guest-fast-single",
                             ЗапрошеноРаботников=1,
                             СоздаватьПараллельнуюНагрузку=False)
        ok, errors = admission(snap, base_passport(mode="Файловый"))
        self.assertTrue(ok, errors)
        ok2, errors2 = admission(snap, None)
        self.assertTrue(ok2, errors2)
        # координатор перепроверяет гарантию снимка 04
        bad = base_snapshot(КодПрофиля="guest-fast-single",
                            ЗапрошеноРаботников=2,
                            СоздаватьПараллельнуюНагрузку=True)
        ok, errors = admission(bad, base_passport())
        self.assertFalse(ok)
        self.assertTrue(any("guest-fast-single" in e for e in errors), errors)
        bad2 = base_snapshot(СоздаватьПараллельнуюНагрузку=False)  # работников 2
        ok, errors = admission(bad2, base_passport())
        self.assertFalse(ok)

    def test_job_limit_and_missing_limits_refused_not_silently_smaller(self):
        ok, errors = admission(base_snapshot(ЗапрошеноРаботников=99),
                               base_passport())
        self.assertFalse(ok)
        self.assertTrue(any("превышает ПределЧислаЗаданийПрофиля" in e
                            for e in errors), errors)
        snap = base_snapshot()
        del snap["ПределЧислаЗаданийПрофиля"]
        ok, errors = admission(snap, base_passport())
        self.assertFalse(ok)
        self.assertTrue(any("ПределЧислаЗаданийПрофиля отсутствует" in e
                            for e in errors), errors)
        snap = base_snapshot()
        del snap["ОкноСекунд"]
        ok, errors = admission(snap, base_passport())
        self.assertFalse(ok)
        self.assertTrue(any("единое окно ступени обязательно" in e
                            for e in errors), errors)

    def test_admission_collects_errors_without_crashing_on_garbage(self):
        for bad in (None, "строка", 42, [], {"ЗапрошеноРаботников": "двое"}):
            with self.subTest(bad=repr(bad)):
                ok, errors = admission(bad, base_passport())
                self.assertFalse(ok)
                self.assertTrue(errors)

    def test_d1_real_guest_profiles_2_snapshot_fixture_is_admitted(self):
        # Регрессия D1: НАСТОЯЩИЙ снимок 04 на диске (guest-profiles/2)
        # обязан проходить допуск; снимок /1 отклоняется до ПланИзСнимка.
        snap = load_fixture("profiles-snapshot-posting.json")
        self.assertEqual(snap["ВерсияПрофилей"], "guest-profiles/2")
        ok, errors = admission(snap, base_passport())
        self.assertTrue(ok, errors)
        old = dict(snap)
        old["ВерсияПрофилей"] = "guest-profiles/1"
        ok, errors = admission(old, base_passport())
        self.assertFalse(ok)
        self.assertTrue(any("guest-profiles/2" in e for e in errors), errors)

    def test_d10_snapshot_available_and_planned_must_be_present(self):
        snap = base_snapshot()
        del snap["Доступно"]
        ok, errors = admission(snap, base_passport())
        self.assertFalse(ok)
        self.assertTrue(any("поле Доступно обязано быть Истина" in e
                            for e in errors), errors)
        snap = base_snapshot(Доступно=False)
        ok, errors = admission(snap, base_passport())
        self.assertFalse(ok)
        snap = base_snapshot()
        del snap["Шаги"][0]["ПлановоеЧислоНаблюдений"]
        ok, errors = admission(snap, base_passport())
        self.assertFalse(ok)
        self.assertTrue(any("ПлановоеЧислоНаблюдений шага обязательно" in e
                            for e in errors), errors)


# --------------------------------------------------------------------------
# Перекрытие: полное / частичное / пустое / очередь; дедлайн и очистка
# --------------------------------------------------------------------------

class Guest06OverlapTests(unittest.TestCase):

    def test_full_common_intersection_means_all_requested(self):
        windows = [
            {"НачалоИзмеренияUtcМс": 1000, "КонецИзмеренияUtcМс": 2000},
            {"НачалоИзмеренияUtcМс": 1100, "КонецИзмеренияUtcМс": 2100},
            {"НачалоИзмеренияUtcМс": 1200, "КонецИзмеренияUtcМс": 2200},
            {"НачалоИзмеренияUtcМс": 1300, "КонецИзмеренияUtcМс": 1900},
        ]
        ov = compute_overlap(windows, 4)
        self.assertTrue(ov["Доступно"])
        self.assertEqual(ov["ОдновременноРаботало"], 4)
        self.assertEqual(ov["МаксимумОдновременноПоОкнам"], 4)
        self.assertEqual(ov["НачалоПересеченияUtcМс"], 1300)   # max начал
        self.assertEqual(ov["КонецПересеченияUtcМс"], 1900)    # min концов
        self.assertEqual(ov["ДлительностьПересеченияМс"], 600)

    def test_partial_overlap_subgroup_max_is_separate_from_common_unknown(self):
        # D3: пустое ОБЩЕЕ пересечение → Неопределено (не 0 и не максимум=3)
        windows = [
            {"НачалоИзмеренияUtcМс": 0, "КонецИзмеренияUtcМс": 1000},
            {"НачалоИзмеренияUtcМс": 100, "КонецИзмеренияUtcМс": 1100},
            {"НачалоИзмеренияUtcМс": 200, "КонецИзмеренияUtcМс": 1200},
            {"НачалоИзмеренияUtcМс": 1300, "КонецИзмеренияUtcМс": 2000},
        ]
        ov = compute_overlap(windows, 4)
        self.assertTrue(ov["Доступно"])
        self.assertIsNone(ov["ОдновременноРаботало"])  # все четверо не подтверждены
        self.assertEqual(ov["МаксимумОдновременноПоОкнам"], 3)  # подгруппа из трёх
        joined = " ".join(ov["Ограничения"])
        self.assertIn("Общее пересечение всех окон пусто", joined)

    def test_empty_intersection_with_four_created_is_unknown_not_created_count(self):
        windows = [
            {"НачалоИзмеренияUtcМс": 0, "КонецИзмеренияUtcМс": 500},
            {"НачалоИзмеренияUtcМс": 600, "КонецИзмеренияUtcМс": 1100},
            {"НачалоИзмеренияUtcМс": 1200, "КонецИзмеренияUtcМс": 1700},
            {"НачалоИзмеренияUtcМс": 1800, "КонецИзмеренияUtcМс": 2300},
        ]
        ov = compute_overlap(windows, 4)
        self.assertIsNone(ov["ОдновременноРаботало"])  # D3: не 0, не 4, не 1
        self.assertEqual(ov["МаксимумОдновременноПоОкнам"], 1)
        self.assertIn("очередь", " ".join(ov["Ограничения"]))

    def test_touching_windows_do_not_overlap(self):
        windows = [
            {"НачалоИзмеренияUtcМс": 0, "КонецИзмеренияUtcМс": 1000},
            {"НачалоИзмеренияUtcМс": 1000, "КонецИзмеренияUtcМс": 2000},
        ]
        ov = compute_overlap(windows, 2)
        self.assertIsNone(ov["ОдновременноРаботало"])
        self.assertEqual(ov["МаксимумОдновременноПоОкнам"], 1)

    def test_missing_or_invalid_windows_are_unknown_not_created_count(self):
        windows = [
            {"НачалоИзмеренияUtcМс": 0, "КонецИзмеренияUtcМс": 1000},
            {"НачалоИзмеренияUtcМс": None, "КонецИзмеренияUtcМс": None},
            {"НачалоИзмеренияUtcМс": 500, "КонецИзмеренияUtcМс": 500},
            None,
        ]
        ov = compute_overlap(windows, 4)
        self.assertFalse(ov["Доступно"])
        self.assertIsNone(ov["ОдновременноРаботало"])  # неизвестно ≠ 0 и ≠ 4
        self.assertEqual(ov["МаксимумОдновременноПоОкнам"], 1)
        empty = compute_overlap([], 4)
        self.assertIsNone(empty["ОдновременноРаботало"])
        self.assertIsNone(empty["МаксимумОдновременноПоОкнам"])

    def test_d4_barrier_gate_not_reached_stops_before_measurement(self):
        self.assertEqual(barrier_gate(reached=True), "измерение")
        self.assertEqual(barrier_gate(reached=False),
                         "стоп-барьер-не-достигнут")
        self.assertEqual(barrier_gate(reached=False, deadline_hit=True),
                         "стоп-до-барьера")
        self.assertEqual(barrier_gate(reached=True, flag_hit=True),
                         "стоп-до-барьера")

    def test_d6_worker_admission_requires_coordinator_block(self):
        params = {
            "ИдентификаторПрогона": "RUN1",
            "ИдентификаторРаботника": "W1",
            "ДедлайнUtcМс": 9999,
        }
        ok, errors = worker_admission(params)  # без Допуск — отказ
        self.assertFalse(ok)
        self.assertTrue(any("структура допуска" in e for e in errors), errors)
        ok, errors = worker_admission(None)
        self.assertFalse(ok)
        good = dict(params)
        good["Допуск"] = {
            "ИдентификаторСнимка": "guest-posting|guest-profiles/2|fp",
            "ИдентификаторПрогона": "RUN1",
            "ИдентификаторРаботника": "W1",
            "ДедлайнUtcМс": 9999,
        }
        ok, errors = worker_admission(good)
        self.assertTrue(ok, errors)
        for mutate in (
                {"ИдентификаторПрогона": "OTHER"},
                {"ИдентификаторРаботника": "W2"},
                {"ДедлайнUtcМс": 1111},
                {"ИдентификаторСнимка": ""}):
            bad = dict(good)
            bad["Допуск"] = {**good["Допуск"], **mutate}
            with self.subTest(mutate=mutate):
                ok, errors = worker_admission(bad)
                self.assertFalse(ok, errors)

    def test_worker_stop_decision_deadline_and_flag(self):
        self.assertTrue(should_stop(2000, 2000)[0])
        self.assertTrue(should_stop(2001, 2000)[0])
        self.assertFalse(should_stop(1999, 2000)[0])
        stopped, reason = should_stop(100, 2000, flag=True)
        self.assertTrue(stopped)
        self.assertIn("флаг", reason)
        # флаг недоступен (None) — решает только дедлайн
        self.assertFalse(should_stop(100, 2000, flag=None)[0])
        # некорректный дедлайн не останавливает молча по ложной причине —
        # валидация работника такой случай запрещает до измерения (статика)

    def test_cleanup_only_own_prefix_and_idempotent(self):
        keys = [
            "BENCH06-RUN1-W1-001", "BENCH06-RUN1-W1-002",
            "BENCH06-RUN1-W12-001",           # чужой работник W12
            "BENCH06-RUN1-W2-001",            # чужой работник
            "BENCH06-OTHER-W1-001",           # чужой прогон
            "USER-DOC-123",                   # не наше — не трогаем
            "BENCH06-RUN1-W1",                # сам префикс без суффикса — не ключ
            42, None,                          # мусор — не удаляем
        ]
        first = cleanup_own(keys, "RUN1", "W1")
        self.assertEqual(first["Удалено"],
                         ["BENCH06-RUN1-W1-001", "BENCH06-RUN1-W1-002"])
        self.assertEqual(len(first["Осталось"]), 7)
        second = cleanup_own(first["Осталось"], "RUN1", "W1")
        self.assertEqual(second["Удалено"], [])  # идемпотентно
        # W1 не является префиксом W12
        self.assertFalse(is_own("BENCH06-RUN1-W12-001", data_prefix("RUN1", "W1")))
        # санитизация зеркалит BSL: пробелы/дефисы внутри частей → _
        self.assertEqual(data_prefix("RUN 1", "W-1"), "BENCH06-RUN_1-W_1")


# --------------------------------------------------------------------------
# Фикстуры состояний заданий
# --------------------------------------------------------------------------

class Guest06FixtureTests(unittest.TestCase):

    def test_fixture_set_is_complete_and_schema_consistent(self):
        names = {p.name for p in FIXTURES.glob("load-*.json")}
        self.assertEqual(names, EXPECTED_FIXTURES)
        for name in sorted(EXPECTED_FIXTURES):
            with self.subTest(fixture=name):
                fx = load_fixture(name)
                self.assertEqual(len(fx["Работники"]), fx["ЗапрошеноРаботников"])
                ids = [w["ИдентификаторРаботника"] for w in fx["Работники"]]
                self.assertEqual(len(set(ids)), len(ids))
                for w in fx["Работники"]:
                    prefix = data_prefix(fx["ИдентификаторПрогона"],
                                         w["ИдентификаторРаботника"])
                    for key in w["КлючиДанных"]:
                        self.assertTrue(is_own(key, prefix),
                                        f"{name}: чужой ключ {key}")
                    # состояние задания из известного набора этого черновика
                    self.assertIn(w["СостояниеЗадания"],
                                  {"Завершено", "Ошибка", "Отменено", "Активно"})

    def _check_overlap_expectation(self, fx):
        """Ожидание фикстуры сверяется независимым пересчётом по сырым окнам."""
        got = coordinator_finish(fx)
        exp = fx["Ожидание"]
        base = fx["БазаUtcМс"]
        ov = got["Перекрытие"]
        if "ОдновременноРаботало" in exp:
            self.assertEqual(ov["ОдновременноРаботало"],
                             exp["ОдновременноРаботало"], fx["Сценарий"])
        if "МаксимумОдновременноПоОкнам" in exp:
            self.assertEqual(ov["МаксимумОдновременноПоОкнам"],
                             exp["МаксимумОдновременноПоОкнам"], fx["Сценарий"])
        if "НачалоПересеченияСмещениеМс" in exp:
            self.assertEqual(ov["НачалоПересеченияUtcМс"] - base,
                             exp["НачалоПересеченияСмещениеМс"], fx["Сценарий"])
            self.assertEqual(ov["КонецПересеченияUtcМс"] - base,
                             exp["КонецПересеченияСмещениеМс"], fx["Сценарий"])
            self.assertEqual(ov["ДлительностьПересеченияМс"],
                             exp["ДлительностьПересеченияМс"], fx["Сценарий"])
        if "ОшибокРаботников" in exp:
            self.assertEqual(got["ОшибкиРаботников"], exp["ОшибокРаботников"],
                             fx["Сценарий"])
        if "АктивныхПослеЛимита" in exp:
            self.assertEqual(got["АктивныхПослеЛимита"],
                             exp["АктивныхПослеЛимита"], fx["Сценарий"])
        if "РанняяОшибкаДоБарьера" in exp:
            self.assertEqual(got["РанняяОшибкаДоБарьера"],
                             exp["РанняяОшибкаДоБарьера"], fx["Сценарий"])
        if "ТекстОчисткиСерииНепуст" in exp:
            self.assertEqual(bool(got["ТекстОчисткиСерии"]),
                             exp["ТекстОчисткиСерииНепуст"], fx["Сценарий"])
        if "СтатусСтупени" in exp:
            self.assertEqual(got["СтатусСтупени"], exp["СтатусСтупени"],
                             fx["Сценарий"])
        self.assertEqual(got["СтупеньУспешна"], exp["СтупеньУспешна"],
                         fx["Сценарий"])
        return got

    def test_fixture_full_overlap_all_simultaneous(self):
        got = self._check_overlap_expectation(load_fixture("load-overlap-full.json"))
        self.assertTrue(got["Перекрытие"]["ПересечениеНеПусто"])
        self.assertEqual(got["ОстатокСобственныхКлючей"], 0)

    def test_fixture_partial_no_common_but_subgroup_of_three(self):
        got = self._check_overlap_expectation(
            load_fixture("load-overlap-partial.json"))
        self.assertFalse(got["Перекрытие"]["ПересечениеНеПусто"])
        self.assertFalse(got["СтупеньУспешна"])
        # D2: частичное пересечение — статус именно ПерекрытиеНеПодтверждено
        self.assertEqual(got["СтатусСтупени"], "ПерекрытиеНеПодтверждено")

    def test_fixture_queue_stretched_start_is_not_parallelism(self):
        fx = load_fixture("load-overlap-empty-queue.json")
        got = self._check_overlap_expectation(fx)
        submissions = [w["ПостановкаНачалоUtcМс"] for w in fx["Работники"]]
        starts = [w["НачалоРаботыUtcМс"] for w in fx["Работники"]]
        self.assertLessEqual(max(submissions) - min(submissions), 300)
        self.assertEqual(max(starts) - min(starts),
                         fx["Ожидание"]["РастяжениеСтартовМс"])
        self.assertIsNone(got["Перекрытие"]["ОдновременноРаботало"])  # D3
        self.assertIn("очередь", " ".join(got["Перекрытие"]["Ограничения"]))

    def test_fixture_one_worker_error_step_not_successful_others_finish(self):
        fx = load_fixture("load-error-one.json")
        got = self._check_overlap_expectation(fx)
        self.assertEqual(got["ОшибкиРаботников"], ["W2"])
        self.assertFalse(got["СтупеньУспешна"])
        by_id = {w["ИдентификаторРаботника"]: w for w in fx["Работники"]}
        error_end = by_id["W2"]["КонецИзмеренияUtcМс"]
        for wid in ("W1", "W3", "W4"):
            # остальные довели окно после момента ошибки W2 (правило)
            self.assertGreater(by_id[wid]["КонецИзмеренияUtcМс"], error_end, wid)
            self.assertEqual(by_id[wid]["СостояниеЗадания"], "Завершено", wid)
        # ошибка одного — в ступень ошибкой, а не в успешные наблюдения:
        bad = [o for o in by_id["W2"]["Наблюдения"]
               if o["Фаза"] == "Измерение" and not _obs_is_success(o)]
        self.assertEqual(len(bad), 1)
        self.assertIsNone(bad[0]["ДлительностьМс"])

    def test_fixture_error_before_barrier_early_poll_cancels_rest(self):
        # D5: ошибка задания до барьера (опрос) — остальные отменены до
        # измерения, окон нет, статус именно ОшибкаЗаданияДоБарьера.
        fx = load_fixture("load-error-before-barrier.json")
        got = self._check_overlap_expectation(fx)
        self.assertTrue(got["РанняяОшибкаДоБарьера"])
        self.assertEqual(got["СтатусСтупени"], "ОшибкаЗаданияДоБарьера")
        self.assertEqual(got["АктивныхПослеЛимита"], 0)
        for w in fx["Работники"]:
            self.assertIsNone(w["НачалоИзмеренияUtcМс"], w["ИдентификаторРаботника"])

    def test_fixture_cleanup_unavailable_with_keys_fails_step(self):
        # D8: полное пересечение, но живая очистка недоступна при попытке
        # с ключами → ТекстОчисткиСерии непуст, статус ОшибкаОчистки.
        fx = load_fixture("load-cleanup-unavailable.json")
        got = self._check_overlap_expectation(fx)
        self.assertTrue(got["ТекстОчисткиСерии"])
        self.assertEqual(got["СтатусСтупени"], "ОшибкаОчистки")
        self.assertFalse(got["СтупеньУспешна"])
        # ветка без попытки очистки (ключей 0): только ограничение, ступень
        # зеркально успешна при полном пересечении
        import copy as _copy
        fx0 = _copy.deepcopy(fx)
        for w in fx0["Работники"]:
            w["Очистка"]["ЧислоКлючейПопыткиОчистки"] = 0
        got0 = coordinator_finish(fx0)
        self.assertEqual(got0["ТекстОчисткиСерии"], "")
        self.assertEqual(got0["СтатусСтупени"], "Выполнена")

    def test_fixture_cleanup_error_unmasked_step_fails(self):
        # Немаскированная ветка Очистка.Ошибка (Исполнитель:1011-1020):
        # активных после лимита нет, живая очистка доступна, но у W1
        # Очистка.Ошибка непуста и Осталось=1. Зеркало обязано дать
        # ОшибкаОчистки с дословной склейкой BSL — не ложную «Выполнена».
        fx = load_fixture("load-cleanup-error.json")
        w1 = fx["Работники"][0]
        self.assertEqual(w1["ИдентификаторРаботника"], "W1")
        self.assertIs(w1["Очистка"]["ЖиваяОчисткаДоступна"], True)
        self.assertNotEqual(w1["Очистка"]["Ошибка"], "")
        self.assertEqual(w1["Очистка"]["ОсталосьСобственныхКлючей"], 1)
        got = self._check_overlap_expectation(fx)
        self.assertEqual(got["АктивныхПослеЛимита"], 0)
        self.assertEqual(got["ОшибкиРаботников"], [])
        self.assertEqual(got["СтатусСтупени"], "ОшибкаОчистки")
        self.assertFalse(got["СтупеньУспешна"])
        self.assertEqual(
            got["ТекстОчисткиСерии"],
            f"работник {w1['НомерРаботника']}: {w1['Очистка']['Ошибка']}")
        # Приоритет активных сохранён: та же фикстура с активными после
        # лимита даёт НеОстановленыПослеЛимита раньше ветки очистки
        # (каскад Исполнителя; leaked-фикстура приёмки — тот же приоритет).
        import copy as _copy2
        fx_active = _copy2.deepcopy(fx)
        fx_active["СостоянияПослеЛимита"] = ["Активно"] + [
            "Завершено"] * (len(fx_active["Работники"]) - 1)
        got_active = coordinator_finish(fx_active)
        self.assertEqual(got_active["СтатусСтупени"],
                         "НеОстановленыПослеЛимита")
        self.assertFalse(got_active["СтупеньУспешна"])
        self.assertEqual(got_active["ТекстОчисткиСерии"],
                         got["ТекстОчисткиСерии"])

    def test_fixture_cancel_no_active_left_and_cleanup_idempotent(self):
        fx = load_fixture("load-cancel.json")
        got = self._check_overlap_expectation(fx)
        self.assertEqual(got["АктивныхПослеЛимита"], 0)
        self.assertEqual(got["ОстатокСобственныхКлючей"], 0)
        self.assertEqual(got["ПовторнаяОчисткаУдаляет"], 0)
        # окон у W3/W4 нет → одновременность неизвестна, но максимум по
        # двум валидным окнам виден отдельно
        self.assertIsNone(got["Перекрытие"]["ОдновременноРаботало"])
        self.assertFalse(got["Перекрытие"]["Доступно"])

    def test_fixture_lost_coordinator_workers_deadline_and_self_cleanup(self):
        fx = load_fixture("load-coordinator-lost.json")
        self.assertTrue(fx["КоординаторПотерянПослеПостановки"])
        deadline = fx["ДедлайнUtcМс"]
        by_deadline = []
        for w in fx["Работники"]:
            # каждый работник уложился в собственный дедлайн сам
            self.assertLessEqual(w["КонецИзмеренияUtcМс"], deadline,
                                 w["ИдентификаторРаботника"])
            # очистка только своих ключей, повторная удаляет ноль
            first = cleanup_own(w["КлючиДанных"], fx["ИдентификаторПрогона"],
                                w["ИдентификаторРаботника"])
            self.assertEqual(own_residue(first["Осталось"],
                                         fx["ИдентификаторПрогона"],
                                         w["ИдентификаторРаботника"]), [])
            second = cleanup_own(first["Осталось"], fx["ИдентификаторПрогона"],
                                 w["ИдентификаторРаботника"])
            self.assertEqual(second["Удалено"], [])
            if any("Тайм" in str(o.get("Статус") or "")
                   for o in w["Наблюдения"]):
                by_deadline.append(w["ИдентификаторРаботника"])
        self.assertEqual(by_deadline, fx["Ожидание"]["РаботникиПоДедлайну"])
        active_after = sum(1 for s in fx["СостоянияПослеЛимита"] if s == "Активно")
        self.assertEqual(active_after, fx["Ожидание"]["АктивныхПослеДедлайна"])
        self.assertFalse(fx["Ожидание"]["СтупеньУспешна"])


# --------------------------------------------------------------------------
# Статика BSL: барьер/окна/постановка/допуск/операции и живая очистка
# --------------------------------------------------------------------------

class Guest06StaticBslTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.coord = COORD_BSL.read_text(encoding="utf-8")
        cls.worker = WORKER_BSL.read_text(encoding="utf-8")

    def test_versions_and_exports_present(self):
        self.assertIn('Возврат "guest/1"', self.coord)
        self.assertIn('Возврат "guest/1"', self.worker)
        self.assertIn('Возврат "guest-load/1"', self.coord)
        for marker in ("Функция ПроверитьДопускЗапуска",
                       "Функция РассчитатьПерекрытиеОкон",
                       "Функция ЗапуститьСтупень",
                       "Функция ОстановитьСтупень",
                       "Функция ПроверитьОтсутствиеРаботающихЗаданий",
                       "Функция ОчиститьТолькоСобственныеДанные",
                       "Функция ПрефиксДанныхПрогона"):
            self.assertIn(marker, self.coord)
        for marker in ("Функция ВыполнитьРаботуНагрузки",
                       "Процедура ВыполнитьФоновуюРаботу",
                       "Функция ВыполнитьПовторИзмерения",
                       "Функция СледуетОстановиться",
                       "Функция ПроверитьФлагОстановки",
                       "Функция ПроверитьДопускРаботника",
                       "Функция ОчиститьТолькоСобственныеДанные",
                       "Функция ПроверитьОстатокСвоихДанныхПоСпискуКлючей"):
            self.assertIn(marker, self.worker)
        # D1: актуальный снимок — guest-profiles/2; /1 нигде не принимается
        self.assertIn('"guest-profiles/2"', self.coord)
        self.assertNotIn('"guest-profiles/1"', self.coord)
        self.assertNotIn('"guest-profiles/1"', self.worker)
        # D7: нового регистра флагов не предлагается
        self.assertNotIn("БенчмаркФлагиЗапускаНагрузки", self.coord)
        self.assertNotIn("БенчмаркФлагиЗапускаНагрузки", self.worker)

    def test_core_helpers_delegated_no_local_copies(self):
        # simplify-миграция: тела ПолеСтруктуры/ЭтоЧисло/ЭтоЦелоеЧисло/
        # НормализоватьРежимИБ/ОбъединитьСтроки живут только в
        # БенчмаркЯдро; локальных копий в координаторе и работнике быть не
        # должно, каждый прежний вызов обязан делегировать в Ядро.
        # Делегаты работника в Исполнитель (Префикс/Ключ/ЭтоСобственные/
        # Очистить) миграцией не трогаются и обязаны остаться.
        coord_counts = (("ЗначениеПоляСтруктуры", 65), ("ЭтоЧисло", 10),
                        ("ЭтоЦелоеЧисло", 12), ("НормализоватьРежимИБ", 2),
                        ("ОбъединитьСтроки", 7))
        # 2026-12-14 (операции 06): +11 ЗначениеПоляСтруктуры (идентификаторы/
        # объём в повторе, объём в помощнике, контрольная сумма в наблюдении,
        # поля живой очистки), +1 ЭтоЧисло (объём), +3 ЭтоЦелоеЧисло (повторы/
        # объём), +1 ОбъединитьСтроки (ошибки живого удаления).
        worker_counts = (("ЗначениеПоляСтруктуры", 48), ("ЭтоЧисло", 14),
                         ("ЭтоЦелоеЧисло", 6), ("ОбъединитьСтроки", 4))
        for src, counts in ((self.coord, coord_counts),
                            (self.worker, worker_counts)):
            for marker in ("Функция ПолеСтруктуры(", "Функция ЭтоЧисло(",
                           "Функция ЭтоЦелоеЧисло(",
                           "Функция ОбъединитьСтроки("):
                self.assertNotIn(marker, src, marker)
            for fn, expected in counts:
                self.assertEqual(src.count(f"БенчмаркЯдро.{fn}("), expected, fn)
            for bare in ("ПолеСтруктуры", "ЭтоЧисло", "ЭтоЦелоеЧисло",
                         "ОбъединитьСтроки", "НормализоватьРежимИБ"):
                self.assertIsNone(
                    re.search(r"(?<![\w.])" + bare + r"\s*\(", src), bare)
        self.assertNotIn("Функция НормализоватьРежимИБ(", self.coord)
        # прежние места вызовов НормализоватьРежимИБ — теперь делегация в Ядро
        self.assertIn("БенчмаркЯдро.НормализоватьРежимИБ("
                      "БенчмаркЯдро.ЗначениеПоляСтруктуры("
                      'ПаспортСтруктура, "РежимИБ"))', self.coord)
        self.assertIn("БенчмаркЯдро.НормализоватьРежимИБ("
                      "БенчмаркЯдро.ОпределитьРежимИБ())", self.coord)
        # simplify-делегаты работника в Исполнитель не сломаны
        for marker in ("БенчмаркИсполнительНагрузки.ПрефиксДанныхПрогона(",
                       "БенчмаркИсполнительНагрузки.СформироватьКлючДанных(",
                       "БенчмаркИсполнительНагрузки.ЭтоСобственныеДанные(",
                       "БенчмаркИсполнительНагрузки."
                       "ОчиститьТолькоСобственныеДанные("):
            self.assertIn(marker, self.worker, marker)

    def test_admission_static_heavy_requires_both_independent_checks(self):
        seg = segment(self.coord, "Функция ПроверитьДопускЗапуска",
                      "Функция РассчитатьПерекрытиеОкон")
        for marker in ("РежимТяжёлый", "ПодтвержденаИзолированнаяТестоваяИБ",
                       "Клиент-серверный", "паспорт среды 01 не передан",
                       "Файловая ИБ: параллельные фоновые задания",
                       "ПределЧислаЗаданийПрофиля отсутствует",
                       "GUEST-FAST-SINGLE", "ФоновыеЗадания",
                       "guest-profiles/2", "ПлановоеЧислоНаблюдений",
                       "поле Доступно обязано быть Истина",
                       "ПлановоеЧислоНаблюдений шага обязательно"):
            self.assertIn(marker, seg, marker)
        # boolean снимка один запуск не разрешает: обе проверки в одном сегменте
        self.assertLess(seg.index("ПодтвержденаИзолированнаяТестоваяИБ"),
                        seg.index("Клиент-серверный") + len(seg))

    def test_overlap_static_uses_max_start_min_end_and_never_created(self):
        seg = segment(self.coord, "Функция РассчитатьПерекрытиеОкон",
                      "Функция ПрефиксДанныхПрогона")
        for marker in ("МаксНачало", "МинКонец", "МаксимумОдновременноПоОкнам",
                       'Вставить("ОдновременноРаботало", Неопределено)'):
            self.assertIn(marker, seg, marker)
        # D3: пустое общее пересечение — Неопределено, а не 0
        self.assertNotIn('Вставить("ОдновременноРаботало", 0)', seg)
        launch = segment(self.coord, "Функция ЗапуститьСтупень",
                         "Функция ОстановитьСтупень")
        # в живом пути ОдновременноРаботало: либо честное Неопределено
        # до расчёта, либо значение из перекрытия окон — и ничего иного
        lines = [ln for ln in launch.splitlines()
                 if 'Вставить("ОдновременноРаботало"' in ln]
        self.assertEqual(len(lines), 2)
        for ln in lines:
            self.assertTrue("Неопределено" in ln
                            or "Перекрытие.ОдновременноРаботало" in ln, ln)
        self.assertIn("Перекрытие.ОдновременноРаботало", launch)
        self.assertIsNone(re.search(
            r'ОдновременноРаботало"\s*,\s*[^)\n]*СозданоЗаданий', launch))

    def test_launch_static_submission_limit_barrier_and_stats_handoff(self):
        seg = segment(self.coord, "Функция ЗапуститьСтупень",
                      "Функция ОстановитьСтупень")
        for marker in ("ФоновыеЗадания.Выполнить(",
                       "БенчмаркРаботникНагрузки.ВыполнитьФоновуюРаботу",
                       "МоментБарьераUtcМс", "ДедлайнUtcМс",
                       "БенчмаркПрофилиНагрузки.ПланИзСнимка",
                       "БенчмаркЯдро.ОпределитьРежимИБ",
                       "БенчмаркСтатистикаНагрузки.РассчитатьСтупень",
                       "РассчитатьПерекрытиеОкон(",
                       "ПределЗаданий", "ОшибкаПостановки",
                       "РаботающихЗаданийПослеЛимита",
                       "ОдиночныйПутьНеСоздаётФоновыхЗаданий",
                       # D6/D7/D5/D8/D2 в живом пути координатора
                       'Вставить("Допуск"', "ИдентификаторСнимка",
                       "СброситьФлагОстановкиПрогона",
                       "ДождатьсяЗаписейЗаданий(ЗаписиЗаданий, ДедлайнМс, МоментБарьераМс)",
                       "ОшибкаЗаданияДоБарьера", "ОшибкаОчистки",
                       "ЧислоКлючейПопыткиОчистки",
                       "Перекрытие.ПересечениеНеПусто",
                       "Перекрытие.ОдновременноРаботало = ЗапрошеноРаботников",
                       "Перекрытие.ЧислоВалидныхОкон = ЗапрошеноРаботников",
                       'Вставить("Выполнена", СтатусСтупени = "Выполнена")'):
            self.assertIn(marker, seg, marker)

    def test_worker_phases_order_measurement_outside_prep_and_cleanup(self):
        # D9: шапка работника называет фактический порядок кода
        self.assertIn("подготовка → прогрев (Фаза=Прогрев) → ожидание барьера",
                      self.worker[:3000])
        main = segment(self.worker, "Функция ВыполнитьРаботуНагрузки",
                       "Процедура ВыполнитьФоновуюРаботу")

        def phase_assign(text, field):
            # только настоящие присвоения метки «сейчас» (не инициализацию
            # полей Неопределено в начале результата)
            m = re.search(r'Вставить\("' + re.escape(field)
                          + r'"[^)]*ТекущаяУниверсальнаяДатаВМиллисекундах',
                          text, re.S)
            self.assertIsNotNone(m, field)
            return m.start()

        i_prep = phase_assign(main, "НачалоПодготовкиUtcМс")
        i_prep_end = phase_assign(main, "КонецПодготовкиUtcМс")
        i_barrier = main.index("ОжиданиеБарьера(")
        # D9: окно измерения открывается началом ПЕРВОГО выполненного
        # повтора — присвоение НачалоИзмерения стоит ПОСЛЕ вызова повтора
        # внутри цикла измерения и только под ОкноИзмеренияНачато.
        i_repeat = main.index("ПовторИзмерения = ВыполнитьПовторИзмерения(")
        i_meas_start = main.index('Вставить("НачалоИзмеренияUtcМс"', i_repeat)
        i_meas_end = phase_assign(main, "КонецИзмеренияUtcМс")
        # последняя очистка в главной функции — после конца измерения
        # (ранние вызовы очистки на путях ошибок барьера/прогрева — отдельно)
        i_cleanup = main.rindex("ВыполнитьОчисткуРезультата(Результат,")
        self.assertLess(i_prep, i_prep_end)
        self.assertLess(i_prep_end, i_barrier)
        self.assertLess(i_barrier, i_repeat)
        self.assertLess(i_repeat, i_meas_start)
        self.assertLess(i_meas_start, i_meas_end)
        self.assertLess(i_meas_end, i_cleanup)
        self.assertIn("ОкноИзмеренияНачато", main)
        # внутри цикла измерения: повторы, проверки остановки, окно — без очистки
        meas = main[i_repeat:i_meas_end]
        self.assertIn("СледуетОстановиться(", main[main.index(
            "Для НомерПовтора = 1 По ЧислоПовторов Цикл"):i_meas_end])
        self.assertNotIn("НачалоОчисткиUtcМс", meas)
        # до измерения: подготовка, прогрев (Фаза=Прогрев) и барьер раздельно
        before = main[i_prep_end:i_repeat]
        self.assertIn('"Прогрев"', before)
        self.assertIn("ОжиданиеБарьера(", before)
        # D4: ветка «барьер не достигнут» — до цикла измерения, с очисткой
        # и возвратом; D9: остановка до барьера — фаза «ДоБарьера»
        i_not_reached = main.index("Не Ожидание.Достигнут")
        self.assertLess(i_barrier, i_not_reached)
        self.assertLess(i_not_reached, i_repeat)
        self.assertIn('"ДоБарьера"', main[i_barrier:i_repeat])
        # очистка в помощнике: начало раньше конца, число ключей попытки (D8)
        helper = segment(self.worker, "Процедура ВыполнитьОчисткуРезультата",
                         "Функция УдалитьСобственныеЗаписиИзИБ")
        self.assertLess(phase_assign(helper, "НачалоОчисткиUtcМс"),
                        phase_assign(helper, "КонецОчисткиUtcМс"))
        self.assertIn("ОчиститьТолькоСобственныеДанные(", helper)
        self.assertIn("ЧислоКлючейПопыткиОчистки", helper)

    def test_d6_worker_guard_before_phases_and_d7_existing_flag_register(self):
        main = segment(self.worker, "Функция ВыполнитьРаботуНагрузки",
                       "Процедура ВыполнитьФоновуюРаботу")
        i_guard = main.index("ПроверитьДопускРаботника(ПараметрыРаботы)")
        i_prep = main.index('Вставить("НачалоПодготовкиUtcМс"',
                            main.index("ФАЗА ПОДГОТОВКИ"))
        self.assertLess(i_guard, i_prep)
        self.assertIn("Отказ допуска работника", main)
        # D7: чтение флага — существующая функция хранилища по регистру
        # ФлагиОстановкиПрогонов; метаданного поиска нового регистра нет
        flag_fn = segment(self.worker, "Функция ПроверитьФлагОстановки",
                          "Функция ПроверитьДопускРаботника")
        self.assertIn("БенчмаркХранилищеПрогонов.НуженОстановПрогона(", flag_fn)
        self.assertIn("ФлагиОстановкиПрогонов", flag_fn)
        self.assertNotIn("НайтиПоИмени", flag_fn)

    def test_d5_early_polling_before_barrier_in_coordinator_wait(self):
        wait = segment(self.coord, "Функция ДождатьсяЗаписейЗаданий",
                       "Функция НормализоватьСписокЗаданий")
        for marker in ("РанняяОшибкаДоБарьера", "ОшибкаДоБарьера",
                       "МоментБарьераМс", '"ШИБ"'):
            self.assertIn(marker, wait, marker)
        # отмена общей веткой после опроса (не только тайм-аут)
        self.assertIn("Результат.Таймаут ИЛИ Результат.РанняяОшибкаДоБарьера",
                      wait)

    def test_worker_deadline_flag_and_supported_operations_execute(self):
        main = segment(self.worker, "Функция ВыполнитьРаботуНагрузки",
                       "Процедура ВыполнитьФоновуюРаботу")
        self.assertIn("ДедлайнUtcМс работника не задан", main)
        self.assertIn("МоментБарьераUtcМс обязателен", main)
        self.assertIn("ФлагиОстановкиПрогонов", self.worker)
        self.assertIn("ПроверитьФлагОстановки(", main)
        self.assertIn("СледуетОстановиться(", main)
        repeat = segment(self.worker, "Функция ВыполнитьПовторИзмерения",
                         "Функция ВыполнитьРаботуНагрузки")
        # Заглушки больше нет ни в одной ветке модуля (приёмка 14.12):
        # поддерживаемая операция реально исполняется и возвращает
        # измеренную длительность с контрольной суммой.
        self.assertNotIn("Исполнитель операции шага не подключён", self.worker)
        self.assertNotIn("черновик 06 оставляет здесь честный отказ",
                         self.worker)
        for marker in ('"026"', '"DB_POINT"', '"TX_SPLIT_COMMIT"',
                       '"TX_BATCH_COMMIT"',
                       "до доказательства очистки на живом хранилище",
                       "Неподдерживаемый код операции",
                       'Вставить("Статус", "ОК")',
                       'Вставить("КонтрольнаяСумма", КонтрольнаяСумма)',
                       'Вставить("ДлительностьМс", ДлительностьМс)',
                       # неуспех/неизвестный код — без длительности и суммы
                       'Вставить("ДлительностьМс", Неопределено)',
                       'Вставить("КонтрольнаяСумма", Неопределено)'):
            self.assertIn(marker, repeat, marker)
        # 026: объём из фактических полей той же формулой, что подготовка;
        # таймер только вокруг вычисления цепочки.
        self.assertIn("ЧислоКлючейПоПараметрам(ПараметрыРаботы)", repeat)
        self.assertIn("СидПоКлючам(", repeat)
        i_begin = repeat.index(
            "НачалоВычисленияМс = ТекущаяУниверсальнаяДатаВМиллисекундах()")
        i_loop = repeat.index("Для ИндексИтерации = 1 По ЧислоИтераций Цикл")
        i_dur = repeat.index("- НачалоВычисленияМс;")
        self.assertLess(i_begin, i_loop)
        self.assertLess(i_loop, i_dur)
        vol = segment(self.worker, "Функция ЧислоКлючейПоПараметрам",
                      "Функция СидПоКлючам")
        self.assertIn('"ОбъёмДанныхЗаписей"', vol)
        self.assertIn('"ЧислоПовторов"', vol)
        seed = segment(self.worker, "Функция СидПоКлючам",
                       "Функция СоздатьСобственныеЗаписиDB_POINT")
        self.assertIn("СформироватьКлючДанных(", seed)
        # DB_POINT: таймер открывается до точечного чтения собственной записи
        i_read = repeat.index("НачалоЧтенияМс = ТекущаяУниверсальнаяДатаВМиллисекундах()")
        i_point = repeat.index("Справочники.Товары.НайтиПоНаименованию(")
        i_read_end = repeat.index("КонецЧтенияМс = ТекущаяУниверсальнаяДатаВМиллисекундах()")
        self.assertLess(i_read, i_point)
        self.assertLess(i_point, i_read_end)
        self.assertIn("НаименованиеПрочтено <> КлючДанных", repeat)
        # Python-зеркало: формула объёма 026 и детерминизм контрольной суммы.
        self.assertEqual(keys_count(0, 7), 7)
        self.assertEqual(keys_count(50, 7), 50)
        self.assertEqual(keys_count(None, 3), 3)
        self.assertEqual(keys_count(0, 0), 0)
        self.assertEqual(operation_026_iterations(7), 300000)
        self.assertEqual(operation_026_iterations(500), 1000000)
        self.assertEqual(operation_026_iterations(100000), 5000000)
        sum1 = operation_026_checksum("RUN06-LIVE026", "W1", 1, 7)
        sum1_again = operation_026_checksum("RUN06-LIVE026", "W1", 1, 7)
        sum2 = operation_026_checksum("RUN06-LIVE026", "W1", 2, 7)
        self.assertEqual(sum1, sum1_again)
        self.assertNotEqual(sum1, sum2)
        self.assertGreater(sum1, 0)

    def test_worker_dbpoint_preparation_and_live_cleanup_only_own(self):
        main = segment(self.worker, "Функция ВыполнитьРаботуНагрузки",
                       "Процедура ВыполнитьФоновуюРаботу")
        # Подготовка DB_POINT — внутри фазы подготовки (после ключей,
        # до конца подготовки и барьера), т.е. вне измерения.
        i_keys = main.index('Вставить("КлючиДанныхСобственные"')
        i_create = main.index("СоздатьСобственныеЗаписиDB_POINT(")
        i_prep_end = main.index('Вставить("КонецПодготовкиUtcМс"', i_create)
        i_barrier = main.index("ОжиданиеБарьера(")
        self.assertLess(i_keys, i_create)
        self.assertLess(i_create, i_prep_end)
        self.assertLess(i_prep_end, i_barrier)
        # Создание: Товары по точному Наименованию-ключу, идемпотентно,
        # без усечения > 100 и без присвоения Кода ключом.
        create = segment(self.worker,
                         "Функция СоздатьСобственныеЗаписиDB_POINT",
                         "#КонецОбласти")
        for marker in ("Справочники.Товары.НайтиПоНаименованию(КлючДанных)",
                       "Справочники.Товары.СоздатьЭлемент()",
                       "ОбъектЗаписи.Наименование = КлючДанных;",
                       "СтрДлина(КлючДанных) > 100",
                       "ЧислоУжеБыло"):
            self.assertIn(marker, create, marker)
        self.assertNotIn("ОбъектЗаписи.Код = ", create)
        # Живое удаление: поиск по точному наименованию, повторная точная
        # проверка, префикс-фильтр, счётчики и остаток.
        dele = segment(self.worker, "Функция УдалитьСобственныеЗаписиИзИБ",
                       "Функция ЧислоКлючейПоПараметрам")
        for marker in ("Справочник.Товары КАК Спр",
                       "Спр.Наименование В (&Наименования)",
                       "ИмяЗаписи = Строка(ОбъектЗаписи.Наименование);",
                       "СвоиКлючи.Найти(ИмяЗаписи) <> Неопределено",
                       "ОбъектЗаписи.Удалить();",
                       "ЭтоСобственныеДанные(КлючКандидат, ПрефиксПроверки)",
                       'Вставить("ЧислоУдалено", ЧислоУдалено)',
                       'Вставить("ЧислоПопыткаУдалить", СвоиКлючи.Количество())',
                       'Вставить("Осталось", ОсталосьКлючей.Количество())',
                       'Вставить("ОсталосьКлючей", ОсталосьКлючей)'):
            self.assertIn(marker, dele, marker)
        # Старая честная недоступность не должна вернуться ни текстом,
        # ни возвращаемым Доступно=Ложь из живого удаления.
        self.assertNotIn("Живая очистка ИБ недоступна", self.worker)
        self.assertNotIn(
            "регистр тестовых данных нагрузки не зарегистрирован", self.worker)
        self.assertIn('Вставить("Доступно", Истина)', dele)
        # Очистка результата: префикс проброшен, живая доступность и ошибка
        # удаления честно попадают в результат очистки (D8-стык координатора).
        helper = segment(self.worker, "Процедура ВыполнитьОчисткуРезультата",
                         "Функция УдалитьСобственныеЗаписиИзИБ")
        for marker in ("УдалитьСобственныеЗаписиИзИБ(Фильтр.Удалено, Фильтр.Префикс)",
                       'Вставить("ЖиваяОчисткаДоступна", ЖиваяОчистка.Доступно)',
                       'Вставить("Ошибка",',
                       '"ЧислоУдаленоЗаписейИзИБ"',
                       '"ОсталосьСобственныхКлючей"'):
            self.assertIn(marker, helper, marker)
        # Python-зеркало живого удаления: свои (включая дубли) удалены,
        # чужие (пользовательская запись и другой работник W12) целы,
        # повторная очистка отсутствующих идемпотентна, совпадение без
        # учёта регистра без точного равенства не удаляется.
        prefix = data_prefix("RUN06X", "W1")
        own1, own2 = prefix + "-001", prefix + "-002"
        foreign = data_prefix("RUN06X", "W12") + "-001"
        records = {own1: 1, own2: 2, "USER-DOC-001": 1, foreign: 1}
        live = live_cleanup(records, [own1, own2, "USER-DOC-001", foreign],
                            prefix)
        self.assertEqual(live["ЧислоПопыткаУдалить"], 2)
        self.assertEqual(live["ЧислоУдалено"], 3)
        self.assertEqual(live["Осталось"], [])
        self.assertEqual(live["Ошибка"], "")
        self.assertEqual(live["ЗаписиПосле"],
                         {"USER-DOC-001": 1, foreign: 1})
        again = live_cleanup(live["ЗаписиПосле"], [own1, own2], prefix)
        self.assertEqual(again["ЧислоУдалено"], 0)
        self.assertEqual(again["Осталось"], [])
        self.assertEqual(again["Ошибка"], "")
        case_only = live_cleanup({own1.lower(): 1}, [own1], prefix)
        self.assertEqual(case_only["ЧислоУдалено"], 0)
        self.assertEqual(case_only["Осталось"], [own1])
        self.assertNotEqual(case_only["Ошибка"], "")

    def test_no_user_documents_and_only_own_prefix_discipline(self):
        for src in (self.coord, self.worker):
            self.assertNotIn("Документы.", src)
            self.assertIn("ЭтоСобственныеДанные(", src)
        # Координатор справочники не трогает вообще. Работник — только
        # Товары и только тремя точками механизма DB_POINT/очистки
        # (подготовка, точечное чтение, живое удаление): каждое
        # «Справочники.» обязано быть «Справочники.Товары.».
        self.assertNotIn("Справочники.", self.coord)
        self.assertEqual(self.worker.count("Справочники."),
                         self.worker.count("Справочники.Товары."))
        self.assertGreater(self.worker.count("Справочники.Товары."), 0)
        # Simplify: канонический литерал префикса — в координаторе;
        # работник делегирует ему. Единственное исключение — структурная
        # запасная проверка «BENCH06-» внутри живого удаления без явного
        # префикса (основной путь всегда получает Фильтр.Префикс).
        self.assertIn('"BENCH06-"', self.coord)
        self.assertIn("БенчмаркИсполнительНагрузки.ПрефиксДанныхПрогона(", self.worker)
        self.assertEqual(self.worker.count('"BENCH06-"'), 1)
        dele = segment(self.worker, "Функция УдалитьСобственныеЗаписиИзИБ",
                       "Функция ЧислоКлючейПоПараметрам")
        self.assertEqual(dele.count('"BENCH06-"'), 1)

    def test_no_bare_ZapisZadanie_token(self):
        # Регрессия validate-11qa (а): голый токен ЗаписьЗадание (без «я»)
        # в цикле по ЗаписьЗадания — переменная не определена, живой запуск
        # падал бы в этом месте.
        self.assertIsNone(re.search(r"ЗаписьЗадание(?![а-яА-Я0-9_])",
                                    self.coord))
        self.assertIn("Для Каждого ЗаписьЗадания Из ЗаписиЗаданий Цикл",
                      self.coord)

    def test_bsl_balanced_structure(self):
        for name, src in (("coordinator", self.coord), ("worker", self.worker)):
            with self.subTest(module=name):
                self.assertEqual(src.count("#Область"), src.count("#КонецОбласти"))
                starts = re.findall(r"^\s*(?:Функция|Процедура)\s", src, re.M)
                ends = re.findall(r"^\s*Конец(?:Функции|Процедуры)", src, re.M)
                self.assertEqual(len(starts), len(ends), (len(starts), len(ends)))
                tries = re.findall(r"^\s*Попытка\s*;?\s*$", src, re.M)
                ends_try = re.findall(r"^\s*КонецПопытки\s*;?\s*$", src, re.M)
                self.assertEqual(len(tries), len(ends_try))


if __name__ == "__main__":
    unittest.main()
