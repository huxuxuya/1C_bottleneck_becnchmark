"""U1: БенчмаркКаталогДиагностики — чистый источник плана по коду профиля.

Зеркало: Python повторяет решения BSL-модуля (размещение листа, этап,
доступность по шагам снимка профиля, самопроверку структуры) поверх
фактических данных, извлечённых из исходников: каталог проб парсится из
БенчмаркДиагностикиBSL.ПолучитьКаталог(), множества этапов этапов и таблица
основных операций — из самого модуля каталога, шаги — из снимков профилей
benchmarks/profiles/*.json (зеркало БенчмаркПрофилиНагрузки). Живой прогон
1С не запускается; уровень проверки — контракт (статика + зеркало).
"""

from pathlib import Path
import json
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркКаталогДиагностики/Module.bsl"
)
MDO_PATH = (
    ROOT
    / "edt/benchmark/src/CommonModules/БенчмаркКаталогДиагностики/БенчмаркКаталогДиагностики.mdo"
)
BSL_CATALOG_PATH = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркДиагностикиBSL/Module.bsl"
)
PROFILES_DIR = ROOT / "benchmarks/profiles"
FIXTURES_DIR = ROOT / "benchmarks/fixtures/route-ui"

# Поля узла UI02 (НовыйУзел БенчмаркМаршрутДиагностики) дословно + поля каталога.
UI02_FIELDS = [
    "ИдентификаторУзла", "ИдентификаторРодителя", "ИдентификаторВхода",
    "ВидУзла", "ТипСвязи", "Заголовок", "ИдентификаторИзмерения",
    "КодПравила", "ИдентификаторВывода", "ИдентификаторШага",
    "КодОперации", "СостояниеУзла", "Раскрыт", "Выбран",
    "ПризнакГлавногоОтклонения",
    "ЭтоГлавноеОтклонение", "КонтрольИсполнен", "КонтрольПригоден",
    "СсылкаРодителяРазрешена", "УровеньДерева", "Участок",
    "ИдентификаторУчастка", "Подгруппа", "ИдентификаторПодгруппы",
    "ПризнакУчастка", "ПризнакПодгруппы", "КатегорияУзла",
    "ИдентификаторыПредков", "ПризнакСлияния", "ИдентификаторИсходногоУзла",
    "ИдентификаторыИсходныхУзлов", "ИдентификаторИсходногоРодителя",
    "ПолнотаГруппы", "УникальныхИзмеренийВсего", "УникальныхИзмеренийДоступно",
    "ПричиныНедоступности", "КоличествоПричинНедоступности",
    "ВхожденийПричинНедоступностиВсего", "Ограничения",
]
CATALOG_FIELDS = [
    "Этап", "ДоступноПоПрофилю", "ПричинаНедоступности", "ВПрофиле",
    "КодМетодики", "КодТочки", "НаименованиеКаталога", "СтатусКаталога",
    "ОграничениеКаталога", "ИдентификаторыШаговПрофиля", "РежимыКлючейПрофиля",
]

SECTIONS = [
    ("server-1c", "Сервер 1С"),
    ("database", "База данных"),
    ("storage", "Хранилище"),
    ("network", "Сеть"),
    ("client", "Клиент"),
    ("app-operations", "Прикладные операции"),
    ("load-tests", "Нагрузочные испытания"),
]
# (код входа, слаг, заголовок, главный код, родитель входа) — как UI02.
ENTRIES = [
    ("DOC_POSTING", "doc-posting", "Проведение документа", "DOC_POSTING", "node-section-app-operations"),
    ("BSL_ADAPTIVE_SPEED", "bsl-adaptive-speed", "Вычисления BSL", "BSL_ADAPTIVE_SPEED", "node-section-server-1c.processor"),
    ("MEM_COLLECTION", "mem-collection", "Операции с коллекциями", "MEM_COLLECTION", "node-section-server-1c.memory"),
    ("DB_POINT_QUERY", "db-point-query", "Точечное чтение", "DB_POINT_QUERY", "node-section-database.reading"),
    ("DB_JOIN_SORT", "db-join-sort", "Соединение и сортировка", "DB_JOIN_SORT", "node-section-database.reading"),
    ("TX_SPLIT_COMMIT", "tx-split-commit", "Раздельная фиксация", "TX_SPLIT_COMMIT", "node-section-database.writing"),
    ("TX_BATCH_COMMIT", "tx-batch-commit", "Пакетная фиксация", "TX_BATCH_COMMIT", "node-section-database.writing"),
    ("CLIENT_RESPONSE", "client-response", "Клиентский отклик", "", "node-section-client"),
    ("LOAD_PEAK", "load-peak", "Часы пик (нагрузка)", "", "node-section-load-tests"),
]
ENTRY_BY_ID = {e[0]: e for e in ENTRIES}
ENTRY_BY_SLUG = {e[1]: e for e in ENTRIES}


def load_catalog():
    text = BSL_CATALOG_PATH.read_text(encoding="utf-8")
    rows = []
    for raw in re.findall(r'"(\d{3}\|[^"]*)"', text):
        fields = raw.split("|")
        if len(fields) == 8:
            rows.append({
                "Номер": fields[0], "Код": fields[1], "Наименование": fields[2],
                "Профиль": fields[3], "Статус": fields[4], "Звено": fields[5],
                "Ресурс": fields[6], "Ограничение": fields[7],
            })
    return rows


def load_module_text():
    return MODULE_PATH.read_text(encoding="utf-8")


def load_stage_sets():
    text = load_module_text()
    base = re.search(r'МножествоБазовая\s*=\s*"([^"]*)"', text).group(1)
    deepening = re.search(r'МножествоУточнение\s*=\s*"([^"]*)"', text).group(1)
    return ({s for s in base.split(",") if s},
            {s for s in deepening.split(",") if s})


def load_primaries():
    text = load_module_text()
    primaries = []
    for code, number, title in re.findall(
            r'"([A-Z][A-Z_]+)\|(\d{3})\|([^"]*)"', text):
        if code in ENTRY_BY_ID and code not in [p[0] for p in primaries]:
            primaries.append((code, number, title))
    return primaries


def slug(code):
    value = re.sub(r"[^a-z0-9-]", "-", str(code).strip().lower()
                   .replace("_", "-").replace(" ", "-")
                   .replace(".", "-").replace("/", "-"))
    value = re.sub(r"-+", "-", value).strip("-")
    return value


def point_code(code):
    return "TX_SPLIT_COMMIT" if code.strip().upper() == "TX_SINGLE_COMMIT" else code.strip()


def entry_for(number, point):
    point_up = point.upper()
    try:
        num = int(number)
    except ValueError:
        num = None
    if num is not None and 1 <= num <= 11:
        return "BSL_ADAPTIVE_SPEED"
    if number == "080" or point_up == "DOC_POSTING":
        return "DOC_POSTING"
    if number in {"029", "034"} or point_up in {"BACKGROUND_QUEUE", "RPHOST_SKEW"}:
        return "LOAD_PEAK"
    if number in {"026", "028", "030"} or point_up in {
            "BSL_ADAPTIVE_SPEED", "RPHOST_SATURATION", "SESSION_COLD_CALL"}:
        return "BSL_ADAPTIVE_SPEED"
    if number in {"032", "033"} or point_up in {
            "MEM_COLLECTION", "PROCESS_MEM_GROWTH", "SESSION_MEM_PROXY"}:
        return "MEM_COLLECTION"
    if number in {"047", "048", "049", "050", "053"} or point_up in {
            "DB_POINT_QUERY", "DB_WARM_INDEX_LOOKUP"}:
        return "DB_POINT_QUERY"
    if number in {"054", "055"} or point_up in {
            "DB_JOIN_SORT", "DB_SORT_SCALE_PROXY", "DB_INDEX_COVER_PROXY"}:
        return "DB_JOIN_SORT"
    if number == "059" or point_up in {"TX_SPLIT_COMMIT", "TX_SINGLE_COMMIT"}:
        return "TX_SPLIT_COMMIT"
    if number in {"060", "062", "063", "081"} or point_up in {
            "TX_BATCH_COMMIT", "TX_LOCK_KEY", "TX_LOCK_WIDTH", "REGISTER_CONTENTION"}:
        return "TX_BATCH_COMMIT"
    if number in {"069", "070", "071", "072", "074", "077", "078", "085", "086", "088"} \
            or point_up in {"CLIENT_SERVER_CALL", "NET_SMALL_RTT", "NET_SINGLE_FLOW",
                            "NET_TCP_FLOW_LIMIT", "NET_LOADED_RTT", "NET_MTU_PROXY"}:
        return "CLIENT_RESPONSE"
    return ""


def parent_for(number, entry, resource):
    if number in {"029", "034", "031", "035"}:
        return "node-section-server-1c.worker-processes"
    if number in {"062", "063", "081", "064", "066", "067"}:
        return "node-section-database.writing.locks"
    if number in {"070", "071", "072", "074", "073", "075", "076", "089"}:
        return "node-section-network"
    if number == "028":
        return "node-bsl-adaptive-speed.load-impact"
    if number == "030":
        return "node-bsl-adaptive-speed.stability"
    if number.isdigit() and 36 <= int(number) <= 46:
        return "node-section-storage"
    if number == "084":
        return "node-section-app-operations"
    if number in {"087", "090"}:
        return "node-section-client"
    if entry:
        return "node-" + ENTRY_BY_ID[entry][1]
    if resource == "Запросы и чтение":
        return "node-section-database.reading"
    if resource == "Запись и транзакции":
        return "node-section-database.writing"
    return ""


def new_node(node_id, parent, entry, kind, link, title):
    node = {field: None for field in UI02_FIELDS + CATALOG_FIELDS}
    node.update({
        "ИдентификаторУзла": node_id, "ИдентификаторРодителя": parent,
        "ИдентификаторВхода": entry, "ВидУзла": kind, "ТипСвязи": link,
        "Заголовок": title, "ИдентификаторИзмерения": "", "КодПравила": "",
        "ИдентификаторВывода": "", "ИдентификаторШага": "", "КодОперации": "",
        "СостояниеУзла": "НеЗапускалось", "Раскрыт": False, "Выбран": False,
        "ПризнакГлавногоОтклонения": False, "ЭтоГлавноеОтклонение": False,
        "КонтрольИсполнен": False, "КонтрольПригоден": False,
        "СсылкаРодителяРазрешена": True, "УровеньДерева": 0, "Участок": "",
        "ИдентификаторУчастка": "", "Подгруппа": "", "ИдентификаторПодгруппы": "",
        "ПризнакУчастка": False, "ПризнакПодгруппы": False, "КатегорияУзла": "",
        "ИдентификаторыПредков": [], "ПризнакСлияния": False,
        "ИдентификаторИсходногоУзла": "", "ИдентификаторыИсходныхУзлов": [],
        "ИдентификаторИсходногоРодителя": "", "ПолнотаГруппы": "НеПрименимо",
        "УникальныхИзмеренийВсего": 0, "УникальныхИзмеренийДоступно": 0,
        "ПричиныНедоступности": [], "КоличествоПричинНедоступности": 0,
        "ВхожденийПричинНедоступностиВсего": 0, "Ограничения": [],
        "Этап": "", "ДоступноПоПрофилю": False, "ПричинаНедоступности": "",
        "ВПрофиле": False, "КодМетодики": "", "КодТочки": "",
        "НаименованиеКаталога": "", "СтатусКаталога": "", "ОграничениеКаталога": "",
        "ИдентификаторыШаговПрофиля": [], "РежимыКлючейПрофиля": [],
    })
    return node


def stage_for(number, primary, base_set, deepening_set):
    if primary or number in base_set:
        return "Базовая"
    if number in deepening_set:
        return "Уточнение"
    return "Углубление"


def build_catalog(profile_code, catalog):
    """Python mirror of КаталогПоПрофилю over parsed catalog + profile JSON."""
    code = (profile_code or "").strip()
    primaries = load_primaries()
    base_set, deepening_set = load_stage_sets()

    def error(reason):
        return {"Доступно": False, "Причина": reason, "Ошибки": [reason],
                "КодПрофиля": code, "ВерсияКаталогаДиагностики": "catalog-ui/1",
                "ВерсияПрофилей": "", "ВерсияМаршрута": "route-ui/1",
                "ШагиПрофиля": [], "Узлы": [], "Дерево": [], "Корни": [],
                "Ограничения": [], "ОшибкиПроверкиКаталога": [],
                "КоличествоУзлов": 0, "КоличествоОпераций": 0,
                "КоличествоДоступныхПоПрофилю": 0}

    if not code:
        return error("Код профиля пуст: каталог строится только по явному коду профиля.")
    profile_path = PROFILES_DIR / f"{code}.json"
    known = {"guest-fast-single", "guest-posting", "guest-mixed"}
    if code not in known or not profile_path.exists():
        return error(f"Неизвестный код профиля: {code}")
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    if profile.get("РежимТяжёлый") and not profile.get("ПодтвержденаИзолированнаяТестоваяИБ"):
        return error("Снимок плана профиля недоступен: Тяжёлый режим требует "
                     "подтверждения изолированной тестовой ИБ.")
    steps = []
    for index, op in enumerate(profile["Операции"], start=1):
        steps.append({
            "ИдентификаторШага": f"S{index:02d}:{op['КодОперации']}:{op['РежимКлючей']}",
            "КодОперации": op["КодОперации"], "РежимКлючей": op["РежимКлючей"],
            "ОбъёмДанныхЗаписей": None, "ЧислоПовторов": op["ЧислоПовторов"],
            "ЕдиницаБюджета": op["ЕдиницаБюджета"],
        })

    nodes, by_id, restrictions = [], {}, []

    def add(node):
        if node["ИдентификаторУзла"] in by_id:
            text = (f"Дублирующийся ключ узла каталога «{node['ИдентификаторУзла']}»: "
                    "сохранён один узел, дубль — ограничение.")
            restrictions.append(text)
            by_id[node["ИдентификаторУзла"]]["Ограничения"].append(text)
            return by_id[node["ИдентификаторУзла"]]
        nodes.append(node)
        by_id[node["ИдентификаторУзла"]] = node
        return node

    add(new_node("route-root", "", "", "Группа", "Корень", "Прогон"))
    for section_id, title in SECTIONS:
        node = add(new_node(f"node-section-{section_id}", "route-root", "",
                            "Группа", "СправочнаяГруппа", title))
        node["ИдентификаторУчастка"] = section_id
        node["Участок"] = title
        node["ПризнакУчастка"] = True
        node["КатегорияУзла"] = "Участок"
    subgroups = [
        ("node-section-server-1c.processor", "node-section-server-1c", "Процессор", "Подгруппа"),
        ("node-section-server-1c.memory", "node-section-server-1c", "Память", "Подгруппа"),
        ("node-section-server-1c.worker-processes", "node-section-server-1c", "Рабочие процессы", "Подгруппа"),
        ("node-section-database.reading", "node-section-database", "Чтение", "Подгруппа"),
        ("node-section-database.writing", "node-section-database", "Запись", "Подгруппа"),
        ("node-section-database.writing.locks", "node-section-database.writing", "Блокировки", "Блокировки"),
        ("node-section-database.writing.tx-compare", "node-section-database.writing", "Сравнение способов записи", "СравнениеСпособовЗаписи"),
    ]
    for node_id, parent, title, category in subgroups:
        node = add(new_node(node_id, parent, "", "Группа", "СправочнаяГруппа", title))
        node["ПризнакПодгруппы"] = True
        node["КатегорияУзла"] = category
        node["Подгруппа"] = title
        node["ИдентификаторПодгруппы"] = node_id
    for entry_id, entry_slug, title, _main, parent in ENTRIES:
        node = add(new_node(f"node-{entry_slug}", parent, entry_id,
                            "Группа", "СправочнаяГруппа", title))
        node["КатегорияУзла"] = "Вход"
        node["КодТочки"] = entry_id
    for node_id, title, category in [
            ("node-bsl-adaptive-speed.stability", "Стабильность и прогрев", "СтабильностьИПрогрев"),
            ("node-bsl-adaptive-speed.load-impact", "Влияние нагрузки", "ВлияниеНагрузки")]:
        node = add(new_node(node_id, "node-bsl-adaptive-speed", "BSL_ADAPTIVE_SPEED",
                            "Группа", "СправочнаяГруппа", title))
        node["КатегорияУзла"] = category
        node["Этап"] = "Уточнение"

    for entry_id, number, title in primaries:
        _eid, entry_slug, _t, main, _p = ENTRY_BY_ID[entry_id]
        node = add(new_node(f"node-{entry_slug}.operation", f"node-{entry_slug}",
                            entry_id, "Операция", "СоставнаяОперация", title))
        node["КодОперации"] = main
        node["КодТочки"] = main
        node["КодМетодики"] = number
        node["Этап"] = "Базовая"
        node["КатегорияУзла"] = "ОсновнаяОперация"

    for row in catalog:
        number = row["Номер"]
        point = point_code(row["Код"])
        entry = entry_for(number, point)
        parent = parent_for(number, entry, row["Ресурс"])
        if not parent:
            restrictions.append(f"Для каталожной пробы «{number}» место не определено.")
            continue
        if entry:
            _eid, entry_slug, _t, main, _p = ENTRY_BY_ID[entry]
            segment = "operation" if point == main else slug(point)
            node_id = f"node-{entry_slug}.{segment}"
        else:
            node_id = f"{parent}.{slug(point)}"
        existing = by_id.get(node_id)
        if existing is not None:
            if not existing["НаименованиеКаталога"]:
                existing["КодМетодики"] = number
                existing["НаименованиеКаталога"] = row["Наименование"]
                existing["СтатусКаталога"] = row["Статус"]
                existing["ОграничениеКаталога"] = row["Ограничение"]
                continue
            text = (f"Дублирующийся ключ узла каталога «{node_id}» для пробы "
                    f"«{number}»: сохранён существующий узел, дубль — ограничение.")
            restrictions.append(text)
            existing["Ограничения"].append(text)
            continue
        title = row["Наименование"]
        prefix = f"{number}. "
        if title.startswith(prefix):
            title = title[len(prefix):]
        node = add(new_node(node_id, parent, entry, "Операция",
                            "СоставнаяОперация", title))
        node["КодОперации"] = point
        node["КодТочки"] = point
        node["КодМетодики"] = number
        node["НаименованиеКаталога"] = row["Наименование"]
        node["СтатусКаталога"] = row["Статус"]
        node["ОграничениеКаталога"] = row["Ограничение"]
        node["Этап"] = stage_for(number, False, base_set, deepening_set)
        node["КатегорияУзла"] = "КаталожнаяОперация"
        if parent == "node-section-database.writing.locks":
            node["КатегорияУзла"] = "Блокировка"
        elif parent == "node-section-server-1c.worker-processes":
            node["КатегорияУзла"] = "РабочийПроцесс"
        elif parent == "node-section-network":
            node["КатегорияУзла"] = "Сеть"
        elif parent == "node-bsl-adaptive-speed.stability":
            node["КатегорияУзла"] = "СтабильностьИПрогрев"
        elif parent == "node-bsl-adaptive-speed.load-impact":
            node["КатегорияУзла"] = "ВлияниеНагрузки"
        elif parent == "node-section-storage":
            node["КатегорияУзла"] = "Хранилище"
        if number == "038":
            node["Ограничения"].append(
                "038: в каталоге это серверный временный файл (открытие, запись 4 МиБ, "
                "Flush и закрытие одним временем); путь и устройство не сопоставлены "
                "с ИБ или журналом СУБД, долговечность и WAL не измеряются. Лист "
                "остаётся в участке «Хранилище» и не выдаётся за хранилище СУБД.")

    for node in nodes:
        if node["ВидУзла"] != "Операция":
            continue
        for step in steps:
            step_code = step["КодОперации"].upper()
            if step_code == node["КодТочки"].upper() or step_code == node["КодМетодики"].upper():
                if step["ИдентификаторШага"] not in node["ИдентификаторыШаговПрофиля"]:
                    node["ИдентификаторыШаговПрофиля"].append(step["ИдентификаторШага"])
                if step["РежимКлючей"] not in node["РежимыКлючейПрофиля"]:
                    node["РежимыКлючейПрофиля"].append(step["РежимКлючей"])
        node["ВПрофиле"] = bool(node["ИдентификаторыШаговПрофиля"])
        if not node["ВПрофиле"]:
            reason = (f"Не входит в профиль {code}: в снимке плана нет шага с этим "
                      "кодом операции; для результата нужен отдельный запуск "
                      "с подходящим профилем.")
            node["ПричинаНедоступности"] = reason
            node["ПричиныНедоступности"].append(reason)
            node["КоличествоПричинНедоступности"] = 1
        elif "НЕДОСТУПНО" in node["СтатусКаталога"].upper():
            reason = (f"Входит в профиль {code}, но каталог помечает источник "
                      f"недоступным: {node['СтатусКаталога']}. {node['ОграничениеКаталога']}")
            node["ПричинаНедоступности"] = reason
            node["ПричиныНедоступности"].append(reason)
            node["КоличествоПричинНедоступности"] = 1
        else:
            node["ДоступноПоПрофилю"] = True

    for node in nodes:
        ancestors = []
        seen = {node["ИдентификаторУзла"]}
        current = node["ИдентификаторРодителя"]
        while current and current not in seen and len(ancestors) < 1000:
            seen.add(current)
            parent_node = by_id.get(current)
            if parent_node is None:
                break
            ancestors.insert(0, current)
            current = parent_node["ИдентификаторРодителя"]
        node["ИдентификаторыПредков"] = ancestors
        node["УровеньДерева"] = len(ancestors)
    for node in nodes:
        if node["ВидУзла"] == "Операция" and node["ДоступноПоПрофилю"]:
            for ancestor_id in node["ИдентификаторыПредков"]:
                by_id[ancestor_id]["ДоступноПоПрофилю"] = True

    check = validate_catalog(nodes)
    restrictions.extend(check["Ограничения"])
    operations = [n for n in nodes if n["ВидУзла"] == "Операция"]
    return {
        "Доступно": True, "Причина": "", "Ошибки": [], "КодПрофиля": code,
        "ВерсияКаталогаДиагностики": "catalog-ui/1",
        "ВерсияПрофилей": profile.get("ВерсияПрофилей", ""),
        "ВерсияМаршрута": "route-ui/1", "ШагиПрофиля": steps,
        "Узлы": nodes, "Дерево": nodes,
        "Корни": [f"node-section-{sid}" for sid, _t in SECTIONS],
        "Ограничения": restrictions,
        "ОшибкиПроверкиКаталога": check["Ошибки"],
        "КоличествоУзлов": len(nodes),
        "КоличествоОпераций": len(operations),
        "КоличествоДоступныхПоПрофилю": sum(
            1 for n in operations if n["ДоступноПоПрофилю"]),
        "_by_id": by_id,
    }


def validate_catalog(nodes):
    """Mirror of ПроверитьКаталог: duplicates/cycles/lost parents as restrictions."""
    errors, duplicates, cycles, lost = [], [], [], []
    by_id, counts = {}, {}
    for node in nodes or []:
        node_id = str(node.get("ИдентификаторУзла", "") or "").strip()
        if not node_id:
            errors.append("Узел каталога без ИдентификаторУзла пропущен проверкой.")
            continue
        counts[node_id] = counts.get(node_id, 0) + 1
        by_id.setdefault(node_id, node)
    for node_id, count in counts.items():
        if count > 1:
            duplicates.append(node_id)
            errors.append(f"Дублирующийся ключ узла каталога «{node_id}»: "
                          "сохранён один узел, остальные — ограничение.")
    for node in nodes or []:
        node_id = str(node.get("ИдентификаторУзла", "") or "").strip()
        parent = str(node.get("ИдентификаторРодителя", "") or "").strip()
        if not node_id:
            continue
        if parent and parent not in by_id:
            if node_id not in lost:
                lost.append(node_id)
            errors.append(f"Родитель узла каталога «{parent}» не найден для узла "
                          f"«{node_id}»: связь потеряна, выдуманный корень не создаётся.")
            continue
        seen = {node_id}
        current = parent
        steps = 0
        found = False
        while current and steps < 1000:
            if current in seen:
                found = True
                break
            seen.add(current)
            current_node = by_id.get(current)
            if current_node is None:
                break
            current = str(current_node.get("ИдентификаторРодителя", "") or "").strip()
            steps += 1
        if found and node_id not in cycles:
            cycles.append(node_id)
            errors.append(f"Циклическая ссылка родителей у узла каталога «{node_id}»: "
                          "подъём оборван, узел остаётся с ограничением.")
        elif steps >= 1000 and node_id not in cycles:
            cycles.append(node_id)
            errors.append(f"Слишком длинная цепочка родителей у узла каталога «{node_id}».")
    return {"Доступно": not errors, "Ошибки": errors, "Ограничения": list(errors),
            "ДублиКлючей": duplicates, "Циклы": cycles, "ПотерянныеРодители": lost}


class CatalogByProfileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()
        cls.fast = build_catalog("guest-fast-single", cls.catalog)
        cls.posting = build_catalog("guest-posting", cls.catalog)

    def test_catalog_parsed_from_bsl_source(self):
        self.assertGreaterEqual(len(self.catalog), 60)
        numbers = [row["Номер"] for row in self.catalog]
        self.assertEqual(len(numbers), len(set(numbers)))
        codes = [row["Код"] for row in self.catalog]
        self.assertIn("TX_SINGLE_COMMIT", codes)
        self.assertIn("FILE_FLUSH_ACK", codes)

    def test_fast_and_posting_nonempty_with_t1_roots(self):
        expected_roots = [f"node-section-{sid}" for sid, _t in SECTIONS]
        for result in (self.fast, self.posting):
            self.assertTrue(result["Доступно"], result["Причина"])
            self.assertEqual(result["Корни"], expected_roots)
            self.assertGreater(result["КоличествоУзлов"], 0)
            self.assertGreater(result["КоличествоОпераций"], 0)
            by_id = result["_by_id"]
            for entry_id, entry_slug, _t, _m, _p in ENTRIES:
                self.assertIn(f"node-{entry_slug}", by_id)

    def test_at_least_one_path_to_real_operation(self):
        for result, leaf_id in ((self.fast, "node-bsl-adaptive-speed.operation"),
                                (self.posting, "node-tx-split-commit.operation")):
            leaf = result["_by_id"][leaf_id]
            self.assertEqual(leaf["ВидУзла"], "Операция")
            self.assertTrue(leaf["ВПрофиле"], leaf_id)
            self.assertTrue(leaf["ДоступноПоПрофилю"], leaf_id)
            ancestors = leaf["ИдентификаторыПредков"]
            self.assertIn("route-root", ancestors)
            self.assertTrue(any(a.startswith("node-section-") for a in ancestors))

    def test_keys_stable_between_calls(self):
        again = build_catalog("guest-fast-single", self.catalog)
        self.assertEqual([n["ИдентификаторУзла"] for n in self.fast["Узлы"]],
                         [n["ИдентификаторУзла"] for n in again["Узлы"]])
        self.assertEqual(self.fast["КоличествоОпераций"], again["КоличествоОпераций"])

    def test_unknown_profile_is_explicit_error_not_empty_tree(self):
        result = build_catalog("guest-no-such-profile", self.catalog)
        self.assertFalse(result["Доступно"])
        self.assertIn("guest-no-such-profile", result["Причина"])
        self.assertEqual(result["Узлы"], [])
        self.assertTrue(result["Ошибки"])
        empty = build_catalog("", self.catalog)
        self.assertFalse(empty["Доступно"])
        self.assertIn("пуст", empty["Причина"].lower())

    def test_heavy_unconfirmed_profile_snapshot_unavailable(self):
        result = build_catalog("guest-mixed", self.catalog)
        self.assertFalse(result["Доступно"])
        self.assertIn("Тяжёлый", result["Причина"])
        self.assertEqual(result["Узлы"], [])

    def test_profile_availability_is_static_by_snapshot_steps(self):
        self.assertEqual(self.fast["КоличествоДоступныхПоПрофилю"], 1)
        bsl_leaf = self.fast["_by_id"]["node-bsl-adaptive-speed.operation"]
        self.assertEqual(bsl_leaf["КодМетодики"], "026")
        self.assertEqual(bsl_leaf["ИдентификаторыШаговПрофиля"],
                         ["S01:026:не применимо"])
        tx_leaf = self.fast["_by_id"]["node-tx-split-commit.operation"]
        self.assertFalse(tx_leaf["ВПрофиле"])
        self.assertIn("Не входит в профиль guest-fast-single",
                      tx_leaf["ПричинаНедоступности"])

        self.assertEqual(self.posting["КоличествоДоступныхПоПрофилю"], 2)
        split_leaf = self.posting["_by_id"]["node-tx-split-commit.operation"]
        batch_leaf = self.posting["_by_id"]["node-tx-batch-commit.operation"]
        self.assertEqual(split_leaf["ИдентификаторыШаговПрофиля"],
                         ["S01:TX_SPLIT_COMMIT:одинаковые",
                          "S03:TX_SPLIT_COMMIT:независимые"])
        self.assertEqual(batch_leaf["ИдентификаторыШаговПрофиля"],
                         ["S02:TX_BATCH_COMMIT:одинаковые",
                          "S04:TX_BATCH_COMMIT:независимые"])
        self.assertEqual(split_leaf["КодМетодики"], "059")
        self.assertEqual(batch_leaf["КодМетодики"], "060")
        self.assertEqual(split_leaf["КодТочки"], "TX_SPLIT_COMMIT")
        self.assertEqual(batch_leaf["КодТочки"], "TX_BATCH_COMMIT")

    def test_posting_tx_steps_have_comparable_volume(self):
        steps = self.posting["ШагиПрофиля"]
        self.assertEqual(len(steps), 4)
        repeats = {s["ЧислоПовторов"] for s in steps}
        self.assertEqual(repeats, {3})
        modes = {s["РежимКлючей"] for s in steps}
        self.assertEqual(modes, {"одинаковые", "независимые"})

    def test_operation_count_is_catalog_plus_unmerged_primaries(self):
        catalog_points = {point_code(r["Код"]) for r in self.catalog}
        primaries = load_primaries()
        unmerged = [p for p in primaries if p[0] not in catalog_points]
        self.assertEqual(len(primaries), 7)
        self.assertEqual(len(unmerged), 5)
        self.assertEqual(self.fast["КоличествоОпераций"],
                         len(self.catalog) + len(unmerged))

    def test_every_operation_reachable_and_parents_exist(self):
        by_id = self.fast["_by_id"]
        self.assertEqual(validate_catalog(self.fast["Узлы"])["Ошибки"], [])
        for node in self.fast["Узлы"]:
            parent = node["ИдентификаторРодителя"]
            if parent:
                self.assertIn(parent, by_id, node["ИдентификаторУзла"])
            if node["ВидУзла"] == "Операция":
                self.assertIn("route-root", node["ИдентификаторыПредков"])
                self.assertTrue(any(a.startswith("node-section-")
                                    for a in node["ИдентификаторыПредков"]))

    def test_stages_from_test_tree(self):
        by_id = self.posting["_by_id"]
        self.assertEqual(by_id["node-tx-split-commit.operation"]["Этап"], "Базовая")
        self.assertEqual(by_id["node-tx-batch-commit.operation"]["Этап"], "Базовая")
        self.assertEqual(by_id["node-bsl-adaptive-speed.operation"]["Этап"], "Базовая")
        stability = by_id["node-bsl-adaptive-speed.session-cold-call"]
        self.assertEqual(stability["КодМетодики"], "030")
        self.assertEqual(stability["Этап"], "Уточнение")
        deep = by_id["node-section-storage.file-random-iops"]
        self.assertEqual(deep["КодМетодики"], "039")
        self.assertEqual(deep["Этап"], "Углубление")
        for node in self.posting["Узлы"]:
            if node["ВидУзла"] == "Операция":
                self.assertIn(node["Этап"], {"Базовая", "Уточнение", "Углубление"})

    def test_plan_is_not_measurement(self):
        for node in self.posting["Узлы"]:
            self.assertEqual(node["СостояниеУзла"], "НеЗапускалось")
            self.assertEqual(node["ИдентификаторИзмерения"], "")
            self.assertNotIn("Значение", node)
            self.assertNotIn("Бюджет", node)

    def test_038_measures_temp_file_not_db_storage(self):
        node = self.fast["_by_id"]["node-section-storage.file-flush-ack"]
        self.assertEqual(node["КодМетодики"], "038")
        self.assertEqual(node["КодТочки"], "FILE_FLUSH_ACK")
        self.assertEqual(node["ИдентификаторРодителя"], "node-section-storage")
        restrictions = " ".join(node["Ограничения"])
        self.assertIn("временный файл", restrictions)
        self.assertIn("WAL не измеряются", restrictions)
        self.assertIn("не сопоставлены с ИБ или журналом СУБД", restrictions)

    def test_no_duplicate_keys_in_real_catalog(self):
        for result in (self.fast, self.posting):
            ids = [n["ИдентификаторУзла"] for n in result["Узлы"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(result["ОшибкиПроверкиКаталога"], [])


class Ui02CompatibilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()
        cls.result = build_catalog("guest-fast-single", cls.catalog)
        cls.by_id = cls.result["_by_id"]
        cls.fixture = json.loads(
            (FIXTURES_DIR / "02-normal-7-of-7.json").read_text(encoding="utf-8"))

    def test_fixture_result_keys_exist_in_catalog_plan(self):
        observations = self.fixture["Вход"]["Блок"]["Наблюдения"]
        for obs in observations:
            point = obs["ИдентификаторТочки"]
            matches = [n for n in self.result["Узлы"]
                       if n["КодТочки"] == point and n["ВидУзла"] == "Операция"]
            self.assertTrue(matches, f"точка результата {point} без узла каталога")

    def test_primary_operation_keys_match_ui02_shape(self):
        for _eid, entry_slug, _t, main, parent in ENTRIES:
            if not main:
                continue
            entrada = self.by_id[f"node-{entry_slug}"]
            self.assertEqual(entrada["ИдентификаторРодителя"], parent)
            operation = self.by_id[f"node-{entry_slug}.operation"]
            self.assertEqual(operation["ИдентификаторРодителя"], f"node-{entry_slug}")
            self.assertEqual(operation["КодТочки"], main)
            self.assertTrue(operation["ИдентификаторУзла"].endswith(".operation"))

    def test_all_nine_entradas_present(self):
        expected = self.fixture["ОжидаемыйРезультат"]["ДевятьВходов"]
        self.assertEqual(len(expected), 9)
        for item in expected:
            entry_id = item["ИдентификаторВхода"]
            entry_slug = ENTRY_BY_ID[entry_id][1]
            self.assertIn(f"node-{entry_slug}", self.by_id)

    def test_duplicate_fixture_code_still_single_catalog_key(self):
        fixture = json.loads(
            (FIXTURES_DIR / "07-duplicate-probe-code.json").read_text(encoding="utf-8"))
        points = [o["ИдентификаторТочки"] for o in fixture["Вход"]["Блок"]["Наблюдения"]
                  if o["ИдентификаторТочки"] == "TX_SPLIT_COMMIT"]
        self.assertEqual(len(points), 2)
        tx_nodes = [n for n in self.result["Узлы"]
                    if n["ИдентификаторУзла"] == "node-tx-split-commit.operation"]
        self.assertEqual(len(tx_nodes), 1)


class StructureValidationTest(unittest.TestCase):
    def test_synthetic_duplicates_cycle_and_lost_parent(self):
        nodes = [
            {"ИдентификаторУзла": "route-root", "ИдентификаторРодителя": ""},
            {"ИдентификаторУзла": "node-a", "ИдентификаторРодителя": "route-root"},
            {"ИдентификаторУзла": "node-a", "ИдентификаторРодителя": "route-root"},
            {"ИдентификаторУзла": "node-b", "ИдентификаторРодителя": "node-c"},
            {"ИдентификаторУзла": "node-c", "ИдентификаторРодителя": "node-b"},
            {"ИдентификаторУзла": "node-d", "ИдентификаторРодителя": "node-missing"},
        ]
        check = validate_catalog(nodes)  # must not raise
        self.assertFalse(check["Доступно"])
        self.assertEqual(check["ДублиКлючей"], ["node-a"])
        self.assertEqual(sorted(check["Циклы"]), ["node-b", "node-c"])
        self.assertEqual(check["ПотерянныеРодители"], ["node-d"])
        self.assertTrue(check["Ограничения"])

    def test_cycle_fixture_links_are_reported(self):
        fixture = json.loads(
            (FIXTURES_DIR / "10-cycle-and-lost-parent.json").read_text(encoding="utf-8"))
        links = fixture["Вход"]["СвязиВетвей"]
        check = validate_catalog(links)
        self.assertIn("node-a", check["Циклы"])
        self.assertIn("node-b", check["Циклы"])
        self.assertIn("node-c", check["ПотерянныеРодители"])
        self.assertTrue(fixture["ОжидаемыйРезультат"]["ЦиклОбнаружен"])

    def test_clean_synthetic_catalog_passes(self):
        nodes = [
            {"ИдентификаторУзла": "route-root", "ИдентификаторРодителя": ""},
            {"ИдентификаторУзла": "node-a", "ИдентификаторРодителя": "route-root"},
        ]
        check = validate_catalog(nodes)
        self.assertTrue(check["Доступно"])
        self.assertEqual(check["Ошибки"], [])


class StaticContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = load_module_text()
        code_lines = [line.split("//", 1)[0] for line in cls.text.splitlines()]
        cls.code = "\n".join(code_lines)

    def test_exports_and_sources(self):
        for export in ("Функция КаталогПоПрофилю(Знач КодПрофиля) Экспорт",
                       "Функция ПроверитьКаталог(Знач УзлыКаталога) Экспорт",
                       "Функция ВерсияКаталогаДиагностики() Экспорт"):
            self.assertIn(export, self.text)
        self.assertIn("БенчмаркДиагностикиBSL.ПолучитьКаталог()", self.text)
        self.assertIn("БенчмаркПрофилиНагрузки.ПолучитьПрофиль(Код)", self.text)
        self.assertIn("БенчмаркПрофилиНагрузки.СформироватьСнимокПлана(Профиль)", self.text)

    def test_node_fields_verbatim_in_bsl(self):
        for field in UI02_FIELDS + CATALOG_FIELDS:
            self.assertIn(f'Вставить("{field}"', self.text, field)

    def test_module_does_not_run_or_query(self):
        for forbidden in ("ВыполнитьПоКоду(", "БенчмаркРаннер.", "Новый Запрос",
                          "Справочники.", "ВыполнитьПакет(", "ВыполнитьПрогон("):
            self.assertNotIn(forbidden, self.code, forbidden)
        self.assertIn('"НеЗапускалось"', self.text)

    def test_mdo_uuid_unique_and_name_matches(self):
        mdo_text = MDO_PATH.read_text(encoding="utf-8")
        self.assertIn("<name>БенчмаркКаталогДиагностики</name>", mdo_text)
        uuid = re.search(r'uuid="([^"]+)"', mdo_text).group(1)
        occurrences = 0
        for path in ROOT.glob("edt/**/*.mdo"):
            if uuid in path.read_text(encoding="utf-8"):
                occurrences += 1
        self.assertEqual(occurrences, 1, uuid)


if __name__ == "__main__":
    unittest.main()
