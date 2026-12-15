"""UI02: static contract checks for БенчмаркМаршрутДиагностики plus a Python
mirror of its pure tree-building decisions.

Фикстуры UI01 (benchmarks/fixtures/route-ui/) на момент написания ещё не
созданы параллельной задачей, поэтому входы строятся минимально в коде —
структуры повторяют фактические поля модулей 03/09/10 и блока guest/1.
Живой прогон тестами не запускается.
"""

from copy import deepcopy
from pathlib import Path
import json
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = (
    ROOT
    / "edt/benchmark/src/CommonModules/БенчмаркМаршрутДиагностики/Module.bsl"
)
MDO_PATH = (
    ROOT
    / "edt/benchmark/src/CommonModules/БенчмаркМаршрутДиагностики/БенчмаркМаршрутДиагностики.mdo"
)
CONFIGURATION_PATH = ROOT / "edt/benchmark/src/Configuration/Configuration.mdo"

RUN_ID = "RUN-A"


# ---------------------------------------------------------------------------
# Python mirror of the BSL pure model (decisions only, no text analysis)
# ---------------------------------------------------------------------------

ENTRIES = [
    ("DOC_POSTING", "doc-posting", "Проведение документа", "DOC_POSTING"),
    ("BSL_ADAPTIVE_SPEED", "bsl-adaptive-speed", "Вычисления BSL", "BSL_ADAPTIVE_SPEED"),
    ("MEM_COLLECTION", "mem-collection", "Операции с коллекциями", "MEM_COLLECTION"),
    ("DB_POINT_QUERY", "db-point-query", "Точечное чтение", "DB_POINT_QUERY"),
    ("DB_JOIN_SORT", "db-join-sort", "Соединение и сортировка", "DB_JOIN_SORT"),
    ("TX_SPLIT_COMMIT", "tx-split-commit", "Раздельная фиксация", "TX_SPLIT_COMMIT"),
    ("TX_BATCH_COMMIT", "tx-batch-commit", "Пакетная фиксация", "TX_BATCH_COMMIT"),
    ("CLIENT_RESPONSE", "client-response", "Клиентский отклик", ""),
    ("LOAD_PEAK", "load-peak", "Часы пик (нагрузка)", ""),
]
ENTRY_BY_ID = {e[0]: e for e in ENTRIES}
RULE_TO_ENTRY = {
    "R1": "BSL_ADAPTIVE_SPEED",
    "R2": "MEM_COLLECTION",
    "R3": "LOAD_PEAK",
    "R4": "TX_SPLIT_COMMIT",
    "R5": "TX_BATCH_COMMIT",
    "R7": "CLIENT_RESPONSE",
}
POINT_CODES = {
    "DOC_POSTING": "DOC_POSTING",
    "BACKGROUND_QUEUE": "LOAD_PEAK",
    "RPHOST_SKEW": "LOAD_PEAK",
    "BSL_ADAPTIVE_SPEED": "BSL_ADAPTIVE_SPEED",
    "RPHOST_SATURATION": "BSL_ADAPTIVE_SPEED",
    "SESSION_COLD_CALL": "BSL_ADAPTIVE_SPEED",
    "MEM_COLLECTION": "MEM_COLLECTION",
    "PROCESS_MEM_GROWTH": "MEM_COLLECTION",
    "SESSION_MEM_PROXY": "MEM_COLLECTION",
    "DB_POINT_QUERY": "DB_POINT_QUERY",
    "DB_WARM_INDEX_LOOKUP": "DB_POINT_QUERY",
    "DB_JOIN_SORT": "DB_JOIN_SORT",
    "DB_SORT_SCALE_PROXY": "DB_JOIN_SORT",
    "DB_INDEX_COVER_PROXY": "DB_JOIN_SORT",
    "TX_SPLIT_COMMIT": "TX_SPLIT_COMMIT",
    "TX_SINGLE_COMMIT": "TX_SPLIT_COMMIT",
    "TX_TRIAGE_SINGLE": "TX_SPLIT_COMMIT",
    "TX_BATCH_COMMIT": "TX_BATCH_COMMIT",
    "TX_TRIAGE_BATCH": "TX_BATCH_COMMIT",
    "TX_LOCK_KEY": "TX_BATCH_COMMIT",
    "TX_LOCK_WIDTH": "TX_BATCH_COMMIT",
    "REGISTER_CONTENTION": "TX_BATCH_COMMIT",
    "CLIENT_SERVER_CALL": "CLIENT_RESPONSE",
    "NET_SMALL_RTT": "CLIENT_RESPONSE",
    "NET_SINGLE_FLOW": "CLIENT_RESPONSE",
    "NET_TCP_FLOW_LIMIT": "CLIENT_RESPONSE",
    "NET_LOADED_RTT": "CLIENT_RESPONSE",
    "NET_MTU_PROXY": "CLIENT_RESPONSE",
}
METHOD_TO_ENTRY = {
    "080": "DOC_POSTING",
    "034": "LOAD_PEAK",
    "029": "LOAD_PEAK",
    "026": "BSL_ADAPTIVE_SPEED",
    "028": "BSL_ADAPTIVE_SPEED",
    "030": "BSL_ADAPTIVE_SPEED",
    "032": "MEM_COLLECTION",
    "033": "MEM_COLLECTION",
    "047": "DB_POINT_QUERY",
    "048": "DB_POINT_QUERY",
    "049": "DB_POINT_QUERY",
    "050": "DB_POINT_QUERY",
    "053": "DB_POINT_QUERY",
    "054": "DB_JOIN_SORT",
    "055": "DB_JOIN_SORT",
    "059": "TX_SPLIT_COMMIT",
    "060": "TX_BATCH_COMMIT",
    "062": "TX_BATCH_COMMIT",
    "063": "TX_BATCH_COMMIT",
    "081": "TX_BATCH_COMMIT",
    "027": "CLIENT_RESPONSE",
    "070": "CLIENT_RESPONSE",
    "071": "CLIENT_RESPONSE",
    "072": "CLIENT_RESPONSE",
    "074": "CLIENT_RESPONSE",
    "077": "CLIENT_RESPONSE",
    "078": "CLIENT_RESPONSE",
    "085": "CLIENT_RESPONSE",
    "086": "CLIENT_RESPONSE",
    "088": "CLIENT_RESPONSE",
}
# T1 (tree-rework): участки первого уровня и отображение девяти входов.
SECTIONS = [
    ("server-1c", "Сервер 1С"),
    ("database", "База данных"),
    ("storage", "Хранилище"),
    ("network", "Сеть"),
    ("client", "Клиент"),
    ("app-operations", "Прикладные операции"),
    ("load-tests", "Нагрузочные испытания"),
]
ENTRY_PARENT = {
    "DOC_POSTING": "node-section-app-operations",
    "BSL_ADAPTIVE_SPEED": "node-section-server-1c.processor",
    "MEM_COLLECTION": "node-section-server-1c.memory",
    "DB_POINT_QUERY": "node-section-database.reading",
    "DB_JOIN_SORT": "node-section-database.reading",
    "TX_SPLIT_COMMIT": "node-section-database.writing",
    "TX_BATCH_COMMIT": "node-section-database.writing",
    "CLIENT_RESPONSE": "node-section-client",
    "LOAD_PEAK": "node-section-load-tests",
}
NETWORK_METHODS = {"070", "071", "072", "074"}
NETWORK_POINTS = {
    "NET_SINGLE_FLOW", "NET_TCP_FLOW_LIMIT", "NET_LOADED_RTT", "NET_MTU_PROXY",
}

ENTRY_QUESTIONS = {
    "DOC_POSTING": "Что ещё замедлилось в том же прогоне, кроме проведения?",
    "BSL_ADAPTIVE_SPEED": "Исчезает ли задержка после прогрева или снятия нагрузки?",
    "MEM_COLLECTION": "Меняется ли скорость расчёта без крупных выделений памяти?",
    "DB_POINT_QUERY": "Помогает ли повторный поиск по тому же индексу?",
    "DB_JOIN_SORT": "Сохранилась ли скорость чтения по ключу на том же объёме?",
    "TX_SPLIT_COMMIT": "Помогает ли уменьшение числа фиксаций при том же объёме?",
    "TX_BATCH_COMMIT": "Что меняется при переходе на независимые ключи?",
    "CLIENT_RESPONSE": "Зависит ли задержка от размера ответа или числа вызовов?",
    "LOAD_PEAK": "Сколько заданий действительно выполнялось одновременно?",
}


def slug(code):
    text = re.sub(r"[^a-z0-9-]", "-", str(code or "").lower())
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


def point_of(m):
    return m.get("ИдентификаторТочки") or m.get("КодПробы") or ""


def method_of(m):
    return str(m.get("КодПробыМетодики") or m.get("КодМетодики") or "")


def is_038(m):
    return method_of(m) == "038" or point_of(m).upper() == "FILE_FLUSH_ACK"


def method_number(m):
    text = method_of(m)
    return int(text) if text.isdigit() else None


def entry_of_measurement(m):
    number = method_number(m)
    if number is not None and 1 <= number <= 11:
        return "BSL_ADAPTIVE_SPEED"
    point_upper = point_of(m).upper()
    if point_upper in POINT_CODES:
        return POINT_CODES[point_upper]
    return METHOD_TO_ENTRY.get(method_of(m), "")


def place_of_measurement(m, entry):
    """Mirror of BSL МестоИзмерения: (parent_node_id, КатегорияУзла)."""
    point = point_of(m).upper()
    method = method_of(m)
    if method in ("029", "034") or point in ("BACKGROUND_QUEUE", "RPHOST_SKEW"):
        return "node-section-server-1c.worker-processes", "РабочийПроцесс"
    if (
        method in ("062", "063", "081")
        or point in ("TX_LOCK_KEY", "TX_LOCK_WIDTH", "REGISTER_CONTENTION")
    ):
        return "node-section-database.writing.locks", "Блокировка"
    if method in NETWORK_METHODS or point in NETWORK_POINTS:
        return "node-section-network", "Сеть"
    if method == "028" or point == "RPHOST_SATURATION":
        return "node-bsl-adaptive-speed.load-impact", "ВлияниеНагрузки"
    number = method_number(m)
    if point == "SESSION_COLD_CALL" or method == "030" or (
        number is not None and 1 <= number <= 11
    ):
        return "node-bsl-adaptive-speed.stability", "СтабильностьИПрогрев"
    if not entry:
        return "node-other-observations", "ПрочееНаблюдение"
    main_point = ENTRY_BY_ID[entry][3]
    category = (
        "ОсновнаяОперация"
        if main_point and point == main_point.upper()
        else "СвязанноеНаблюдение"
    )
    return f"node-{ENTRY_BY_ID[entry][1]}", category


def interrupted(status):
    upper = str(status or "").upper()
    return (
        "ЧАСТИЧН" in upper
        or "ОСТАНОВЛЕН" in upper
        or "НЕПОДТВЕРЖДЕНО" in upper
        or "НЕ ПОДТВЕРЖДЕНО" in upper
    )


def _more_is_better(m):
    # Словарь UI03 регистронезависимо; пусто/неизвестно — не «больше лучше».
    return str(m.get("НаправлениеМетрики") or "").strip().upper() == "БОЛЬШЕЛУЧШЕ"


def _fact_worse_than_budget(m, value, budget):
    return value < budget if _more_is_better(m) else value > budget


def state_of(m, concl=None, run_status=""):
    if m is None:
        return "НеЗапускалось"
    value = m.get("Значение")
    if not isinstance(value, (int, float)):
        if interrupted(run_status) or interrupted(m.get("Статус", "")):
            return "Прервано"
        return "Недоступно"
    # CE3: ноль при бюджете > 0 недействителен; статус «ОК» при факте хуже
    # бюджета по направлению метрики — противоречие, состояние по факту/бюджету.
    budget_pre = m.get("Бюджет")
    if value < 0 or (
        value == 0 and isinstance(budget_pre, (int, float)) and budget_pre > 0
    ):
        return "Недоступно"
    status_pre = str(m.get("Статус", "")).upper()
    if (
        status_pre in ("ОК", "OK")
        and isinstance(budget_pre, (int, float))
        and budget_pre > 0
        and _fact_worse_than_budget(m, value, budget_pre)
    ):
        return "Отклонение"
    if concl:
        state_data = concl.get("СостояниеДанных", "")
        if state_data == "Отклонение":
            return "Отклонение"
        if state_data == "Штатные":
            return "ВБюджете"
        verdict = concl.get("Вердикт", "")
        if verdict == "Подтверждено":
            return "Отклонение"
        if verdict == "В пределах бюджета в этом опыте":
            return "ВБюджете"
    state_data = m.get("СостояниеДанных", "")
    if state_data == "Отклонение":
        return "Отклонение"
    if state_data == "Штатные":
        return "ВБюджете"
    status = str(m.get("Статус", "")).upper()
    if "ЗАМЕДЛЕНИЕ" in status or "УЗКОЕ МЕСТО" in status or "УЗКОЕМЕСТО" in status:
        return "Отклонение"
    if status in ("ОК", "OK"):
        return "ВБюджете"
    budget = m.get("Бюджет")
    if budget is None or not isinstance(budget, (int, float)) or budget <= 0:
        return "Измерено"
    return "Отклонение" if _fact_worse_than_budget(m, value, budget) else "ВБюджете"


def binding_038_complete(source):
    if not isinstance(source, dict):
        return False
    binding = source.get("Привязка038")
    if not isinstance(binding, dict):
        return False
    path = binding.get("ЦелевойПуть", "")
    device = binding.get("УстройствоИлиMount") or binding.get("Устройство") or ""
    journal = binding.get("ЖурналСУБДПодтверждён") is True
    sync = binding.get("СинхронностьПодтверждена") is True or binding.get("Синхронно") is True
    return bool(path) and bool(device) and journal and sync


def normalize_measurement(raw, run_id, from_observation):
    point = point_of(raw)
    rep = raw.get("НомерПовтора") or 0
    att = raw.get("НомерПопытки") or 0
    run = raw.get("ИдентификаторПрогона") or run_id
    mid = raw.get("ИдентификаторИзмерения") or f"{run}|{point}|{rep}|{att}"
    value = raw.get("Значение")
    if not isinstance(value, (int, float)):
        value = None
    budget = raw.get("Бюджет")
    if budget is None:
        budget = raw.get("ЦелевоеЗначение")
    if not isinstance(budget, (int, float)):
        budget = None
    return {
        "ИдентификаторИзмерения": mid,
        "ИдентификаторПрогона": run,
        "ИдентификаторТочки": point,
        "КодПробыМетодики": method_of(raw),
        "КодПробыМетодикиЧисло": int(method_of(raw))
        if method_of(raw).isdigit()
        else None,
        "КодМетрики": raw.get("КодМетрики") or raw.get("Операция") or "",
        "НомерПовтора": rep,
        "НомерПопытки": att,
        "ИдентификаторНаблюденияГостя": raw.get("ИдентификаторНаблюденияГостя")
        or raw.get("Идентификатор", ""),
        "НаименованиеПробы": raw.get("НаименованиеПробы", ""),
        "Значение": value,
        "Единица": raw.get("Единица", ""),
        "Бюджет": budget,
        "Статус": raw.get("Статус", ""),
        "ТипСвидетельства": raw.get("ТипСвидетельства", ""),
        "СостояниеДанных": raw.get("СостояниеДанных", ""),
        "ПризнакГлавногоОтклонения": raw.get("ПризнакГлавногоОтклонения") is True,
        "КоличествоСтрокСКодом": raw.get("КоличествоСтрокСКодом", 1),
        "СостояниеПары": raw.get("СостояниеПары", ""),
        "Исход": raw.get("Исход", ""),
        "ИсходПары": raw.get("ИсходПары", ""),
        "ИсходКонтроля": raw.get("ИсходКонтроля", ""),
        "ПризнакПригодности": raw.get("ПризнакПригодности", ""),
        "СостояниеКонтроля": raw.get("СостояниеКонтроля", ""),
        # D8: поля сравнения как есть, absent = None (не выдумывать).
        "Профиль": raw.get("Профиль"),
        "ВерсияРеализации": raw.get("ВерсияРеализации"),
        "Статистика": raw.get("Статистика"),
        "Паспорт": raw.get("Паспорт"),
        "НаправлениеМетрики": raw.get("НаправлениеМетрики"),
        "РазмерВыборки": raw.get("РазмерВыборки")
        if isinstance(raw.get("РазмерВыборки"), (int, float))
        else None,
        "ФактическийПараллелизм": raw.get("ФактическийПараллелизм")
        if isinstance(raw.get("ФактическийПараллелизм"), (int, float))
        else None,
        "ФактическийОбъём": raw.get("ФактическийОбъём")
        if isinstance(raw.get("ФактическийОбъём"), (int, float))
        else None,
        "ЕдиницаОбъёма": raw.get("ЕдиницаОбъёма", ""),
        "ПерекрытиеПодтверждено": raw.get("ПерекрытиеПодтверждено"),
        "СнимокСтенда": raw.get("СнимокСтенда"),
        "ВерсияМетодики": raw.get("ВерсияМетодики"),
        "РежимИБ": raw.get("РежимИБ"),
        "_raw": raw,
    }


def has_tx_pair(pairs):
    for pair in pairs or []:
        if not isinstance(pair, dict):
            continue
        marker = (
            pair.get("КодДоступнойПроверки")
            or pair.get("КодПроверки")
            or pair.get("ТипПары")
            or ""
        )
        if "TX_PAIR" in str(marker).upper():
            return True
        if "TX_PAIR_059_060" in str(pair.get("КодИсполнителя", "")):
            return True
        if pair.get("ИдентификаторДиагностическогоПрогона"):
            return True
        if len(pair.get("Измерения") or []) >= 2 and pair.get("КодИсходнойПробы"):
            return True
    return False


def pair_measurement_ids(pairs):
    ids = []
    for pair in pairs or []:
        if not isinstance(pair, dict):
            continue
        for field in ("Измерения", "ИдентификаторыИзмеренийКонтроля"):
            for item in pair.get(field) or []:
                if isinstance(item, dict):
                    mid = item.get("ИдентификаторИзмерения") or item.get("Идентификатор", "")
                else:
                    mid = str(item)
                if mid and mid not in ids:
                    ids.append(mid)
    return ids


OUTCOME_FIELDS = (
    "СостояниеПары",
    "ИсходПары",
    "ИсходКонтроля",
    "Исход",
    "ПризнакПригодности",
    "СостояниеКонтроля",
    "Состояние",
    "Статус",
    "СостояниеДанных",
    "ТипСвидетельства",
    "РезультатПары",
)


def outcome_token(source):
    if not isinstance(source, dict):
        return ""
    joined = " ".join(str(source.get(f, "") or "") for f in OUTCOME_FIELDS).upper()
    if "ШУМ" in joined or "NOISE" in joined:
        return "Шум"
    if "ОШИБ" in joined or "ERROR" in joined:
        return "Ошибка"
    if "ПРЕРВАН" in joined or "ОСТАНОВЛЕН" in joined:
        return "Прервано"
    return ""


def measurement_outcome(m):
    if not isinstance(m, dict):
        return "НеПригоден"
    token = outcome_token(m)
    if token:
        return token
    # raw-исходные поля могли остаться только в _raw у сырых измерений пары
    raw = m.get("_raw") or {}
    token_raw = outcome_token(raw) if raw else ""
    if token_raw:
        return token_raw
    value = m.get("Значение")
    if not isinstance(value, (int, float)) or value <= 0:
        return "НеПригоден"
    return "Пригоден"


def side_of_pair(m):
    point = point_of(m).upper()
    method = method_of(m)
    if point in ("TX_SINGLE_COMMIT", "TX_SPLIT_COMMIT", "TX_TRIAGE_SINGLE") or method == "059":
        return "single"
    if point in ("TX_BATCH_COMMIT", "TX_TRIAGE_BATCH") or method == "060":
        return "batch"
    return ""


def empty_pair_evaluation():
    return {
        "ЕстьПара": False,
        "Пригодна": False,
        "Причины": [],
        "ИзмеренияСторон": [],
    }


def evaluate_pair(pairs, by_id):
    first = None
    for pair in pairs or []:
        if not isinstance(pair, dict):
            continue
        marker = (
            pair.get("КодДоступнойПроверки")
            or pair.get("КодПроверки")
            or pair.get("ТипПары")
            or ""
        )
        recognized = (
            "TX_PAIR" in str(marker).upper()
            or "TX_PAIR_059_060" in str(pair.get("КодИсполнителя", ""))
            or bool(pair.get("ИдентификаторДиагностическогоПрогона"))
            or (
                len(pair.get("Измерения") or []) >= 2
                and bool(pair.get("КодИсходнойПробы"))
            )
        )
        if not recognized:
            continue
        reasons = []
        token = outcome_token(pair)
        if token == "Шум":
            reasons.append("Исход пары 059/060 — Шум: направление эффекта не установлено.")
        elif token == "Ошибка":
            reasons.append("Исход пары 059/060 — Ошибка: пригодного результата нет.")
        elif token == "Прервано":
            reasons.append("Пара 059/060 прервана: пригодного результата нет.")
        sides = []
        for mid in pair_measurement_ids([pair]):
            if mid in by_id and by_id[mid] not in sides:
                sides.append(by_id[mid])
        single = next((m for m in sides if side_of_pair(m) == "single"), None)
        batch = next((m for m in sides if side_of_pair(m) == "batch"), None)
        for m in sides:
            outcome = measurement_outcome(m)
            if outcome == "Шум" and "Сторона пары в состоянии Шум: эффект не установлен." not in reasons:
                reasons.append("Сторона пары в состоянии Шум: эффект не установлен.")
            elif outcome == "Ошибка":
                reasons.append("Сторона пары с ошибкой: пригодного результата нет.")
            elif outcome == "Прервано":
                reasons.append("Сторона пары прервана: пригодного результата нет.")
            elif outcome == "НеПригоден":
                reasons.append(
                    "Сторона пары без пригодного значения (значение отсутствует или не больше нуля): пара не пригодна."
                )
        if single is None or batch is None:
            reasons.append("Стороны пары 059/060 не разрешены во входе: пригодность не установлена.")
        else:
            v_single = single.get("ФактическийОбъём")
            v_batch = batch.get("ФактическийОбъём")
            if v_single is None or v_batch is None:
                reasons.append(
                    "Фактический объём сторон пары не зафиксирован: объём не зафиксирован — ветвь не подтверждается."
                )
            elif v_single != v_batch:
                reasons.append(
                    f"Фактический объём сторон пары не равен: 059 — {v_single}, 060 — {v_batch}."
                )
            u_single = single.get("ЕдиницаОбъёма", "")
            u_batch = batch.get("ЕдиницаОбъёма", "")
            if not u_single or not u_batch:
                reasons.append(
                    "Единица объёма стороны пары не зафиксирована: объём не подтверждён."
                )
            elif str(u_single) != str(u_batch):
                reasons.append("Единица объёма сторон пары различается: объёмы не сопоставимы.")
        current = {
            "ЕстьПара": True,
            "Пригодна": not reasons and single is not None and batch is not None,
            "Причины": reasons,
            "ИзмеренияСторон": sides,
        }
        if current["Пригодна"]:
            return current
        if first is None:
            first = current
    return first if first is not None else empty_pair_evaluation()


def detect_links(links):
    summary = {
        "ЦиклОбнаружен": False,
        "ОбрубленнаяСвязь": "",
        "ПотерянныеРодители": [],
        "НеразрешённыеСсылки": [],
        "Ограничения": [],
    }
    parents = {}
    order = []
    for link in links or []:
        if not isinstance(link, dict):
            continue
        node_id = str(link.get("ИдентификаторУзла") or "")
        if not node_id or node_id in parents:
            continue
        parents[node_id] = str(link.get("ИдентификаторРодителя") or "")
        order.append(node_id)
    for node_id in order:
        parent = parents[node_id]
        if parent and parent not in parents:
            if node_id not in summary["ПотерянныеРодители"]:
                summary["ПотерянныеРодители"].append(node_id)
            if parent not in summary["НеразрешённыеСсылки"]:
                summary["НеразрешённыеСсылки"].append(parent)
            summary["Ограничения"].append(
                f"СвязиВетвей: узел «{node_id}» ссылается на отсутствующего родителя «{parent}»."
            )
    for start in order:
        if summary["ЦиклОбнаружен"]:
            break
        seen = set()
        current = start
        steps_n = 0
        while current:
            steps_n += 1
            if steps_n > 500 or current in seen:
                break
            seen.add(current)
            parent = parents.get(current, "")
            if not parent:
                break
            if parent in seen:
                summary["ЦиклОбнаружен"] = True
                summary["ОбрубленнаяСвязь"] = f"{current}.ИдентификаторРодителя"
                summary["Ограничения"].append(
                    f"СвязиВетвей: цикл распознан («{start}»): связь "
                    f"«{summary['ОбрубленнаяСвязь']}» оборвана с ограничением."
                )
                break
            current = parent
            if current not in parents:
                break
    return summary


def repeat_keys(pair):
    repeat = (
        pair.get("ИдентификаторИзмеренияПовтора")
        or pair.get("ИдентификаторПовторногоИзмерения")
        or pair.get("КлючПовтора")
        or pair.get("ИдентификаторПовторногоПрогона")
        or ""
    )
    source = (
        pair.get("ИдентификаторИсходногоИзмерения")
        or pair.get("ИдентификаторИсходногоID")
        or pair.get("КлючИсточника")
        or pair.get("ИдентификаторИсходногоПрогона")
        or ""
    )
    return repeat, source


def entry_of_rule(rule, linked):
    rule = str(rule or "").upper()
    if rule == "R6":
        entries = {entry_of_measurement(m) for m in linked}
        if "DB_JOIN_SORT" in entries and "DB_POINT_QUERY" not in entries:
            return "DB_JOIN_SORT"
        return "DB_POINT_QUERY"
    return RULE_TO_ENTRY.get(rule, "")


def new_node(node_id, parent, entry, kind, link, title):
    return {
        "ИдентификаторУзла": node_id,
        "ИдентификаторРодителя": parent,
        "ИдентификаторВхода": entry,
        "ВидУзла": kind,
        "ТипСвязи": link,
        "Заголовок": title,
        "ИдентификаторИзмерения": "",
        "КодПравила": "",
        "ИдентификаторВывода": "",
        "ИдентификаторШага": "",
        "КодОперации": "",
        "СостояниеУзла": "НеЗапускалось",
        "Раскрыт": False,
        "Выбран": False,
        "ПризнакГлавногоОтклонения": False,
        "КонтрольИсполнен": False,
        "КонтрольПригоден": False,
        "СсылкаРодителяРазрешена": True,
        # T1: поля иерархии участков (зеркало НовыйУзел BSL).
        "УровеньДерева": 0,
        "Участок": "",
        "ИдентификаторУчастка": "",
        "Подгруппа": "",
        "ИдентификаторПодгруппы": "",
        "ПризнакУчастка": False,
        "ПризнакПодгруппы": False,
        "КатегорияУзла": "",
        "ИдентификаторыПредков": [],
        "ПризнакСлияния": False,
        "ИдентификаторИсходногоУзла": "",
        "ИдентификаторыИсходныхУзлов": [],
        "ИдентификаторИсходногоРодителя": "",
        "ПолнотаГруппы": "НеПрименимо",
        "УникальныхИзмеренийВсего": 0,
        "УникальныхИзмеренийДоступно": 0,
        "ПричиныНедоступности": [],
        "КоличествоПричинНедоступности": 0,
        "ВхожденийПричинНедоступностиВсего": 0,
        "Ограничения": [],
    }


def ancestors_of(nodes, node):
    """Идентификаторы предков от корня к родителю (без узла), цикл = обрыв."""
    if node is None:
        return []
    by_id_local = {n["ИдентификаторУзла"]: n for n in nodes}
    chain = []
    seen = {node["ИдентификаторУзла"]}
    current = node
    steps = 0
    while current["ИдентификаторРодителя"]:
        steps += 1
        if steps > 500:
            break
        parent = by_id_local.get(current["ИдентификаторРодителя"])
        if parent is None or parent["ИдентификаторУзла"] in seen:
            break
        seen.add(parent["ИдентификаторУзла"])
        chain.insert(0, parent["ИдентификаторУзла"])
        current = parent
    return chain


def descendants_of(nodes, group):
    result = []
    for node in nodes:
        if node["ИдентификаторУзла"] == group["ИдентификаторУзла"]:
            continue
        if group["ИдентификаторУзла"] in ancestors_of(nodes, node):
            result.append(node)
    return result


def mark_merges(nodes):
    for group in nodes:
        if group["ВидУзла"] != "Группа":
            continue
        children = [
            n for n in nodes if n["ИдентификаторРодителя"] == group["ИдентификаторУзла"]
        ]
        if len(children) != 1:
            continue
        child = children[0]
        if child["ВидУзла"] != "Операция" or not child["ИдентификаторИзмерения"]:
            continue
        main_code = ""
        if group["ИдентификаторВхода"]:
            main_code = ENTRY_BY_ID[group["ИдентификаторВхода"]][3]
        if group["Заголовок"].upper() != child["Заголовок"].upper() and (
            not main_code or child["КодОперации"].upper() != main_code.upper()
        ):
            continue
        group["ПризнакСлияния"] = True
        child["ПризнакСлияния"] = True
        if not child["ИдентификаторИсходногоУзла"]:
            child["ИдентификаторИсходногоУзла"] = group["ИдентификаторУзла"]
        if group["ИдентификаторУзла"] not in child["ИдентификаторыИсходныхУзлов"]:
            child["ИдентификаторыИсходныхУзлов"].append(group["ИдентификаторУзла"])
        if not group["ИдентификаторИсходногоУзла"]:
            group["ИдентификаторИсходногоУзла"] = child["ИдентификаторУзла"]
        if child["ИдентификаторУзла"] not in group["ИдентификаторыИсходныхУзлов"]:
            group["ИдентификаторыИсходныхУзлов"].append(child["ИдентификаторУзла"])


def fill_hierarchy(nodes):
    by_id_local = {n["ИдентификаторУзла"]: n for n in nodes}
    for node in nodes:
        ancestors = ancestors_of(nodes, node)
        node["ИдентификаторыПредков"] = ancestors
        node["УровеньДерева"] = len(ancestors)
        if node["ПризнакПодгруппы"]:
            node["Подгруппа"] = node["Заголовок"]
            node["ИдентификаторПодгруппы"] = node["ИдентификаторУзла"]
        for ancestor_id in reversed(ancestors):
            ancestor = by_id_local.get(ancestor_id)
            if ancestor is None:
                continue
            if not node["ПризнакУчастка"] and ancestor["ПризнакУчастка"]:
                node["Участок"] = ancestor["Заголовок"]
                node["ИдентификаторУчастка"] = ancestor["ИдентификаторУчастка"]
            if (
                not node["ПризнакПодгруппы"]
                and not node["ИдентификаторПодгруппы"]
                and ancestor["ПризнакПодгруппы"]
            ):
                node["Подгруппа"] = ancestor["Заголовок"]
                node["ИдентификаторПодгруппы"] = ancestor["ИдентификаторУзла"]
    for node in nodes:
        sources = []
        if node["ВидУзла"] == "Группа" or node["СостояниеУзла"] in (
            "Недоступно",
            "Прервано",
        ):
            sources.append(node)
        if node["ВидУзла"] == "Группа":
            sources.extend(
                d
                for d in descendants_of(nodes, node)
                if d["СостояниеУзла"] in ("Недоступно", "Прервано")
            )
        reasons = []
        total = 0
        for source in sources:
            for text in source["Ограничения"]:
                total += 1
                if text not in reasons:
                    reasons.append(text)
        node["ПричиныНедоступности"] = reasons
        node["КоличествоПричинНедоступности"] = len(reasons)
        node["ВхожденийПричинНедоступностиВсего"] = total


def build_route(inp):
    block = inp.get("Блокguest1") or inp.get("Блок") or {}
    model = inp.get("Модель10") or inp.get("Модель") or {}
    if not model and not block and any(
        k in inp for k in ("Наблюдения", "Выводы", "ПланДиагностики", "Паспорт")
    ):
        block = inp
    run_id = (
        inp.get("ИдентификаторПрогона")
        or block.get("ИдентификаторПрогона", "")
        or model.get("ИдентификаторПрогона", "")
    )
    main_code = (
        inp.get("ГлавнаяОперацияСводки")
        or inp.get("ГлавнаяОперация")
        or ((inp.get("Сводка") or {}).get("КодУзкогоМеста", ""))
    ).upper()
    run_status = model.get("СтатусПрогона") or block.get("СтатусПрогона", "")
    pairs = list(inp.get("ПарыИз") or inp.get("Пары") or [])

    raw_measurements = list(inp.get("ИзмеренияМаршрута") or inp.get("Измерения") or [])
    from_obs = not raw_measurements
    if from_obs:
        raw_measurements = list(block.get("Наблюдения") or [])
    pair059060 = inp.get("Пара059060")
    if isinstance(pair059060, dict):
        pair_ids = []
        for raw_pair_m in pair059060.get("ИзмеренияПары") or []:
            if isinstance(raw_pair_m, dict):
                raw_measurements.append(raw_pair_m)
                pair_ids.append(raw_pair_m.get("ИдентификаторИзмерения", ""))
        pairs.append(
            {
                "ИдентификаторИсходногоПрогона": pair059060.get(
                    "ИдентификаторИсходногоПрогона", ""
                ),
                "КодИсходнойПробы": pair059060.get("КодИсходнойПробы", ""),
                "ИдентификаторДиагностическогоПрогона": pair059060.get(
                    "ИдентификаторДиагностическогоПрогона", ""
                ),
                "Состояние": pair059060.get("Состояние", ""),
                "ИсходПары": pair059060.get("ИсходПары", ""),
                "ИсходКонтроля": pair059060.get("ИсходКонтроля", ""),
                "Измерения": pair_ids,
            }
        )

    measurements = []
    seen_ids = set()
    route_limits = []
    by_id = {}
    by_obs = {}
    for raw in raw_measurements:
        if not isinstance(raw, dict):
            continue
        m = normalize_measurement(raw, run_id, from_obs)
        if m["ИдентификаторИзмерения"] in seen_ids:
            route_limits.append(
                f"Дублирующийся ИдентификаторИзмерения «{m['ИдентификаторИзмерения']}»"
            )
            continue
        seen_ids.add(m["ИдентификаторИзмерения"])
        measurements.append(m)
        by_id[m["ИдентификаторИзмерения"]] = m
        if m["ИдентификаторНаблюденияГостя"]:
            by_obs[m["ИдентификаторНаблюденияГостя"]] = m

    conclusions = block.get("Выводы") or model.get("ВыводыПоУчасткам") or []
    plan = block.get("ПланДиагностики") or block.get("План") or {}
    steps = plan.get("Шаги") or []
    branches = plan.get("НеВключённыеВетки") or []
    executed_ids = set()
    for item in plan.get("ВыполненныеШаги") or []:
        if isinstance(item, str) and item.strip():
            executed_ids.add(item.strip())
        elif isinstance(item, dict) and item.get("ИдентификаторШага"):
            executed_ids.add(item["ИдентификаторШага"])
    passport = block.get("Паспорт") or {}

    def linked_of(holder):
        result = []
        for ref in (holder or {}).get("СсылкиНаФакты") or []:
            m = by_id.get(ref) or by_obs.get(ref)
            if m is not None and m not in result:
                result.append(m)
        return result

    def find_conclusion_for(m, node_entry):
        for concl in conclusions:
            if m in linked_of(concl):
                return concl
        entry_m = entry_of_measurement(m) or node_entry
        for concl in conclusions:
            if linked_of(concl):
                continue
            rule = concl.get("КодПравила") or concl.get("СтрокаГипотезы", "")
            if entry_of_rule(rule, []) == entry_m:
                return concl
        return None

    def find_conclusion(concl_id):
        for concl in conclusions:
            if concl.get("Идентификатор") == concl_id:
                return concl
        return None

    nodes = [new_node("route-root", "", "", "Группа", "Корень", "Прогон")]
    for section_slug, section_title in SECTIONS:
        section = new_node(
            f"node-section-{section_slug}", "route-root", "", "Группа",
            "СправочнаяГруппа", section_title,
        )
        section["ИдентификаторУчастка"] = section_slug
        section["Участок"] = section_title
        section["ПризнакУчастка"] = True
        section["КатегорияУзла"] = "Участок"
        nodes.append(section)
    for node_id, parent_id, title in (
        ("node-section-server-1c.processor", "node-section-server-1c", "Процессор"),
        ("node-section-server-1c.memory", "node-section-server-1c", "Память"),
        (
            "node-section-server-1c.worker-processes",
            "node-section-server-1c",
            "Рабочие процессы",
        ),
        ("node-section-database.reading", "node-section-database", "Чтение"),
        ("node-section-database.writing", "node-section-database", "Запись"),
    ):
        subgroup = new_node(node_id, parent_id, "", "Группа", "СправочнаяГруппа", title)
        subgroup["ПризнакПодгруппы"] = True
        subgroup["КатегорияУзла"] = "Подгруппа"
        nodes.append(subgroup)
    locks = new_node(
        "node-section-database.writing.locks", "node-section-database.writing",
        "", "Группа", "СправочнаяГруппа", "Блокировки",
    )
    locks["КатегорияУзла"] = "Блокировки"
    nodes.append(locks)
    tx_compare = new_node(
        "node-section-database.writing.tx-compare", "node-section-database.writing",
        "", "Группа", "СправочнаяГруппа", "Сравнение способов записи",
    )
    tx_compare["КатегорияУзла"] = "СравнениеСпособовЗаписи"
    nodes.append(tx_compare)
    others = new_node(
        "node-other-observations", "route-root", "", "Группа",
        "СправочнаяГруппа", "Прочие наблюдения",
    )
    others["КатегорияУзла"] = "ПрочиеНаблюдения"
    nodes.append(others)
    for entry_id, entry_slug, title, _main in ENTRIES:
        entry_node = new_node(
            f"node-{entry_slug}", ENTRY_PARENT[entry_id], entry_id,
            "Группа", "СправочнаяГруппа", title,
        )
        entry_node["КатегорияУзла"] = "Вход"
        nodes.append(entry_node)
    stability = new_node(
        "node-bsl-adaptive-speed.stability", "node-bsl-adaptive-speed",
        "BSL_ADAPTIVE_SPEED", "Группа", "СправочнаяГруппа", "Стабильность и прогрев",
    )
    stability["КатегорияУзла"] = "СтабильностьИПрогрев"
    nodes.append(stability)
    load_impact = new_node(
        "node-bsl-adaptive-speed.load-impact", "node-bsl-adaptive-speed",
        "BSL_ADAPTIVE_SPEED", "Группа", "СправочнаяГруппа", "Влияние нагрузки",
    )
    load_impact["КатегорияУзла"] = "ВлияниеНагрузки"
    nodes.append(load_impact)

    def node_by_id(node_id):
        for node in nodes:
            if node["ИдентификаторУзла"] == node_id:
                return node
        return None

    def unique_id(base):
        candidate = base
        n = 1
        while node_by_id(candidate) is not None:
            n += 1
            candidate = f"{base}-{n}"
        return candidate

    list_038 = []
    first_by_point = {}
    for m in measurements:
        if is_038(m):
            list_038.append(m)
            continue
        point_upper = point_of(m).upper()
        if point_upper:
            current = first_by_point.get(point_upper)
            if current is None or (current["НомерПовтора"] != 0 and m["НомерПовтора"] == 0):
                first_by_point[point_upper] = m
        entry = entry_of_measurement(m)
        title = m["НаименованиеПробы"] or point_of(m) or "Измерение"
        if not entry:
            node = new_node(
                unique_id(f"node-unmapped.{slug(point_of(m))}"),
                "node-other-observations", "", "Операция", "СправочнаяГруппа", title,
            )
            node["Ограничения"].append(
                "Вход маршрута не определён по кодам входа: факт сохранён в группе «Прочие наблюдения»."
            )
            node["ИдентификаторИзмерения"] = m["ИдентификаторИзмерения"]
            node["КодОперации"] = point_of(m)
            node["КатегорияУзла"] = "ПрочееНаблюдение"
            nodes.append(node)
            continue
        _, entry_slug, _, main_point = ENTRY_BY_ID[entry]
        if point_of(m).upper() == main_point.upper() and main_point:
            segment = "operation"
        else:
            segment = slug(point_of(m)) or slug(m["КодПробыМетодики"])
        if m["НомерПовтора"]:
            segment += f"-rep{m['НомерПовтора']}"
        if m["НомерПопытки"]:
            segment += f"-att{m['НомерПопытки']}"
        parent_id, category = place_of_measurement(m, entry)
        node_id = unique_id(f"node-{entry_slug}.{segment}")
        node = new_node(
            node_id,
            parent_id, entry, "Операция", "СоставнаяОперация", title,
        )
        node["ИдентификаторИзмерения"] = m["ИдентификаторИзмерения"]
        node["КодОперации"] = point_of(m)
        node["КатегорияУзла"] = category
        if parent_id != f"node-{entry_slug}":
            node["ИдентификаторИсходногоУзла"] = node_id
            node["ИдентификаторыИсходныхУзлов"].append(node_id)
            node["ИдентификаторИсходногоРодителя"] = f"node-{entry_slug}"
        nodes.append(node)

    for code in ("BSL_ADAPTIVE_SPEED", "DB_POINT_QUERY", "DB_JOIN_SORT",
                 "TX_SPLIT_COMMIT", "TX_BATCH_COMMIT"):
        m = first_by_point.get(code)
        if m is None:
            continue
        entry = entry_of_measurement(m)
        node = new_node(
            unique_id(f"node-doc-posting.{ENTRY_BY_ID[entry][1]}"),
            "node-doc-posting", "DOC_POSTING", "Операция", "СоставнаяОперация",
            m["НаименованиеПробы"] or point_of(m),
        )
        node["ИдентификаторИзмерения"] = m["ИдентификаторИзмерения"]
        node["КодОперации"] = point_of(m)
        nodes.append(node)

    # Вторичные факты входа — под основную операцию входа (если измерена).
    for node in nodes:
        if node["КатегорияУзла"] != "СвязанноеНаблюдение" or not node["ИдентификаторВхода"]:
            continue
        main_point_sec = ENTRY_BY_ID[node["ИдентификаторВхода"]][3]
        if not main_point_sec:
            continue
        for candidate in nodes:
            if (
                candidate["ВидУзла"] == "Операция"
                and candidate["КодОперации"].upper() == main_point_sec.upper()
                and candidate["ИдентификаторВхода"] == node["ИдентификаторВхода"]
                and candidate["ИдентификаторУзла"] != node["ИдентификаторУзла"]
            ):
                node["ИдентификаторИсходногоРодителя"] = node["ИдентификаторРодителя"]
                node["ИдентификаторРодителя"] = candidate["ИдентификаторУзла"]
                break

    for node in nodes:
        if node["ВидУзла"] != "Операция" or not node["ИдентификаторИзмерения"]:
            continue
        m = by_id.get(node["ИдентификаторИзмерения"])
        concl = find_conclusion_for(m, node["ИдентификаторВхода"]) if m else None
        if concl:
            node["ИдентификаторВывода"] = concl.get("Идентификатор", "")
            node["КодПравила"] = concl.get("КодПравила") or concl.get("СтрокаГипотезы", "")
            if concl.get("СсылкиНаФакты") and not linked_of(concl):
                node["Ограничения"].append("СсылкиНаФакты вывода не разрешены в измерения входа.")
        node["СостояниеУзла"] = state_of(m, concl, run_status)
        if m is not None:
            value_m = m.get("Значение")
            budget_m = m.get("Бюджет")
            if isinstance(value_m, (int, float)) and (
                value_m < 0
                or (value_m == 0 and isinstance(budget_m, (int, float)) and budget_m > 0)
            ):
                node["Ограничения"].append(
                    "Значение 0 при бюджете больше 0: ниже разрешения таймера / недействительное измерение."
                )
            if (
                str(m.get("Статус", "")).upper() in ("ОК", "OK")
                and isinstance(value_m, (int, float))
                and isinstance(budget_m, (int, float))
                and budget_m > 0
                and _fact_worse_than_budget(m, value_m, budget_m)
            ):
                if _more_is_better(m):
                    node["Ограничения"].append(
                        "Статус «ОК» противоречит направлению метрики «больше лучше» (значение ниже бюджета): состояние по факту и бюджету."
                    )
                else:
                    node["Ограничения"].append(
                        "Статус «ОК» противоречит превышению бюджета: состояние по факту и бюджету."
                    )
        if node["КодОперации"].upper() == main_code and main_code:
            node["ПризнакГлавногоОтклонения"] = node["СостояниеУзла"] == "Отклонение"
            if m is not None:
                m["ПризнакГлавногоОтклонения"] = node["ПризнакГлавногоОтклонения"]

    pair_evaluation = evaluate_pair(pairs, by_id)
    pair_done = pair_evaluation["ЕстьПара"]
    # B2: канонический источник Привязка038 — верхний уровень входа/блока
    # (BSL Привязка038Подтверждена(Норм, Блок, Неопределено)); привязка только
    # на измерении 038 каноном НЕ является (подъём в UI03 — задача T4).
    binding038 = binding_038_complete(inp) or binding_038_complete(block)

    def parent_for(entry, rule=""):
        if rule == "R4":
            compare_node = node_by_id("node-section-database.writing.tx-compare")
            if compare_node is not None:
                return compare_node
        if entry:
            main_point = ENTRY_BY_ID[entry][3]
            if main_point:
                for node in nodes:
                    if (
                        node["ВидУзла"] == "Операция"
                        and node["КодОперации"].upper() == main_point.upper()
                        and node["ИдентификаторВхода"] == entry
                    ):
                        return node
            return node_by_id(f"node-{ENTRY_BY_ID[entry][1]}")
        return node_by_id("route-root")

    for step in steps:
        if not isinstance(step, dict):
            continue
        concl = find_conclusion(step.get("ИдентификаторВывода", ""))
        linked = linked_of(step) or (linked_of(concl) if concl else [])
        if concl:
            entry = entry_of_rule(
                step.get("КодПравила") or concl.get("КодПравила", ""), linked
            )
        elif linked:
            entry = entry_of_measurement(linked[0])
        else:
            entry = entry_of_rule(step.get("КодПравила", ""), linked)
        step_executed = step.get("ИдентификаторШага") in executed_ids or (
            step.get("КодПравила") == "R4" and pair_done
        )
        suitable_linked = next(
            (m for m in linked if measurement_outcome(m) == "Пригоден"), None
        )
        executed_suitable = (
            pair_evaluation["Пригодна"]
            if step.get("КодПравила") == "R4"
            else bool(step_executed and suitable_linked is not None)
        )
        parent = parent_for(entry, step.get("КодПравила", ""))
        entry_slug = ENTRY_BY_ID[entry][1] if entry else "root"
        code_segment = slug(step.get("КодДоступнойПроверки", "")) or slug(step.get("КодПравила", ""))
        node = new_node(
            unique_id(f"node-{entry_slug}.check-{str(step.get('КодПравила','')).lower()}.{code_segment}"),
            parent["ИдентификаторУзла"], entry,
            "ВыполненныйКонтроль" if executed_suitable else "ПроверкаГипотезы",
            "КонтрольДля",
            "Контроль: " + step.get("КодДоступнойПроверки", step.get("КодПравила", "")),
        )
        node["КодПравила"] = step.get("КодПравила", "")
        node["ИдентификаторВывода"] = step.get("ИдентификаторВывода", "")
        node["ИдентификаторШага"] = step.get("ИдентификаторШага", "")
        node["КонтрольИсполнен"] = bool(step_executed)
        node["КонтрольПригоден"] = bool(executed_suitable)
        if step.get("КодПравила") == "R4" and pair_evaluation["ИзмеренияСторон"]:
            node["ИдентификаторИзмерения"] = pair_evaluation["ИзмеренияСторон"][0][
                "ИдентификаторИзмерения"
            ]
        elif linked:
            node["ИдентификаторИзмерения"] = linked[0]["ИдентификаторИзмерения"]
        if executed_suitable:
            state_m = (
                pair_evaluation["ИзмеренияСторон"][0]
                if step.get("КодПравила") == "R4" and pair_evaluation["ИзмеренияСторон"]
                else suitable_linked
            )
            node["СостояниеУзла"] = state_of(state_m, concl, run_status)
        elif step_executed:
            node["СостояниеУзла"] = "Недоступно"
            if step.get("КодПравила") == "R4":
                for reason in pair_evaluation["Причины"]:
                    if reason not in node["Ограничения"]:
                        node["Ограничения"].append(reason)
            else:
                node["Ограничения"].append(
                    "Шаг отмечен выполненным, но пригодного связанного измерения во входе нет."
                )
        else:
            node["СостояниеУзла"] = "Предложено"
        nodes.append(node)

    for branch in branches:
        if not isinstance(branch, dict):
            continue
        if branch.get("ТипВетки") == "Штатная":
            continue
        concl_id = branch.get("ИдентификаторВывода", "")
        represented = any(
            n["ИдентификаторВывода"] == concl_id and n["ВидУзла"] == "ПроверкаГипотезы"
            for n in nodes
        )
        if represented and branch.get("ТипВетки") != "УжеВыполнено":
            continue
        concl = find_conclusion(concl_id)
        linked = linked_of(concl) if concl else []
        entry = entry_of_rule(
            branch.get("КодПравила") or (concl or {}).get("КодПравила", ""), linked
        )
        parent = parent_for(entry, branch.get("КодПравила", ""))
        entry_slug = ENTRY_BY_ID[entry][1] if entry else "root"
        done = branch.get("ТипВетки") == "УжеВыполнено"
        suitable_linked = next(
            (m for m in linked if measurement_outcome(m) == "Пригоден"), None
        )
        suitable_branch = bool(
            done
            and (
                suitable_linked is not None
                or (branch.get("КодПравила") == "R4" and pair_evaluation["Пригодна"])
            )
        )
        node = new_node(
            unique_id(f"node-{entry_slug}.check-{str(branch.get('КодПравила','')).lower()}"),
            parent["ИдентификаторУзла"], entry,
            "ВыполненныйКонтроль" if suitable_branch else "ПроверкаГипотезы",
            "КонтрольДля", "Проверка недоступна: " + branch.get("КодПравила", ""),
        )
        node["КодПравила"] = branch.get("КодПравила", "")
        node["ИдентификаторВывода"] = concl_id
        node["КонтрольИсполнен"] = bool(done)
        node["КонтрольПригоден"] = suitable_branch
        if linked:
            node["ИдентификаторИзмерения"] = linked[0]["ИдентификаторИзмерения"]
        if suitable_branch:
            node["СостояниеУзла"] = state_of(suitable_linked or linked[0], concl, run_status)
        elif done:
            node["СостояниеУзла"] = "Недоступно"
            node["Ограничения"].append(
                "План отмечает шаг выполненным, но пригодного связанного измерения во входе нет."
            )
        else:
            node["СостояниеУзла"] = "Недоступно"
        nodes.append(node)

    if pair_done and not any(
        n["ИдентификаторВхода"] == "TX_SPLIT_COMMIT" and n["КодПравила"] == "R4"
        and n["ВидУзла"] in ("ПроверкаГипотезы", "ВыполненныйКонтроль")
        for n in nodes
    ):
        parent = parent_for("TX_SPLIT_COMMIT", "R4")
        node = new_node(
            "node-tx-split-commit.check-r4.tx-pair-059-060",
            parent["ИдентификаторУзла"], "TX_SPLIT_COMMIT",
            "ВыполненныйКонтроль" if pair_evaluation["Пригодна"] else "ПроверкаГипотезы",
            "КонтрольДля", "Пара 059/060: число фиксаций",
        )
        node["КодПравила"] = "R4"
        node["КонтрольИсполнен"] = True
        node["КонтрольПригоден"] = bool(pair_evaluation["Пригодна"])
        sides = pair_evaluation["ИзмеренияСторон"]
        if sides:
            node["ИдентификаторИзмерения"] = sides[0]["ИдентификаторИзмерения"]
        if pair_evaluation["Пригодна"] and sides:
            node["СостояниеУзла"] = state_of(sides[0], None, run_status)
        else:
            node["СостояниеУзла"] = "Недоступно"
            for reason in pair_evaluation["Причины"]:
                if reason not in node["Ограничения"]:
                    node["Ограничения"].append(reason)
            if not sides:
                node["Ограничения"].append(
                    "Пара передана, но её измерения не разрешены во входе."
                )
        nodes.append(node)

    repeat_map = {}
    for pair in pairs:
        if isinstance(pair, dict):
            rep, src = repeat_keys(pair)
            if rep and src:
                repeat_map[rep] = src

    def chain_cyclic(start):
        seen = set()
        current = start
        steps_n = 0
        while current:
            steps_n += 1
            if steps_n > 500 or current in seen:
                return True
            seen.add(current)
            current = repeat_map.get(current)
        return False

    for pair in pairs:
        if not isinstance(pair, dict):
            continue
        rep, src = repeat_keys(pair)
        if not rep and not src:
            continue
        if chain_cyclic(rep):
            route_limits.append(f"Цикл ссылок повторов «{rep}» → «{src}» оборван.")
            continue
        source_m = by_id.get(src)
        repeat_m = by_id.get(rep)
        entry = ""
        if source_m is not None:
            entry = entry_of_measurement(source_m)
        elif repeat_m is not None:
            entry = entry_of_measurement(repeat_m)
        parent = None
        if source_m is not None:
            for node in nodes:
                if node["ИдентификаторИзмерения"] == src and node["ВидУзла"] == "Операция":
                    parent = node
                    break
        if parent is None:
            parent = parent_for(entry)
        entry_slug = ENTRY_BY_ID[entry][1] if entry else "root"
        node = new_node(
            unique_id(f"node-{entry_slug}.repeat-{slug(rep) or 'repeat'}"),
            parent["ИдентификаторУзла"], entry,
            "ВыполненныйКонтроль", "ПовторПосле", "Повтор после изменения",
        )
        if repeat_m is not None:
            node["ИдентификаторИзмерения"] = repeat_m["ИдентификаторИзмерения"]
            node["КодОперации"] = point_of(repeat_m)
            node["СостояниеУзла"] = state_of(repeat_m, None, run_status)
        else:
            node["СостояниеУзла"] = "Недоступно"
            node["Ограничения"].append("Повтор не разрешён в измерения входа.")
        if source_m is None:
            node["Ограничения"].append(
                f"Исходное измерение «{src}» отсутствует во входе: связь показана как ограничение."
            )
        nodes.append(node)

    if list_038:
        if binding038:
            for m in list_038:
                parent = node_by_id("node-section-storage") or parent_for("TX_SPLIT_COMMIT")
                node = new_node(
                    unique_id(f"node-tx-split-commit.check-038.{slug(m['ИдентификаторИзмерения'])}"),
                    parent["ИдентификаторУзла"], "TX_SPLIT_COMMIT",
                    "ПроверкаГипотезы", "СправочнаяГруппа",
                    "038: сброс временного файла (контекст)",
                )
                node["КатегорияУзла"] = "Хранилище"
                node["ИдентификаторИсходногоРодителя"] = "node-tx-split-commit"
                node["ИдентификаторИзмерения"] = m["ИдентификаторИзмерения"]
                node["КодОперации"] = point_of(m)
                node["КодПравила"] = "R4"
                node["СостояниеУзла"] = state_of(m, None, run_status)
                node["Ограничения"].append(
                    "038 — только контекстный прокси временного файла; журнал СУБД не измеряет."
                )
                nodes.append(node)
        else:
            tx_node = node_by_id("node-tx-split-commit")
            if tx_node is not None:
                tx_node["Ограничения"].append(
                    "038 не привязан к хранилищу подтверждённо: контроль по нему не строится."
                )
            storage_node = node_by_id("node-section-storage")
            if storage_node is not None:
                storage_node["Ограничения"].append(
                    "038 не привязан к хранилищу подтверждённо: в участке «Хранилище» узел не построен."
                )
            route_limits.append("038 без полной привязки: узел 038 не построен.")

    state_priority = {
        "Отклонение": 6,
        "Недоступно": 5,
        "Прервано": 4,
        "ВБюджете": 3,
        "Измерено": 2,
        "Предложено": 1,
    }

    def group_state(group):
        # T1: снизу вверх по уникальным измерениям потомков; состояние и
        # полнота — раздельные поля, пустая группа не «ВБюджете».
        # D31-14: счётчики полноты — только первичные (ОсновнаяОперация)
        # с Факт>0 и Бюджет>0; состояние — по всем измерениям.
        unique = {}
        primary = set()
        primary_available = set()
        has_proposed = False
        for node in descendants_of(nodes, group):
            if node["СостояниеУзла"] == "Предложено" and node["ВидУзла"] in (
                "ПроверкаГипотезы",
                "ВыполненныйКонтроль",
            ):
                has_proposed = True
            if not node["ИдентификаторИзмерения"] or node["СостояниеУзла"] == "Предложено":
                continue
            current = unique.get(node["ИдентификаторИзмерения"])
            if current is None or state_priority.get(
                node["СостояниеУзла"], 0
            ) > state_priority.get(current, 0):
                unique[node["ИдентификаторИзмерения"]] = node["СостояниеУзла"]
            if node.get("КатегорияУзла") == "ОсновнаяОперация":
                primary.add(node["ИдентификаторИзмерения"])
                m_primary = by_id.get(node["ИдентификаторИзмерения"])
                if m_primary is not None:
                    value_p = m_primary.get("Значение")
                    budget_p = m_primary.get("Бюджет")
                    if (
                        isinstance(value_p, (int, float))
                        and value_p > 0
                        and isinstance(budget_p, (int, float))
                        and budget_p > 0
                    ):
                        primary_available.add(node["ИдентификаторИзмерения"])
        states = set(unique.values())
        total = len(unique)
        group["УникальныхИзмеренийВсего"] = len(primary)
        group["УникальныхИзмеренийДоступно"] = len(primary_available)
        if total == 0:
            group["ПолнотаГруппы"] = "НетДанных"
            return "Предложено" if has_proposed else "НеЗапускалось"
        if not primary:
            group["ПолнотаГруппы"] = "НетДанных"
        else:
            group["ПолнотаГруппы"] = (
                "Полная" if len(primary_available) == len(primary) else "Неполная"
            )
        if "Отклонение" in states:
            return "Отклонение"
        if "ВБюджете" in states and "Измерено" not in states:
            return "ВБюджете"
        if "ВБюджете" in states or "Измерено" in states:
            return "Измерено"
        if "Недоступно" in states:
            return "Недоступно"
        if "Прервано" in states:
            return "Прервано"
        return "НеЗапускалось"

    for node in reversed(nodes):
        if node["ВидУзла"] == "Группа" and node["ИдентификаторУзла"] != "route-root":
            node["СостояниеУзла"] = group_state(node)
            if node["ИдентификаторВхода"] in ("CLIENT_RESPONSE", "LOAD_PEAK"):
                has_op = any(
                    n["ВидУзла"] == "Операция"
                    and n["ИдентификаторВхода"] == node["ИдентификаторВхода"]
                    for n in nodes
                )
                if not has_op:
                    node["Ограничения"].append(
                        "В сохранённом прогоне измерения этого входа нет: «Не запускалось», не ноль."
                    )
    nodes[0]["СостояниеУзла"] = group_state(nodes[0])

    def main_candidate_rank(node):
        # T4R3: базовый .operation выше повторов .operation-repN и DOC-копий;
        # первый из равных побеждает (не последний встречный).
        is_doc = node["ИдентификаторУзла"].startswith("node-doc-posting.")
        is_operation = node["ИдентификаторУзла"].endswith(".operation")
        if is_operation and not is_doc:
            return 5
        if is_operation:
            return 4
        if not is_doc:
            return 3
        return 2

    main_node = None
    if main_code:
        best_rank = -1
        for node in nodes:
            if (
                node["ВидУзла"] == "Операция"
                and node["КодОперации"].upper() == main_code
                and node["СостояниеУзла"] == "Отклонение"
            ):
                rank = main_candidate_rank(node)
                if rank > best_rank:
                    main_node = node
                    best_rank = rank
        if main_node is None:
            best_rank = -1
            for node in nodes:
                if node["ВидУзла"] == "Операция" and node["КодОперации"].upper() == main_code:
                    rank = main_candidate_rank(node)
                    if rank > best_rank:
                        main_node = node
                        best_rank = rank
            if main_node is not None:
                main_node["Ограничения"].append(
                    f"Расхождение классификации: главная операция сводки «{main_code}», "
                    f"а узел в состоянии «{main_node['СостояниеУзла']}»."
                )
    if main_node is not None:
        seen_main = set()
        steps_main = 0
        current = main_node
        while current is not None and current["ИдентификаторРодителя"]:
            steps_main += 1
            if steps_main > 500 or current["ИдентификаторУзла"] in seen_main:
                main_node["Ограничения"].append("Подъём от главного узла оборван (цикл/предел).")
                break
            seen_main.add(current["ИдентификаторУзла"])
            current["Раскрыт"] = True
            current = node_by_id(current["ИдентификаторРодителя"])

    mark_merges(nodes)
    fill_hierarchy(nodes)

    links_summary = detect_links(inp.get("СвязиВетвей") or [])
    for text in links_summary["Ограничения"]:
        if text not in route_limits:
            route_limits.append(text)

    node_ids = {n["ИдентификаторУзла"] for n in nodes}
    for node in nodes:
        if node["ИдентификаторРодителя"] and node["ИдентификаторРодителя"] not in node_ids:
            node["СсылкаРодителяРазрешена"] = False
            node["Ограничения"].append(
                "Родитель узла отсутствует в дереве: ссылка оборвана и помечена."
            )
        if node["ИдентификаторИзмерения"] and node["ИдентификаторИзмерения"] not in by_id:
            node["Ограничения"].append("Измерение отсутствует во входе маршрута.")

    context = {
        "ИдентификаторПрогона": run_id,
        "ВерсияКонтрактаГостя": block.get("ВерсияКонтракта") or model.get("ВерсияКонтракта", ""),
        "ВерсияМетодики": passport.get("ВерсияМетодики", ""),
        "ВерсияМодели10": model.get("ВерсияМодели", ""),
        "ВерсияМаршрута": "route-ui/1",
        "СтатусПрогона": run_status,
        "ИдентификаторГлавнойОперации": main_code,
        "ИдентификаторВыбраннойОперации": "",
        "ИдентификаторКорняДерева": "route-root",
        "ИдентификаторВыбранногоУзла": "",
        "ИдентификаторСвязанногоКонтроля": "",
        "Покрытие": {
            "Проверено": (model.get("Покрытие") or {}).get("Проверено"),
            "Всего": (model.get("Покрытие") or {}).get("Всего"),
        },
    }
    return {
        "ВерсияМаршрута": "route-ui/1",
        "Контекст": context,
        "Узлы": nodes,
        "Дерево": nodes,
        "Измерения": measurements,
        "Выводы": conclusions,
        "Шаги": steps,
        "НеВключённыеВетки": branches,
        "Паспорт": passport,
        "ПарыИз": pairs,
        "ИдентификаторГлавногоУзла": main_node["ИдентификаторУзла"] if main_node else "",
        "Привязка038Подтверждена": binding038,
        "Участки": [
            {
                "ИдентификаторУчастка": slug_id,
                "ИдентификаторУзла": f"node-section-{slug_id}",
                "Заголовок": title,
            }
            for slug_id, title in SECTIONS
        ],
        "ВыполненныеШаги": sorted(executed_ids),
        "ОценкаПары": pair_evaluation,
        "СвязиВетвейОбнаружение": links_summary,
        "Ограничения": route_limits,
        "_by_id": by_id,
        "_by_obs": by_obs,
    }


def split_codes(text):
    parts = re.split(r"[+;]", str(text or ""))
    return [p.strip() for p in parts if p.strip()]


def get_branch(route, node_id):
    node = next((n for n in route["Узлы"] if n["ИдентификаторУзла"] == node_id), None)
    if node is None:
        return None
    # B1 канон слияния: канонический ID слитой строки = ID ребёнка-операции;
    # выбор группы-слияния возвращает полную ветвь ребёнка.
    requested_id = node["ИдентификаторУзла"]
    if node["ВидУзла"] == "Группа" and node.get("ПризнакСлияния"):
        children = [
            n
            for n in route["Узлы"]
            if n["ИдентификаторРодителя"] == node["ИдентификаторУзла"]
            and n["ВидУзла"] == "Операция"
            and n["ИдентификаторИзмерения"]
        ]
        if len(children) == 1:
            node = children[0]
    by_id = route["_by_id"]
    by_obs = route["_by_obs"]

    def linked_of(holder):
        result = []
        for ref in (holder or {}).get("СсылкиНаФакты") or []:
            m = by_id.get(ref) or by_obs.get(ref)
            if m is not None and m not in result:
                result.append(m)
        return result

    concl = next(
        (c for c in route["Выводы"] if c.get("Идентификатор") == node["ИдентификаторВывода"]),
        None,
    )
    if concl is None and node["ИдентификаторИзмерения"] in by_id:
        m = by_id[node["ИдентификаторИзмерения"]]
        for candidate in route["Выводы"]:
            if m in linked_of(candidate):
                concl = candidate
                break
    step = next(
        (s for s in route["Шаги"] if s.get("ИдентификаторШага") == node["ИдентификаторШага"]),
        None,
    )
    if step is None and concl is not None:
        step = next(
            (s for s in route["Шаги"] if s.get("ИдентификаторВывода") == concl.get("Идентификатор")),
            None,
        )
    branch_plan = next(
        (
            b for b in route["НеВключённыеВетки"]
            if b.get("ИдентификаторВывода")
            == (concl or {}).get("Идентификатор", node["ИдентификаторВывода"])
        ),
        None,
    )

    control_measurements = []
    for holder in (step, concl):
        for m in linked_of(holder):
            if m not in control_measurements:
                control_measurements.append(m)
    if node["ВидУзла"] == "ВыполненныйКонтроль" and node["ИдентификаторИзмерения"] in by_id:
        m = by_id[node["ИдентификаторИзмерения"]]
        if m not in control_measurements:
            control_measurements.append(m)
    if node["КодПравила"] == "R4":
        for mid in pair_measurement_ids(route["ПарыИз"]):
            if mid in by_id and by_id[mid] not in control_measurements:
                control_measurements.append(by_id[mid])
    control_ids = [
        m["ИдентификаторИзмерения"]
        for m in control_measurements
        if m["ИдентификаторИзмерения"] != node["ИдентификаторИзмерения"]
        or node["ВидУзла"] == "ВыполненныйКонтроль"
    ]

    hypothesis = ""
    alternative = ""
    if step:
        hyps = step.get("ГипотезыРазличаемые") or []
        if hyps:
            hypothesis = str(hyps[0])
        if len(hyps) >= 2:
            alternative = str(hyps[1])
    if concl:
        hypothesis = hypothesis or concl.get("Гипотеза", "")
        if not alternative and concl.get("Альтернативы"):
            alternative = str(concl["Альтернативы"][0])
    hypothesis_source = "Отсутствует"
    if step and (step.get("ГипотезыРазличаемые") or []):
        if str(step["ГипотезыРазличаемые"][0]).strip():
            hypothesis_source = "Шаг09"
    if hypothesis_source == "Отсутствует" and concl and concl.get("Гипотеза"):
        hypothesis_source = "Вывод03"
    # D10: навигационный вопрос входа — не гипотеза, а отдельный fallback.
    navigation_question = ENTRY_QUESTIONS.get(node["ИдентификаторВхода"], "") if node["ИдентификаторВхода"] else ""
    refutation = ""
    if step:
        refutation = step.get("ОпровергающееНаблюдение") or refutation
    if concl:
        refutation = refutation or concl.get("ОпровергающееНаблюдение", "")
    interpretation = ""
    if step:
        interpretation = step.get("ИнтерпретацияИсходов") or interpretation
    if concl:
        interpretation = interpretation or concl.get("ИнтерпретацияИсходов", "")
    criterion = ""
    if step:
        criterion = step.get("КритерийПовторногоЗамера") or criterion
    if concl:
        criterion = criterion or concl.get("КритерийПовторногоЗамера", "")
    code_basis = ""
    if step:
        code_basis = step.get("КодДоступнойПроверки", "") or code_basis
    if concl:
        code_basis = code_basis or concl.get("КодДоступнойПроверки", "")

    question = {
        "ГипотезаПроверяемая": hypothesis,
        "Альтернатива": alternative,
        "РазличающееНаблюдение": refutation,
        "УсловиеПроведения": (step or {}).get("УсловиеПроведения")
        or (concl or {}).get("УсловиеПроведения", ""),
        "ИнтерпретацияИсходов": interpretation,
        "КритерийПовторногоЗамера": criterion,
        "ОснованиеВыбора": {
            "ИдентификаторШага": (step or {}).get("ИдентификаторШага", node["ИдентификаторШага"]),
            "КодПравила": (step or concl or {}).get("КодПравила", node["КодПравила"]),
            "КодДоступнойПроверки": code_basis,
        },
        "НавигационныйВопросВхода": navigation_question,
        "ИсточникГипотезы": hypothesis_source,
    }

    codes = []
    if step and step.get("КодыПроверок"):
        codes = [str(c).strip() for c in step["КодыПроверок"] if str(c).strip()]
    if not codes and step:
        codes = split_codes(step.get("КодДоступнойПроверки", ""))
    if not codes and concl:
        codes = split_codes(concl.get("КодДоступнойПроверки", ""))
    action_limits = []
    if any(c.upper() == "FILE_FLUSH_ACK" or c == "038" for c in codes):
        action_limits.append(
            "038 FILE_FLUSH_ACK никогда не исполняемый код: временный файл гостя, журнал СУБД не измеряет."
        )
    codes = [c for c in codes if c.upper() != "FILE_FLUSH_ACK" and c != "038"]
    passport_map = {
        p.get("Код"): p
        for p in (route["Паспорт"].get("Проверки") or [])
        if isinstance(p, dict)
    }
    available = bool(codes)
    reasons = []
    rule_code = (
        (step or {}).get("КодПравила")
        or (concl or {}).get("КодПравила")
        or node["КодПравила"]
        or ""
    ).upper()
    # M5/D3: пустые коды — первой причиной, человеческим текстом экрана;
    # R5 (конкуренция ключей) требует подтверждённого перекрытия сеансов.
    if not codes:
        reasons.append(
            "Для проверки нужны два одновременных сеанса."
            if rule_code == "R5"
            else "Автоматическая проверка недоступна."
        )
    for code in codes:
        check = passport_map.get(code)
        if check is None:
            available = False
            reasons.append(
                "Проверка недоступна: такая проверка не предусмотрена для этого стенда."
            )
            action_limits.append(
                f"Код «{code}» отсутствует в паспорте 01: доступность не предполагается."
            )
        elif check.get("Доступно") is not True:
            available = False
            check_reason = str(check.get("Причина") or "")
            reasons.append(
                "Проверка недоступна"
                + (f": {check_reason}" if check_reason else ".")
            )
            action_limits.append(
                f"Код «{code}» недоступен по паспорту 01"
                + (f": {check_reason}" if check_reason else ".")
            )
    passport_full = route["Паспорт"] or {}
    availability = passport_full.get("Доступность") or {}

    def context_available(name):
        record = availability.get(name)
        if not isinstance(record, dict):
            return False
        return record.get("Доступно") is True or record.get("Состояние") == "Доступно"

    if rule_code in ("R3", "R5"):
        if not context_available("ФоновыеЗадания"):
            available = False
            reasons.append(
                "Проверка недоступна: фоновые задания не подтверждены для этого стенда; "
                "пробы требуют одновременной работы сеансов — это отсутствие данных, "
                "а не отрицательный результат."
            )
        if passport_full.get("РежимИБ") != "Клиент-серверный":
            available = False
            mode_now = str(passport_full.get("РежимИБ") or "") or "не указан"
            reasons.append(
                f"Проверка недоступна: нужен клиент-серверный режим ИБ (сейчас: {mode_now}); "
                "при текущем режиме пробы недоступны — это отсутствие данных, "
                "а не отрицательный результат."
            )
    if rule_code == "R7" and not context_available("КлиентскиеВызовы"):
        available = False
        reasons.append(
            "Проверка недоступна: клиентские вызовы не подтверждены для этого стенда; "
            "сетевой контроль серверным каталогом не различается."
        )

    pair_eval = route.get("ОценкаПары") or empty_pair_evaluation()
    suitable_control = bool(node.get("КонтрольПригоден")) or (
        rule_code == "R4" and bool(pair_eval.get("Пригодна"))
    )
    if not suitable_control and step is not None:
        if step.get("ИдентификаторШага", node["ИдентификаторШага"]) in (
            route.get("ВыполненныеШаги") or []
        ):
            suitable_control = any(
                measurement_outcome(m) == "Пригоден"
                and (
                    m["ИдентификаторИзмерения"] != node["ИдентификаторИзмерения"]
                    or node["ВидУзла"] == "ВыполненныйКонтроль"
                )
                for m in control_measurements
            )

    branch_type = (branch_plan or {}).get("ТипВетки", "")
    state_data = (concl or {}).get("СостояниеДанных", "")
    evidence_type = (concl or {}).get("ТипСвидетельства", "")
    has_both_tx = "TX_SINGLE_COMMIT" in codes and "TX_BATCH_COMMIT" in codes
    if suitable_control:
        action_type = "НетДействия"
        executor = "TX_PAIR_059_060" if rule_code == "R4" else ""
        reasons.append(
            "Контроль уже выполнен и пригоден: повторный запуск не предлагается (уже выполнен)."
        )
    elif branch_type == "НетДоступногоКонтроля":
        action_type = (
            "ПодготовитьЗаявку"
            if (branch_plan or {}).get("ЗаявкаСледующегоУровня")
            else "НетДействия"
        )
        executor = ""
    elif state_data == "Штатные":
        action_type = "НетДействия"
        executor = ""
    elif (
        state_data in ("Ошибочные", "Отсутствующие", "Неполные")
        or evidence_type in ("Ошибка", "Отсутствует")
    ):
        action_type = "ПовторПробы"
        executor = node["КодОперации"]
    elif has_both_tx:
        action_type = "ПараTX"
        executor = "TX_PAIR_059_060"
    elif codes:
        action_type = "КонтрольнаяПроба"
        executor = code_basis or codes[0]
    else:
        action_type = "НетДействия"
        executor = ""

    outcomes = []
    if interpretation:
        outcomes.append({"КодИсхода": "Подтверждено", "ВлияниеНаВывод": interpretation})
    if refutation:
        outcomes.append(
            {
                "КодИсхода": "Опровергнуто",
                "ВлияниеНаВывод": "Различающее наблюдение: " + refutation,
            }
        )
    if criterion:
        outcomes.append({"КодИсхода": "Шум", "ВлияниеНаВывод": criterion})
    if not available or action_type == "НетДействия":
        outcomes.append({"КодИсхода": "Недоступно", "ВлияниеНаВывод": "; ".join(reasons)})

    action = {
        "ТипДействия": action_type,
        "КодИсполнителя": executor,
        "ИдентификаторШага": (step or {}).get("ИдентификаторШага", node["ИдентификаторШага"]),
        "ДоступноИзПаспорта": bool(available and action_type != "НетДействия" and not suitable_control),
        "Ограничения": action_limits,
        "ПричинаОтказа": "; ".join(reasons),
        "ОжидаемыеИсходы": outcomes,
    }

    limits = list(node["Ограничения"])
    if concl and concl.get("ДиагностикаПоКомпонентуИсключена") is True:
        limits.append(
            "Измерена задержка участка целиком: конкретный компонент внутри участка не диагностируется."
        )
    verdict = (concl or {}).get("Вердикт", "")
    external = (concl or {}).get("СтатусВнешнейГипотезы", "")
    if verdict == "Подтверждено" and not suitable_control:
        limits.append(
            "Вердикт 03 без исполненного пригодного контроля ветвь не подтверждает. ТребуетсяКонтроль."
        )
    if rule_code == "R4" and pair_eval.get("ЕстьПара") and not pair_eval.get("Пригодна"):
        for reason in pair_eval.get("Причины") or []:
            if reason not in limits:
                limits.append(reason)
    next_action = (branch_plan or {}).get("Действие", "") or (step or {}).get(
        "СледующееДействие", ""
    )
    if suitable_control and verdict == "Подтверждено":
        branch_state = "Подтверждена"
    elif suitable_control and verdict == "В пределах бюджета в этом опыте":
        branch_state = "Опровергнута"
    elif external == "Гипотеза" and not suitable_control:
        branch_state = "НужнаВнешняяПроверка"
    else:
        branch_state = "Неопределённо"
    result = {
        "ИдентификаторыИзмеренийКонтроля": control_ids,
        "Вердикт": verdict,
        "УверенностьЛокализации": (concl or {}).get("УверенностьЛокализации", ""),
        "СтатусВнешнейГипотезы": external,
        "ПределыВывода": limits,
        "Адресат": (concl or {}).get("Адресат", ""),
        "СледующееДействие": next_action,
        "СостояниеВетви": branch_state,
    }
    main_path = []
    main_id = route.get("ИдентификаторГлавногоУзла", "")
    if main_id:
        main_path_node = next(
            (n for n in route["Узлы"] if n["ИдентификаторУзла"] == main_id), None
        )
        if main_path_node is not None:
            main_path = ancestors_of(route["Узлы"], main_path_node) + [main_id]
    return {
        "ИдентификаторУзла": node["ИдентификаторУзла"],
        "Узел": node,
        "Вопрос": question,
        "Действие": action,
        "Итог": result,
        "Ограничения": limits + [t for t in action_limits if t not in limits],
        "СостояниеУзла": node["СостояниеУзла"],
        "ИдентификаторЗапрошенногоУзла": requested_id,
        "ИдентификаторыПредков": ancestors_of(route["Узлы"], node),
        "ПутьКГлавномуУзлу": main_path,
    }


def active_branch(route, selected_id=""):
    main_code = route["Контекст"]["ИдентификаторГлавнойОперации"]
    main_node_id = route["ИдентификаторГлавногоУзла"]
    wanted = selected_id or main_node_id or "route-root"
    branch = get_branch(route, wanted)
    if branch is None:
        return {
            "Доступно": False,
            "Причина": f"Узел «{wanted}» отсутствует в маршруте текущего прогона.",
            "ИдентификаторВыбранногоУзла": selected_id,
            "ИдентификаторВыбраннойОперации": "",
            "ИдентификаторГлавнойОперации": main_code,
            "ИдентификаторГлавногоУзла": main_node_id,
            "Ветвь": None,
            "ИдентификаторыПредков": [],
            "ПутьКГлавномуУзлу": [],
        }
    return {
        "Доступно": True,
        "Причина": "",
        "ИдентификаторВыбранногоУзла": branch["ИдентификаторУзла"],
        "ИдентификаторВыбраннойОперации": branch["Узел"]["КодОперации"],
        "ИдентификаторГлавнойОперации": main_code,
        "ИдентификаторГлавногоУзла": main_node_id,
        "Ветвь": branch,
        "Вопрос": branch["Вопрос"],
        "Действие": branch["Действие"],
        "Итог": branch["Итог"],
        "Ограничения": branch["Ограничения"],
        "ИдентификаторыПредков": branch["ИдентификаторыПредков"],
        "ПутьКГлавномуУзлу": branch["ПутьКГлавномуУзлу"],
    }


# ---------------------------------------------------------------------------
# Minimal synthetic input (mirrors block guest/1 + model 10 + UI03 data)
# ---------------------------------------------------------------------------


def measurement(code, method, value, budget, status="ОК", name=None):
    return {
        "ИдентификаторИзмерения": f"{RUN_ID}|{code}|0|0",
        "ИдентификаторПрогона": RUN_ID,
        "ИдентификаторТочки": code,
        "КодПробыМетодики": method,
        "КодМетрики": code.lower(),
        "НомерПовтора": 0,
        "НомерПопытки": 0,
        "ИдентификаторНаблюденияГостя": f"obs-{code}-1",
        "НаименованиеПробы": name or code,
        "Значение": value,
        "Единица": "мс",
        "Бюджет": budget,
        "Статус": status,
        "Источник": "BSL",
    }


def base_input():
    measurements = [
        measurement("DOC_POSTING", "080", 1.8, 2.0, name="Проведение документа"),
        measurement("BSL_ADAPTIVE_SPEED", "026", 900, 500, status="Замедление", name="Вычисления BSL"),
        measurement("MEM_COLLECTION", "033", 100, 200, name="Операции с коллекциями"),
        measurement("DB_POINT_QUERY", "047", 4, 5, name="Точечное чтение"),
        measurement("DB_JOIN_SORT", "054", 6, 10, name="Соединение и сортировка"),
        measurement("TX_SPLIT_COMMIT", "059", 18, 5, status="Замедление", name="Раздельная фиксация"),
        measurement("TX_BATCH_COMMIT", "060", 4, 5, name="Пакетная фиксация"),
    ]
    conclusions = [
        {
            "Идентификатор": "rule-R4-obs-TX_SPLIT_COMMIT-1",
            "КодПравила": "R4",
            "Операция": "tx.commit.mean_ms",
            "ИзмеренныйУчасток": "Сервер 1С ↔ СУБД",
            "Значение": 18,
            "Единица": "мс",
            "Бюджет": 5,
            "ТипСвидетельства": "Прямое измерение",
            "СостояниеДанных": "Отклонение",
            "Вердикт": "Не определено",
            "УверенностьЛокализации": "Средняя",
            "СтатусВнешнейГипотезы": "Не определена",
            "Гипотеза": "Задержка зависит от числа фиксаций",
            "Альтернативы": ["Эффекта пакетирования в этой серии нет"],
            "КодДоступнойПроверки": "TX_SINGLE_COMMIT;TX_BATCH_COMMIT",
            "УсловиеПроведения": "Один фактор — число записей на транзакцию при том же объёме",
            "ИнтерпретацияИсходов": "Пакет быстрее при том же объёме — эффект пакетирования как фактор серии установлен одной стороной",
            "КритерийПовторногоЗамера": "Повтор пары при том же объёме; различимость по ступеням 02",
            "ОпровергающееНаблюдение": "Если пара при признаке ЭффектНеОбнаружен даёт сопоставимые задержки, гипотеза об эффекте пакетирования в этой серии опровергается",
            "Адресат": "Администратор СУБД",
            "ДиагностикаПоКомпонентуИсключена": True,
            "СсылкиНаФакты": ["obs-TX_SPLIT_COMMIT-1", "obs-TX_BATCH_COMMIT-1"],
        },
        {
            "Идентификатор": "rule-R1-obs-BSL_ADAPTIVE_SPEED-1",
            "КодПравила": "R1",
            "Операция": "bsl.iteration.mean_ns",
            "ИзмеренныйУчасток": "rphost",
            "Значение": 900,
            "Единица": "нс",
            "Бюджет": 500,
            "ТипСвидетельства": "Прямое измерение",
            "СостояниеДанных": "Отклонение",
            "Вердикт": "Не определено",
            "УверенностьЛокализации": "Низкая",
            "СтатусВнешнейГипотезы": "Гипотеза",
            "Гипотеза": "Замедление BSL зависит от нагрузки",
            "Альтернативы": ["Замедление устойчиво независимо от нагрузки"],
            "КодДоступнойПроверки": "RPHOST_SATURATION",
            "УсловиеПроведения": "Один фактор — нагрузка при том же объёме",
            "ИнтерпретацияИсходов": "В покое укладывается в бюджет — зависимость от нагрузки усилена",
            "КритерийПовторногоЗамера": "Повтор в покое тем же кодом",
            "ОпровергающееНаблюдение": "Если повтор в покое укладывается в бюджет, а замедление под нагрузкой не повторяется, гипотеза опровергнута",
            "Адресат": "Администратор ВМ",
            "ДиагностикаПоКомпонентуИсключена": True,
            "СсылкиНаФакты": ["obs-BSL_ADAPTIVE_SPEED-1"],
        },
        {
            "Идентификатор": "rule-R2-obs-MEM_COLLECTION-1",
            "КодПравила": "R2",
            "Операция": "bsl.working_set.elapsed_ms",
            "ИзмеренныйУчасток": "rphost",
            "Значение": 100,
            "Единица": "мс",
            "Бюджет": 200,
            "ТипСвидетельства": "Прямое измерение",
            "СостояниеДанных": "Штатные",
            "Вердикт": "В пределах бюджета в этом опыте",
            "УверенностьЛокализации": "Не определена",
            "СтатусВнешнейГипотезы": "Не требуется",
            "Гипотеза": "Рост связан с объёмом выделений",
            "Альтернативы": [],
            "КодДоступнойПроверки": "PROCESS_MEM_GROWTH",
            "УсловиеПроведения": "",
            "ИнтерпретацияИсходов": "",
            "КритерийПовторногоЗамера": "",
            "ОпровергающееНаблюдение": "",
            "Адресат": "Администратор ОС",
            "ДиагностикаПоКомпонентуИсключена": False,
            "СсылкиНаФакты": ["obs-MEM_COLLECTION-1"],
        },
    ]
    steps = [
        {
            "ИдентификаторШага": "P09-R4-TX_SINGLE_COMMIT+TX_BATCH_COMMIT",
            "КодПравила": "R4",
            "ИдентификаторВывода": "rule-R4-obs-TX_SPLIT_COMMIT-1",
            "Операция": "tx.commit.mean_ms",
            "ИзмеренныйУчасток": "Сервер 1С ↔ СУБД",
            "ГипотезыРазличаемые": [
                "Эффект пакетирования: 060 заметно быстрее 059 при одинаковом объёме",
                "Эффекта пакетирования нет: 059 и 060 сопоставимы",
            ],
            "КодДоступнойПроверки": "TX_SINGLE_COMMIT+TX_BATCH_COMMIT",
            "КодыПроверок": ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"],
            "УсловиеПроведения": "Один фактор — число записей на транзакцию при одинаковом объёме и независимых ключах",
            "ИнтерпретацияИсходов": "Направление принимается только из сравнения ступеней 02",
            "КритерийПовторногоЗамера": "Повтор после изменения одного фактора",
            "ОпровергающееНаблюдение": "Если пара даёт сопоставимые задержки, гипотеза об эффекте пакетирования в этой серии опровергается",
            "СсылкиНаФакты": ["obs-TX_SPLIT_COMMIT-1"],
            "Адресат": "Администратор СУБД",
        }
    ]
    passport = {
        "ВерсияМетодики": "0.0.3",
        "Проверки": [
            {"Код": "TX_SINGLE_COMMIT", "Доступно": True, "Причина": ""},
            {"Код": "TX_BATCH_COMMIT", "Доступно": True, "Причина": ""},
            {"Код": "RPHOST_SATURATION", "Доступно": True, "Причина": ""},
            {"Код": "PROCESS_MEM_GROWTH", "Доступно": True, "Причина": ""},
        ],
        "Доступность": {
            "ФоновыеЗадания": {"Доступно": False, "Состояние": "Недоступно"},
            "КлиентскиеВызовы": {"Доступно": False, "Состояние": "Недоступно"},
        },
    }
    block = {
        "ВерсияКонтракта": "guest/1",
        "ИдентификаторПрогона": RUN_ID,
        "СтатусПрогона": "Завершён",
        "Наблюдения": [],
        "Выводы": conclusions,
        "ПланДиагностики": {
            "Решение": "План",
            "ПланПолный": True,
            "Шаги": steps,
            "НеВключённыеВетки": [],
            "СрезанныеШаги": [],
            "ВыполненныеШаги": [],
        },
        "Паспорт": passport,
    }
    model = {
        "ВерсияМодели": "10-1.0",
        "ВерсияКонтракта": "guest/1",
        "ИдентификаторПрогона": RUN_ID,
        "СтатусПрогона": "Завершён",
        "Покрытие": {"Проверено": 7, "Всего": 7, "Непокрытое": []},
        "ВыводыПоУчасткам": [],
        "Измерения": [],
    }
    return {
        "Модель10": model,
        "Блокguest1": block,
        "ИзмеренияМаршрута": measurements,
        "ПарыИз": [],
        "ГлавнаяОперацияСводки": "TX_SPLIT_COMMIT",
    }


def node_by_id(route, node_id):
    return next(
        (n for n in route["Узлы"] if n["ИдентификаторУзла"] == node_id), None
    )


# ---------------------------------------------------------------------------
# Mirror behaviour tests
# ---------------------------------------------------------------------------


class RouteMirrorTests(unittest.TestCase):
    def test_nine_entries_and_absent_client_load(self):
        # T1 честная замена плоского пина: девять входов — узлы Категории
        # «Вход» в порядке ENTRIES; группы первого уровня — участки.
        route = build_route(base_input())
        entry_ids = [
            n["ИдентификаторВхода"]
            for n in route["Узлы"]
            if n["ВидУзла"] == "Группа" and n["КатегорияУзла"] == "Вход"
        ]
        self.assertEqual(
            entry_ids,
            [e[0] for e in ENTRIES],
        )
        self.assertEqual(
            [s["Заголовок"] for s in route["Участки"]],
            [t for _slug, t in SECTIONS],
        )
        root_children = [
            n["Заголовок"]
            for n in route["Узлы"]
            if n["ИдентификаторРодителя"] == "route-root"
        ]
        self.assertEqual(
            root_children,
            [t for _slug, t in SECTIONS] + ["Прочие наблюдения"],
        )
        # Таблица вход -> родитель в иерархии участков.
        expected_parents = {
            "node-doc-posting": "node-section-app-operations",
            "node-bsl-adaptive-speed": "node-section-server-1c.processor",
            "node-mem-collection": "node-section-server-1c.memory",
            "node-db-point-query": "node-section-database.reading",
            "node-db-join-sort": "node-section-database.reading",
            "node-tx-split-commit": "node-section-database.writing",
            "node-tx-batch-commit": "node-section-database.writing",
            "node-client-response": "node-section-client",
            "node-load-peak": "node-section-load-tests",
        }
        for node_id, parent_id in expected_parents.items():
            node = node_by_id(route, node_id)
            self.assertIsNotNone(node, node_id)
            self.assertEqual(node["ИдентификаторРодителя"], parent_id, node_id)
        # Состояния участков снизу вверх; пустые — не «ВБюджете».
        self.assertEqual(
            node_by_id(route, "node-section-server-1c")["СостояниеУзла"],
            "Отклонение",
        )
        self.assertEqual(
            node_by_id(route, "node-section-database")["СостояниеУзла"],
            "Отклонение",
        )
        storage = node_by_id(route, "node-section-storage")
        self.assertEqual(storage["СостояниеУзла"], "НеЗапускалось")
        self.assertEqual(storage["ПолнотаГруппы"], "НетДанных")
        self.assertEqual(
            node_by_id(route, "node-section-network")["СостояниеУзла"],
            "НеЗапускалось",
        )
        # Путь к главному узлу: корень -> участки -> ... -> главная операция.
        active = active_branch(route)
        self.assertEqual(
            active["ПутьКГлавномуУзлу"],
            [
                "route-root",
                "node-section-database",
                "node-section-database.writing",
                "node-tx-split-commit",
                "node-tx-split-commit.operation",
            ],
        )
        check = node_by_id(
            route,
            "node-tx-split-commit.check-r4.tx-single-commit-tx-batch-commit",
        )
        self.assertEqual(
            check["ИдентификаторРодителя"],
            "node-section-database.writing.tx-compare",
        )
        for node_id in ("node-client-response", "node-load-peak"):
            node = node_by_id(route, node_id)
            self.assertIsNotNone(node, node_id)
            self.assertEqual(node["СостояниеУзла"], "НеЗапускалось")
            self.assertEqual(node["ПолнотаГруппы"], "НетДанных")
            self.assertTrue(
                any("не ноль" in text for text in node["Ограничения"]),
                node["Ограничения"],
            )
        self.assertIsNotNone(node_by_id(route, "route-root"))

    def test_doc_reuses_point_measurement_one_contribution(self):
        route = build_route(base_input())
        point_id = f"{RUN_ID}|DB_POINT_QUERY|0|0"
        own = node_by_id(route, "node-db-point-query.operation")
        in_doc = node_by_id(route, "node-doc-posting.db-point-query")
        self.assertIsNotNone(own)
        self.assertIsNotNone(in_doc)
        self.assertEqual(own["ИдентификаторИзмерения"], point_id)
        self.assertEqual(in_doc["ИдентификаторИзмерения"], point_id)
        self.assertNotEqual(own["ИдентификаторУзла"], in_doc["ИдентификаторУзла"])
        ids = [m["ИдентификаторИзмерения"] for m in route["Измерения"]]
        self.assertEqual(ids.count(point_id), 1)
        self.assertEqual(len(ids), 7)

    def test_duplicate_measurement_id_deduped(self):
        inp = base_input()
        inp["ИзмеренияМаршрута"].append(dict(inp["ИзмеренияМаршрута"][3]))
        route = build_route(inp)
        ids = [m["ИдентификаторИзмерения"] for m in route["Измерения"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(
            any("Дублирующийся" in text for text in route["Ограничения"])
        )

    def test_main_default_and_branch_switch_keeps_main(self):
        route = build_route(base_input())
        default = active_branch(route)
        self.assertTrue(default["Доступно"])
        self.assertEqual(
            default["ИдентификаторВыбранногоУзла"],
            "node-tx-split-commit.operation",
        )
        self.assertEqual(default["ИдентификаторВыбраннойОперации"], "TX_SPLIT_COMMIT")
        self.assertEqual(default["ИдентификаторГлавнойОперации"], "TX_SPLIT_COMMIT")

        switched = active_branch(route, "node-bsl-adaptive-speed.operation")
        self.assertTrue(switched["Доступно"])
        self.assertEqual(switched["ИдентификаторВыбраннойОперации"], "BSL_ADAPTIVE_SPEED")
        # Главное отклонение сводки при смене ветви не меняется.
        self.assertEqual(switched["ИдентификаторГлавнойОперации"], "TX_SPLIT_COMMIT")
        self.assertEqual(
            switched["Вопрос"]["ГипотезаПроверяемая"],
            "Замедление BSL зависит от нагрузки",
        )
        self.assertNotEqual(
            switched["Вопрос"]["ГипотезаПроверяемая"],
            default["Вопрос"]["ГипотезаПроверяемая"],
        )

    def test_unknown_node_is_unavailable_not_substituted(self):
        route = build_route(base_input())
        active = active_branch(route, "node-not-existing")
        self.assertFalse(active["Доступно"])
        self.assertIsNone(active["Ветвь"])
        self.assertEqual(active["ИдентификаторГлавнойОперации"], "TX_SPLIT_COMMIT")

    def test_tx_pair_action_refutation_and_not_confirmed_without_fact(self):
        route = build_route(base_input())
        branch = get_branch(route, "node-tx-split-commit.operation")
        self.assertIsNotNone(branch)
        self.assertEqual(branch["Действие"]["ТипДействия"], "ПараTX")
        self.assertEqual(branch["Действие"]["КодИсполнителя"], "TX_PAIR_059_060")
        self.assertTrue(branch["Действие"]["ДоступноИзПаспорта"])
        outcome_codes = {o["КодИсхода"] for o in branch["Действие"]["ОжидаемыеИсходы"]}
        self.assertIn("Подтверждено", outcome_codes)
        self.assertIn("Опровергнуто", outcome_codes)
        self.assertIn("Шум", outcome_codes)
        self.assertIn("опровергается", branch["Вопрос"]["РазличающееНаблюдение"])
        # Предложенный шаг без факта контроля гипотезу не подтверждает.
        self.assertNotEqual(branch["Итог"]["СостояниеВетви"], "Подтверждена")
        self.assertTrue(
            any("участка целиком" in text for text in branch["Ограничения"]),
            branch["Ограничения"],
        )

        check = node_by_id(
            route,
            "node-tx-split-commit.check-r4.tx-single-commit-tx-batch-commit",
        )
        self.assertIsNotNone(check)
        self.assertEqual(check["ВидУзла"], "ПроверкаГипотезы")
        self.assertEqual(check["СостояниеУзла"], "Предложено")

    def test_executed_pair_confirms_only_with_fact(self):
        inp = base_input()
        inp["Блокguest1"]["Выводы"][0]["Вердикт"] = "Подтверждено"
        pair_single = measurement("TX_TRIAGE_SINGLE", "059", 18, 5, status="Замедление")
        pair_single["ФактическийОбъём"] = 15
        pair_single["ЕдиницаОбъёма"] = "записей"
        pair_batch = measurement("TX_TRIAGE_BATCH", "060", 4, 5)
        pair_batch["ФактическийОбъём"] = 15
        pair_batch["ЕдиницаОбъёма"] = "записей"
        inp["ИзмеренияМаршрута"].extend([pair_single, pair_batch])
        inp["ПарыИз"] = [
            {
                "ТипПары": "TX_PAIR_059_060",
                "ИдентификаторДиагностическогоПрогона": "RUN-TX",
                "КодИсходнойПробы": "TX_SPLIT_COMMIT",
                "Измерения": [
                    f"{RUN_ID}|TX_TRIAGE_SINGLE|0|0",
                    f"{RUN_ID}|TX_TRIAGE_BATCH|0|0",
                ],
            }
        ]
        route = build_route(inp)
        check = node_by_id(
            route,
            "node-tx-split-commit.check-r4.tx-single-commit-tx-batch-commit",
        )
        self.assertIsNotNone(check)
        self.assertEqual(check["ВидУзла"], "ВыполненныйКонтроль")
        branch = get_branch(route, check["ИдентификаторУзла"])
        self.assertEqual(branch["Итог"]["СостояниеВетви"], "Подтверждена")
        self.assertIn(
            f"{RUN_ID}|TX_TRIAGE_SINGLE|0|0",
            branch["Итог"]["ИдентификаторыИзмеренийКонтроля"]
            + branch["Итог"]["ИдентификаторыИзмеренийКонтроля"],
        )

    def _pair_input(self, verdict="Подтверждено", state="", volume_single=15, volume_batch=15):
        inp = base_input()
        inp["Блокguest1"]["Выводы"][0]["Вердикт"] = verdict
        pair_single = measurement("TX_TRIAGE_SINGLE", "059", 18, 5, status="Замедление")
        pair_batch = measurement("TX_TRIAGE_BATCH", "060", 4, 5)
        if volume_single is not None:
            pair_single["ФактическийОбъём"] = volume_single
            pair_single["ЕдиницаОбъёма"] = "записей"
        if volume_batch is not None:
            pair_batch["ФактическийОбъём"] = volume_batch
            pair_batch["ЕдиницаОбъёма"] = "записей"
        inp["ИзмеренияМаршрута"].extend([pair_single, pair_batch])
        pair = {
            "ТипПары": "TX_PAIR_059_060",
            "ИдентификаторДиагностическогоПрогона": "RUN-TX",
            "КодИсходнойПробы": "TX_SPLIT_COMMIT",
            "Измерения": [
                f"{RUN_ID}|TX_TRIAGE_SINGLE|0|0",
                f"{RUN_ID}|TX_TRIAGE_BATCH|0|0",
            ],
        }
        if state:
            pair["Состояние"] = state
        inp["ПарыИз"] = [pair]
        return inp

    def test_ce1_verdict_without_executed_control_not_confirmed(self):
        inp = base_input()
        inp["Блокguest1"]["Выводы"][0]["Вердикт"] = "Подтверждено"
        route = build_route(inp)
        branch = get_branch(route, "node-tx-split-commit.operation")
        self.assertIsNotNone(branch)
        self.assertNotEqual(branch["Итог"]["СостояниеВетви"], "Подтверждена")
        self.assertEqual(branch["Итог"]["СостояниеВетви"], "Неопределённо")
        self.assertTrue(
            any("ТребуетсяКонтроль" in t for t in branch["Ограничения"]),
            branch["Ограничения"],
        )

    def test_ce2_pair_noise_and_volume_mismatch_not_executed_control(self):
        inp = self._pair_input(state="Шум", volume_single=100, volume_batch=10)
        route = build_route(inp)
        check = node_by_id(
            route, "node-tx-split-commit.check-r4.tx-single-commit-tx-batch-commit"
        )
        self.assertIsNotNone(check)
        self.assertNotEqual(check["ВидУзла"], "ВыполненныйКонтроль")
        self.assertEqual(check["СостояниеУзла"], "Недоступно")
        joined = " ".join(check["Ограничения"])
        self.assertIn("Шум", joined)
        self.assertIn("не равен", joined)
        branch = get_branch(route, check["ИдентификаторУзла"])
        self.assertNotEqual(branch["Итог"]["СостояниеВетви"], "Подтверждена")

    def test_ce2_pair_volume_absent_not_confirmed(self):
        inp = self._pair_input(volume_single=None, volume_batch=None)
        route = build_route(inp)
        check = node_by_id(
            route, "node-tx-split-commit.check-r4.tx-single-commit-tx-batch-commit"
        )
        self.assertIsNotNone(check)
        self.assertNotEqual(check["ВидУзла"], "ВыполненныйКонтроль")
        self.assertTrue(
            any("объём не зафиксирован" in t for t in check["Ограничения"]),
            check["Ограничения"],
        )
        branch = get_branch(route, check["ИдентификаторУзла"])
        self.assertNotEqual(branch["Итог"]["СостояниеВетви"], "Подтверждена")

    def test_adv1_side_value_absent_pair_not_suitable(self):
        inp = self._pair_input()
        for m in inp["ИзмеренияМаршрута"]:
            if m["ИдентификаторТочки"] == "TX_TRIAGE_SINGLE":
                m["Значение"] = None
        route = build_route(inp)
        check = node_by_id(
            route, "node-tx-split-commit.check-r4.tx-single-commit-tx-batch-commit"
        )
        self.assertIsNotNone(check)
        self.assertNotEqual(check["ВидУзла"], "ВыполненныйКонтроль")
        self.assertTrue(
            any("без пригодного значения" in t for t in check["Ограничения"]),
            check["Ограничения"],
        )
        branch = get_branch(route, check["ИдентификаторУзла"])
        self.assertNotEqual(branch["Итог"]["СостояниеВетви"], "Подтверждена")

    def test_adv4_empty_volume_unit_not_suitable(self):
        inp = self._pair_input()
        for m in inp["ИзмеренияМаршрута"]:
            if m["ИдентификаторТочки"] == "TX_TRIAGE_BATCH":
                m["ЕдиницаОбъёма"] = ""
        route = build_route(inp)
        check = node_by_id(
            route, "node-tx-split-commit.check-r4.tx-single-commit-tx-batch-commit"
        )
        self.assertIsNotNone(check)
        self.assertNotEqual(check["ВидУзла"], "ВыполненныйКонтроль")
        self.assertTrue(
            any("Единица объёма" in t for t in check["Ограничения"]),
            check["Ограничения"],
        )
        branch = get_branch(route, check["ИдентификаторУзла"])
        self.assertNotEqual(branch["Итог"]["СостояниеВетви"], "Подтверждена")

    def test_ce5_suitable_pair_not_reproposed(self):
        inp = self._pair_input()
        route = build_route(inp)
        for node_id in (
            "node-tx-split-commit.operation",
            "node-tx-split-commit.check-r4.tx-single-commit-tx-batch-commit",
        ):
            branch = get_branch(route, node_id)
            self.assertIsNotNone(branch, node_id)
            self.assertEqual(branch["Действие"]["ТипДействия"], "НетДействия")
            self.assertFalse(branch["Действие"]["ДоступноИзПаспорта"])
            self.assertIn("уже выполнен", branch["Действие"]["ПричинаОтказа"])

    def test_ce6_038_never_executable_even_with_full_binding(self):
        inp = base_input()
        step = inp["Блокguest1"]["ПланДиагностики"]["Шаги"][0]
        step["КодыПроверок"] = ["FILE_FLUSH_ACK"]
        step["КодДоступнойПроверки"] = "FILE_FLUSH_ACK"
        inp["Блокguest1"]["Паспорт"]["Проверки"].append(
            {"Код": "FILE_FLUSH_ACK", "Доступно": True, "Причина": ""}
        )
        inp["Блокguest1"]["Привязка038"] = {
            "ЦелевойПуть": "/tmp/guest-tmp",
            "УстройствоИлиMount": "/dev/guest",
            "ЖурналСУБДПодтверждён": True,
            "СинхронностьПодтверждена": True,
        }
        route = build_route(inp)
        branch = get_branch(route, "node-tx-split-commit.operation")
        self.assertIsNotNone(branch)
        self.assertNotEqual(branch["Действие"]["ТипДействия"], "КонтрольнаяПроба")
        self.assertNotEqual(branch["Действие"]["КодИсполнителя"], "FILE_FLUSH_ACK")
        joined = " ".join(branch["Ограничения"])
        self.assertIn("временный файл", joined)
        self.assertIn("журнал СУБД не измеряет", joined)

    def test_ce3_zero_value_not_in_budget(self):
        inp = base_input()
        zero = dict(inp["ИзмеренияМаршрута"][2])
        zero["Значение"] = 0
        zero["Статус"] = "ОК"
        inp["ИзмеренияМаршрута"][2] = zero
        route = build_route(inp)
        mem = node_by_id(route, "node-mem-collection.operation")
        self.assertIsNotNone(mem)
        self.assertEqual(mem["СостояниеУзла"], "Недоступно")
        self.assertTrue(
            any("ниже разрешения таймера" in t for t in mem["Ограничения"]),
            mem["Ограничения"],
        )

    def test_contradictory_ok_status_with_exceedance(self):
        inp = base_input()
        doc = dict(inp["ИзмеренияМаршрута"][0])
        doc["Значение"] = 320
        doc["Бюджет"] = 250
        doc["Статус"] = "ОК"
        inp["ИзмеренияМаршрута"][0] = doc
        route = build_route(inp)
        node = node_by_id(route, "node-doc-posting.operation")
        self.assertIsNotNone(node)
        self.assertEqual(node["СостояниеУзла"], "Отклонение")
        self.assertTrue(
            any("противоречит превышению бюджета" in t for t in node["Ограничения"]),
            node["Ограничения"],
        )

    def test_metric_direction_comparison(self):
        # U3-statistics D2: направление метрики (словарь UI03) в состоянии.
        # Статус пуст — проверяем именно ветку сравнения с бюджетом.
        cases = [
            ("БольшеЛучше", 1250, 1000, "ВБюджете"),
            ("большеЛучше", 800, 1000, "Отклонение"),
            ("МеньшеЛучше", 640, 500, "Отклонение"),
            ("БОЛЬШЕЛУЧШЕ", 1000, 1000, "ВБюджете"),
            (None, 1250, 1000, "Отклонение"),
            ("", 800, 1000, "ВБюджете"),
            ("Неизвестно", 1250, 1000, "Отклонение"),
        ]
        for direction, value, budget, expected in cases:
            with self.subTest(direction=direction, value=value, budget=budget):
                raw = measurement(
                    "DOC_POSTING", "080", value, budget, status=""
                )
                if direction is not None:
                    raw["НаправлениеМетрики"] = direction
                m = normalize_measurement(raw, RUN_ID, False)
                self.assertEqual(state_of(m), expected)

    def test_metric_direction_ops_contradictory_ok_status(self):
        # CE3 под направление: «ОК» + ops-факт ниже бюджета — противоречие,
        # состояние по факту; ops-факт выше бюджета с «ОК» противоречия нет.
        for value, expected, contradiction in (
            (800, "Отклонение", True),
            (1250, "ВБюджете", False),
        ):
            with self.subTest(value=value):
                inp = base_input()
                doc = dict(inp["ИзмеренияМаршрута"][0])
                doc["Значение"] = value
                doc["Бюджет"] = 1000
                doc["Статус"] = "ОК"
                doc["НаправлениеМетрики"] = "БольшеЛучше"
                inp["ИзмеренияМаршрута"][0] = doc
                route = build_route(inp)
                node = node_by_id(route, "node-doc-posting.operation")
                self.assertIsNotNone(node)
                self.assertEqual(node["СостояниеУзла"], expected)
                limitations = node["Ограничения"]
                if contradiction:
                    self.assertTrue(
                        any(
                            "противоречит направлению метрики" in t
                            and "ниже бюджета" in t
                            for t in limitations
                        ),
                        limitations,
                    )
                else:
                    self.assertFalse(
                        any("противоречит" in t for t in limitations),
                        limitations,
                    )

    def test_ce7_main_node_fallback_when_classification_diverges(self):
        inp = base_input()
        inp["ГлавнаяОперацияСводки"] = "MEM_COLLECTION"
        route = build_route(inp)
        active = active_branch(route)
        self.assertTrue(active["Доступно"])
        self.assertEqual(
            active["ИдентификаторВыбранногоУзла"], "node-mem-collection.operation"
        )
        mem = node_by_id(route, "node-mem-collection.operation")
        self.assertTrue(
            any("Расхождение классификации" in t for t in mem["Ограничения"]),
            mem["Ограничения"],
        )

    def _bsl_repeat(self, number):
        repeat = measurement(
            "BSL_ADAPTIVE_SPEED", "026", 900, 500, status="Замедление",
            name="Вычисления BSL",
        )
        repeat["ИдентификаторИзмерения"] = (
            f"{RUN_ID}|BSL_ADAPTIVE_SPEED|{number}|0"
        )
        repeat["НомерПовтора"] = number
        repeat["ИдентификаторНаблюденияГостя"] = f"obs-BSL-rep{number}"
        return repeat

    def test_t4r3_main_node_prefers_operation_over_repeats(self):
        # T4R3: операция и повторы 026 в Отклонении — главный именно базовый
        # узел .operation (первый, не последний rep), путь оканчивается им.
        inp = base_input()
        inp["ГлавнаяОперацияСводки"] = "BSL_ADAPTIVE_SPEED"
        inp["ИзмеренияМаршрута"].extend([self._bsl_repeat(1), self._bsl_repeat(2)])
        route = build_route(inp)
        self.assertIsNotNone(
            node_by_id(route, "node-bsl-adaptive-speed.operation-rep1")
        )
        self.assertEqual(
            route["ИдентификаторГлавногоУзла"],
            "node-bsl-adaptive-speed.operation",
        )
        active = active_branch(route)
        self.assertEqual(
            active["ИдентификаторВыбранногоУзла"],
            "node-bsl-adaptive-speed.operation",
        )
        self.assertEqual(
            active["ПутьКГлавномуУзлу"][-1],
            "node-bsl-adaptive-speed.operation",
        )

    def test_t4r3_main_falls_back_to_repeat_without_operation(self):
        # Узла .operation нет (только повторы) — главный честно один из них.
        inp = base_input()
        inp["ГлавнаяОперацияСводки"] = "BSL_ADAPTIVE_SPEED"
        inp["ИзмеренияМаршрута"] = [
            m for m in inp["ИзмеренияМаршрута"]
            if m["ИдентификаторТочки"] != "BSL_ADAPTIVE_SPEED"
        ] + [self._bsl_repeat(1), self._bsl_repeat(2)]
        route = build_route(inp)
        self.assertIsNone(node_by_id(route, "node-bsl-adaptive-speed.operation"))
        self.assertEqual(
            route["ИдентификаторГлавногоУзла"],
            "node-bsl-adaptive-speed.operation-rep1",
        )
        active = active_branch(route)
        self.assertTrue(active["Доступно"])
        self.assertEqual(
            active["ПутьКГлавномуУзлу"][-1],
            "node-bsl-adaptive-speed.operation-rep1",
        )

    def test_fixture10_cycle_and_lost_parent_doslovno(self):
        fixture_path = (
            ROOT / "benchmarks/fixtures/route-ui/10-cycle-and-lost-parent.json"
        )
        data = json.loads(fixture_path.read_text(encoding="utf-8"))
        route = build_route(data["Вход"])
        summary = route["СвязиВетвейОбнаружение"]
        self.assertTrue(summary["ЦиклОбнаружен"])
        self.assertEqual(
            summary["ОбрубленнаяСвязь"], "node-b.ИдентификаторРодителя"
        )
        self.assertEqual(summary["ПотерянныеРодители"], ["node-c"])
        self.assertIn("node-missing-parent", summary["НеразрешённыеСсылки"])

    def test_d8_comparison_fields_preserved_absent_stays_absent(self):
        inp = base_input()
        rich = dict(inp["ИзмеренияМаршрута"][2])
        rich.update(
            {
                "Профиль": "baseline",
                "ВерсияРеализации": "reg-1",
                "Статистика": "среднее",
                "НаправлениеМетрики": "меньше-лучше",
                "РазмерВыборки": 30,
                "ФактическийПараллелизм": 1,
                "ПерекрытиеПодтверждено": True,
                "Паспорт": {"РежимИБ": "Файловый"},
                "СнимокСтенда": {"ВерсияСнимкаСтенда": "stand-snapshot/1"},
                "ВерсияМетодики": "0.0.3",
                "РежимИБ": "Клиент-серверный",
            }
        )
        inp["ИзмеренияМаршрута"][2] = rich
        route = build_route(inp)
        mem_id = f"{RUN_ID}|MEM_COLLECTION|0|0"
        stored = next(
            m for m in route["Измерения"] if m["ИдентификаторИзмерения"] == mem_id
        )
        self.assertEqual(stored["Профиль"], "baseline")
        self.assertEqual(stored["ВерсияРеализации"], "reg-1")
        self.assertEqual(stored["Статистика"], "среднее")
        self.assertEqual(stored["НаправлениеМетрики"], "меньше-лучше")
        self.assertEqual(stored["РазмерВыборки"], 30)
        self.assertEqual(stored["ФактическийПараллелизм"], 1)
        self.assertIs(stored["ПерекрытиеПодтверждено"], True)
        self.assertEqual(stored["Паспорт"], {"РежимИБ": "Файловый"})
        self.assertEqual(
            stored["СнимокСтенда"], {"ВерсияСнимкаСтенда": "stand-snapshot/1"}
        )
        self.assertEqual(stored["ВерсияМетодики"], "0.0.3")
        self.assertEqual(stored["РежимИБ"], "Клиент-серверный")
        doc = next(
            m for m in route["Измерения"]
            if m["ИдентификаторТочки"] == "DOC_POSTING"
        )
        self.assertIsNone(doc["Профиль"])
        self.assertIsNone(doc["РазмерВыборки"])
        self.assertIsNone(doc["ПерекрытиеПодтверждено"])
        self.assertIsNone(doc["СнимокСтенда"])
        self.assertIsNone(doc["ВерсияМетодики"])
        self.assertIsNone(doc["РежимИБ"])

    def test_d9_contextual_gate_background_jobs(self):
        inp = base_input()
        # В этом сценарии замер TX_BATCH относится к выводу R5, а не к паре R4.
        inp["Блокguest1"]["Выводы"][0]["СсылкиНаФакты"] = ["obs-TX_SPLIT_COMMIT-1"]
        inp["Блокguest1"]["Выводы"].append(
            {
                "Идентификатор": "rule-R5-obs-TX_BATCH_COMMIT-1",
                "КодПравила": "R5",
                "Операция": "tx.lock.key_ms",
                "ИзмеренныйУчасток": "Сервер 1С ↔ СУБД",
                "Значение": 40,
                "Единица": "мс",
                "Бюджет": 10,
                "ТипСвидетельства": "Прямое измерение",
                "СостояниеДанных": "Отклонение",
                "Вердикт": "Не определено",
                "Гипотеза": "Хуже на общих ключах",
                "Альтернативы": ["Конкуренции нет"],
                "КодДоступнойПроверки": "TX_LOCK_KEY",
                "УсловиеПроведения": "Подтверждённое перекрытие",
                "ИнтерпретацияИсходов": "Хуже на общих — конкуренция усилена",
                "КритерийПовторногоЗамера": "Повтор при равном объёме",
                "ОпровергающееНаблюдение": "Равное время — гипотеза опровергнута",
                "Адресат": "Специалист 1С",
                "СсылкиНаФакты": ["obs-TX_BATCH_COMMIT-1"],
            }
        )
        inp["Блокguest1"]["ПланДиагностики"]["Шаги"] = [
            {
                "ИдентификаторШага": "P09-R5-TX_LOCK_KEY",
                "КодПравила": "R5",
                "ИдентификаторВывода": "rule-R5-obs-TX_BATCH_COMMIT-1",
                "ГипотезыРазличаемые": ["Хуже на общих ключах", "Конкуренции нет"],
                "КодДоступнойПроверки": "TX_LOCK_KEY",
                "КодыПроверок": ["TX_LOCK_KEY"],
                "СсылкиНаФакты": ["obs-TX_BATCH_COMMIT-1"],
            }
        ]
        inp["Блокguest1"]["Паспорт"]["Проверки"].append(
            {"Код": "TX_LOCK_KEY", "Доступно": True, "Причина": ""}
        )
        route = build_route(inp)
        branch = get_branch(route, "node-tx-batch-commit.operation")
        self.assertIsNotNone(branch)
        self.assertFalse(branch["Действие"]["ДоступноИзПаспорта"])
        self.assertIn(
            "фоновые задания не подтверждены для этого стенда",
            branch["Действие"]["ПричинаОтказа"],
        )
        self.assertNotIn("Гейт 09", branch["Действие"]["ПричинаОтказа"])

    def test_m5_d3_human_refusal_texts_no_jargon(self):
        # M5/D3: панельная ПричинаОтказа — человеческий текст minimal.md,
        # без «действие не выдумывается» и без кодов в начале строки;
        # коды проверок остаются в деталях (Ограничения действия).
        route = build_route(base_input())
        plain = get_branch(route, "node-client-response")
        self.assertTrue(
            plain["Действие"]["ПричинаОтказа"].startswith(
                "Автоматическая проверка недоступна."
            ),
            plain["Действие"]["ПричинаОтказа"],
        )
        self.assertNotIn("не выдумывается", plain["Действие"]["ПричинаОтказа"])
        self.assertNotIn("Исполняемый код", plain["Действие"]["ПричинаОтказа"])

        inp_r5 = base_input()
        r5 = deepcopy(inp_r5["Блокguest1"]["Выводы"][0])
        r5.update({
            "Идентификатор": "rule-R5-obs-TX_BATCH_COMMIT-1",
            "КодПравила": "R5",
            "КодДоступнойПроверки": "",
            "СсылкиНаФакты": ["obs-TX_BATCH_COMMIT-1"],
        })
        inp_r5["Блокguest1"]["Выводы"] = [r5]
        inp_r5["Блокguest1"]["ПланДиагностики"]["Шаги"] = []
        route_r5 = build_route(inp_r5)
        branch_r5 = get_branch(route_r5, "node-tx-batch-commit.operation")
        self.assertTrue(
            branch_r5["Действие"]["ПричинаОтказа"].startswith(
                "Для проверки нужны два одновременных сеанса."
            ),
            branch_r5["Действие"]["ПричинаОтказа"],
        )

        inp_passport = base_input()
        inp_passport["Блокguest1"]["Паспорт"]["Проверки"] = [
            p for p in inp_passport["Блокguest1"]["Паспорт"]["Проверки"]
            if p["Код"] not in ("TX_SINGLE_COMMIT", "TX_BATCH_COMMIT")
        ]
        route_p = build_route(inp_passport)
        branch_p = get_branch(route_p, "node-tx-split-commit.operation")
        refusal = branch_p["Действие"]["ПричинаОтказа"]
        self.assertIn(
            "Проверка недоступна: такая проверка не предусмотрена для этого стенда.",
            refusal,
        )
        self.assertNotIn("Код «TX_SINGLE_COMMIT» отсутствует", refusal)
        details = " ".join(branch_p["Действие"]["Ограничения"])
        self.assertIn("Код «TX_SINGLE_COMMIT» отсутствует в паспорте 01", details)

    def test_d10_navigation_question_not_hypothesis_and_next_action_from_step(self):
        route = build_route(base_input())
        client_branch = get_branch(route, "node-client-response")
        self.assertIsNotNone(client_branch)
        self.assertEqual(client_branch["Вопрос"]["ГипотезаПроверяемая"], "")
        self.assertIn("размер", client_branch["Вопрос"]["НавигационныйВопросВхода"])
        self.assertEqual(client_branch["Вопрос"]["ИсточникГипотезы"], "Отсутствует")

        tx_branch = get_branch(route, "node-tx-split-commit.operation")
        self.assertEqual(tx_branch["Итог"]["СледующееДействие"], "")
        self.assertNotIn("Провести шаг", tx_branch["Итог"]["СледующееДействие"])

        inp = base_input()
        inp["Блокguest1"]["ПланДиагностики"]["Шаги"][0][
            "СледующееДействие"
        ] = "Показать результат пары после выполнения"
        route2 = build_route(inp)
        tx_branch2 = get_branch(route2, "node-tx-split-commit.operation")
        self.assertEqual(
            tx_branch2["Итог"]["СледующееДействие"],
            "Показать результат пары после выполнения",
        )

    def test_038_without_binding_hidden_with_binding_contextual(self):
        inp = base_input()
        orphan = measurement("FILE_FLUSH_ACK", "038", 12, None)
        orphan["Значение"] = 12
        inp["ИзмеренияМаршрута"].append(orphan)
        route = build_route(inp)
        self.assertFalse(
            any(".check-038" in n["ИдентификаторУзла"] for n in route["Узлы"])
        )
        tx_entry = node_by_id(route, "node-tx-split-commit")
        self.assertTrue(
            any("не привязан" in t for t in tx_entry["Ограничения"]),
            tx_entry["Ограничения"],
        )

        inp2 = base_input()
        orphan2 = measurement("FILE_FLUSH_ACK", "038", 12, None)
        inp2["ИзмеренияМаршрута"].append(orphan2)
        inp2["Блокguest1"]["Привязка038"] = {
            "ЦелевойПуть": "/data/db",
            "УстройствоИлиMount": "/dev/sdb1",
            "ЖурналСУБДПодтверждён": True,
            "СинхронностьПодтверждена": True,
        }
        route2 = build_route(inp2)
        contextual = [
            n for n in route2["Узлы"] if ".check-038" in n["ИдентификаторУзла"]
        ]
        self.assertEqual(len(contextual), 1)

        # B2 расхождение закрыто: привязка только на измерении 038 — узла нет
        # (канон — верхний уровень входа/блока, как BSL).
        inp3 = base_input()
        orphan3 = measurement("FILE_FLUSH_ACK", "038", 12, None)
        orphan3["Привязка038"] = {
            "ЦелевойПуть": "/data/db",
            "УстройствоИлиMount": "/dev/sdb1",
            "ЖурналСУБДПодтверждён": True,
            "СинхронностьПодтверждена": True,
        }
        inp3["ИзмеренияМаршрута"].append(orphan3)
        route3 = build_route(inp3)
        self.assertFalse(route3["Привязка038Подтверждена"])
        self.assertFalse(
            any(".check-038" in n["ИдентификаторУзла"] for n in route3["Узлы"])
        )

    def test_repeat_cycle_broken_with_limitation(self):
        inp = base_input()
        inp["ПарыИз"] = [
            {
                "ИдентификаторИзмеренияПовтора": "A|TX_SPLIT_COMMIT|1|0",
                "ИдентификаторИсходногоИзмерения": "B|TX_SPLIT_COMMIT|0|0",
            },
            {
                "ИдентификаторИзмеренияПовтора": "B|TX_SPLIT_COMMIT|0|0",
                "ИдентификаторИсходногоИзмерения": "A|TX_SPLIT_COMMIT|1|0",
            },
        ]
        route = build_route(inp)  # must terminate
        self.assertTrue(
            any("Цикл" in text for text in route["Ограничения"]),
            route["Ограничения"],
        )
        self.assertFalse(
            any(n["ТипСвязи"] == "ПовторПосле" for n in route["Узлы"])
        )

    def test_repeat_with_missing_source_is_limitation(self):
        inp = base_input()
        present = dict(inp["ИзмеренияМаршрута"][5])
        present["ИдентификаторИзмерения"] = f"{RUN_ID}|TX_SPLIT_COMMIT|1|0"
        present["НомерПовтора"] = 1
        inp["ИзмеренияМаршрута"].append(present)
        inp["ПарыИз"] = [
            {
                "ИдентификаторИзмеренияПовтора": f"{RUN_ID}|TX_SPLIT_COMMIT|1|0",
                "ИдентификаторИсходногоИзмерения": "RUN-X|TX_SPLIT_COMMIT|0|0",
            }
        ]
        route = build_route(inp)
        repeat_nodes = [n for n in route["Узлы"] if n["ТипСвязи"] == "ПовторПосле"]
        self.assertEqual(len(repeat_nodes), 1)
        self.assertTrue(
            any("отсутствует во входе" in t for t in repeat_nodes[0]["Ограничения"]),
            repeat_nodes[0]["Ограничения"],
        )

    def test_absent_value_is_not_zero_and_not_in_budget(self):
        inp = base_input()
        broken = dict(inp["ИзмеренияМаршрута"][2])
        broken["Значение"] = None
        broken["Статус"] = "Ошибка"
        inp["ИзмеренияМаршрута"][2] = broken
        route = build_route(inp)
        mem = node_by_id(route, "node-mem-collection.operation")
        self.assertIsNotNone(mem)
        self.assertEqual(mem["СостояниеУзла"], "Недоступно")
        stored = next(
            m for m in route["Измерения"]
            if m["ИдентификаторИзмерения"] == mem["ИдентификаторИзмерения"]
        )
        self.assertIsNone(stored["Значение"])

    def test_shtatnye_branch_has_no_action(self):
        route = build_route(base_input())
        branch = get_branch(route, "node-mem-collection.operation")
        self.assertIsNotNone(branch)
        # Вывод R2 снят по связанному замеру; штатные данные не получают контроль.
        self.assertEqual(branch["Узел"]["СостояниеУзла"], "ВБюджете")
        self.assertEqual(branch["Действие"]["ТипДействия"], "НетДействия")

    def test_raw_block_input_without_wrapper(self):
        inp = base_input()
        raw_block = dict(inp["Блокguest1"])
        raw_block["Наблюдения"] = [
            {
                "Идентификатор": "obs-TX_SPLIT_COMMIT-1",
                "ИдентификаторПрогона": RUN_ID,
                "КодПробы": "TX_SPLIT_COMMIT",
                "КодМетодики": "059",
                "Операция": "tx.commit.mean_ms",
                "НаименованиеПробы": "Раздельная фиксация",
                "Значение": 18,
                "Единица": "мс",
                "Бюджет": 5,
                "Статус": "Замедление",
                "НомерПовтора": 0,
                "НомерПопытки": 0,
            }
        ]
        route = build_route({**raw_block, "ГлавнаяОперацияСводки": "TX_SPLIT_COMMIT"})
        self.assertIsNotNone(node_by_id(route, "node-tx-split-commit.operation"))
        self.assertEqual(route["Контекст"]["ИдентификаторПрогона"], RUN_ID)


    def test_t1_contextual_probes_grouped_and_unknown_in_others(self):
        inp = base_input()
        inp["ИзмеренияМаршрута"].extend(
            [
                measurement("CPU_001", "001", 100, None),
                measurement("SESSION_COLD_CALL", "030", 110, None),
                measurement("RPHOST_SATURATION", "028", 120, None),
                measurement("UNKNOWN_XYZ", "999", 5, None),
            ]
        )
        route = build_route(inp)
        stability = node_by_id(route, "node-bsl-adaptive-speed.cpu-001")
        self.assertIsNotNone(stability)
        self.assertEqual(
            stability["ИдентификаторРодителя"], "node-bsl-adaptive-speed.stability"
        )
        self.assertEqual(stability["Участок"], "Сервер 1С")
        cold = node_by_id(route, "node-bsl-adaptive-speed.session-cold-call")
        self.assertEqual(
            cold["ИдентификаторРодителя"], "node-bsl-adaptive-speed.stability"
        )
        load_impact = node_by_id(route, "node-bsl-adaptive-speed.rphost-saturation")
        self.assertEqual(
            load_impact["ИдентификаторРодителя"],
            "node-bsl-adaptive-speed.load-impact",
        )
        for probe in (stability, cold, load_impact):
            self.assertNotEqual(probe["ИдентификаторРодителя"], "route-root")
            self.assertIn("route-root", probe["ИдентификаторыПредков"])
        unknown = node_by_id(route, "node-unmapped.unknown-xyz")
        self.assertIsNotNone(unknown)
        self.assertEqual(
            unknown["ИдентификаторРодителя"], "node-other-observations"
        )
        self.assertIn(
            f"{RUN_ID}|UNKNOWN_XYZ|0|0",
            [m["ИдентификаторИзмерения"] for m in route["Измерения"]],
        )

    def test_t1_secondary_locks_workers_and_network_placement(self):
        inp = base_input()
        inp["ИзмеренияМаршрута"].extend(
            [
                measurement("PROCESS_MEM_GROWTH", "032", 50, 100),
                measurement("TX_LOCK_KEY", "062", 20, 10),
                measurement("BACKGROUND_QUEUE", "034", 7, None),
                measurement("NET_SINGLE_FLOW", "070", 9, None),
            ]
        )
        route = build_route(inp)
        mem_secondary = node_by_id(route, "node-mem-collection.process-mem-growth")
        self.assertIsNotNone(mem_secondary)
        self.assertEqual(
            mem_secondary["ИдентификаторРодителя"], "node-mem-collection.operation"
        )
        self.assertEqual(
            mem_secondary["ИдентификаторИсходногоРодителя"],
            "node-mem-collection",
        )
        lock = node_by_id(route, "node-tx-batch-commit.tx-lock-key")
        self.assertIsNotNone(lock)
        self.assertEqual(
            lock["ИдентификаторРодителя"], "node-section-database.writing.locks"
        )
        self.assertEqual(lock["ИдентификаторВхода"], "TX_BATCH_COMMIT")
        self.assertEqual(lock["Участок"], "База данных")
        queue = node_by_id(route, "node-load-peak.background-queue")
        self.assertIsNotNone(queue)
        self.assertEqual(
            queue["ИдентификаторРодителя"],
            "node-section-server-1c.worker-processes",
        )
        self.assertEqual(queue["ИдентификаторВхода"], "LOAD_PEAK")
        net = node_by_id(route, "node-client-response.net-single-flow")
        self.assertIsNotNone(net)
        self.assertEqual(net["ИдентификаторРодителя"], "node-section-network")
        self.assertEqual(net["Участок"], "Сеть")

    def test_root_without_ancestors_builds_without_error(self):
        # T4-smoke контрпример: узел без предков (route-root). В BSL цикл
        # «Количество()-1 По 0» без гарда давал Предки[-1]; в зеркале
        # reversed([]) безопасен — здесь фиксируется сам факт постройки
        # маршрута как есть и пустых предков корня.
        lone_root = new_node("route-root", "", "", "Группа", "Корень", "Прогон")
        fill_hierarchy([lone_root])  # не должно падать
        self.assertEqual(lone_root["ИдентификаторыПредков"], [])
        self.assertEqual(lone_root["УровеньДерева"], 0)
        route = build_route(base_input())
        root = node_by_id(route, "route-root")
        self.assertIsNotNone(root)
        self.assertEqual(root["ИдентификаторыПредков"], [])
        self.assertEqual(root["УровеньДерева"], 0)

    def test_real_block_fixture_section_states_not_empty(self):
        # T4R2-smoke регрессия на реальном сохранённом блоке: участок с
        # измеренным потомком обязан агрегировать его состояние снизу вверх,
        # участки без данных остаются честными НетДанных/НеЗапускалось.
        fixture = (
            ROOT / "benchmarks/fixtures/guest/report-real-block-c2b8.json"
        )
        data = json.loads(fixture.read_text(encoding="utf-8"))
        route = build_route({**data["Блок"], "ГлавнаяОперацияСводки": ""})
        server = node_by_id(route, "node-section-server-1c")
        self.assertIsNotNone(server)
        self.assertEqual(server["СостояниеУзла"], "Отклонение")
        # D31-14: в блоке только контекстная проба 001 — первичных измерений
        # у участка нет, поэтому полнота честно НетДанных при состоянии
        # Отклонение (состояние считается по всем измерениям, полнота —
        # только по первичным). Прежний пин «Полная» переписан по смыслу.
        self.assertEqual(server["ПолнотаГруппы"], "НетДанных")
        self.assertEqual(server["УникальныхИзмеренийВсего"], 0)
        self.assertEqual(server["УникальныхИзмеренийДоступно"], 0)
        database = node_by_id(route, "node-section-database")
        self.assertEqual(database["СостояниеУзла"], "НеЗапускалось")
        self.assertEqual(database["ПолнотаГруппы"], "НетДанных")
        for section_id in ("node-section-storage", "node-section-network"):
            section = node_by_id(route, section_id)
            self.assertEqual(section["СостояниеУзла"], "НеЗапускалось")
            self.assertEqual(section["ПолнотаГруппы"], "НетДанных")

    def test_b1_merged_group_resolves_to_child_full_branch(self):
        # B1 дословно: канонический ID слитой строки = ID ребёнка-операции;
        # АктивнаяВетвь(группа-слияние) == полная ветвь операции, а не
        # навигационный вопрос входа; АктивнаяВетвь(.operation) — та же ветвь.
        route = build_route(base_input())
        via_group = active_branch(route, "node-mem-collection")
        via_child = active_branch(route, "node-mem-collection.operation")
        self.assertTrue(via_group["Доступно"])
        self.assertEqual(
            via_group["ИдентификаторВыбранногоУзла"],
            "node-mem-collection.operation",
        )
        self.assertEqual(
            via_group["Ветвь"]["ИдентификаторЗапрошенногоУзла"],
            "node-mem-collection",
        )
        self.assertEqual(via_group["Вопрос"], via_child["Вопрос"])
        self.assertEqual(via_group["Действие"], via_child["Действие"])
        self.assertEqual(via_group["Итог"], via_child["Итог"])
        self.assertEqual(via_group["Ветвь"]["Узел"]["ИдентификаторУзла"],
                         via_child["Ветвь"]["Узел"]["ИдентификаторУзла"])
        # Не навигационный вопрос входа: гипотеза — из вывода 03 операции.
        self.assertEqual(
            via_group["Вопрос"]["ГипотезаПроверяемая"],
            "Рост связан с объёмом выделений",
        )
        self.assertNotEqual(
            via_group["Вопрос"]["ГипотезаПроверяемая"],
            ENTRY_QUESTIONS["MEM_COLLECTION"],
        )
        # Предки ветви ребёнка включают группу-слияния.
        self.assertIn(
            "node-mem-collection", via_group["ИдентификаторыПредков"]
        )
        self.assertEqual(
            via_group["ИдентификаторыПредков"],
            via_child["ИдентификаторыПредков"],
        )

    def test_t1_partial_group_shows_state_and_completeness_together(self):
        inp = base_input()
        broken = dict(inp["ИзмеренияМаршрута"][3])
        broken["Значение"] = None
        broken["Статус"] = "Ошибка"
        inp["ИзмеренияМаршрута"][3] = broken
        route = build_route(inp)
        reading = node_by_id(route, "node-section-database.reading")
        # DB_JOIN в бюджете, DB_POINT недоступен: состояние и неполнота разом.
        self.assertEqual(reading["СостояниеУзла"], "ВБюджете")
        self.assertEqual(reading["ПолнотаГруппы"], "Неполная")
        self.assertEqual(reading["УникальныхИзмеренийВсего"], 2)
        self.assertEqual(reading["УникальныхИзмеренийДоступно"], 1)

    def test_d31_14_completeness_counts_only_primary_with_fact_and_goal(self):
        # D31-14: числитель — первичные с Факт>0 и Бюджет>0; primary с целью 0
        # числитель не увеличивает; контекстные измерения полноту не двигают.
        inp = base_input()
        mem = dict(inp["ИзмеренияМаршрута"][2])
        mem["Бюджет"] = 0
        inp["ИзмеренияМаршрута"][2] = mem
        inp["ИзмеренияМаршрута"].append(measurement("CPU_001", "001", 100, None))
        route = build_route(inp)
        memory = node_by_id(route, "node-section-server-1c.memory")
        self.assertEqual(memory["УникальныхИзмеренийВсего"], 1)
        self.assertEqual(memory["УникальныхИзмеренийДоступно"], 0)
        self.assertEqual(memory["ПолнотаГруппы"], "Неполная")
        # Сервер: первичные 026 (факт>0, цель>0) и MEM (цель 0) -> 2/1;
        # контекстная 001 в счётчики не входит.
        server = node_by_id(route, "node-section-server-1c")
        self.assertEqual(server["УникальныхИзмеренийВсего"], 2)
        self.assertEqual(server["УникальныхИзмеренийДоступно"], 1)
        self.assertEqual(server["ПолнотаГруппы"], "Неполная")
        # Состояние группы не изменено принципом: отклонение 026 решает.
        self.assertEqual(server["СостояниеУзла"], "Отклонение")

    def test_t1_merge_marking_and_collapsed_unavailable_reasons(self):
        inp = base_input()
        # MEM: единственный ребёнок повторяет вход -> пометка слияния.
        route = build_route(inp)
        mem_entry = node_by_id(route, "node-mem-collection")
        mem_op = node_by_id(route, "node-mem-collection.operation")
        self.assertTrue(mem_entry["ПризнакСлияния"])
        self.assertTrue(mem_op["ПризнакСлияния"])
        self.assertEqual(
            mem_op["ИдентификаторИсходногоУзла"], "node-mem-collection"
        )
        # Одинаковые причины (нулевое значение) свёрнуты с количеством.
        inp2 = base_input()
        for index in (3, 4):
            zero = dict(inp2["ИзмеренияМаршрута"][index])
            zero["Значение"] = 0
            zero["Статус"] = "ОК"
            inp2["ИзмеренияМаршрута"][index] = zero
        route2 = build_route(inp2)
        reading = node_by_id(route2, "node-section-database.reading")
        self.assertEqual(
            reading["КоличествоПричинНедоступности"],
            len(reading["ПричиныНедоступности"]),
        )
        self.assertGreaterEqual(
            reading["ВхожденийПричинНедоступностиВсего"],
            reading["КоличествоПричинНедоступности"],
        )
        self.assertTrue(
            any("ниже разрешения таймера" in t for t in reading["ПричиныНедоступности"]),
            reading["ПричиныНедоступности"],
        )


# ---------------------------------------------------------------------------
# Static BSL / metadata checks
# ---------------------------------------------------------------------------


class RouteModuleStaticTests(unittest.TestCase):
    def setUp(self):
        self.source = MODULE_PATH.read_text(encoding="utf-8")
        self.mdo = MDO_PATH.read_text(encoding="utf-8")

    def test_exports_doslovno(self):
        for signature in (
            "Функция ВерсияМаршрута() Экспорт",
            "Функция СформироватьМаршрут(ВходМаршрута) Экспорт",
            "Функция СформироватьДеревоМаршрута(Знач Вход) Экспорт",
            "Функция ПолучитьВетвь(Знач Маршрут, Знач ИдентификаторУзла) Экспорт",
            "Функция АктивнаяВетвь(Знач Маршрут, Знач ИдентификаторВыбранногоУзла = \"\") Экспорт",
            "Функция ПредкиУзла(Знач Маршрут, Знач ИдентификаторУзла) Экспорт",
            "Функция ПутьКГлавномуУзлу(Знач Маршрут) Экспорт",
        ):
            self.assertIn(signature, self.source)

    def test_no_launch_or_ib_access_calls(self):
        banned = [
            r"ВыполнитьПоКоду\s*\(",
            r"ВыполнитьАдреснуюПаруФиксации\s*\(",
            r"ИсполнитьЯдро\w*\s*\(",
            r"HTTPЗапрос",
            r"Новый Запрос",
            r"ВыполнитьЗапрос\s*\(",
            r"ПолучитьСсылкуПрогона\s*\(",
            r"не ПустаяСтрокаУзла\s*\(",
            r"Справочники\.",
            r"Документы\.",
            r"РегистрыСведений\.",
            r"ИнформационныеРегистры\.",
        ]
        for pattern in banned:
            self.assertIsNone(
                re.search(pattern, self.source),
                f"pure route module must not contain call/access: {pattern}",
            )

    def test_contract_field_names_present(self):
        for field in (
            "ИдентификаторУзла",
            "ИдентификаторРодителя",
            "ИдентификаторВхода",
            "ВидУзла",
            "ТипСвязи",
            "ИдентификаторИзмерения",
            "КодПравила",
            "ИдентификаторВывода",
            "ИдентификаторШага",
            "СостояниеУзла",
            "Раскрыт",
            "Выбран",
            "ИдентификаторПрогона",
            "ВерсияКонтрактаГостя",
            "ВерсияМетодики",
            "ВерсияМодели10",
            "ВерсияМаршрута",
            "СтатусПрогона",
            "ИдентификаторГлавнойОперации",
            "ИдентификаторВыбраннойОперации",
            "ИдентификаторКорняДерева",
            "ИдентификаторВыбранногоУзла",
            "ИдентификаторСвязанногоКонтроля",
            "Покрытие",
            "ГипотезаПроверяемая",
            "Альтернатива",
            "РазличающееНаблюдение",
            "УсловиеПроведения",
            "ИнтерпретацияИсходов",
            "КритерийПовторногоЗамера",
            "ОснованиеВыбора",
            "ТипДействия",
            "ПодписьДляЧеловека",
            "КодИсполнителя",
            "ТочкаВызова",
            "ДоступноИзПаспорта",
            "ПричинаОтказа",
            "ОжидаемыеИсходы",
            "КодИсхода",
            "ВлияниеНаВывод",
            "ИдентификаторыИзмеренийКонтроля",
            "Вердикт",
            "УверенностьЛокализации",
            "СтатусВнешнейГипотезы",
            "ПределыВывода",
            "Адресат",
            "СледующееДействие",
            "СостояниеВетви",
            "ПризнакГлавногоОтклонения",
            "КоличествоСтрокСКодом",
            # T1: поля иерархии участков для формы T2.
            "УровеньДерева",
            "Участок",
            "ИдентификаторУчастка",
            "Подгруппа",
            "ИдентификаторПодгруппы",
            "ПризнакУчастка",
            "ПризнакПодгруппы",
            "КатегорияУзла",
            "ИдентификаторыПредков",
            "ПризнакСлияния",
            "ИдентификаторИсходногоУзла",
            "ИдентификаторыИсходныхУзлов",
            "ИдентификаторИсходногоРодителя",
            "ПолнотаГруппы",
            "УникальныхИзмеренийВсего",
            "УникальныхИзмеренийДоступно",
            "ПричиныНедоступности",
            "КоличествоПричинНедоступности",
            "ВхожденийПричинНедоступностиВсего",
            "ПутьКГлавномуУзлу",
            "ИдентификаторЗапрошенногоУзла",
            "Участки",
        ):
            self.assertIn(field, self.source, field)

    def test_nine_entries_states_and_guards(self):
        for entry in (
            "DOC_POSTING",
            "BSL_ADAPTIVE_SPEED",
            "MEM_COLLECTION",
            "DB_POINT_QUERY",
            "DB_JOIN_SORT",
            "TX_SPLIT_COMMIT",
            "TX_BATCH_COMMIT",
            "CLIENT_RESPONSE",
            "LOAD_PEAK",
        ):
            self.assertIn(entry, self.source)
        for state in (
            '"Измерено"',
            '"Предложено"',
            '"Недоступно"',
            '"НеЗапускалось"',
            '"Прервано"',
            '"ВБюджете"',
            '"Отклонение"',
        ):
            self.assertIn(state, self.source)
        for token in (
            "TX_PAIR_059_060",
            "ТребуетсяКонтроль",
            "уже выполнен",
            "объём не зафиксирован",
            "ниже разрешения таймера",
            "противоречит превышению бюджета",
            "Расхождение классификации",
            "СвязиВетвей",
            "СсылкаРодителяРазрешена",
            "НавигационныйВопросВхода",
            "ИсточникГипотезы",
            "Для проверки нужны два одновременных сеанса",
            "Автоматическая проверка недоступна",
            "ФоновыеЗадания",
            "КлиентскиеВызовы",
            "НаправлениеМетрики",
            "БОЛЬШЕЛУЧШЕ",
            "РазмерВыборки",
            "ФактическийПараллелизм",
            "ПерекрытиеПодтверждено",
            "СнимокСтенда",
            "ВерсияРеализации",
            "Привязка038",
            "ЦелевойПуть",
            "УстройствоИлиMount",
            "ЖурналСУБДПодтверждён",
            "СинхронностьПодтверждена",
            "FILE_FLUSH_ACK",
            "Цикл ссылок",
            "route-root",
            '"route-ui/1"',
            "один фактор",
        ):
            self.assertIn(token, self.source, token)

    def test_mdo_preset_and_unique_uuid(self):
        self.assertIn("<name>БенчмаркМаршрутДиагностики</name>", self.mdo)
        self.assertIn("<server>true</server>", self.mdo)
        self.assertIn("<externalConnection>true</externalConnection>", self.mdo)
        self.assertIn("<clientManagedApplication>false</clientManagedApplication>", self.mdo)
        match = re.search(r'uuid="([^"]+)"', self.mdo)
        self.assertIsNotNone(match)
        uuid_value = match.group(1)
        self.assertTrue(
            uuid_value.startswith("60000002-"),
            f"uuid must use free 60000002 range: {uuid_value}",
        )
        occurrences = []
        for mdo_file in ROOT.glob("edt/**/src/**/*.mdo"):
            text = mdo_file.read_text(encoding="utf-8", errors="ignore")
            if uuid_value in text:
                occurrences.append(str(mdo_file))
        for extra in ROOT.glob("edt/*/**/*.mdo"):
            text = extra.read_text(encoding="utf-8", errors="ignore")
            if uuid_value in text and str(extra) not in occurrences:
                occurrences.append(str(extra))
        self.assertEqual(len(occurrences), 1, occurrences)

    def test_configuration_registered_by_ui05(self):
        # UI05 зарегистрировал оба модуля маршрута (uuid — в их .mdo).
        configuration = CONFIGURATION_PATH.read_text(encoding="utf-8")
        self.assertIn("CommonModule.БенчмаркМаршрутДиагностики", configuration)
        self.assertIn("CommonModule.БенчмаркСвязиМаршрута", configuration)

    def test_reverse_loops_guarded_against_empty(self):
        # T4-smoke: гард количества перед циклом предков.
        # T4R2-smoke: шаг цикла «Для» в 1С всегда +1 — нисходящие заголовки
        # «Количество() - 1 По 0» не выполняются вовсе (все группы остались
        # в дефолтном «НеЗапускалось»); оба обратных прохода обязаны идти
        # возрастающим счётчиком с обратным индексом. Пина фиксирует класс.
        start = self.source.index("Процедура ЗаполнитьИерархиюИПричины")
        segment = self.source[start:self.source.index("КонецПроцедуры", start)]
        self.assertIn("Предки.Количество() > 0", segment)
        self.assertIn("Предки.Количество() - 1 - СчётчикПредка", segment)
        self.assertIn(
            "Сборка.Узлы.Количество() - 1 - СчётчикСКонца", self.source
        )
        descending_headers = re.findall(r"Количество\(\) - 1 По 0", self.source)
        self.assertEqual(descending_headers, [], descending_headers)

    def test_repeat_probe_caption_no_fix_unknown_cause_m5d3(self):
        # M5/D3: подпись повтора не советует устранять неустановленную причину.
        self.assertIn(
            '"Повторить исходный замер в период минимальной активности сервера"',
            self.source,
        )
        self.assertNotIn("после устранения причины", self.source)

    def test_main_candidate_priority_prefers_operation_suffix(self):
        # T4R3: выбор главного — по приоритету (.operation выше повторов),
        # а не перезаписью каждым следующим не-doc кандидатом.
        self.assertIn("ПриоритетКандидатаГлавногоУзла(Узел)", self.source)
        self.assertIn('Сред(Узел.ИдентификаторУзла, ДлинаИД - 9, 10) = ".operation"', self.source)
        self.assertNotIn(
            'ИЛИ СтрНайти(Узел.ИдентификаторУзла, "node-doc-posting.") <> 1 Тогда',
            self.source,
        )

    def test_main_node_key_both_names_written(self):
        # UI05 п.5: UI02 пишет оба ключа главного узла одним значением
        # (форма UI04 читает ЭтоГлавноеОтклонение, контракт — Признак...).
        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('Вставить("ЭтоГлавноеОтклонение"', module)
        self.assertIn('Вставить("ЭтоГлавноеОтклонение", '
                      'Узел.ПризнакГлавногоОтклонения)', module)


if __name__ == "__main__":
    unittest.main()
