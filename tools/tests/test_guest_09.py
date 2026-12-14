"""Планировщик различающих проверок (задача 09, guest-plan/1).

Python-эталон спецификации в этом файле повторяет алгоритм модуля
БенчмаркПланДиагностики на фикстурах plan-*.json; статически проверяется,
что BSL несёт ту же таблицу контролей, те же запреты (нет запуска проб,
нет тяжёлого исполняемого профиля, нет дат/случайных ID) и те же гейты.
Живое исполнение BSL/раннера здесь не заявляется.
"""

import copy
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркПланДиагностики/Module.bsl"
CATALOG_BSL = ROOT / "edt/benchmark/src/CommonModules/БенчмаркДиагностикиBSL/Module.bsl"
DOC = ROOT / "docs/guest-plan.md"

# Зеркало ПолучитьТаблицуКонтролей() модуля 09 (коды; время; гипотезы A/B;
# гейты фон/клиент-сервер/клиент-вызовы). Статика ниже сверяет с BSL.
TABLE = {
    "R1": {
        "codes": ["RPHOST_SATURATION", "SESSION_COLD_CALL"], "time": 30,
        "hyp": [
            "Замедление BSL зависит от нагрузки: в покое повтор укладывается в бюджет, под нагрузкой — нет",
            "Замедление BSL устойчиво независимо от нагрузки: в покое повтор так же превышает бюджет или расхождение объясняет холодный вызов",
        ],
        "bg": False, "cs": False, "cc": False,
    },
    "R2": {
        "codes": ["PROCESS_MEM_GROWTH", "SESSION_MEM_PROXY"], "time": 30,
        "hyp": [
            "Рост времени операций с коллекциями связан с объёмом выделений: время растёт с объёмом при том же алгоритме и не растёт без крупных выделений",
            "Рост времени не связан с выделениями памяти: тот же рост наблюдается в варианте без крупных выделений или при неизменном объёме",
        ],
        "bg": False, "cs": False, "cc": False,
    },
    "R3": {
        "codes": ["BACKGROUND_QUEUE"], "time": 60,
        "hyp": [
            "Дефицит работников при подтверждённом перекрытии: постановка быстрая, старт отложен, одновременно работало меньше запрошенного",
            "Дефицит не показан: перекрытие в окне не подтверждено или одновременно работало запрошенное число",
        ],
        "bg": True, "cs": True, "cc": False,
    },
    "R4": {
        "codes": ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"], "time": 30,
        "hyp": [
            "Эффект пакетирования: групповая фиксация 060 заметно быстрее одиночной 059 при одинаковом объёме и независимых ключах",
            "Эффекта пакетирования в этой серии нет: 059 и 060 сопоставимы при одинаковом объёме и независимых ключах",
        ],
        "bg": False, "cs": False, "cc": False,
    },
    "R5": {
        "codes": ["TX_LOCK_KEY", "TX_LOCK_WIDTH", "REGISTER_CONTENTION"], "time": 90,
        "hyp": [
            "Совпадающие ключи хуже независимых при одинаковом объёме и подтверждённом перекрытии",
            "Конкуренции за ключи в этой серии нет: совпадающие и независимые ключи дают одинаковое время при одинаковом объёме и перекрытии",
        ],
        "bg": True, "cs": True, "cc": False,
    },
    "R6": {
        "codes": ["DB_WARM_INDEX_LOOKUP", "DB_SORT_SCALE_PROXY", "DB_INDEX_COVER_PROXY"], "time": 30,
        "hyp": [
            "Участок чтения локализован: точечное чтение в бюджете, соединение и сортировка медленнее на том же объёме при нормальном контроле BSL",
            "Участок чтения не локализован: медленны оба вида доступа или медленен контроль BSL в том же интервале",
        ],
        "bg": False, "cs": False, "cc": False,
    },
    "R7": {
        "codes": ["NET_SMALL_RTT", "NET_SINGLE_FLOW", "CLIENT_SERVER_CALL"], "time": 30,
        "hyp": [
            "Канал клиент-сервер: малый вызов в норме, большой ответ растёт на передаче при той же серверной части",
            "Сеть не выделена: серверная часть полностью объясняет время вызова или малый вызов так же медленен",
        ],
        "bg": False, "cs": False, "cc": True,
    },
}
CRITERION_DEFAULT = (
    "Повторный замер после изменения одного фактора за раз; отклонение "
    "подтверждено, если медиана независимых повторов остаётся выше бюджета "
    "при том же объёме. Иначе гипотеза о факторе в этой серии не подтверждена"
)
NUMBER_ALIAS = {
    "028": "RPHOST_SATURATION", "030": "SESSION_COLD_CALL",
    "032": "PROCESS_MEM_GROWTH", "033": "SESSION_MEM_PROXY",
    "034": "BACKGROUND_QUEUE", "038": "FILE_FLUSH_ACK",
    "047": "DB_WARM_INDEX_LOOKUP", "053": "DB_INDEX_COVER_PROXY",
    "054": "DB_SORT_SCALE_PROXY", "062": "TX_LOCK_KEY",
    "063": "TX_LOCK_WIDTH", "081": "REGISTER_CONTENTION",
}


def canon(code):
    c = str(code or "").strip().upper()
    if c in ("TX_SPLIT_COMMIT", "059"):
        return "TX_SINGLE_COMMIT"
    if c == "060":
        return "TX_BATCH_COMMIT"
    return NUMBER_ALIAS.get(c, c)


def load_catalog():
    text = CATALOG_BSL.read_text(encoding="utf-8")
    catalog = {}
    for num, code, profile, status in re.findall(
            r'"(\d{3})\|([A-Z0-9_]+)\|[^"]*?\|([A-Z0-9_]+)\|([^"|]+)\|', text):
        catalog[canon(code)] = {"Номер": num, "Профиль": profile.strip(), "Статус": status.strip()}
    return catalog


CATALOG = load_catalog()


def load_cases():
    return json.loads((FIXTURES / "plan-cases.json").read_text(encoding="utf-8"))["Случаи"]


def case_by_id(cid):
    for c in load_cases():
        if c["ИдентификаторПримера"] == cid:
            return c
    raise AssertionError(cid)


def _fn_body(code, name):
    m = re.search(r"(?:Функция|Процедура) " + re.escape(name) + r"\b(.*?)(?:КонецФункции|КонецПроцедуры)", code, re.S)
    assert m, name
    return m.group(1)


def strip_comments(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))


def rule_of(concl):
    code = str(concl.get("КодПравила") or concl.get("СтрокаГипотезы") or "").strip().upper()
    if code in TABLE:
        return code
    codes = str(concl.get("КодДоступнойПроверки") or "").upper()
    sect = str(concl.get("ИзмеренныйУчасток") or "").upper()
    if "TX_LOCK" in codes or "REGISTER_CONTENTION" in codes:
        return "R5"
    if "TX_SINGLE" in codes or "TX_BATCH" in codes or "TX_SPLIT" in codes:
        return "R4"
    if "BACKGROUND_QUEUE" in codes:
        return "R3"
    if "MEM_GROWTH" in codes or "SESSION_MEM" in codes:
        return "R2"
    if "DB_WARM" in codes or "DB_SORT" in codes or "DB_INDEX" in codes:
        return "R6"
    if "NET_" in codes or "CLIENT_SERVER_CALL" in codes:
        return "R7"
    if "RPHOST" in codes or "SESSION_COLD" in codes:
        return "R1"
    if "ПАМЯТЬ" in sect:
        return "R2"
    if "ПРОЦЕСС" in sect:
        return "R3"
    if "ЗАПИСЬ И ТРАНЗАКЦИИ" in sect:
        return "R4"
    if "ЗАПРОСЫ И ЧТЕНИЕ" in sect:
        return "R6"
    if "СЕТЬ" in sect:
        return "R7"
    if "CPU" in sect:
        return "R1"
    return ""


def is_deviation(concl):
    state = concl.get("СостояниеДанных")
    if state == "Отклонение":
        return True
    if state:
        return False
    val, bud = concl.get("Значение"), concl.get("Бюджет")
    return isinstance(val, (int, float)) and isinstance(bud, (int, float)) and bud > 0 and val > bud


def code_available(code, passport):
    """(доступно, причина) — зеркало ПроверкаДоступностиКода."""
    entry = CATALOG.get(code)
    if entry and (entry["Профиль"] == "UNAVAILABLE" or "НЕДОСТУПНО" in entry["Статус"].upper()):
        return False, "каталог: недоступно в BSL"
    if not isinstance(passport, dict):
        if entry is None:
            return False, "кода нет в каталоге и паспорт не предъявлен"
        return True, ""
    if "СписокДоступныхПроверок" in passport:
        avail = [canon(x) for x in passport.get("СписокДоступныхПроверок") or []]
        return (code in avail), ("" if code in avail else "паспорт: код отсутствует в СписокДоступныхПроверок")
    if "Проверки" in passport:
        for probe in passport.get("Проверки") or []:
            if canon(probe.get("Код")) == code:
                if probe.get("Доступно") is True or probe.get("Состояние") == "Доступно":
                    return True, ""
                return False, "паспорт: " + str(probe.get("Причина") or "")
        return False, "паспорт: код отсутствует в Проверки"
    return False, "паспорт без Проверки/СписокДоступныхПроверок"


def ctx_ok(passport, name):
    if not isinstance(passport, dict):
        return False
    entry = (passport.get("Доступность") or {}).get(name) or {}
    return entry.get("Доступно") is True or entry.get("Состояние") == "Доступно"


def binding_038_full(inp, concl=None):
    # D5: только верхнеуровневый Вход.Привязка038; поле в выводе 03 не живёт.
    for src in (inp,):
        bind = (src or {}).get("Привязка038")
        if not isinstance(bind, dict):
            continue
        if (bind.get("ЦелевойПуть") and (bind.get("УстройствоИлиMount") or bind.get("Устройство"))
                and bind.get("ЖурналСУБДПодтверждён") is True
                and (bind.get("СинхронностьПодтверждена") is True or bind.get("Синхронно") is True)):
            return True
    return False


def profile_notes(inp):
    """Заметки по профилю входа (D7): тяжёлый / параллельный posting / не распознан."""
    raw = None
    for name in ("Профиль", "ПрофильПлана", "СнимокПлана"):
        if inp.get(name) is not None:
            raw = inp.get(name)
            break
    if not isinstance(raw, dict):
        return [{"Тип": "ПрофильНеРаспознан", "КодПрофиля": "",
                 "Текст": "профиль не распознан, тяжёлость не подтверждена: профиль отсутствует или не является структурой"}]
    code = str(raw.get("КодПрофиля") or "")
    upper = code.upper()
    if raw.get("РежимТяжёлый") is True or upper == "GUEST-MIXED":
        return [{"Тип": "ТяжёлыйПрофильИлиИсполнитель06_08", "КодПрофиля": code or "не указан",
                 "Текст": "Тяжёлый профиль во входе НЕ включён в исполняемый план: требуется отдельное подтверждение"}]
    if upper == "GUEST-POSTING":
        return [{"Тип": "ПараллельноеПроведениеПрофиля", "КодПрофиля": code,
                 "Текст": "параллельное проведение — отдельное подтверждение, планировщик не назначает; шаги остаются в быстром одиночном профиле"}]
    if upper not in ("GUEST-FAST-SINGLE", "GUEST-POSTING", "GUEST-MIXED"):
        return [{"Тип": "ПрофильНеРаспознан", "КодПрофиля": code,
                 "Текст": "профиль не распознан, тяжёлость не подтверждена: код не входит в известные коды guest-profiles/2"}]
    return []


def combo_key(rule, codes):
    return rule + "|" + "+".join(sorted({canon(c) for c in codes if str(c).strip()}))


def profile_of(inp):
    for name in ("Профиль", "ПрофильПлана", "СнимокПлана"):
        if isinstance(inp.get(name), dict):
            return inp[name]
    return None


def orderly_distinguishes(rule, avail):
    if rule == "R4":
        return "TX_SINGLE_COMMIT" in avail and "TX_BATCH_COMMIT" in avail
    if rule == "R6":
        return ("DB_WARM_INDEX_LOOKUP" in avail
                and ("DB_SORT_SCALE_PROXY" in avail or "DB_INDEX_COVER_PROXY" in avail))
    return len(avail) > 0


def stop_code(branches, cuts, conclusions):
    if not any(is_deviation(c) for c in conclusions if isinstance(c, dict)):
        if conclusions and all(c.get("СостояниеДанных") == "Штатные" for c in conclusions if isinstance(c, dict)):
            return "НетОтклонений"
        return "НетПрямыхДанных"
    if branches and all(b["ТипВетки"] == "УжеВыполнено" for b in branches):
        return "ПовторБезНовогоФактаЗапрещён"
    if branches and all(b["ТипВетки"] == "НетДоступногоКонтроля" for b in branches):
        return "НетДоступногоКонтроля"
    if not branches and cuts:
        return "БюджетВремениИсчерпан"
    return "НеразрешимоДоступнымиСредствами"


def plan(inp):
    """Эталон guest-plan/1: зеркало СформироватьПланДиагностики."""
    if not isinstance(inp, dict):
        return {"Доступно": False, "Решение": "Стоп", "КодПричиныСтоп": "", "Шаги": []}
    version = str(inp.get("ВерсияКонтракта") or "")
    if version and version.upper() != "GUEST/1":
        return {"Доступно": False, "Решение": "Стоп", "КодПричиныСтоп": "", "Шаги": []}
    conclusions = [c for c in (inp.get("Выводы") or []) if isinstance(c, dict)]
    profile = profile_of(inp)
    budget = inp.get("БюджетВремениСекунд")
    if not isinstance(budget, (int, float)):
        pred = (profile or {}).get("ПределВремениСекунд")
        budget = pred if isinstance(pred, (int, float)) else 60
    max_steps = inp.get("МаксимальноеЧислоШагов")
    max_steps = int(max_steps) if isinstance(max_steps, (int, float)) and max_steps > 0 else 4
    passport = inp.get("Паспорт") if isinstance(inp.get("Паспорт"), dict) else None
    source_run = (inp.get("ИдентификаторПрогона")
                  or next((c.get("ИдентификаторПрогона") for c in conclusions if c.get("ИдентификаторПрогона")), "")
                  or (passport or {}).get("ИдентификаторПрогона") or "")
    notes = profile_notes(inp)
    if not conclusions:
        return {"Доступно": False, "Решение": "Стоп", "КодПричиныСтоп": "НетИсходныхВыводов",
                "ИдентификаторПрогонаИсходный": source_run, "БюджетВремениСекунд": budget,
                "СуммарноеПредельноеВремяСекунд": 0, "Шаги": [], "НеВключённыеВетки": [],
                "СрезанныеШаги": [], "ТребуемоеОтдельноеПодтверждение": notes,
                "ПланПолный": False, "Причина": "Выводы 03 отсутствуют"}
    done_ids, done_combos = set(), set()
    for item in inp.get("ВыполненныеШаги") or []:
        if isinstance(item, str):
            done_ids.add(item.strip())
        elif isinstance(item, dict):
            if item.get("ИдентификаторШага"):
                done_ids.add(item["ИдентификаторШага"])
            combo_parts = [canon(pp) for pp in re.split(r"[;+]", str(item.get("КодДоступнойПроверки") or "")) if pp.strip()]
            if item.get("КодПравила") and combo_parts:
                done_combos.add(combo_key(item["КодПравила"], combo_parts))

    wrapped = sorted(conclusions, key=lambda c: (
        rule_of(c), str(c.get("Операция") or ""),
        str(c.get("Идентификатор") or (rule_of(c) + "-" + str(c.get("Операция") or "")))))
    steps, branches, cuts = [], [], []
    total = 0
    seen_ids = {}
    for concl in wrapped:
        rule = rule_of(concl)
        concl_id = concl.get("Идентификатор") or (rule + "-" + str(concl.get("Операция") or ""))
        branch = {
            "КодПравила": rule, "ИдентификаторВывода": concl_id,
            "Операция": concl.get("Операция"), "ИзмеренныйУчасток": concl.get("ИзмеренныйУчасток"),
            "Значение": concl.get("Значение"), "Единица": concl.get("Единица"),
            "Бюджет": concl.get("Бюджет"), "ТипВетки": "", "Причина": "", "Действие": "",
            "Адресат": concl.get("Адресат") or "", "ЗаявкаСледующегоУровня": "",
            "ИдентификаторПрогонаИсходный": inp.get("ИдентификаторПрогона") or concl.get("ИдентификаторПрогона") or (passport or {}).get("ИдентификаторПрогона") or "",
            "ИнтервалНачалоUtc": concl.get("ИнтервалНачалоUtc") or "",
            "ИнтервалКонецUtc": concl.get("ИнтервалКонецUtc") or "",
            "СмещениеЧасовогоПояса": concl.get("СмещениеЧасовогоПояса") or "",
            "УверенностьЛокализации": concl.get("УверенностьЛокализации") or "",
            "СтатусВнешнейГипотезы": concl.get("СтатусВнешнейГипотезы") or "",
        }
        if not is_deviation(concl):
            state = concl.get("СостояниеДанных")
            branch["ТипВетки"] = "Штатная" if state == "Штатные" else "НетПрямыхДанныхДляКонтроля"
            branch["Причина"] = "состояние «%s»" % state
            branch["Действие"] = concl.get("СледующаяПроверка") or "действие по типу свидетельства"
            branches.append(branch)
            continue
        if rule not in TABLE:
            branch["ТипВетки"] = "ПравилоНеОпределено"
            branch["Причина"] = "Строка гипотезы не определена: контроль не выдумывается"
            branches.append(branch)
            continue
        spec = TABLE[rule]
        gate_fail = ""
        if spec["bg"] and not ctx_ok(passport, "ФоновыеЗадания"):
            gate_fail = "Паспорт 01: фоновые задания не подтверждены"
        elif spec["cs"] and (passport or {}).get("РежимИБ") != "Клиент-серверный":
            gate_fail = "Паспорт 01: режим ИБ не клиент-серверный"
        elif spec["cc"] and not ctx_ok(passport, "КлиентскиеВызовы"):
            gate_fail = "Паспорт 01: клиентские вызовы не подтверждены"
        if gate_fail:
            branch["ТипВетки"] = "НетДоступногоКонтроля"
            branch["Причина"] = gate_fail
            branch["Действие"] = "Не предлагается фиктивный шаг: заявка следующего уровня"
            branch["ЗаявкаСледующегоУровня"] = "стенд с подтверждённым контекстом по паспорту 01"
            branches.append(branch)
            continue
        avail, skipped = [], []
        for code in spec["codes"]:
            ok, why = code_available(code, passport)
            if ok:
                avail.append(code)
            else:
                skipped.append({"Код": code, "Причина": why})
        if not orderly_distinguishes(rule, avail):
            branch["ТипВетки"] = "НетДоступногоКонтроля"
            branch["Причина"] = "Минимум различающего набора не собран"
            branch["Действие"] = "Заявка следующего уровня: " + str(concl.get("СледующаяПроверка") or "")
            branch["ЗаявкаСледующегоУровня"] = str(concl.get("Адресат") or "")
            branches.append(branch)
            continue
        base_id = "P09-" + rule + "-" + "+".join(avail)
        if base_id in seen_ids:
            seen_ids[base_id] += 1
            step_id = base_id + "-" + str(seen_ids[base_id])
        else:
            seen_ids[base_id] = 1
            step_id = base_id
        combo = combo_key(rule, avail)
        if step_id in done_ids or combo in done_combos:
            branch["ТипВетки"] = "УжеВыполнено"
            branch["Причина"] = "Шаг уже выполнен: повтор без нового факта запрещён"
            branches.append(branch)
            continue
        if len(steps) >= max_steps:
            cuts.append({"КодПравила": rule, "ИдентификаторВывода": concl_id,
                         "ИдентификаторШага": step_id, "ПредельноеВремяСекунд": spec["time"],
                         "ПричинаСрезания": "превышен предел числа шагов",
                         "ПотеряПокрытие": "не покрыт в этой итерации"})
            continue
        if total + spec["time"] > budget:
            cuts.append({"КодПравила": rule, "ИдентификаторВывода": concl_id,
                         "ИдентификаторШага": step_id, "ПредельноеВремяСекунд": spec["time"],
                         "ПричинаСрезания": "превышен суммарный бюджет времени",
                         "ПотеряПокрытие": "вывод не покрыт в этой итерации"})
            continue
        step_notes = [
            "Меняется один фактор за раз; остальные параметры неизменны",
            "Шаг отменяем вызывающим; планировщик пробу не запускает",
            "Планировщик не выбирает сторону противоречия",
        ]
        if rule == "R4":
            if binding_038_full(inp, concl):
                step_notes.append("038 FILE_FLUSH_ACK допустим только как контекстный прокси временного файла гостя при полной привязке к хранилищу и в исполняемые коды шага не включён; задержку журнала СУБД он не доказывает")
            else:
                step_notes.append("038 не назначается: полная привязка к хранилищу и синхронность входом не подтверждены")
        if rule == "R1":
            step_notes.append("Повтор исходной операции в покое выполняет раннер; повтор под нагрузкой требует отдельного подтверждения")
        if rule in ("R3", "R5"):
            step_notes.append("Предел 07 и матрица 08 этим шагом не запускаются")
        condition = concl.get("УсловиеПроведения") or "Меняется один фактор за раз"
        condition_sanitized = False
        if rule == "R1" and "под нагрузкой" in condition.lower() \
                and "не исполняемый шаг плана" not in condition.lower():
            if "и под нагрузкой" in condition:
                condition = condition.replace(
                    "и под нагрузкой",
                    " — повтор под нагрузкой только отдельная пометка, не исполняемый шаг плана")
            else:
                def _repl(m):
                    before = condition[:m.start()].lower()
                    if before.rstrip().endswith("повтор"):
                        return "под нагрузкой только отдельная пометка, не исполняемый шаг плана"
                    return "повтор под нагрузкой только отдельная пометка, не исполняемый шаг плана"
                condition = re.sub(r"под\s+нагрузкой", _repl, condition, count=1, flags=re.IGNORECASE)
            condition_sanitized = True
            step_notes.append("Условие R1 санитизировано при переносе из 03: повтор под нагрузкой не является исполняемым шагом плана")
        step_run = inp.get("ИдентификаторПрогона") or concl.get("ИдентификаторПрогона") or (passport or {}).get("ИдентификаторПрогона") or ""
        step = {
            "КодПрофиля": "guest-fast-single",
            "ИдентификаторШага": step_id,
            "КодПравила": rule,
            "ИдентификаторВывода": concl_id,
            "ИдентификаторПрогонаИсходный": step_run,
            "ИнтервалНачалоUtc": concl.get("ИнтервалНачалоUtc") or "",
            "ИнтервалКонецUtc": concl.get("ИнтервалКонецUtc") or "",
            "СмещениеЧасовогоПояса": concl.get("СмещениеЧасовогоПояса") or "",
            "УверенностьЛокализации": concl.get("УверенностьЛокализации") or "",
            "СтатусВнешнейГипотезы": concl.get("СтатусВнешнейГипотезы") or "",
            "Операция": concl.get("Операция"), "ИзмеренныйУчасток": concl.get("ИзмеренныйУчасток"),
            "Значение": concl.get("Значение"), "Единица": concl.get("Единица"),
            "Бюджет": concl.get("Бюджет"),
            "ТипСвидетельства": concl.get("ТипСвидетельства"),
            "СостояниеДанных": concl.get("СостояниеДанных"),
            "Вердикт": concl.get("Вердикт"),
            "ГипотезаИсходная": concl.get("Гипотеза"),
            "ГипотезыРазличаемые": list(spec["hyp"]),
            "КодДоступнойПроверки": "+".join(avail),
            "КодыПроверок": avail,
            "ПропущенныеКоды": skipped,
            "КодПроверкиВыводаИсходный": concl.get("КодДоступнойПроверки"),
            "УсловиеПроведения": condition,
            "ИнтерпретацияИсходов": concl.get("ИнтерпретацияИсходов") or "Исходы интерпретируются по новым фактам 03",
            "КритерийПовторногоЗамера": concl.get("КритерийПовторногоЗамера") or CRITERION_DEFAULT,
            "ОпровергающееНаблюдение": concl.get("ОпровергающееНаблюдение") or "Повтор в изменившемся факторе укладывается в бюджет",
            "ПротиворечияИсходные": concl.get("Противоречия") or [],
            "АльтернативыИсходные": concl.get("Альтернативы") or [],
            "СсылкиНаФакты": concl.get("СсылкиНаФакты") or [],
            "Адресат": concl.get("Адресат") or "",
            "ПредельноеВремяСекунд": spec["time"],
            "ЕдиницаПредельногоВремени": "секунд",
            "Отменяемый": True,
            "ДиагностикаПоКомпонентуИсключена": True,
            "Примечания": step_notes,
        }
        total += spec["time"]
        steps.append(step)

    uncovered = sum(1 for b in branches if b["ТипВетки"] != "Штатная") + len(cuts)
    result = {
        "Доступно": True, "Причина": "", "ВерсияКонтракта": "guest/1",
        "ВерсияПлана": "guest-plan/1", "ИдентификаторПрогонаИсходный": source_run,
        "Решение": "План" if steps else "Стоп",
        "ПланПолный": uncovered == 0 and len(steps) > 0,
        "КодПричиныСтоп": "" if steps else stop_code(branches, cuts, conclusions),
        "БюджетВремениСекунд": budget, "СуммарноеПредельноеВремяСекунд": total,
        "Шаги": steps, "НеВключённыеВетки": branches, "СрезанныеШаги": cuts,
        "ТребуемоеОтдельноеПодтверждение": notes, "Примечания": [],
    }
    if steps and not result["ПланПолный"]:
        result["Причина"] = "План частичный: потеря покрытия названа в СрезанныеШаги/НеВключённыеВетки"
    return result


def projection(result):
    return {
        "Решение": result["Решение"],
        "КодПричиныСтоп": result.get("КодПричиныСтоп", ""),
        "ПланПолный": result.get("ПланПолный", False),
        "Шаги": [{
            "ИдентификаторШага": s["ИдентификаторШага"], "КодПравила": s["КодПравила"],
            "КодыПроверок": s["КодыПроверок"], "ПредельноеВремяСекунд": s["ПредельноеВремяСекунд"],
            "КодПрофиля": s["КодПрофиля"],
        } for s in result.get("Шаги") or []],
        "НеВключённыеВетки": [{"КодПравила": b["КодПравила"], "ТипВетки": b["ТипВетки"]}
                              for b in result.get("НеВключённыеВетки") or []],
        "СрезанныеШаги": [{"КодПравила": c["КодПравила"]} for c in result.get("СрезанныеШаги") or []],
        "ТребуемоеОтдельноеПодтверждение": [
            {"Тип": n["Тип"]} for n in result.get("ТребуемоеОтдельноеПодтверждение") or []],
    }


class TestGuest09Fixtures(unittest.TestCase):
    def test_fixtures_match_etalon(self):
        for case in load_cases():
            with self.subTest(case=case["ИдентификаторПримера"]):
                self.assertEqual(projection(plan(case["Вход"])), case["ОжидаемыйПлан"])

    def test_normal_run_one_distinguishing_step(self):
        result = plan(case_by_id("plan-r1-normal")["Вход"])
        self.assertEqual(len(result["Шаги"]), 1)
        step = result["Шаги"][0]
        self.assertEqual(step["Операция"], "bsl.iteration.mean_ns")
        self.assertEqual(step["ИзмеренныйУчасток"], "Сервер 1С / CPU")
        self.assertEqual((step["Значение"], step["Единица"], step["Бюджет"]), (390, "нс/итер", 250))
        self.assertEqual(step["ТипСвидетельства"], "Прямое измерение")
        self.assertEqual(len(step["ГипотезыРазличаемые"]), 2)
        self.assertTrue(step["КодДоступнойПроверки"])
        self.assertIn("один фактор", step["УсловиеПроведения"])
        self.assertTrue(step["ИнтерпретацияИсходов"])
        self.assertTrue(step["КритерийПовторногоЗамера"])
        self.assertTrue(step["ОпровергающееНаблюдение"])
        self.assertEqual(step["ИдентификаторПрогонаИсходный"], "run-09")
        self.assertTrue(step["Отменяемый"])
        self.assertTrue(step["ДиагностикаПоКомпонентуИсключена"])

    def test_two_signals_two_separate_steps(self):
        result = plan(case_by_id("plan-two-signals")["Вход"])
        self.assertEqual([s["КодПравила"] for s in result["Шаги"]], ["R1", "R4"])
        self.assertEqual(len({s["ИдентификаторШага"] for s in result["Шаги"]}), 2)
        # Ни один шаг не схлопывает оба сигнала в общую внешнюю причину.
        for step in result["Шаги"]:
            self.assertEqual(step["ИдентификаторПрогонаИсходный"], "run-09")

    def test_no_available_control_is_stop_with_reason(self):
        result = plan(case_by_id("plan-r5-no-control")["Вход"])
        self.assertEqual(result["Решение"], "Стоп")
        self.assertEqual(result["КодПричиныСтоп"], "НетДоступногоКонтроля")
        self.assertEqual(result["Шаги"], [])
        branch = result["НеВключённыеВетки"][0]
        self.assertTrue(branch["ЗаявкаСледующегоУровня"])
        self.assertTrue(result["Причина"] == "" or "фиктивный" not in result["Причина"])

    def test_contradiction_plans_distinction_not_winner(self):
        result = plan(case_by_id("plan-r1-contradiction")["Вход"])
        self.assertEqual(len(result["Шаги"]), 1)
        step = result["Шаги"][0]
        self.assertNotIn("ВыбраннаяГипотеза", step)
        self.assertNotIn("ПобедившаяГипотеза", step)
        self.assertEqual(step["ГипотезыРазличаемые"], TABLE["R1"]["hyp"])
        self.assertTrue(any("не выбирает сторону" in n for n in step["Примечания"]))
        self.assertEqual(step["ПротиворечияИсходные"],
                         ["Контроль повторяет отклонение: гипотеза строки не подтверждена"])

    def test_time_limit_truncates_honestly(self):
        partial = plan(case_by_id("plan-budget-partial")["Вход"])
        self.assertEqual([s["КодПравила"] for s in partial["Шаги"]], ["R1"])
        self.assertFalse(partial["ПланПолный"])
        self.assertEqual([c["КодПравила"] for c in partial["СрезанныеШаги"]], ["R4"])
        self.assertIn("не покрыт", partial["СрезанныеШаги"][0]["ПотеряПокрытие"])
        exhausted = plan(case_by_id("plan-budget-exhausted")["Вход"])
        self.assertEqual(exhausted["Решение"], "Стоп")
        self.assertEqual(exhausted["КодПричиныСтоп"], "БюджетВремениИсчерпан")
        self.assertEqual(exhausted["Шаги"], [])

    def test_heavy_profile_never_executable(self):
        for source in ("plan-heavy-profile-mutation", "plan-r1-normal"):
            inp = copy.deepcopy(case_by_id(source)["Вход"])
            inp["Профиль"] = {
                "КодПрофиля": "guest-mixed", "ВерсияПрофилей": "guest-profiles/2",
                "РежимТяжёлый": True, "ПодтвержденаИзолированнаяТестоваяИБ": True,
                "ПределВремениСекунд": 300,
            }
            result = plan(inp)
            self.assertTrue(result["ТребуемоеОтдельноеПодтверждение"], source)
            steps_dump = json.dumps(result["Шаги"], ensure_ascii=False)
            self.assertNotIn("guest-mixed", steps_dump.lower())
            for step in result["Шаги"]:
                self.assertEqual(step["КодПрофиля"], "guest-fast-single")

    def test_no_loop_after_executed_step(self):
        after = plan(case_by_id("plan-after-step-no-loop")["Вход"])
        self.assertEqual(after["Решение"], "Стоп")
        self.assertEqual(after["КодПричиныСтоп"], "ПовторБезНовогоФактаЗапрещён")
        self.assertEqual(after["Шаги"], [])
        before = plan(case_by_id("plan-r1-normal")["Вход"])
        done_id = case_by_id("plan-after-step-no-loop")["Вход"]["ВыполненныеШаги"][0]["ИдентификаторШага"]
        self.assertEqual(before["Шаги"][0]["ИдентификаторШага"], done_id)

    def test_determinism_and_order_independence(self):
        inp = case_by_id("plan-two-signals")["Вход"]
        first = plan(copy.deepcopy(inp))
        second = plan(copy.deepcopy(inp))
        self.assertEqual(first, second)
        shuffled = copy.deepcopy(inp)
        shuffled["Выводы"] = list(reversed(shuffled["Выводы"]))
        self.assertEqual(projection(plan(shuffled)), projection(first))

    def test_038_only_with_binding_and_never_executable(self):
        no_bind = plan(case_by_id("plan-r4-038-no-binding")["Вход"])["Шаги"][0]
        self.assertEqual(no_bind["КодыПроверок"], ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"])
        self.assertTrue(any("038 не назначается" in n for n in no_bind["Примечания"]))
        with_bind = plan(case_by_id("plan-r4-038-with-binding")["Вход"])["Шаги"][0]
        self.assertNotIn("FILE_FLUSH_ACK", with_bind["КодыПроверок"])
        self.assertTrue(any("контекстный прокси" in n for n in with_bind["Примечания"]))

    def test_shtatnye_no_step(self):
        result = plan(case_by_id("plan-shtatnye")["Вход"])
        self.assertEqual(result["КодПричиныСтоп"], "НетОтклонений")
        self.assertEqual(result["Шаги"], [])


    def _two_same_rule_input(self):
        inp = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        second = copy.deepcopy(inp["Выводы"][0])
        second["Идентификатор"] = "rule-R1-obs-r1-2"
        second["Операция"] = "bsl.iteration.z_ns"
        inp["Выводы"].append(second)
        return inp

    def test_d2_two_same_rule_steps_have_distinct_ids(self):
        result = plan(self._two_same_rule_input())
        ids = [s["ИдентификаторШага"] for s in result["Шаги"]]
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(set(ids)), 2)
        self.assertTrue(ids[1].endswith("-2"), ids)

    def test_d4_executed_second_id_blocks_only_second(self):
        inp = self._two_same_rule_input()
        base = "P09-R1-RPHOST_SATURATION+SESSION_COLD_CALL"
        inp["ВыполненныеШаги"] = [base + "-2"]
        result = plan(inp)
        self.assertEqual([s["ИдентификаторШага"] for s in result["Шаги"]], [base])
        self.assertEqual([b["ТипВетки"] for b in result["НеВключённыеВетки"]], ["УжеВыполнено"])
        # и наоборот: выполнен базовый — планируется только -2
        inp2 = self._two_same_rule_input()
        inp2["ВыполненныеШаги"] = [base]
        result2 = plan(inp2)
        self.assertEqual([s["ИдентификаторШага"] for s in result2["Шаги"]], [base + "-2"])

    def test_d3_reversed_done_combo_blocks(self):
        inp = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        inp["ВыполненныеШаги"] = [{"КодПравила": "R1",
                                   "КодДоступнойПроверки": "SESSION_COLD_CALL;RPHOST_SATURATION"}]
        result = plan(inp)
        self.assertEqual(result["Шаги"], [])
        self.assertEqual(result["НеВключённыеВетки"][0]["ТипВетки"], "УжеВыполнено")
        inp4 = copy.deepcopy(case_by_id("plan-r4-038-no-binding")["Вход"])
        inp4["ВыполненныеШаги"] = [{"КодПравила": "R4",
                                    "КодДоступнойПроверки": "060;TX_SPLIT_COMMIT"}]
        result4 = plan(inp4)
        self.assertEqual(result4["Шаги"], [])

    def test_d1_step_run_id_from_conclusion(self):
        inp = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        del inp["ИдентификаторПрогона"]
        inp["Паспорт"].pop("ИдентификаторПрогона", None)
        inp["Выводы"][0]["ИдентификаторПрогона"] = "run-from-conclusion"
        result = plan(inp)
        self.assertEqual(result["Шаги"][0]["ИдентификаторПрогонаИсходный"], "run-from-conclusion")

    def test_d6_r1_condition_sanitized(self):
        result = plan(case_by_id("plan-03-2.2-real-r1")["Вход"])
        condition = result["Шаги"][0]["УсловиеПроведения"]
        self.assertNotIn("в покое и под нагрузкой", condition)
        self.assertIn("не исполняемый шаг плана", condition)
        self.assertTrue(any("санитизировано" in n for n in result["Шаги"][0]["Примечания"]))

    def test_d7_profile_detection_notes(self):
        base = case_by_id("plan-r1-normal")["Вход"]
        cases = []
        missing = copy.deepcopy(base); missing.pop("Профиль", None); cases.append(missing)
        as_string = copy.deepcopy(base); as_string["Профиль"] = "guest-posting"; cases.append(as_string)
        typo = copy.deepcopy(base); typo["Профиль"] = dict(base["Профиль"], КодПрофиля="guest-postign"); cases.append(typo)
        for inp in cases:
            result = plan(inp)
            types = [n["Тип"] for n in result["ТребуемоеОтдельноеПодтверждение"]]
            self.assertIn("ПрофильНеРаспознан", types, types)
            self.assertTrue(all(n["Текст"].startswith("профиль не распознан") for n in result["ТребуемоеОтдельноеПодтверждение"]))
            for step in result["Шаги"]:
                self.assertEqual(step["КодПрофиля"], "guest-fast-single")
        posting = copy.deepcopy(base)
        posting["Профиль"] = {"КодПрофиля": "guest-posting", "ВерсияПрофилей": "guest-profiles/2",
                              "РежимТяжёлый": False, "СоздаватьПараллельнуюНагрузку": True,
                              "ПределВремениСекунд": 60}
        result = plan(posting)
        self.assertEqual([n["Тип"] for n in result["ТребуемоеОтдельноеПодтверждение"]],
                         ["ПараллельноеПроведениеПрофиля"])
        self.assertIn("параллельное проведение", result["ТребуемоеОтдельноеПодтверждение"][0]["Текст"])
        for step in result["Шаги"]:
            self.assertEqual(step["КодПрофиля"], "guest-fast-single")

    def test_d8_budget_zero_parity_cuts(self):
        inp = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        inp["БюджетВремениСекунд"] = 0
        result = plan(inp)
        self.assertEqual(result["Решение"], "Стоп")
        self.assertEqual(result["КодПричиныСтоп"], "БюджетВремениИсчерпан")
        self.assertEqual([c["КодПравила"] for c in result["СрезанныеШаги"]], ["R1"])
        self.assertEqual(result["Шаги"], [])

    def test_d9_real_0322_fields_carried_not_upgraded(self):
        result = plan(case_by_id("plan-03-2.2-real-r1")["Вход"])
        step = result["Шаги"][0]
        self.assertEqual(step["ИдентификаторПрогонаИсходный"], "run-03-2.2")
        self.assertEqual(step["ИнтервалНачалоUtc"], "2026-12-13T10:00:00")
        self.assertEqual(step["ИнтервалКонецUtc"], "2026-12-13T10:03:00")
        self.assertEqual(step["СмещениеЧасовогоПояса"], "+03:00")
        self.assertEqual(step["УверенностьЛокализации"], "Средняя")
        self.assertEqual(step["СтатусВнешнейГипотезы"], "Не определена")
        self.assertNotIn("УверенностьШага", step)

    def test_d5_conclusion_binding_ignored(self):
        result = plan(case_by_id("plan-r4-038-conclusion-only-binding-ignored")["Вход"])
        step = result["Шаги"][0]
        self.assertEqual(step["КодыПроверок"], ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"])
        self.assertTrue(any("038 не назначается" in n for n in step["Примечания"]))


    def test_d0_sort_constructions_static(self):
        code = strip_comments(MODULE.read_text(encoding="utf-8"))
        self.assertNotIn("Шаг -1", code)
        for name in ("СортироватьСтроки", "СортироватьОбёртки"):
            body = _fn_body(code, name)
            self.assertIn("Пока", body, name)
            self.assertRegex(code, r"Процедура " + name + r"\b")

    def test_d1_plus_form_done_combo_blocks(self):
        # Воспроизведение QA: формат, который сам шаг эмитит ("+").
        inp = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        inp["ВыполненныеШаги"] = [{"КодПравила": "R1",
                                   "КодДоступнойПроверки": "SESSION_COLD_CALL+RPHOST_SATURATION"}]
        result = plan(inp)
        self.assertEqual(result["Шаги"], [])
        self.assertEqual(result["НеВключённыеВетки"][0]["ТипВетки"], "УжеВыполнено")
        inp4 = copy.deepcopy(case_by_id("plan-r4-038-no-binding")["Вход"])
        inp4["ВыполненныеШаги"] = [{"КодПравила": "R4",
                                    "КодДоступнойПроверки": " TX_BATCH_COMMIT + TX_SINGLE_COMMIT "}]
        self.assertEqual(plan(inp4)["Шаги"], [])

    def test_d1_bsl_splits_both_separators_static(self):
        body = _fn_body(strip_comments(MODULE.read_text(encoding="utf-8")), "ВыполненныеШагиЧисла")
        self.assertIn('СтрЗаменить(КодыСтр, "+"', body)
        self.assertIn('СтрРазделить(СтрокаРазбитая, ";"', body)

    def test_d2_passport_run_id_and_priority(self):
        inp = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        del inp["ИдентификаторПрогона"]
        inp["Паспорт"]["ИдентификаторПрогона"] = "run-passport"
        inp["Выводы"][0]["ИдентификаторПрогона"] = "run-conclusion"
        step = plan(inp)["Шаги"][0]
        self.assertEqual(step["ИдентификаторПрогонаИсходный"], "run-conclusion")
        del inp["Выводы"][0]["ИдентификаторПрогона"]
        step = plan(inp)["Шаги"][0]
        self.assertEqual(step["ИдентификаторПрогонаИсходный"], "run-passport")
        inp["ИдентификаторПрогона"] = "run-top"
        step = plan(inp)["Шаги"][0]
        self.assertEqual(step["ИдентификаторПрогонаИсходный"], "run-top")
        # ветка — тот же приоритет (паспортный вариант на R5 без контроля)
        branch_inp = copy.deepcopy(case_by_id("plan-r5-no-control")["Вход"])
        del branch_inp["ИдентификаторПрогона"]
        branch_inp["Паспорт"]["ИдентификаторПрогона"] = "run-passport"
        branch = plan(branch_inp)["НеВключённыеВетки"][0]
        self.assertEqual(branch["ИдентификаторПрогонаИсходный"], "run-passport")

    def test_d2_bsl_unified_priority_static(self):
        code = strip_comments(MODULE.read_text(encoding="utf-8"))
        body = _fn_body(code, "ИсходныйПрогонПоВыводу")
        pos_top = body.find('"ИдентификаторПрогона"')
        self.assertGreater(pos_top, -1)
        order = [body.find('ТекстПоля(Вход'), body.find('ТекстПоля(Вывод'), body.find('ТекстПоля(Паспорт')]
        self.assertTrue(all(x >= 0 for x in order), order)
        self.assertEqual(order, sorted(order))
        self.assertIn("ИсходныйПрогонПоВыводу(Вход, Вывод, Паспорт)",
                      _fn_body(code, "НовыйШаг"))

    def test_d3_posting_without_flag_note(self):
        inp = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        inp["Профиль"] = {"КодПрофиля": "guest-posting", "ВерсияПрофилей": "guest-profiles/2",
                          "РежимТяжёлый": False, "ПределВремениСекунд": 60}
        result = plan(inp)
        self.assertEqual([n["Тип"] for n in result["ТребуемоеОтдельноеПодтверждение"]],
                         ["ПараллельноеПроведениеПрофиля"])
        inp["Профиль"]["СоздаватьПараллельнуюНагрузку"] = False
        self.assertEqual([n["Тип"] for n in plan(inp)["ТребуемоеОтдельноеПодтверждение"]],
                         ["ПараллельноеПроведениеПрофиля"])

    def test_d4_sanitize_case_and_no_i_variants(self):
        inp = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        inp["Выводы"][0]["УсловиеПроведения"] = "Сначала ПОВТОР BSL В ПОКОЕ И ПОД НАГРУЗКОЙ при том же объёме; меняется один фактор."
        step = plan(inp)["Шаги"][0]
        self.assertNotIn("ПОД НАГРУЗКОЙ", step["УсловиеПроведения"])
        self.assertIn("не исполняемый шаг плана", step["УсловиеПроведения"])
        inp2 = copy.deepcopy(case_by_id("plan-r1-normal")["Вход"])
        inp2["Выводы"][0]["УсловиеПроведения"] = "Сначала повтор BSL в покое, повтор под нагрузкой при том же объёме; меняется один фактор."
        step2 = plan(inp2)["Шаги"][0]
        self.assertIn("не исполняемый шаг плана", step2["УсловиеПроведения"])
        self.assertNotIn("повтор повтор", step2["УсловиеПроведения"].lower())

    def test_d4_bsl_sanitize_robust_static(self):
        body = _fn_body(strip_comments(MODULE.read_text(encoding="utf-8")), "НовыйШаг")
        self.assertIn("ВРег(", body)
        self.assertIn("ПОД НАГРУЗКОЙ", body)
        self.assertIn("НЕ ИСПОЛНЯЕМЫЙ ШАГ ПЛАНА", body)

    def test_step_contract_fields_complete(self):
        required = {
            "КодПрофиля", "ИдентификаторШага", "КодПравила", "Операция",
            "ИзмеренныйУчасток", "Значение", "Единица", "Бюджет",
            "ТипСвидетельства", "ГипотезыРазличаемые", "КодДоступнойПроверки",
            "УсловиеПроведения", "ИнтерпретацияИсходов", "КритерийПовторногоЗамера",
            "ОпровергающееНаблюдение", "ПредельноеВремяСекунд", "Отменяемый",
            "ИдентификаторПрогонаИсходный", "ИнтервалНачалоUtc", "ИнтервалКонецUtc",
            "СмещениеЧасовогоПояса", "УверенностьЛокализации", "СтатусВнешнейГипотезы",
        }
        for case in load_cases():
            for step in plan(case["Вход"]).get("Шаги") or []:
                with self.subTest(case=case["ИдентификаторПримера"], step=step["ИдентификаторШага"]):
                    self.assertTrue(required <= set(step))
                    self.assertEqual(len(step["ГипотезыРазличаемые"]), 2)


class TestGuest09BslStatic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = MODULE.read_text(encoding="utf-8")
        cls.code = strip_comments(cls.raw)

    def test_planner_never_launches(self):
        for forbidden in ("ВыполнитьПоКоду", "БенчмаркИсполнительНагрузки",
                          "ТекущаяУниверсальнаяДата", "Новый УникальныйИдентификатор",
                          "ЗапускБенчмарка"):
            self.assertNotIn(forbidden, self.code, forbidden)

    def test_only_fast_profile_is_assigned_to_steps(self):
        assignments = re.findall(r'Вставить\("КодПрофиля",\s*"([^"]+)"\)', self.code)
        self.assertEqual(assignments, ["guest-fast-single"])
        self.assertIn("РежимТяжёлый", self.code)
        self.assertIn("ТребуемоеОтдельноеПодтверждение", self.code)
        self.assertIn("требуется отдельное подтверждение", self.code)

    def test_table_mirrors_bsl_and_catalog(self):
        bsl_tables = re.findall(r'МассивИзСтрок\("([^"]+)"\)', self.code)
        self.assertEqual(len(bsl_tables), 7)
        for row, packed in zip(sorted(TABLE), bsl_tables):
            self.assertEqual(packed.split(";"), TABLE[row]["codes"], row)
        for spec in TABLE.values():
            for code in spec["codes"]:
                self.assertIn(code, CATALOG, code)
                self.assertIn(code, self.code)
            for hyp in spec["hyp"]:
                self.assertIn(hyp, self.code)

    def test_catalog_unavailable_codes_block_r7(self):
        for code in ("NET_SMALL_RTT", "NET_SINGLE_FLOW", "CLIENT_SERVER_CALL"):
            self.assertEqual(CATALOG[code]["Профиль"], "UNAVAILABLE", code)

    def test_antiloop_and_038_and_alias_present(self):
        for phrase in ("ВыполненныеШаги", "без нового факта", "038 не назначается",
                       "TX_SPLIT_COMMIT", "один фактор", "guest-plan/1",
                       "БюджетВремениИсчерпан", "НетДоступногоКонтроля",
                       "ПовторБезНовогоФактаЗапрещён", "СрезанныеШаги"):
            self.assertIn(phrase, self.code, phrase)


    @staticmethod
    def _fn_body(code, name):
        return _fn_body(code, name)

    def test_d1_d9_bsl_step_carries_run_interval_confidence(self):
        body = _fn_body(self.code, "НовыйШаг")
        for field in ("ИдентификаторПрогонаИсходный", "ИнтервалНачалоUtc", "ИнтервалКонецUtc",
                      "СмещениеЧасовогоПояса", "УверенностьЛокализации", "СтатусВнешнейГипотезы"):
            self.assertIn('Вставить("%s"' % field, body, field)
        branch = _fn_body(self.code, "НоваяВетка")
        for field in ("ИнтервалНачалоUtc", "УверенностьЛокализации", "СтатусВнешнейГипотезы",
                      "ИдентификаторПрогонаИсходный"):
            self.assertIn('Вставить("%s"' % field, branch, field)

    def test_d2_suffix_assigned_to_step_itself_bsl(self):
        self.assertRegex(self.code, r"Кандидат\.Шаг\.ИдентификаторШага\s*=")

    def test_d3_canonical_combo_sorted_bsl(self):
        body = _fn_body(self.code, "КаноническаяКомбинация")
        self.assertIn("СортироватьСтроки(", body)
        self.assertGreaterEqual(self.code.count("КаноническаяКомбинация("), 3)

    def test_d4_suffix_computed_before_done_check_bsl(self):
        main = _fn_body(self.code, "СформироватьПланДиагностики")
        suffix_pos = main.find("Кандидат.Шаг.ИдентификаторШага")
        done_pos = main.find("Выполнено.Идентификаторы.Найти(ИдентификаторШага)")
        self.assertGreater(suffix_pos, -1)
        self.assertGreater(done_pos, -1)
        self.assertLess(suffix_pos, done_pos)

    def test_d5_binding_only_top_level_bsl(self):
        body = _fn_body(self.code, "Привязка038ПолнаВИсточнике")
        self.assertIn('ПолеИС(Источник, "Привязка038"', body)
        self.assertNotIn("Привязка038ПолнаВИсточнике(Вывод)", self.raw)
        self.assertIn("Привязка038ПолнаВИсточнике(Вход)", self.raw)
        self.assertIn("Привязка038", self.raw)
        case = case_by_id("plan-r4-038-with-binding")
        self.assertIn("Привязка038", case["Вход"])
        self.assertNotIn("Привязка038", case["Вход"]["Выводы"][0])

    def test_d6_r1_sanitize_bsl(self):
        body = _fn_body(self.code, "НовыйШаг")
        self.assertIn("СтрЗаменить(", body)
        self.assertIn("не исполняемый шаг плана", body)
        self.assertIn("и под нагрузкой", body)

    def test_d7_profile_detection_bsl(self):
        body = _fn_body(self.code, "ЗаметкиТяжёлогоПрофиля")
        for needle in ("GUEST-POSTING",
                       "параллельное проведение", "не распознан", "ПрофильНеРаспознан"):
            self.assertIn(needle, body, needle)
        # D3 (решение ведущего): пометка posting — по коду, без флага.
        self.assertNotIn("СоздаватьПараллельнуюНагрузку", body)

    def test_d8_no_early_budget_exit_bsl(self):
        self.assertNotIn("не больше нуля", self.code)
        main = _fn_body(self.code, "СформироватьПланДиагностики")
        self.assertIn("НоваяСреза(", main)

    def test_version_0322_in_bsl_doc_fixtures(self):
        # План потребляет актуальные правила 03-2.2; 03-2.1/03-2.0
        # в BSL, доке и фикстурах не остаются.
        doc = DOC.read_text(encoding="utf-8")
        raw_fixtures = (FIXTURES / "plan-cases.json").read_text(encoding="utf-8")
        for text in (self.raw, doc, raw_fixtures):
            self.assertIn("03-2.2", text)
            self.assertNotIn("03-2.1", text)
            self.assertNotIn("03-2.0", text)

    def test_doc_contract_present(self):
        doc = DOC.read_text(encoding="utf-8")
        for phrase in ("guest-plan/1", "038", "ТребуемоеОтдельноеПодтверждение",
                       "тяжёл", "интегратор", "ВыполненныеШаги"):
            self.assertIn(phrase, doc)


if __name__ == "__main__":
    unittest.main()
