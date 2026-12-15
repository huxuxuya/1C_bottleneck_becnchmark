"""U3: БенчмаркРекомендацииДиагностики — одна рекомендация по фактам узла.

Зеркало: Python повторяет решения BSL-модуля (ветвление по состоянию
данных, CE1 пригодного контроля, направление TX только из сравнения
ступеней 02, фильтр 038, тексты границы) поверх структурных данных:
узел UI02/каталога + вывод 03 / шаг 09 / измерение / действие ветви.
Живой прогон 1С не запускается; уровень проверки — контракт (статика +
зеркало). Регистрация модуля в конфигурации — U4, здесь не делается.
"""

from pathlib import Path
import math
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркРекомендацииДиагностики/Module.bsl"
)
MDO_PATH = (
    ROOT
    / "edt/benchmark/src/CommonModules/БенчмаркРекомендацииДиагностики"
    / "БенчмаркРекомендацииДиагностики.mdo"
)
CONFIG_PATH = ROOT / "edt/benchmark/src/Configuration/Configuration.mdo"

OUTPUT_FIELDS = [
    "Доступно", "Причина", "ВерсияРекомендаций", "ВидРекомендации",
    "ОднаКоманда", "ТипКоманды", "ДоступнаКомандаЗапуска", "Операция",
    "Этап", "ИзмеренныйУчасток", "Значение", "Единица", "Бюджет",
    "ТипСвидетельства", "СостояниеДанных", "СостояниеУзла",
    "ЧтоПроверяем", "ЧтоОзначает", "ПочемуЭтоПодозрительно", "Наблюдение",
    "Гипотеза", "Альтернатива", "ИсточникГипотезы", "ГипотезаПодтверждена",
    "СостояниеВетви", "ВнешняяПроверкаНужна", "АдресатВнешнейПроверки",
    "ГраницаВывода", "СледующееДействиеОдно", "КодДоступнойПроверки",
    "УсловиеПроведения", "ИнтерпретацияИсходов", "ОпровергающееНаблюдение",
    "КритерийПовторногоЗамера", "НаправлениеTX", "Привязка038Подтверждена",
    "ЕслиНедоступно", "Ограничения",
]
UNAVAILABLE_FIELDS = [
    "ПричинаЧеловеческая", "РучнойШаг", "УсловиеПроведения", "КтоПоможет",
]
TEXT_038 = ("038 FILE_FLUSH_ACK не является исполняемым кодом: измеряет "
            "временный файл гостя, журнал СУБД не измеряет; привязка к "
            "хранилищу код исполняемым не делает.")


def field(src, name, default=None):
    if not isinstance(src, dict):
        return default
    return src.get(name, default)


def text(src, name):
    value = field(src, name, None)
    return "" if value is None else str(value).strip()


def first_nonempty(*values):
    for value in values:
        text_value = "" if value is None else str(value).strip()
        if text_value:
            return text_value
    return ""


def num(src, name):
    value = field(src, name, None)
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def arr(src, name):
    value = field(src, name, None)
    return value if isinstance(value, list) else []


def struct_or_none(value):
    return value if isinstance(value, dict) else None


def fmt_number(value):
    if isinstance(value, int) or float(value).is_integer():
        return str(int(value))
    rendered = repr(float(value)).replace(".", ",")
    if rendered.endswith(",0"):
        rendered = rendered[:-2]
    return rendered


def fmt_percent_over(value, budget):
    raw = (value / budget - 1) * 100
    rounded = math.floor(raw * 10 + 0.5) / 10
    rendered = f"{rounded:.1f}".replace(".", ",")
    if rendered.endswith(",0"):
        rendered = rendered[:-2]
    return rendered


def is_time_unit(unit):
    lowered = unit.lower()
    return any(token in lowered for token in ("мс", "нс", "мкс", "µs", "сек")) \
        or lowered in ("с", "s")


def is_038(code):
    cleaned = str(code or "").strip()
    return cleaned.upper() == "FILE_FLUSH_ACK" or cleaned == "038"


def add_unique(items, text_value):
    cleaned = str(text_value or "").strip()
    if cleaned and cleaned not in items:
        items.append(cleaned)


def role_matches(role, code, number, triage_code=""):
    upper = str(role or "").strip().upper()
    return upper == code or upper == number \
        or (bool(triage_code) and upper == triage_code) or code in upper


def direction_from_02(comparison):
    if not isinstance(comparison, dict):
        return ""
    if not (role_matches(text(comparison, "РольA"), "TX_SPLIT_COMMIT", "059", "TX_TRIAGE_SINGLE")
            and role_matches(text(comparison, "РольБ"), "TX_BATCH_COMMIT", "060", "TX_TRIAGE_BATCH")):
        return "Не определён"
    version = text(comparison, "ВерсияМетодикиСтатистики")
    if version and version != "guest-stats/2":
        return "Не определён"
    if "НЕДОСТАТОЧНО ДАННЫХ" in text(comparison, "Вывод").upper():
        return "НедостаточноДанных"
    distinguishable = field(comparison, "Различимы", None)
    if distinguishable is None:
        return "Не определён"
    if distinguishable is not True:
        return "ЭффектНеОбнаружен"
    delta = num(comparison, "РазницаМедианМс")
    if delta is None or delta == 0:
        return "Не определён"
    return "ГрупповаяБыстрее" if delta < 0 else "РаздельнаяБыстрее"


def direction_text(direction):
    return {
        "ГрупповаяБыстрее": " По сравнению ступеней 02 пакетирование различимо: 060 быстрее 059 при одинаковом объёме.",
        "РаздельнаяБыстрее": " По сравнению ступеней 02 раздельная фиксация быстрее групповой: выигрыша пакетирования в этой серии нет.",
        "ЭффектНеОбнаружен": " По сравнению ступеней 02 эффект пакетирования в пределах разброса не обнаружен.",
        "НедостаточноДанных": " По сравнению ступеней 02 данных недостаточно: эффект не установлен и не опровергнут.",
        "Не определён": " Направление 059/060 не установлено: нет принятого сравнения ступеней 02 с ролями A=059, B=060.",
    }.get(direction, "")


def binding_full(source):
    binding = field(source, "Привязка038", None)
    if not isinstance(binding, dict):
        return False
    path = text(binding, "ЦелевойПуть")
    device = first_nonempty(text(binding, "УстройствоИлиMount"), text(binding, "Устройство"))
    journal = field(binding, "ЖурналСУБДПодтверждён", False) is True
    sync = field(binding, "СинхронностьПодтверждена", False) is True \
        or field(binding, "Синхронно", False) is True
    return bool(path and device and journal and sync)


def binding_confirmed(wrapper, node, measurement):
    flag = field(wrapper, "Привязка038Подтверждена", None)
    if isinstance(flag, bool):
        return flag
    return binding_full(wrapper) or binding_full(node) or binding_full(measurement)


def split_codes(raw):
    codes = []
    for part in re.split(r"[+;]", str(raw or "")):
        cleaned = part.strip()
        if cleaned and cleaned not in codes:
            codes.append(cleaned)
    return codes


def control_codes(step, conclusion):
    raw = []
    if isinstance(step, dict):
        for code in arr(step, "КодыПроверок"):
            cleaned = str(code).strip()
            if cleaned and cleaned not in raw:
                raw.append(cleaned)
        if not raw:
            raw = split_codes(text(step, "КодДоступнойПроверки"))
    if not raw and isinstance(conclusion, dict):
        raw = split_codes(text(conclusion, "КодДоступнойПроверки"))
    filtered, was_038 = [], False
    for code in raw:
        if is_038(code):
            was_038 = True
        else:
            filtered.append(code)
    return filtered, was_038


def is_catalog_node(node):
    return any(name in node for name in ("Этап", "ДоступноПоПрофилю", "КодТочки"))


def human_verb(label, code):
    cleaned = str(label or "").strip()
    position = cleaned.find(": ")
    if position > 0 and str(code or "").strip():
        tail = cleaned[position + 2:].strip()
        if str(code).strip().upper() in tail.upper():
            return cleaned[:position].strip()
    return cleaned


def new_result():
    return {
        "Доступно": False, "Причина": "",
        "ВерсияРекомендаций": "recommendations-ui/1",
        "ВидРекомендации": "ОшибкаВхода", "ОднаКоманда": "",
        "ТипКоманды": "НетКоманды", "ДоступнаКомандаЗапуска": False,
        "Операция": "", "Этап": "", "ИзмеренныйУчасток": "",
        "Значение": None, "Единица": "", "Бюджет": None,
        "ТипСвидетельства": "", "СостояниеДанных": "", "СостояниеУзла": "",
        "ЧтоПроверяем": "", "ЧтоОзначает": "", "ПочемуЭтоПодозрительно": "",
        "Наблюдение": "", "Гипотеза": "", "Альтернатива": "",
        "ИсточникГипотезы": "Отсутствует", "ГипотезаПодтверждена": False,
        "СостояниеВетви": "Неопределённо", "ВнешняяПроверкаНужна": False,
        "АдресатВнешнейПроверки": "", "ГраницаВывода": "",
        "СледующееДействиеОдно": "", "КодДоступнойПроверки": "",
        "УсловиеПроведения": "", "ИнтерпретацияИсходов": [],
        "ОпровергающееНаблюдение": "", "КритерийПовторногоЗамера": "",
        "НаправлениеTX": "", "Привязка038Подтверждена": False,
        "ЕслиНедоступно": {name: "" for name in UNAVAILABLE_FIELDS},
        "Ограничения": [],
    }


def fill_manual(result, node, step, conclusion, branch_plan, action,
                rule_code, codes, was_038, condition, addressee):
    result["ВидРекомендации"] = "РучнойШаг"
    result["ОднаКоманда"] = ""
    result["ТипКоманды"] = "НетКоманды"
    result["ДоступнаКомандаЗапуска"] = False
    result["КодДоступнойПроверки"] = ""
    reason = ""
    if isinstance(action, dict):
        reason = text(action, "ПричинаОтказа")
    if not reason:
        reason = text(node, "ПричинаНедоступности")
    if not reason:
        reasons = arr(node, "ПричиныНедоступности")
        if reasons:
            reason = str(reasons[0]).strip()
    if not reason and isinstance(branch_plan, dict):
        reason = text(branch_plan, "Причина")
    if not reason and not codes and rule_code == "R5":
        reason = "Для проверки нужны два одновременных сеанса."
    if not reason and was_038:
        reason = TEXT_038
    if not reason:
        reason = "Автоматическая проверка недоступна."
    result["ЕслиНедоступно"]["ПричинаЧеловеческая"] = reason

    helper = addressee
    if not helper and isinstance(branch_plan, dict):
        helper = text(branch_plan, "Адресат")
    result["ЕслиНедоступно"]["КтоПоможет"] = helper
    result["ЕслиНедоступно"]["УсловиеПроведения"] = condition

    manual = text(step, "СледующееДействие") if isinstance(step, dict) else ""
    if not manual and isinstance(branch_plan, dict):
        manual = text(branch_plan, "Действие")
    if not manual and isinstance(branch_plan, dict) \
            and text(branch_plan, "ЗаявкаСледующегоУровня"):
        manual = ("Подготовьте заявку специалисту по сохранённым фактам: "
                  + text(branch_plan, "ЗаявкаСледующегоУровня"))
    if not manual:
        parts = []
        if condition:
            parts.append("Проведите проверку вручную при условии: " + condition)
        if helper:
            parts.append("помощник: " + helper)
        if parts:
            manual = "; ".join(parts) + ". Измените один фактор и повторите замер."
    if not manual:
        manual = ("Повторите исходный замер в период минимальной активности сервера; "
                  "если отклонение сохранится без подтверждённой причины, "
                  "передайте специалисту интервал и значения.")
    result["ЕслиНедоступно"]["РучнойШаг"] = manual


def recommend(node_info):
    """Python mirror of БенчмаркРекомендацииДиагностики.Рекомендация."""
    result = new_result()
    if not isinstance(node_info, dict):
        result["Причина"] = "Узел и факты не переданы: рекомендацию строить не из чего."
        return result
    wrapper = node_info
    node = struct_or_none(field(wrapper, "Узел", None))
    if node is None:
        if "ИдентификаторУзла" in wrapper or "Заголовок" in wrapper:
            node = wrapper
        else:
            result["Причина"] = ("Узел не передан во входе рекомендации: "
                                 "нужна структура узла UI02 или каталога.")
            return result
    measurement = struct_or_none(field(wrapper, "Измерение", None))
    conclusion = struct_or_none(field(wrapper, "Вывод", None))
    step = struct_or_none(field(wrapper, "Шаг", None))
    action = struct_or_none(field(wrapper, "Действие", None))
    pair_eval = struct_or_none(field(wrapper, "ОценкаПары", None))
    branch_plan = struct_or_none(field(wrapper, "ВеткаПлана", None))
    comparison02 = struct_or_none(field(wrapper, "Сравнение02", None))

    operation = first_nonempty(
        text(node, "Заголовок"),
        text(measurement, "НаименованиеПробы") if measurement else "",
        first_nonempty(text(node, "КодОперации"), text(node, "КодТочки")))
    stage = text(node, "Этап")
    node_state = text(node, "СостояниеУзла")
    measured_section = first_nonempty(
        text(conclusion, "ИзмеренныйУчасток") if conclusion else "",
        text(node, "Участок"))
    data_state = first_nonempty(
        text(conclusion, "СостояниеДанных") if conclusion else "",
        text(measurement, "СостояниеДанных") if measurement else "")
    evidence_type = first_nonempty(
        text(measurement, "ТипСвидетельства") if measurement else "",
        text(conclusion, "ТипСвидетельства") if conclusion else "")

    value = num(measurement, "Значение")
    if value is None:
        value = num(node, "Значение")
    budget = num(measurement, "Бюджет")
    if budget is None:
        budget = num(measurement, "ЦелевоеЗначение")
    if budget is None:
        budget = num(node, "Бюджет")
    if budget is None:
        budget = num(node, "ЦелевоеЗначение")
    unit = text(measurement, "Единица") if measurement else ""
    if not unit:
        unit = first_nonempty(text(node, "Единица"), text(node, "ЕдиницаИзмерения"))
    invalid_zero = value is not None and (value < 0 or (value == 0 and budget is not None and budget > 0))
    has_fact = value is not None and not invalid_zero

    deviation = False
    if node_state == "Отклонение" or data_state == "Отклонение":
        deviation = True
    elif has_fact and budget is not None and budget > 0 and value > budget \
            and data_state != "Штатные":
        deviation = True
    norm = False
    if not deviation:
        if data_state == "Штатные" or node_state == "ВБюджете":
            norm = True
        elif has_fact and budget is not None and budget > 0 and value <= budget:
            norm = True

    hypothesis, alternative, hypothesis_source = "", "", "Отсутствует"
    if isinstance(step, dict):
        hypotheses = arr(step, "ГипотезыРазличаемые")
        if hypotheses and str(hypotheses[0]).strip():
            hypothesis = str(hypotheses[0]).strip()
            hypothesis_source = "Шаг09"
        if len(hypotheses) >= 2:
            alternative = str(hypotheses[1]).strip()
    if not hypothesis and isinstance(conclusion, dict):
        hypothesis = text(conclusion, "Гипотеза")
        if hypothesis:
            hypothesis_source = "Вывод03"
    if not alternative and isinstance(conclusion, dict):
        alternatives = arr(conclusion, "Альтернативы")
        if alternatives:
            alternative = str(alternatives[0]).strip()
    refuting = first_nonempty(
        text(step, "ОпровергающееНаблюдение") if isinstance(step, dict) else "",
        text(conclusion, "ОпровергающееНаблюдение") if conclusion else "")
    condition = first_nonempty(
        text(step, "УсловиеПроведения") if isinstance(step, dict) else "",
        text(conclusion, "УсловиеПроведения") if conclusion else "")
    interpretation_text = first_nonempty(
        text(step, "ИнтерпретацияИсходов") if isinstance(step, dict) else "",
        text(conclusion, "ИнтерпретацияИсходов") if conclusion else "")
    criterion = first_nonempty(
        text(step, "КритерийПовторногоЗамера") if isinstance(step, dict) else "",
        text(conclusion, "КритерийПовторногоЗамера") if conclusion else "")
    rule_code = first_nonempty(
        text(step, "КодПравила") if isinstance(step, dict) else "",
        first_nonempty(text(conclusion, "КодПравила") if conclusion else "",
                       text(node, "КодПравила")))

    suitable = field(node, "КонтрольПригоден", False) is True or (
        rule_code == "R4" and pair_eval is not None
        and field(pair_eval, "Пригодна", False) is True)
    verdict = text(conclusion, "Вердикт") if conclusion else ""
    hypothesis_confirmed = suitable and verdict == "Подтверждено"
    branch_state = "Неопределённо"
    if hypothesis_confirmed:
        branch_state = "Подтверждена"
    elif suitable and verdict == "В пределах бюджета в этом опыте":
        branch_state = "Опровергнута"
    elif conclusion is not None \
            and text(conclusion, "СтатусВнешнейГипотезы") == "Гипотеза" \
            and not suitable:
        branch_state = "НужнаВнешняяПроверка"
    external_needed = branch_state == "НужнаВнешняяПроверка"
    addressee = text(conclusion, "Адресат") if conclusion else ""

    direction = direction_from_02(comparison02)
    binding = binding_confirmed(wrapper, node, measurement)
    codes, was_038 = control_codes(step, conclusion)
    node_038 = is_038(text(node, "КодТочки")) or text(node, "КодМетодики") == "038" \
        or is_038(text(node, "КодОперации"))

    action_type = text(action, "ТипДействия") if isinstance(action, dict) else ""
    action_available = isinstance(action, dict) \
        and field(action, "ДоступноИзПаспорта", False) is True
    action_code = text(action, "КодИсполнителя") if isinstance(action, dict) else ""

    control_available, control_code, is_pair = False, "", False
    if isinstance(action, dict):
        if action_type == "ПараTX" and action_available and action_code and not is_038(action_code):
            control_available, is_pair, control_code = True, True, action_code
        elif action_type == "КонтрольнаяПроба" and action_available and action_code and not is_038(action_code):
            control_available, control_code = True, action_code
    elif codes:
        catalog_unavailable = False
        if is_catalog_node(node) and text(node, "ВидУзла") == "Операция" \
                and field(node, "ДоступноПоПрофилю", False) is not True:
            catalog_unavailable = True
        if is_catalog_node(node) and text(node, "ПричинаНедоступности"):
            catalog_unavailable = True
        if not catalog_unavailable:
            upper_codes = [code.upper() for code in codes]
            both_tx = ("TX_SINGLE_COMMIT" in upper_codes or "TX_SPLIT_COMMIT" in upper_codes) \
                and "TX_BATCH_COMMIT" in upper_codes
            if both_tx:
                control_available, is_pair, control_code = True, True, "TX_PAIR_059_060"
            else:
                control_available = True
                control_code = first_nonempty(
                    text(step, "КодДоступнойПроверки") if isinstance(step, dict) else "",
                    codes[0])
                if is_038(control_code):
                    control_available, control_code = False, ""

    data_bad = data_state in ("Ошибочные", "Отсутствующие", "Неполные") \
        or evidence_type in ("Ошибка", "Отсутствует") or invalid_zero
    repeat_code = first_nonempty(
        text(node, "КодОперации"),
        first_nonempty(text(node, "КодТочки"),
                       text(measurement, "ИдентификаторТочки") if measurement else ""))
    catalog_start = is_catalog_node(node) and not has_fact \
        and node_state == "НеЗапускалось" \
        and field(node, "ДоступноПоПрофилю", False) is True

    if suitable:
        result["ВидРекомендации"] = "УжеВыполнено"
        result["ОднаКоманда"] = "Посмотреть отчёт"
        result["ТипКоманды"] = "ПросмотрОтчёта"
    elif data_bad:
        if repeat_code and action_type != "ПодготовитьЗаявку":
            result["ВидРекомендации"] = "ПовторИсходногоЗамера"
            result["ОднаКоманда"] = "Повторить исходный замер"
            result["ТипКоманды"] = "ПовторИсходногоЗамера"
            result["ДоступнаКомандаЗапуска"] = True
            result["КодДоступнойПроверки"] = repeat_code
        else:
            fill_manual(result, node, step, conclusion, branch_plan, action,
                        rule_code, codes, was_038, condition, addressee)
    elif norm:
        result["ВидРекомендации"] = "Норма"
        result["ОднаКоманда"] = "Посмотреть отчёт"
        result["ТипКоманды"] = "ПросмотрОтчёта"
    elif catalog_start:
        result["ВидРекомендации"] = "БыстрыйСтарт"
        result["ОднаКоманда"] = "Запустить быструю диагностику"
        result["ТипКоманды"] = "ЗапускДиагностики"
        result["ДоступнаКомандаЗапуска"] = True
    elif control_available and (deviation or has_fact
                                 or node_state in ("Предложено", "Отклонение")
                                 or action_type in ("ПараTX", "КонтрольнаяПроба")):
        result["ВидРекомендации"] = "КонтрольДоступен"
        result["ТипКоманды"] = "ЗапускКонтроля"
        result["ДоступнаКомандаЗапуска"] = True
        result["КодДоступнойПроверки"] = control_code
        if is_pair:
            result["ОднаКоманда"] = "Сравнить два способа записи"
        elif isinstance(action, dict) and text(action, "ПодписьДляЧеловека"):
            result["ОднаКоманда"] = human_verb(
                text(action, "ПодписьДляЧеловека"), control_code)
        else:
            result["ОднаКоманда"] = "Выполнить контрольную проверку"
    else:
        fill_manual(result, node, step, conclusion, branch_plan, action,
                    rule_code, codes, was_038, condition, addressee)

    result["Доступно"] = True
    result["Причина"] = ""
    result["Операция"] = operation
    result["Этап"] = stage
    result["ИзмеренныйУчасток"] = measured_section
    result["Значение"] = value
    result["Единица"] = unit
    result["Бюджет"] = budget
    result["ТипСвидетельства"] = evidence_type
    result["СостояниеДанных"] = data_state
    result["СостояниеУзла"] = node_state
    result["УсловиеПроведения"] = condition
    result["ЕслиНедоступно"]["УсловиеПроведения"] = condition
    result["НаправлениеTX"] = direction
    result["Привязка038Подтверждена"] = binding
    result["Гипотеза"] = hypothesis
    result["Альтернатива"] = alternative
    result["ИсточникГипотезы"] = hypothesis_source
    result["ГипотезаПодтверждена"] = hypothesis_confirmed
    result["СостояниеВетви"] = branch_state
    result["ВнешняяПроверкаНужна"] = external_needed
    result["АдресатВнешнейПроверки"] = addressee
    result["ОпровергающееНаблюдение"] = refuting
    result["КритерийПовторногоЗамера"] = criterion

    action_outcomes = arr(action, "ОжидаемыеИсходы") if isinstance(action, dict) else []
    if action_outcomes:
        for outcome in action_outcomes:
            if isinstance(outcome, dict):
                result["ИнтерпретацияИсходов"].append({
                    "КодИсхода": text(outcome, "КодИсхода"),
                    "ВлияниеНаВывод": text(outcome, "ВлияниеНаВывод"),
                })
    else:
        if interpretation_text:
            result["ИнтерпретацияИсходов"].append(
                {"КодИсхода": "Подтверждено", "ВлияниеНаВывод": interpretation_text})
        if refuting:
            result["ИнтерпретацияИсходов"].append({
                "КодИсхода": "Опровергнуто",
                "ВлияниеНаВывод": "Различающее наблюдение: " + refuting})
        if criterion:
            result["ИнтерпретацияИсходов"].append({
                "КодИсхода": "Шум",
                "ВлияниеНаВывод": "Разница в пределах критерия — эффект не установлен: " + criterion})
        if result["ВидРекомендации"] == "РучнойШаг":
            result["ИнтерпретацияИсходов"].append({
                "КодИсхода": "Недоступно",
                "ВлияниеНаВывод": result["ЕслиНедоступно"]["ПричинаЧеловеческая"]})

    if has_fact:
        fact = operation + ": " + fmt_number(value) + ((" " + unit) if unit else "")
        if budget is not None:
            fact += " при бюджете " + fmt_number(budget) + ((" " + unit) if unit else "")
        fact += "."
    elif node_state == "НеЗапускалось" and is_catalog_node(node):
        fact = operation + ": замер ещё не выполнялся."
    else:
        fact = operation + ": значения в переданных данных нет."
    result["ЧтоПроверяем"] = fact
    result["Наблюдение"] = fact + (
        "" if not data_state else " Состояние данных по переданным полям: " + data_state + ".") \
        + direction_text(direction)

    time_text = ""
    if deviation and has_fact and budget is not None and budget > 0 and is_time_unit(unit):
        time_text = "Время выше цели на " + fmt_percent_over(value, budget) + "%. "
    kind = result["ВидРекомендации"]
    if kind == "БыстрыйСтарт":
        result["ЧтоОзначает"] = "План проверки из каталога: замеры ещё не выполнялись, значений нет."
    elif kind in ("Норма", "УжеВыполнено"):
        result["ЧтоОзначает"] = "Замер в пределах бюджета для этого прогона и профиля."
    elif data_bad:
        result["ЧтоОзначает"] = "Измерение не удалось выполнить или оно недействительно: это не ноль и не норма."
    elif deviation:
        result["ЧтоОзначает"] = ("Замер выполнен, значение выше бюджета: операция занимает "
                                 "больше, чем заложено для этого профиля. " + time_text
                                 + "Решение — одна контрольная проверка, меняющая один фактор.")
    elif has_fact:
        result["ЧтоОзначает"] = "Значение измерено, бюджета для сравнения нет — отклонение не утверждается."
    elif kind == "РучнойШаг":
        result["ЧтоОзначает"] = "Результата измерения в переданных данных нет — это не ноль и не норма."
    else:
        result["ЧтоОзначает"] = "Замер ещё не выполнялся."
    result["ПочемуЭтоПодозрительно"] = (time_text + "Значение выше бюджета по сохранённому замеру.") \
        if deviation and not suitable else ""

    boundaries = []
    if kind == "БыстрыйСтарт":
        boundaries.append("Это план каталога, а не измерение: выводов о причинах нет")
    elif has_fact or conclusion is not None:
        section_text = "Измерена задержка участка целиком"
        if measured_section:
            section_text += " («" + measured_section + "»)"
        boundaries.append(section_text + ": конкретный компонент внутри участка этим замером не диагностируется")
    if verdict == "Подтверждено" and not suitable:
        boundaries.append("Вердикт 03 «Подтверждено» без исполненного пригодного контроля ветвь не подтверждает: нужен исполненный контроль с пригодным исходом")
    if direction:
        boundaries.append("Сравнение ступеней 02 само по себе не устанавливает причину отклонения 059")
    if node_038 or was_038:
        boundaries.append("038 измеряет серверный временный файл; задержку журнала СУБД и хранилище ИБ он не измеряет")
        if binding:
            boundaries.append("Привязка к хранилищу подтверждена, но 038 остаётся контекстным прокси и не заменяет контроль TX")
        else:
            boundaries.append("Привязка к хранилищу не подтверждена: контроль по 038 не строится")
    if text(node, "КатегорияУзла") == "ПрочееНаблюдение":
        boundaries.append("Операция сохранена вне текущего каталога (прочие наблюдения): факт показан как есть, в покрытие она не входит")
    elif not stage and not is_catalog_node(node):
        boundaries.append("В переданных данных этап каталога не задан: он не утверждается")
    if kind == "Норма":
        boundaries.append("Вывод ограничен этим прогоном и профилем: для другой нагрузки и другого стенда он не переносится")
    result["ГраницаВывода"] = "; ".join(boundaries) + "."

    if kind == "КонтрольДоступен":
        if is_pair:
            result["СледующееДействиеОдно"] = "Сравнить два способа записи: меняется один фактор — число фиксаций при одинаковом объёме."
        elif hypothesis:
            result["СледующееДействиеОдно"] = result["ОднаКоманда"] + ": " + hypothesis
        elif condition:
            result["СледующееДействиеОдно"] = result["ОднаКоманда"] + \
                " при условии: " + condition + "; меняется один фактор."
        else:
            result["СледующееДействиеОдно"] = result["ОднаКоманда"] + \
                ": меняется один фактор, замер повторяется в тех же условиях."
    elif kind == "БыстрыйСтарт":
        result["СледующееДействиеОдно"] = "Запустить быструю диагностику по выбранному профилю."
    elif kind == "ПовторИсходногоЗамера":
        result["СледующееДействиеОдно"] = "Повторите исходный замер в период минимальной активности сервера; если отклонение сохранится без подтверждённой причины, передайте специалисту интервал и значения."
    elif kind == "РучнойШаг":
        result["СледующееДействиеОдно"] = result["ЕслиНедоступно"]["РучнойШаг"]
    else:
        result["СледующееДействиеОдно"] = "Посмотреть отчёт по этому замеру."

    for restriction in arr(node, "Ограничения"):
        add_unique(result["Ограничения"], str(restriction))
    if conclusion is not None:
        for restriction in arr(conclusion, "Ограничения"):
            add_unique(result["Ограничения"], str(restriction))
        for restriction in arr(conclusion, "Противоречия"):
            add_unique(result["Ограничения"], str(restriction))
        if field(conclusion, "ДиагностикаПоКомпонентуИсключена", False) is True:
            add_unique(result["Ограничения"], "Измерена задержка участка целиком"
                       + ((" («" + measured_section + "»)") if measured_section else "")
                       + ": конкретный компонент внутри участка этим замером не диагностируется.")
    if invalid_zero:
        add_unique(result["Ограничения"],
                   "Значение 0 при бюджете больше 0: ниже разрешения таймера / недействительное измерение, в бюджете не засчитывается.")
    if verdict == "Подтверждено" and not suitable:
        add_unique(result["Ограничения"],
                   "Вердикт 03 «Подтверждено» без исполненного пригодного контроля ветвь не подтверждает. ТребуетсяКонтроль: нужен исполненный контроль с пригодным исходом.")
    if rule_code == "R4" and pair_eval is not None \
            and field(pair_eval, "ЕстьПара", False) is True \
            and field(pair_eval, "Пригодна", False) is not True:
        for reason in arr(pair_eval, "Причины"):
            add_unique(result["Ограничения"], str(reason))
    if was_038:
        add_unique(result["Ограничения"], TEXT_038)
    return result


def ui02_node(**overrides):
    node = {
        "ИдентификаторУзла": "node-bsl-adaptive-speed.operation",
        "ИдентификаторРодителя": "node-bsl-adaptive-speed",
        "ИдентификаторВхода": "BSL_ADAPTIVE_SPEED",
        "ВидУзла": "Операция", "ТипСвязи": "СоставнаяОперация",
        "Заголовок": "Вычисления BSL", "ИдентификаторИзмерения": "run-1|BSL|1|1",
        "КодПравила": "", "ИдентификаторВывода": "", "ИдентификаторШага": "",
        "КодОперации": "BSL_ADAPTIVE_SPEED", "СостояниеУзла": "Отклонение",
        "КатегорияУзла": "ОсновнаяОперация", "КонтрольИсполнен": False,
        "КонтрольПригоден": False, "Ограничения": [],
    }
    node.update(overrides)
    return node


def catalog_node(**overrides):
    node = {
        "ИдентификаторУзла": "node-bsl-adaptive-speed.operation",
        "ИдентификаторРодителя": "node-bsl-adaptive-speed",
        "ИдентификаторВхода": "BSL_ADAPTIVE_SPEED",
        "ВидУзла": "Операция", "ТипСвязи": "СоставнаяОперация",
        "Заголовок": "Вычисления BSL", "ИдентификаторИзмерения": "",
        "КодПравила": "", "ИдентификаторВывода": "", "ИдентификаторШага": "",
        "КодОперации": "BSL_ADAPTIVE_SPEED", "СостояниеУзла": "НеЗапускалось",
        "КатегорияУзла": "ОсновнаяОперация", "Ограничения": [],
        "ПричиныНедоступности": [], "КоличествоПричинНедоступности": 0,
        "Этап": "Базовая", "ДоступноПоПрофилю": True, "ПричинаНедоступности": "",
        "ВПрофиле": True, "КодМетодики": "026", "КодТочки": "BSL_ADAPTIVE_SPEED",
    }
    node.update(overrides)
    return node


def measurement(value, budget, unit, **overrides):
    result = {
        "ИдентификаторИзмерения": "run-1|BSL|1|1",
        "ИдентификаторТочки": "BSL_ADAPTIVE_SPEED",
        "Значение": value, "Бюджет": budget, "Единица": unit,
        "Статус": "ОК", "ТипСвидетельства": "Прямое измерение",
        "СостояниеДанных": "",
    }
    result.update(overrides)
    return result


class RecommendationMirrorTest(unittest.TestCase):
    def test_available_tx_pair_control(self):
        node = ui02_node(
            ИдентификаторУзла="node-tx-split-commit.operation",
            ИдентификаторВхода="TX_SPLIT_COMMIT", Заголовок="Раздельная фиксация",
            КодОперации="TX_SPLIT_COMMIT", КодПравила="R4")
        step = {
            "ИдентификаторШага": "S-R4", "КодПравила": "R4",
            "КодДоступнойПроверки": "TX_SINGLE_COMMIT+TX_BATCH_COMMIT",
            "ГипотезыРазличаемые": ["Пакетирование уменьшит время при том же объёме"],
            "ОпровергающееНаблюдение": "пакетная запись не быстрее при том же объёме",
            "УсловиеПроведения": "одинаковый объём и независимые ключи",
            "ИнтерпретацияИсходов": "различимы по сравнению 02 — эффект как фактор серии",
            "КритерийПовторногоЗамера": "разница больше разброса повторов",
        }
        result = recommend({
            "Узел": node, "Шаг": step,
            "Измерение": measurement(40, 25, "мс", ИдентификаторТочки="TX_SPLIT_COMMIT"),
        })
        self.assertTrue(result["Доступно"])
        self.assertEqual(result["ВидРекомендации"], "КонтрольДоступен")
        self.assertEqual(result["ОднаКоманда"], "Сравнить два способа записи")
        self.assertEqual(result["ТипКоманды"], "ЗапускКонтроля")
        self.assertTrue(result["ДоступнаКомандаЗапуска"])
        self.assertEqual(result["КодДоступнойПроверки"], "TX_PAIR_059_060")
        self.assertIn("40 мс", result["ЧтоПроверяем"])
        self.assertIn("при бюджете 25 мс", result["ЧтоПроверяем"])
        self.assertEqual(result["Гипотеза"], step["ГипотезыРазличаемые"][0])
        self.assertEqual(result["ИсточникГипотезы"], "Шаг09")
        self.assertEqual(result["ОпровергающееНаблюдение"], step["ОпровергающееНаблюдение"])
        self.assertEqual(result["КритерийПовторногоЗамера"], step["КритерийПовторногоЗамера"])
        self.assertIn("один фактор", result["СледующееДействиеОдно"])
        self.assertEqual(result["НаправлениеTX"], "")
        self.assertNotIn("не устанавливает причину отклонения 059", result["ГраницаВывода"])
        outcomes = {item["КодИсхода"]: item["ВлияниеНаВывод"]
                    for item in result["ИнтерпретацияИсходов"]}
        self.assertEqual(outcomes["Подтверждено"], step["ИнтерпретацияИсходов"])
        self.assertIn("Различающее наблюдение:", outcomes["Опровергнуто"])
        self.assertFalse(result["ГипотезаПодтверждена"])

    def test_available_single_control_human_verb(self):
        node = ui02_node(Заголовок="Точечное чтение", КодОперации="DB_POINT_QUERY")
        action = {
            "ТипДействия": "КонтрольнаяПроба",
            "ПодписьДляЧеловека": "Провести контроль: DB_INDEX_COVER_PROXY",
            "КодИсполнителя": "DB_INDEX_COVER_PROXY",
            "ДоступноИзПаспорта": True, "ПричинаОтказа": "",
            "ОжидаемыеИсходы": [{"КодИсхода": "Подтверждено",
                                 "ВлияниеНаВывод": "доступ подтверждён"}],
        }
        result = recommend({
            "Узел": node, "Действие": action,
            "Измерение": measurement(25, 10, "мс"),
        })
        self.assertEqual(result["ВидРекомендации"], "КонтрольДоступен")
        self.assertEqual(result["ОднаКоманда"], "Провести контроль")
        self.assertEqual(result["КодДоступнойПроверки"], "DB_INDEX_COVER_PROXY")
        self.assertNotIn("DB_INDEX_COVER_PROXY", result["ОднаКоманда"])
        self.assertEqual(result["ИнтерпретацияИсходов"][0]["ВлияниеНаВывод"],
                         "доступ подтверждён")

    def test_unavailable_catalog_leaf_manual_step(self):
        reason = ("Не входит в профиль guest-fast-single: в снимке плана нет шага "
                  "с этим кодом операции; для результата нужен отдельный запуск "
                  "с подходящим профилем.")
        node = catalog_node(
            ИдентификаторУзла="node-tx-split-commit.operation",
            Заголовок="Раздельная фиксация", КодОперации="TX_SPLIT_COMMIT",
            КодТочки="TX_SPLIT_COMMIT", КодМетодики="059",
            ДоступноПоПрофилю=False, ВПрофиле=False, ПричинаНедоступности=reason)
        result = recommend({"Узел": node})
        self.assertEqual(result["ВидРекомендации"], "РучнойШаг")
        self.assertEqual(result["ОднаКоманда"], "")
        self.assertFalse(result["ДоступнаКомандаЗапуска"])
        self.assertEqual(result["КодДоступнойПроверки"], "")
        self.assertEqual(result["ЕслиНедоступно"]["ПричинаЧеловеческая"], reason)
        self.assertIn("период минимальной активности сервера", result["ЕслиНедоступно"]["РучнойШаг"])
        self.assertNotIn("после устранения причины", result["ЕслиНедоступно"]["РучнойШаг"])
        self.assertEqual(result["СледующееДействиеОдно"],
                         result["ЕслиНедоступно"]["РучнойШаг"])
        outcomes = {item["КодИсхода"] for item in result["ИнтерпретацияИсходов"]}
        self.assertIn("Недоступно", outcomes)

    def test_038_unbound_never_launch(self):
        node = catalog_node(
            ИдентификаторУзла="node-section-storage.file-flush-ack",
            ИдентификаторРодителя="node-section-storage",
            Заголовок="Запись и flush временного файла", КодОперации="FILE_FLUSH_ACK",
            КодТочки="FILE_FLUSH_ACK", КодМетодики="038", Этап="Углубление")
        result = recommend({
            "Узел": node,
            "Измерение": measurement(12, None, "мс"),
            "Шаг": {"КодДоступнойПроверки": "FILE_FLUSH_ACK"},
        })
        self.assertFalse(result["Привязка038Подтверждена"])
        self.assertEqual(result["КодДоступнойПроверки"], "")
        self.assertFalse(result["ДоступнаКомандаЗапуска"])
        self.assertIn("не является исполняемым кодом",
                      result["ЕслиНедоступно"]["ПричинаЧеловеческая"])
        self.assertIn("Привязка к хранилищу не подтверждена", result["ГраницаВывода"])
        self.assertIn("временный файл", result["ГраницаВывода"])

    def test_038_bound_still_context_only(self):
        node = catalog_node(
            ИдентификаторУзла="node-section-storage.file-flush-ack",
            Заголовок="Запись и flush временного файла", КодОперации="FILE_FLUSH_ACK",
            КодТочки="FILE_FLUSH_ACK", КодМетодики="038", Этап="Углубление")
        bound = measurement(12, None, "мс", Привязка038={
            "ЦелевойПуть": "/data/ib/log", "УстройствоИлиMount": "/dev/sda1",
            "ЖурналСУБДПодтверждён": True, "СинхронностьПодтверждена": True})
        result = recommend({
            "Узел": node, "Измерение": bound,
            "Шаг": {"КодДоступнойПроверки": "FILE_FLUSH_ACK"},
        })
        self.assertTrue(result["Привязка038Подтверждена"])
        self.assertEqual(result["КодДоступнойПроверки"], "")
        self.assertFalse(result["ДоступнаКомандаЗапуска"])
        self.assertIn("остаётся контекстным прокси", result["ГраницаВывода"])

    def test_norm_views_report(self):
        node = ui02_node(СостояниеУзла="ВБюджете", Заголовок="Точечное чтение")
        result = recommend({
            "Узел": node,
            "Измерение": measurement(4, 10, "мс"),
            "Вывод": {"СостояниеДанных": "Штатные", "Вердикт": ""},
        })
        self.assertEqual(result["ВидРекомендации"], "Норма")
        self.assertEqual(result["ОднаКоманда"], "Посмотреть отчёт")
        self.assertEqual(result["ТипКоманды"], "ПросмотрОтчёта")
        self.assertFalse(result["ДоступнаКомандаЗапуска"])
        self.assertEqual(result["ПочемуЭтоПодозрительно"], "")
        self.assertIn("ограничен этим прогоном и профилем", result["ГраницаВывода"])
        self.assertIn("4 мс", result["ЧтоПроверяем"])

    def test_catalog_start_without_fact(self):
        result = recommend({"Узел": catalog_node()})
        self.assertTrue(result["Доступно"])
        self.assertEqual(result["ВидРекомендации"], "БыстрыйСтарт")
        self.assertEqual(result["ОднаКоманда"], "Запустить быструю диагностику")
        self.assertTrue(result["ДоступнаКомандаЗапуска"])
        self.assertEqual(result["Этап"], "Базовая")
        self.assertEqual(result["Гипотеза"], "")
        self.assertIn("план", result["ГраницаВывода"].lower())
        self.assertIn("замер ещё не выполнялся", result["ЧтоПроверяем"])

    def test_hypothesis_without_control_not_confirmed(self):
        node = ui02_node()
        conclusion = {
            "СостояниеДанных": "Отклонение", "Вердикт": "Подтверждено",
            "Гипотеза": "Ожидание планирования vCPU на хосте",
            "СтатусВнешнейГипотезы": "Гипотеза",
            "Адресат": "Администратор гипервизора",
            "ИзмеренныйУчасток": "Вычисления BSL",
            "ДиагностикаПоКомпонентуИсключена": True,
            "ТипСвидетельства": "Прямое измерение",
        }
        result = recommend({
            "Узел": node, "Вывод": conclusion,
            "Измерение": measurement(630, 500, "нс/итерацию"),
        })
        self.assertFalse(result["ГипотезаПодтверждена"])
        self.assertTrue(result["ВнешняяПроверкаНужна"])
        self.assertEqual(result["СостояниеВетви"], "НужнаВнешняяПроверка")
        self.assertEqual(result["ИсточникГипотезы"], "Вывод03")
        self.assertIn("vCPU", result["Гипотеза"])
        self.assertNotIn("vCPU", result["Наблюдение"])
        self.assertIn("без исполненного пригодного контроля ветвь не подтверждает",
                      result["ГраницаВывода"])
        self.assertIn("целиком", result["ГраницаВывода"])
        self.assertEqual(result["ЕслиНедоступно"]["КтоПоможет"], "Администратор гипервизора")
        self.assertIn("Время выше цели на 26%", result["ПочемуЭтоПодозрительно"])
        self.assertIn("630 нс/итерацию", result["ЧтоПроверяем"])

    def test_hypothesis_with_suitable_control_confirmed(self):
        node = ui02_node(КонтрольИсполнен=True, КонтрольПригоден=True)
        conclusion = {
            "СостояниеДанных": "Отклонение", "Вердикт": "Подтверждено",
            "Гипотеза": "Задержка сохраняется без фоновой нагрузки",
            "СтатусВнешнейГипотезы": "Гипотеза",
        }
        result = recommend({
            "Узел": node, "Вывод": conclusion,
            "Измерение": measurement(630, 500, "нс/итерацию"),
        })
        self.assertTrue(result["ГипотезаПодтверждена"])
        self.assertEqual(result["СостояниеВетви"], "Подтверждена")
        self.assertFalse(result["ВнешняяПроверкаНужна"])
        self.assertEqual(result["ВидРекомендации"], "УжеВыполнено")
        self.assertEqual(result["ОднаКоманда"], "Посмотреть отчёт")
        self.assertEqual(result["КодДоступнойПроверки"], "")

    def test_tx_direction_only_from_comparison_02(self):
        node = ui02_node(
            ИдентификаторУзла="node-tx-split-commit.operation",
            Заголовок="Раздельная фиксация", КодОперации="TX_SPLIT_COMMIT",
            КодПравила="R4")
        base = {
            "Узел": node,
            "Шаг": {"КодПравила": "R4",
                    "КодДоступнойПроверки": "TX_SINGLE_COMMIT+TX_BATCH_COMMIT"},
            "Измерение": measurement(40, 25, "мс", ИдентификаторТочки="TX_SPLIT_COMMIT"),
        }
        def with_comparison(comparison):
            payload = dict(base)
            if comparison is not None:
                payload["Сравнение02"] = comparison
            return recommend(payload)

        faster = with_comparison({
            "РольA": "TX_SPLIT_COMMIT", "РольБ": "TX_BATCH_COMMIT",
            "Различимы": True, "РазницаМедианМс": -3,
            "ВерсияМетодикиСтатистики": "guest-stats/2", "Вывод": ""})
        self.assertEqual(faster["НаправлениеTX"], "ГрупповаяБыстрее")
        self.assertIn("060 быстрее 059", faster["Наблюдение"])
        self.assertIn("не устанавливает причину отклонения 059", faster["ГраницаВывода"])

        noise = with_comparison({
            "РольA": "TX_SPLIT_COMMIT", "РольБ": "TX_BATCH_COMMIT",
            "Различимы": False, "РазницаМедианМс": -3,
            "ВерсияМетодикиСтатистики": "guest-stats/2", "Вывод": ""})
        self.assertEqual(noise["НаправлениеTX"], "ЭффектНеОбнаружен")
        self.assertNotIn("060 быстрее", noise["Наблюдение"])

        wrong_roles = with_comparison({
            "РольA": "TX_BATCH_COMMIT", "РольБ": "TX_SPLIT_COMMIT",
            "Различимы": True, "РазницаМедианМс": -3})
        self.assertEqual(wrong_roles["НаправлениеTX"], "Не определён")

        no_comparison = with_comparison(None)
        self.assertEqual(no_comparison["НаправлениеTX"], "")
        self.assertNotIn("быстрее", no_comparison["Наблюдение"])

    def test_error_and_missing_repeat_not_norm(self):
        for state, evidence in (("Ошибочные", "Ошибка"), ("Отсутствующие", "Отсутствует")):
            with self.subTest(state=state):
                node = ui02_node(СостояниеУзла="Недоступно")
                result = recommend({
                    "Узел": node,
                    "Измерение": measurement(None, 500, "нс/итерацию",
                                             ТипСвидетельства=evidence),
                    "Вывод": {"СостояниеДанных": state,
                              "ТипСвидетельства": evidence},
                })
                self.assertEqual(result["ВидРекомендации"], "ПовторИсходногоЗамера")
                self.assertEqual(result["ОднаКоманда"], "Повторить исходный замер")
                self.assertEqual(result["КодДоступнойПроверки"], "BSL_ADAPTIVE_SPEED")
                self.assertEqual(result["СостояниеДанных"], state)
                self.assertIn("не ноль и не норма", result["ЧтоОзначает"])
                self.assertIn("период минимальной активности сервера", result["СледующееДействиеОдно"])
                self.assertNotIn("после устранения причины", result["СледующееДействиеОдно"])

    def test_old_node_outside_catalog(self):
        node = {
            "ИдентификаторУзла": "node-legacy-old.operation",
            "Заголовок": "Старая операция", "ВидУзла": "Операция",
            "КодОперации": "LEGACY_OLD_OPERATION", "СостояниеУзла": "Отклонение",
            "КатегорияУзла": "ПрочееНаблюдение", "Ограничения": [],
        }
        result = recommend({
            "Узел": node,
            "Измерение": measurement(42, 10, "мс",
                                     ИдентификаторТочки="LEGACY_OLD_OPERATION"),
        })
        self.assertEqual(result["Этап"], "")
        self.assertEqual(result["ВидРекомендации"], "РучнойШаг")
        self.assertIn("42 мс", result["ЧтоПроверяем"])
        self.assertTrue("этап" in result["ГраницаВывода"]
                        or "каталога" in result["ГраницаВывода"])
        self.assertNotIn("guest-", str(result))
        self.assertNotIn("guest-", result["ГраницаВывода"])

    def test_invalid_input(self):
        missing = recommend(None)
        self.assertFalse(missing["Доступно"])
        self.assertEqual(missing["ВидРекомендации"], "ОшибкаВхода")
        self.assertIn("не переданы", missing["Причина"])
        empty = recommend({})
        self.assertFalse(empty["Доступно"])
        self.assertIn("Узел не передан", empty["Причина"])


class StaticContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = MODULE_PATH.read_text(encoding="utf-8")
        code_lines = [line.split("//", 1)[0] for line in cls.text.splitlines()]
        cls.code = "\n".join(code_lines)

    def test_exports_and_passthrough_fields(self):
        self.assertIn("Функция Рекомендация(Знач УзелИнформации) Экспорт", self.text)
        self.assertIn("Функция ВерсияРекомендацийДиагностики() Экспорт", self.text)
        self.assertIn('"recommendations-ui/1"', self.text)
        for field_name in OUTPUT_FIELDS + UNAVAILABLE_FIELDS:
            self.assertIn(f'Вставить("{field_name}"', self.text, field_name)

    def test_pure_no_queries_or_runs(self):
        for forbidden in ("ВыполнитьПоКоду(", "Новый Запрос", "БенчмаркРаннер.",
                          "БенчмаркДиагностикиBSL.", "ВыполнитьПакет(",
                          "Справочники.", "ВыполнитьПрогон("):
            self.assertNotIn(forbidden, self.code, forbidden)
        self.assertIsNone(
            re.search(r"Бенчмарк[A-Za-zА-Яа-я]+\.", self.code),
            "вызовы других общих модулей запрещены чистой функции")

    def test_text_anchors(self):
        for anchor in ("Запустить быструю диагностику", "Посмотреть отчёт",
                       "Сравнить два способа записи",
                       "без исполненного пригодного контроля ветвь не подтверждает",
                       "FILE_FLUSH_ACK не является исполняемым кодом",
                       "guest-stats/2", "меняется один фактор",
                       "в период минимальной активности сервера", "временный файл"):
            self.assertIn(anchor, self.text, anchor)

    def test_mdo_uuid_unique_and_registered(self):
        mdo_text = MDO_PATH.read_text(encoding="utf-8")
        self.assertIn("<name>БенчмаркРекомендацииДиагностики</name>", mdo_text)
        uuid = re.search(r'uuid="([^"]+)"', mdo_text).group(1)
        occurrences = 0
        for path in ROOT.glob("edt/**/*.mdo"):
            if uuid in path.read_text(encoding="utf-8"):
                occurrences += 1
        self.assertEqual(occurrences, 1, uuid)
        config_text = CONFIG_PATH.read_text(encoding="utf-8")
        self.assertIn("CommonModule.БенчмаркРекомендацииДиагностики", config_text)


if __name__ == "__main__":
    unittest.main()
