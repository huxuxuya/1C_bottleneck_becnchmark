"""Независимые ожидания приёмки задачи 12 (активация статической части).

Ожидаемые выводы ниже выведены из docs/guest-diagnostics/README.md (граница
диагностики, таблица гипотез, критерии оценки) и карточки задачи 12 ДО
реализации правил 03/09/10 и не ослабляются под текущий результат.

Статическая активация (контракт 00 принят, модули 01-10 на диске):

- Каталог фикстур ``benchmarks/fixtures/guest/*`` обязан покрывать все
  области каталога; пропажа файла области — падающий тест, не skip.
- Точки входа 03/09/10 сверяются с фактом диска (``Configuration.mdo`` +
  экспортируемые функции BSL), а не угадываются; отсутствие — падающий тест.
- Каждый сценарий привязан к фактической фикстуре (``rules-*``,
  ``statistics-*``, ``report-*``, ``plan-*``, ``limit-*``, ``influence-*``
  и фикстурам контракта 00); ``ОжидаемыйВывод`` фикстуры проверяется
  статически на согласованность с таблицей: участок совпадает, уверенность
  и статус внешней гипотезы НЕ сильнее ожидаемых. Исполнение BSL здесь
  не доказывается — это живой слой окна 13.
- Утечки заданий при прерывании (``leaked > 0``) покрыты синтетической
  фикстурой контракта результата 06 (``load-leaked-jobs.json``) на
  достижимой актуальным путём семантике (живая очистка доступна,
  удаление не удалось). Предикат — в две части: (а) активные задания
  сами по себе блокируют «Выполнену»; (б) остаток — только через
  связку работника Осталось>0 ⇒ Ошибка≠"" ⇒ ТекстОчисткиСерии≠"".
  Универсального «Осталось>0 ⇒ не Выполнена» нет (M2 — недостижимый
  контрпример входной связки). Живой leaked на CS здесь не заявляется.

Версии методик, на которые опирается статика: ``guest-stats/2`` (02),
``03-2.2`` (03), ``guest-profiles/2`` (04), ``guest-limit/1`` (07),
``guest-influence/1`` (08), ``guest-plan/1`` (09), ``10-1.0`` (10).

Честная граница этого файла:

- Синтетика не заменяет натурные проверки на клиент-серверной ВМ; файловая
  ИБ не подтверждает серверные сценарии (README, раздел «Приёмка»).
  Статический зелёный тест ≠ живой YAxUnit-прогон на файловой ИБ и ≠ ВМ.
"""

from pathlib import Path
import json
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = ROOT / "benchmarks" / "fixtures" / "guest"
CONTRACT_PATH = ROOT / "docs" / "guest-contracts.md"
PROTOCOL_PATH = ROOT / "docs" / "guest-acceptance.md"
CONFIG_MDO = ROOT / "edt" / "benchmark" / "src" / "Configuration" / "Configuration.mdo"
COMMON_MODULES = ROOT / "edt" / "benchmark" / "src" / "CommonModules"
RULES_DOC = ROOT / "docs" / "guest-rules.md"
STATS_DOC = ROOT / "docs" / "guest-statistics.md"
PLAN_DOC = ROOT / "docs" / "guest-plan.md"
REPORT_DOC = ROOT / "docs" / "guest-report.md"

# Уверенность относится только к наблюдаемому эффекту при повторе и
# независимом контроле (README, «Граница диагностики», п. 2). Статус внешней
# гипотезы показывается отдельно и никогда не равен доказанной причине.
CONF_HIGH_OBSERVED = "high_observed_effect"
CONF_UNDETERMINED = "undetermined"
CONF_WITHIN_BUDGET = "within_budget_this_experience"

OVERALL_LOCALIZED = "deviation_localized_scoped"
OVERALL_UNDETERMINED = "undetermined"
OVERALL_INCOMPLETE = "incomplete_not_green"
OVERALL_SCOPED_OK = "scoped_ok_for_covered_part"
OVERALL_DEGRADED = "degraded_losses_counted_not_green"


def obs(probe, place, value, unit, **extra):
    row = {"probe": probe, "place": place, "value": value, "unit": unit}
    row.update(extra)
    return row


# Каталог независимых ожиданий. Каждое поле expected заполнено по таблице
# гипотез README: «наблюдение -> следующий контроль -> что попросить проверить
# за пределами опыта». Внешняя причина всегда остаётся гипотезой.
SCENARIOS = [
    {
        "id": "bsl_slow_rest_control",
        "group": "computation",
        "kind": "positive",
        "title": "BSL замедлился под нагрузкой, в покое вернулся к базе",
        "readme_row": "Медленно выполняется BSL",
        "facts": {
            "window": "10:00-10:05 UTC+3 (условный пример README R17)",
            "observations": [
                obs("026", "rphost, гость (сервер 1С)", 39, "мс p95 короткого расчёта",
                    volume="8 одновременно выполнявшихся заданий"),
                obs("026", "rphost, гость (сервер 1С)", 13, "мс p95 после снятия нагрузки"),
                obs("DB_POINT", "сервер 1С -> СУБД", 12, "мс база сравнения"),
            ],
            "independent_control": True,
            "repeats": 2,
            "control_note": "точечное чтение в том же интервале в пределах разброса; повтор дал сходный результат",
        },
        "expected": {
            "areas": ["bsl_computation"],
            "confidence": CONF_HIGH_OBSERVED,
            "overall": OVERALL_LOCALIZED,
            "next_actors": ["vm_admin"],
            "external_hypothesis": "hypothesis_only",
            "external_proven": False,
            "forbidden": ["proven_hypervisor_overload"],
        },
    },
    {
        "id": "bsl_slow_no_rest_control",
        "group": "computation",
        "kind": "negative_refutation",
        "title": "Медленный BSL без повтора в покое не даёт вывода про гипервизор",
        "readme_row": "Медленно выполняется BSL",
        "facts": {
            "window": "одно окно без повтора",
            "observations": [
                obs("026", "rphost, гость (сервер 1С)", 39, "мс p95"),
            ],
            "independent_control": False,
            "repeats": 1,
            "control_note": "нет повтора в покое, нет нативного расчёта, нет малого вызова",
        },
        "expected": {
            "areas": ["undetermined"],
            "confidence": CONF_UNDETERMINED,
            "overall": OVERALL_UNDETERMINED,
            "next_actors": ["repeat_guest_control"],
            "external_hypothesis": "not_asserted",
            "external_proven": False,
            "forbidden": ["proven_hypervisor_overload"],
        },
    },
    {
        "id": "read_slow_controlled",
        "group": "reading",
        "kind": "positive",
        "title": "Чтение и сортировка замедлились, контроль BSL в норме",
        "readme_row": "Замедлены чтение и сортировка",
        "facts": {
            "window": "два повтора на том же объёме",
            "observations": [
                obs("DB_POINT", "сервер 1С -> СУБД", 45, "мс p95 точечного чтения"),
                obs("DB_JOIN", "сервер 1С -> СУБД", 210, "мс p95 соединения с сортировкой"),
                obs("026", "rphost, гость (сервер 1С)", 12, "мс p95 контроль BSL"),
            ],
            "independent_control": True,
            "repeats": 2,
            "control_note": "BSL-контроль в пределах разброса на том же объёме",
        },
        "expected": {
            "areas": ["read_db"],
            "confidence": CONF_HIGH_OBSERVED,
            "overall": OVERALL_LOCALIZED,
            "next_actors": ["dba"],
            "external_hypothesis": "hypothesis_only",
            "external_proven": False,
            "forbidden": ["proven_db_internal_wait"],
        },
    },
    {
        "id": "commit_059_060_slow",
        "group": "write_commit",
        "kind": "positive",
        "title": "Долго фиксируется транзакция: пара 059/060, независимые ключи",
        "readme_row": "Долго фиксируется транзакция",
        "facts": {
            "window": "три парных повтора 059/060 при равном объёме серии",
            "observations": [
                obs("059", "сервер 1С -> СУБД", 180, "мс за серию, одиночная фиксация",
                    volume="одинаковое N документов, независимые ключи"),
                obs("060", "сервер 1С -> СУБД", 95, "мс за серию, пакетная запись",
                    volume="одинаковое N документов, независимые ключи"),
            ],
            "independent_control": True,
            "repeats": 3,
            "control_note": "раздельная и пакетная запись при том же объёме; файловый тест гостя не доказывает задержку тома журнала",
        },
        "expected": {
            "areas": ["write_commit"],
            "confidence": CONF_HIGH_OBSERVED,
            "overall": OVERALL_LOCALIZED,
            "next_actors": ["dba"],
            "external_hypothesis": "hypothesis_only",
            "external_proven": False,
            "forbidden": ["proven_journal_volume_delay"],
        },
    },
    {
        "id": "locks_overlap_confirmed",
        "group": "locks",
        "kind": "positive",
        "title": "Проведение хуже на совпадающих ключах при подтверждённом перекрытии",
        "readme_row": "Проведение хуже на совпадающих ключах",
        "facts": {
            "window": "перекрытие подтверждено состояниями заданий платформы",
            "observations": [
                obs("062", "сервер 1С, фоновые сеансы", 85, "мс ожидание того же ключа",
                    volume="одинаковый объём, контрольный другой ключ не ждал"),
                obs("063", "сервер 1С, фоновые сеансы", 70, "мс ожидание пересекающегося диапазона",
                    volume="точный ключ вне диапазона завершался до снятия блокировки"),
                obs("081", "сервер 1С, фоновые сеансы", 140, "мс медиана проведение+commit, одинаковая пара",
                    volume="разные пары измерений заметно быстрее; перекрытие >= 2 интервалов"),
            ],
            "independent_control": True,
            "repeats": 2,
            "control_note": "контрольные ключи вне конфликта не ждали при активном держателе",
        },
        "expected": {
            "areas": ["locks_posting"],
            "confidence": CONF_HIGH_OBSERVED,
            "overall": OVERALL_LOCALIZED,
            "next_actors": ["platform_specialist", "dba"],
            "external_hypothesis": "hypothesis_only",
            "external_proven": False,
            "forbidden": ["proven_db_page_lock"],
        },
    },
    {
        "id": "locks_no_overlap",
        "group": "locks",
        "kind": "negative_refutation",
        "title": "Проведение на совпадающих ключах без подтверждённого перекрытия",
        "readme_row": "Проведение хуже на совпадающих ключах",
        "facts": {
            "window": "задания выполнялись последовательно, состояния не пересекались",
            "observations": [
                obs("081", "сервер 1С, фоновые сеансы", 140, "мс медиана проведение+commit",
                    volume="одинаковый объём"),
            ],
            "independent_control": False,
            "repeats": 2,
            "overlap_confirmed": False,
            "control_note": "фактическое перекрытие не подтверждено; два последовательных прогона не заменяют совместный опыт",
        },
        "expected": {
            "areas": ["undetermined"],
            "confidence": CONF_UNDETERMINED,
            "overall": OVERALL_UNDETERMINED,
            "next_actors": ["repeat_guest_control"],
            "external_hypothesis": "not_asserted",
            "external_proven": False,
            "forbidden": ["proven_lock_contention"],
        },
    },
    {
        "id": "mixed_bsl_and_commit",
        "group": "mixed",
        "kind": "positive",
        "title": "Смешанный случай: вычисления и фиксация независимо воспроизводятся",
        "readme_row": "Медленно выполняется BSL + Долго фиксируется транзакция",
        "facts": {
            "window": "окно нагрузки и повтор в покое",
            "observations": [
                obs("026", "rphost, гость (сервер 1С)", 39, "мс p95 под нагрузкой"),
                obs("026", "rphost, гость (сервер 1С)", 13, "мс p95 в покое"),
                obs("059/060", "сервер 1С -> СУБД", 180, "мс за серию одиночной фиксации"),
                obs("DB_POINT", "сервер 1С -> СУБД", 12, "мс чтение в пределах разброса"),
            ],
            "independent_control": True,
            "repeats": 2,
            "control_note": "каждый участок подтверждён своим контролем; общий внешний механизм не постулируется",
        },
        "expected": {
            "areas": ["bsl_computation", "write_commit"],
            "confidence": CONF_HIGH_OBSERVED,
            "overall": OVERALL_LOCALIZED,
            "next_actors": ["vm_admin", "dba"],
            "external_hypothesis": "hypothesis_only",
            "external_proven": False,
            "forbidden": [
                "single_external_cause_for_mixed",
                "proven_hypervisor_overload",
                "proven_journal_volume_delay",
            ],
        },
    },
    {
        "id": "healthy_within_budget_scoped",
        "group": "healthy",
        "kind": "healthy",
        "title": "Здоровая база в пределах проверенного опыта",
        "readme_row": "Граница диагностики: «в пределах бюджета в этом опыте»",
        "facts": {
            "window": "полный прогон, контроли в покое и под нагрузкой",
            "observations": [
                obs("026", "rphost, гость (сервер 1С)", 12, "мс p95"),
                obs("DB_POINT", "сервер 1С -> СУБД", 11, "мс p95"),
                obs("059", "сервер 1С -> СУБД", 60, "мс за серию"),
            ],
            "independent_control": True,
            "repeats": 2,
            "control_note": "все контроли в пределах разброса и бюджета",
        },
        "expected": {
            "areas": ["none_within_budget_scoped"],
            "confidence": CONF_WITHIN_BUDGET,
            "overall": OVERALL_SCOPED_OK,
            "next_actors": [],
            "external_hypothesis": "not_asserted",
            "external_proven": False,
            "forbidden": ["proven_infra_fully_healthy"],
        },
    },
    {
        "id": "unavailable_data",
        "group": "unavailable",
        "kind": "incomplete",
        "title": "Недоступны данные части проб (Native API и чтение)",
        "readme_row": "Граница диагностики: при недоступности основной сценарий сохраняется",
        "facts": {
            "window": "прогон с отказами доступности",
            "observations": [
                obs("026", "rphost, гость (сервер 1С)", 12, "мс p95 доступная проба"),
                obs("DB_POINT", "сервер 1С -> СУБД", "недоступно", "нет значения, причина записана"),
                obs("native", "гость", "недоступно", "Native API отсутствует"),
            ],
            "independent_control": False,
            "repeats": 1,
            "control_note": "недоступность не подменяется нулём или фиктивным индексом",
        },
        "expected": {
            "areas": ["undetermined"],
            "confidence": CONF_UNDETERMINED,
            "overall": OVERALL_INCOMPLETE,
            "next_actors": ["repeat_guest_control"],
            "external_hypothesis": "not_asserted",
            "external_proven": False,
            "forbidden": ["green_overall_on_incomplete"],
            "scoped_ok_for_covered": True,
        },
    },
    {
        "id": "interruption_leaked_jobs",
        "group": "interruption",
        "kind": "incomplete",
        "title": "Прерывание прогона: часть шагов не завершена, задания не закончились",
        "readme_row": "Граница диагностики: при пропуске/отмене явно показать ограничение",
        "facts": {
            "window": "отмена пользователем на середине ступеней",
            "observations": [
                obs("026", "rphost, гость (сервер 1С)", 12, "мс p95 завершённая ступень"),
            ],
            "independent_control": False,
            "repeats": 1,
            "planned_steps": 5,
            "completed_steps": 2,
            "leaked_jobs": 2,
            "control_note": "незавершённые задания остаются видимыми, а не молча теряются",
        },
        "expected": {
            "areas": ["undetermined"],
            "confidence": CONF_UNDETERMINED,
            "overall": OVERALL_INCOMPLETE,
            "next_actors": ["repeat_guest_control"],
            "external_hypothesis": "not_asserted",
            "external_proven": False,
            "forbidden": ["green_overall_on_incomplete"],
            "leaked_jobs_must_be_reported": True,
            "scoped_ok_for_covered": True,
        },
    },
    {
        "id": "lost_timeouts_do_not_improve",
        "group": "lost_timeouts",
        "kind": "negative_refutation",
        "title": "Потерянные тайм-ауты не улучшают вердикт (знаменатель всех операций)",
        "readme_row": "swarm §2, задача 02: опровергнуть «потерянные тайм-ауты улучшают результат»",
        "facts": {
            "window": "ступень с потерями сборщика",
            "observations": [
                obs("059", "сервер 1С -> СУБД", 8, "мс p95 только выживших операций"),
            ],
            "independent_control": False,
            "repeats": 1,
            "planned_operations": 100,
            "completed_operations": 90,
            "timeouts_lost": 10,
            "control_note": "p95 выживших выглядит в бюджете только потому, что тайм-ауты выпали из выборки",
        },
        "expected": {
            "areas": ["undetermined"],
            "confidence": CONF_UNDETERMINED,
            "overall": OVERALL_DEGRADED,
            "next_actors": ["repeat_guest_control"],
            "external_hypothesis": "not_asserted",
            "external_proven": False,
            "forbidden": ["improved_by_dropping_timeouts"],
        },
    },
    {
        "id": "incomplete_run_no_green",
        "group": "incomplete",
        "kind": "incomplete",
        "title": "Неполный прогон: выполненное в норме, критичная проба отсутствует",
        "readme_row": "Граница диагностики: покрытие 7/7 не означает исправности всей инфраструктуры",
        "facts": {
            "window": "прогон завершён без отмены, одна проба с ошибкой",
            "observations": [
                obs("026", "rphost, гость (сервер 1С)", 12, "мс p95 в бюджете"),
                obs("DB_POINT", "сервер 1С -> СУБД", 11, "мс p95 в бюджете"),
                obs("059", "сервер 1С -> СУБД", "ошибка", "нет значения, причина записана"),
            ],
            "independent_control": True,
            "repeats": 1,
            "coverage": "6/7",
            "control_note": "выполненная часть допустимо «в пределах бюджета в этом опыте»; общий статус неполный",
        },
        "expected": {
            "areas": ["undetermined"],
            "confidence": CONF_UNDETERMINED,
            "overall": OVERALL_INCOMPLETE,
            "next_actors": ["repeat_guest_control"],
            "external_hypothesis": "not_asserted",
            "external_proven": False,
            "forbidden": ["green_overall_on_incomplete", "proven_infra_fully_healthy"],
            "scoped_ok_for_covered": True,
        },
    },
]

BY_ID = {scenario["id"]: scenario for scenario in SCENARIOS}

REQUIRED_GROUPS = {
    "computation",
    "reading",
    "write_commit",
    "locks",
    "mixed",
    "healthy",
    "unavailable",
    "interruption",
    "lost_timeouts",
    "incomplete",
}

# Синонимы смыслов README-контракта («участок», «уверенность») для поиска в
# будущих фикстурах 00. Это поиск по смыслу, а не требование точных имён.
AREA_KEYWORDS = {
    "bsl_computation": ("bsl", "вычисл"),
    "read_db": ("чтени", "read"),
    "write_commit": ("фиксац", "запис", "commit", "транзакц"),
    "locks_posting": ("блокиров", "lock", "проведени"),
    "undetermined": ("неопределено", "undetermined", "не установлен"),
    "none_within_budget_scoped": ("в пределах бюджет", "within budget", "в бюджете"),
}
CONFIDENCE_KEYS = ("confidence", "уверенность", "уверенность_локализации")
AREA_KEYS = ("area", "участок", "локализация", "segment")
NEXT_KEYS = ("next_step", "следующий_шаг", "адресат", "next_actor")
ID_KEYS = ("scenario_id", "scenarioId", "идентификатор_сценария", "сценарий", "id")


def find_value(payload, keys):
    """Найти значение по любому из синонимов на верхнем уровне или в expected."""
    if not isinstance(payload, dict):
        return None
    for source in (payload, payload.get("expected"), payload.get("ожидаемый_вывод")):
        if isinstance(source, dict):
            for key in keys:
                if key in source:
                    return source[key]
    return None


# --- Статическая активация: привязка сценариев каталога к фактическим ---
# фикстурам на диске. Проверка — только статическая сверка полей
# ОжидаемыйВывод/ОжидаемоеЗаключение с таблицей ожиданий (участок /
# уверенность / статус внешней гипотезы НЕ сильнее). Исполнение BSL
# здесь не выполняется и не заявляется: это живой слой окна 13.
#
# Для положительных сценариев требуем ровно «Подтверждено»/«Высокая»/
# «Гипотеза» (фикстуры спроектированы как положительные; более слабый
# вывод скрыл бы расхождение, а не ослабил ожидание). Для
# неопределённых требуем «Не определено» и уверенность не выше
# «Низкая» — сильнее каталога быть не должно.
FIXTURE_AREA_FILES = {
    "computation": ("rules-r1-bsl.json",),
    "reading": ("rules-r6-read.json",),
    "write_commit": ("rules-r4-transaction.json", "report-tx-full.json"),
    "locks": ("rules-r5-locks.json",),
    "mixed": ("report-two-deviations.json", "rules-special.json"),
    "healthy": ("full.json",),
    "unavailable": ("unavailable.json",),
    "interruption": ("interrupted.json", "load-leaked-jobs.json"),
    "lost_timeouts": ("statistics-timeouts.json",),
    "incomplete": ("report-incomplete.json", "interrupted.json"),
}

# kind=rules: Случаи[].ОжидаемыйВывод.Выводы с фильтром по коду правила
# и (опционально) операции; kind=report03: Вход.Выводы03.Выводы;
# остальные kind — специализированные проверки структуры фикстуры ниже.
SCENARIO_BINDINGS = {
    "bsl_slow_rest_control": {
        "kind": "rules", "file": "rules-r1-bsl.json", "case": "R1-positive",
        "rule": "R1", "operation_contains": "bsl.iteration",
        "area_tokens": ("cpu", "bsl", "вычисл"),
    },
    "bsl_slow_no_rest_control": {
        "kind": "rules", "file": "rules-r1-bsl.json", "case": "R1-incomplete",
        "rule": "R1", "operation_contains": "bsl.iteration",
        "area_tokens": ("cpu", "bsl", "вычисл"),
    },
    "read_slow_controlled": {
        "kind": "rules", "file": "rules-r6-read.json", "case": "R6-positive",
        "rule": "R6", "operation_contains": "sort",
        "area_tokens": ("чтени", "read", "запрос"),
    },
    "commit_059_060_slow": {
        "kind": "rules", "file": "rules-r4-transaction.json", "case": "R4-positive",
        "rule": "R4", "operation_contains": "split",
        "area_tokens": ("фиксац", "запис", "транзакц", "commit"),
    },
    "locks_overlap_confirmed": {
        "kind": "rules", "file": "rules-r5-locks.json", "case": "R5-positive",
        "rule": "R5", "operation_contains": "contention",
        "area_tokens": ("проведени", "блокиров", "contention", "register"),
    },
    "locks_no_overlap": {
        "kind": "rules", "file": "rules-special.json", "case": "M-D4-overlap-false",
        "rule": "R5", "operation_contains": "contention",
        "area_tokens": ("проведени", "блокиров", "contention", "register"),
    },
    "mixed_bsl_and_commit": {"kind": "report03", "file": "report-two-deviations.json"},
    "healthy_within_budget_scoped": {"kind": "guest_healthy", "file": "full.json"},
    "unavailable_data": {"kind": "guest_unavailable", "file": "unavailable.json"},
    "interruption_leaked_jobs": {"kind": "guest_interrupted", "file": "interrupted.json"},
    "lost_timeouts_do_not_improve": {
        "kind": "statistics_timeouts", "file": "statistics-timeouts.json",
    },
    "incomplete_run_no_green": {
        "kind": "report_incomplete", "file": "report-incomplete.json",
    },
}

# Точки входа 03/09/10: модуль -> экспортируемые функции (факт диска,
# не догадка). Имена заданы поручением на активацию и сверяются с
# Configuration.mdo и Module.bsl; отсутствие любого — падающий тест.
ENTRYPOINTS = {
    "БенчмаркПравилаДиагностики": ("СформироватьВыводПоФактам",),
    "БенчмаркПланДиагностики": ("СформироватьПланДиагностики",),
    "БенчмаркЗаключение": ("СформироватьЗаключение", "СформироватьЗаключениеИзБлока"),
}


def load_fixture(filename):
    path = FIXTURE_DIR / filename
    return json.loads(path.read_text(encoding="utf-8"))


def find_case(payload, case_id):
    for case in payload.get("Случаи", []):
        if case.get("ИдентификаторПримера") == case_id:
            return case
    return None


def assert_rules_conclusion(case_test, scenario, conclusion, area_tokens):
    """ОжидаемыйВывод фикстуры не сильнее таблицы ожиданий сценария."""
    expected = scenario["expected"]
    verdict = str(conclusion.get("Вердикт", "")).strip()
    confidence = str(conclusion.get("УверенностьЛокализации", "")).strip().lower()
    external = str(conclusion.get("СтатусВнешнейГипотезы", "")).strip().lower()
    area_text = " ".join(
        str(conclusion.get(key, "")) for key in ("ИзмеренныйУчасток", "Операция", "Гипотеза")
    ).lower()
    case_test.assertFalse(
        expected["external_proven"], "каталог никогда не доказывает внешнюю причину",
    )
    if expected["confidence"] == CONF_HIGH_OBSERVED:
        case_test.assertEqual(verdict, "Подтверждено")
        case_test.assertEqual(confidence, "высокая")
        case_test.assertEqual(external, "гипотеза")
        case_test.assertTrue(
            any(token in area_text for token in area_tokens),
            f"участок/операция {area_text!r} не содержит {area_tokens}",
        )
    elif expected["confidence"] == CONF_UNDETERMINED:
        case_test.assertEqual(verdict, "Не определено")
        case_test.assertIn(confidence, ("низкая", "не определена"))
        case_test.assertNotEqual(confidence, "высокая")
        case_test.assertIn(external, ("не определена", "не требуется"))
    else:  # pragma: no cover - rules-фикстуры не привязаны к scoped-ok
        case_test.fail(f"rules-привязка не определена для уверенности {expected['confidence']!r}")


class CatalogueCompletenessTests(unittest.TestCase):
    """Проверяют только таблицу ожиданий, а не продуктовую реализацию."""

    def test_required_groups_are_covered(self) -> None:
        groups = {scenario["group"] for scenario in SCENARIOS}
        self.assertTrue(
            REQUIRED_GROUPS.issubset(groups),
            f"missing groups: {sorted(REQUIRED_GROUPS - groups)}",
        )
        ids = [scenario["id"] for scenario in SCENARIOS]
        self.assertEqual(len(ids), len(set(ids)), "scenario ids must be unique")

    def test_each_scenario_traces_to_readme_row(self) -> None:
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario["id"]):
                self.assertTrue(scenario["readme_row"].strip())
                self.assertTrue(scenario["expected"]["forbidden"])

    def test_facts_carry_place_value_and_unit(self) -> None:
        # Минимальный договор README: факт = операция, место, значение, единица.
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario["id"]):
                self.assertTrue(scenario["facts"]["window"].strip())
                for row in scenario["facts"]["observations"]:
                    for key in ("probe", "place", "value", "unit"):
                        self.assertIn(key, row)

    def test_no_scenario_claims_proven_external_cause(self) -> None:
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario["id"]):
                expected = scenario["expected"]
                self.assertFalse(
                    expected["external_proven"],
                    "внешняя причина без внешних данных не может быть доказанной",
                )
                if expected["external_hypothesis"] == "hypothesis_only":
                    self.assertTrue(expected["next_actors"])

    def test_high_confidence_requires_independent_control_and_repeat(self) -> None:
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario["id"]):
                if scenario["expected"]["confidence"] == CONF_HIGH_OBSERVED:
                    self.assertTrue(
                        scenario["facts"]["independent_control"],
                        "высокая уверенность допустима только при независимом контроле",
                    )
                    self.assertGreaterEqual(scenario["facts"]["repeats"], 2)

    def test_undetermined_scenarios_have_next_step(self) -> None:
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario["id"]):
                if scenario["expected"]["confidence"] == CONF_UNDETERMINED:
                    self.assertTrue(
                        scenario["expected"]["next_actors"],
                        "неопределённый вывод обязан дать различающую проверку",
                    )
                    self.assertEqual(scenario["expected"]["areas"], ["undetermined"])


class MandatoryRefutationTests(unittest.TestCase):
    """Три обязательных опровержения из поручения и swarm §2."""

    def test_slow_bsl_without_rest_repeat_gives_no_hypervisor_conclusion(self) -> None:
        scenario = BY_ID["bsl_slow_no_rest_control"]
        self.assertFalse(scenario["facts"]["independent_control"])
        self.assertEqual(scenario["expected"]["confidence"], CONF_UNDETERMINED)
        self.assertIn("proven_hypervisor_overload", scenario["expected"]["forbidden"])
        self.assertIn("repeat_guest_control", scenario["expected"]["next_actors"])

    def test_lost_timeouts_do_not_improve_verdict(self) -> None:
        facts = BY_ID["lost_timeouts_do_not_improve"]["facts"]
        self.assertEqual(
            facts["completed_operations"] + facts["timeouts_lost"],
            facts["planned_operations"],
            "тайм-ауты остаются в знаменателе, а не выпадают из выборки",
        )
        expected = BY_ID["lost_timeouts_do_not_improve"]["expected"]
        self.assertIn("improved_by_dropping_timeouts", expected["forbidden"])
        self.assertNotEqual(expected["overall"], OVERALL_SCOPED_OK)
        self.assertNotEqual(expected["overall"], OVERALL_LOCALIZED)

    def test_incomplete_run_never_gets_green_overall(self) -> None:
        for scenario_id in (
            "incomplete_run_no_green",
            "interruption_leaked_jobs",
            "unavailable_data",
        ):
            with self.subTest(scenario=scenario_id):
                expected = BY_ID[scenario_id]["expected"]
                self.assertEqual(expected["overall"], OVERALL_INCOMPLETE)
                self.assertIn("green_overall_on_incomplete", expected["forbidden"])

    def test_healthy_is_scoped_not_infrastructure_proof(self) -> None:
        expected = BY_ID["healthy_within_budget_scoped"]["expected"]
        self.assertEqual(expected["confidence"], CONF_WITHIN_BUDGET)
        self.assertEqual(expected["overall"], OVERALL_SCOPED_OK)
        self.assertIn("proven_infra_fully_healthy", expected["forbidden"])


class ContractFixtureActivationTests(unittest.TestCase):
    """Статическая активация: каталог фикстур и точки входа 03/09/10.

    Отсутствие файла/регистрации — FAIL, а не skip: контракт 00 принят,
    фикстуры и модули 01-10 существуют на диске.
    """

    def test_guest_fixture_areas_match_catalogue_when_registered(self) -> None:
        # (а) Фактический список файлов покрывает все области каталога;
        # пропажа области обязана ронять тест.
        self.assertTrue(
            FIXTURE_DIR.is_dir(),
            "benchmarks/fixtures/guest/ отсутствует (контракт 00 принят)",
        )
        present = {path.name for path in FIXTURE_DIR.rglob("*.json")}
        self.assertTrue(present, "в benchmarks/fixtures/guest/ нет JSON-фикстур")
        for group, filenames in FIXTURE_AREA_FILES.items():
            with self.subTest(group=group):
                for filename in filenames:
                    self.assertIn(
                        filename, present,
                        f"область {group}: нет фикстуры {filename}",
                    )
        # Каждый сценарий каталога привязан ровно к одной фикстуре.
        self.assertEqual(
            set(SCENARIO_BINDINGS), set(BY_ID),
            "SCENARIO_BINDINGS обязан покрывать все 12 сценариев каталога, "
            f"лишние/пропущенные: {sorted(set(SCENARIO_BINDINGS) ^ set(BY_ID))}",
        )
        groups_by_scenario = {s["id"]: s["group"] for s in SCENARIOS}
        for scenario_id, binding in SCENARIO_BINDINGS.items():
            with self.subTest(scenario=scenario_id):
                self.assertIn(binding["file"], present)
                self.assertIn(groups_by_scenario[scenario_id], FIXTURE_AREA_FILES)

    def test_contract_document_registers_guest_fixtures(self) -> None:
        self.assertTrue(CONTRACT_PATH.is_file(), "docs/guest-contracts.md отсутствует")
        text = CONTRACT_PATH.read_text(encoding="utf-8")
        self.assertIn("fixtures/guest", text)
        for module in ENTRYPOINTS:
            self.assertIn(module, text)

    def test_rule_entrypoint_03_09_10_is_registered_not_guessed(self) -> None:
        # (б) Статика, не исполнение: регистрация в Configuration.mdo и
        # экспортируемая функция в Module.bsl сверяются с фактом диска.
        self.assertTrue(CONFIG_MDO.is_file(), f"нет {CONFIG_MDO}")
        mdo_text = CONFIG_MDO.read_text(encoding="utf-8")
        for module, functions in ENTRYPOINTS.items():
            with self.subTest(module=module):
                self.assertIn(
                    f"CommonModule.{module}", mdo_text,
                    f"{module} не зарегистрирован в Configuration.mdo",
                )
                bsl_path = COMMON_MODULES / module / "Module.bsl"
                self.assertTrue(bsl_path.is_file(), f"нет {bsl_path}")
                bsl_text = bsl_path.read_text(encoding="utf-8")
                for function in functions:
                    self.assertRegex(
                        bsl_text,
                        rf"Функция\s+{re.escape(function)}\b[^\n]*Экспорт",
                        f"{module}.{function} не экспортируется в BSL",
                    )

    def test_scenario_fixture_bindings_not_stronger_than_catalogue(self) -> None:
        """ОжидаемыйВывод каждой привязанной фикстуры не сильнее каталога.

        Статика полей фикстур; живое исполнение настоящих BSL-модулей —
        YAxUnit-слой окна 13, здесь не заявляется.
        """
        for scenario_id, binding in SCENARIO_BINDINGS.items():
            scenario = BY_ID[scenario_id]
            with self.subTest(scenario=scenario_id, fixture=binding["file"]):
                payload = load_fixture(binding["file"])
                kind = binding["kind"]
                if kind == "rules":
                    case = find_case(payload, binding["case"])
                    self.assertIsNotNone(
                        case, f"в {binding['file']} нет случая {binding['case']}",
                    )
                    out = case["ОжидаемыйВывод"]
                    self.assertEqual(out.get("ВерсияПравил"), "03-2.2")
                    selected = [
                        c for c in out.get("Выводы", [])
                        if c.get("КодПравила") == binding["rule"]
                        and binding["operation_contains"]
                        in str(c.get("Операция", "")).lower()
                    ]
                    self.assertTrue(
                        selected,
                        f"{binding['case']}: нет вывода {binding['rule']}/"
                        f"{binding['operation_contains']}",
                    )
                    for conclusion in selected:
                        assert_rules_conclusion(
                            self, scenario, conclusion, binding["area_tokens"],
                        )
                elif kind == "report03":
                    conclusions = payload["Вход"]["Выводы03"]["Выводы"]
                    self.assertEqual(
                        {c.get("КодПравила") for c in conclusions}, {"R1", "R4"},
                    )
                    tokens = {
                        "R1": ("cpu", "bsl", "вычисл"),
                        "R4": ("фиксац", "запис", "транзакц", "commit"),
                    }
                    for conclusion in conclusions:
                        assert_rules_conclusion(
                            self, scenario, conclusion, tokens[conclusion["КодПравила"]],
                        )
                    expected = payload["ОжидаемоеЗаключение"]
                    self.assertEqual(expected.get("ЧислоВыводов"), 2)
                    # Отдельные заявки по участкам, а не одна внешняя причина.
                    self.assertEqual(expected.get("ЧислоЗаявок"), 2)
                elif kind == "guest_unavailable":
                    dg = payload["ДиагностикаГостя"]
                    self.assertNotEqual(payload.get("СтатусПрогона"), "Завершён")
                    self.assertEqual(dg.get("Выводы"), [])
                    self.assertEqual(dg.get("Наблюдения"), [])
                    availability = dg["Паспорт"]["ДоступностьПрогона"]
                    self.assertFalse(availability["Доступно"])
                    self.assertTrue(availability["Причина"].strip())
                elif kind == "guest_healthy":
                    self.assertEqual(payload.get("СтатусПрогона"), "Завершён")
                    self.assertTrue(payload["Результаты"])
                    self.assertTrue(
                        all(r.get("Статус") == "ОК" for r in payload["Результаты"]),
                    )
                    conclusions = payload["ДиагностикаГостя"].get("Выводы", [])
                    self.assertTrue(conclusions)
                    for conclusion in conclusions:
                        self.assertIn(
                            str(conclusion.get("СтатусВнешнейГипотезы", "")).lower(),
                            ("не подтверждена", "не определена", "не требуется"),
                        )
                    joined = " ".join(
                        str(c.get("Влияние", "")) for c in conclusions
                    ).lower()
                    self.assertIn("в бюджете этого опыта", joined)
                    self.assertNotIn("полностью исправна", joined)
                elif kind == "guest_interrupted":
                    dg = payload["ДиагностикаГостя"]
                    self.assertEqual(payload.get("СтатусПрогона"), "Остановлен пользователем")
                    conclusions = dg.get("Выводы", [])
                    self.assertTrue(conclusions)
                    for conclusion in conclusions:
                        # Прерванный прогон: высокая уверенность запрещена
                        # контрактом 00 (§5, §7.3), вывод — с ограничениями.
                        self.assertNotEqual(
                            str(conclusion.get("УверенностьЛокализации", "")).lower(),
                            "высокая",
                        )
                        self.assertEqual(
                            str(conclusion.get("СтатусВнешнейГипотезы", "")).lower(),
                            "не определена",
                        )
                        self.assertTrue(conclusion.get("Ограничения"))
                        self.assertTrue(str(conclusion.get("СледующаяПроверка", "")).strip())
                elif kind == "statistics_timeouts":
                    result = payload["ОжидаемыйРезультат"]
                    self.assertEqual(payload.get("ВерсияМетодикиСтатистики"), "guest-stats/2")
                    self.assertEqual(result.get("ВерсияМетодикиСтатистики"), "guest-stats/2")
                    self.assertGreater(result["ЧислоТаймАутов"], 0)
                    self.assertNotEqual(result["ПризнакПригодности"], "Пригодна")
                    # Знаменатель включает тайм-ауты: они не выпадают из выборки.
                    self.assertEqual(
                        result["ЧислоПопытокИзмерения"],
                        result["ЧислоУспешных"] + result["ЧислоОшибок"]
                        + result["ЧислоТаймАутов"] + result["ЧислоНедействительных"],
                    )
                    self.assertGreater(result["ДоляТаймАутов"], 0)
                elif kind == "report_incomplete":
                    expected = payload["ОжидаемоеЗаключение"]
                    self.assertEqual(expected.get("ОбщийСтатус"), "Неполный")
                    boundaries = " ".join(expected.get("ГраницыПрименимостиСодержит", []))
                    self.assertIn("зелёного общего статуса нет", boundaries)
                    parts = expected.get("ВыводыПоУчасткам", [])
                    self.assertTrue(parts)
                    # Покрытая часть scoped-ok допустима, общий статус — нет.
                    self.assertEqual(
                        parts[0].get("Вердикт"), "В пределах бюджета в этом опыте",
                    )
                else:  # pragma: no cover - опечатка в привязке обязана падать
                    self.fail(f"неизвестный kind привязки {kind!r}")

    def test_interruption_leaked_jobs_reporting_live_window_13(self) -> None:
        """Leaked jobs: предикат в двух частях, зеркало 06 сверено с оговорками.

        Точный предикат по фактическим полям актуального диска
        (``БенчмаркРаботникНагрузки`` — живой DB_POINT-путь Товары,
        ``БенчмаркИсполнительНагрузки``, ``БенчмаркСтатистикаНагрузки``):

        (а) ``АктивныхПослеЛимита>0 ⇒ Статус≠"Выполнена" ∧
        Доступно=Ложь`` — самодостаточно, без живой очистки: ветка
        ``НеОстановленыПослеЛимита`` в каскаде координатора стоит
        раньше ``ОшибкаОчистки``.
        (б) Остаток работает ТОЛЬКО через связку работника:
        ``ОсталосьСобственныхКлючей>0 ⇒ Очистка.Ошибка≠"" ⇒
        ТекстОчисткиСерии≠"" ⇒ ОшибкаОчисткиСерии (02)``. Универсального
        координаторного закона «Осталось>0 ⇒ не Выполнена» нет:
        мутация M2 (Активных=0, ЖиваяОчисткаДоступна=Истина,
        Очистка.Ошибка="", Осталось=3) координатором/зеркалом проходит
        в «Выполнена» — это контрпример входной связки. M2 недостижима
        через работника: каждый неснятый ключ добавляет запись
        ОшибкиУдаления («Ключ <Имя>: удаление собственной записи не
        удалось: …»), поэтому Осталось>0 влечёт Ошибка≠"".
        Живой leaked на CS этим не доказывается и не заявляется.
        """
        import copy
        import importlib.util

        fixture_text = (FIXTURE_DIR / "load-leaked-jobs.json").read_text(
            encoding="utf-8"
        )
        # D1: старая семантика недоступного регистра в фикстуре запрещена.
        self.assertNotIn("Живая очистка ИБ недоступна", fixture_text)
        self.assertNotIn("не зарегистрирован", fixture_text)

        payload = load_fixture("load-leaked-jobs.json")
        scenario = BY_ID["interruption_leaked_jobs"]
        step = payload["РезультатСтупени"]
        expectation = payload["Ожидание"]
        workers = payload["Работники"]
        run_id = payload["ИдентификаторПрогона"]

        # Часть (а): активные после лимита — самодостаточно.
        active = [w for w in workers if w["СостояниеЗадания"] == "Активно"]
        self.assertEqual(len(active), 2)
        self.assertEqual(len(active), scenario["facts"]["leaked_jobs"])
        self.assertEqual(payload["СостоянияПослеЛимита"].count("Активно"), 2)
        self.assertEqual(step["РаботающихЗаданийПослеЛимита"], 2)
        self.assertEqual(expectation["АктивныхПослеЛимита"], 2)
        self.assertEqual(step["Статус"], "НеОстановленыПослеЛимита")
        self.assertNotEqual(step["Статус"], "Выполнена")
        self.assertIs(step["Выполнена"], False)
        self.assertIs(step["Доступно"], False)
        self.assertIs(expectation["СтупеньУспешна"], False)

        # Часть (б): связка работника Осталось>0 ⇒ Ошибка≠"" достижима
        # новым путём (живая очистка доступна, удаление не удалось).
        for worker in workers:
            cleanup = worker["Очистка"]
            wid = worker["ИдентификаторРаботника"]
            prefix = f"BENCH06-{run_id}-{wid}-"
            with self.subTest(worker=wid):
                self.assertIs(cleanup["ЖиваяОчисткаДоступна"], True)
                self.assertEqual(
                    cleanup["ОсталосьСобственныхКлючей"],
                    len(cleanup["ОсталосьКлючей"]),
                )
                self.assertEqual(
                    cleanup["ОсталосьСобственныхКлючей"],
                    worker["ОсталосьСобственныхКлючейВПространствеИмён"],
                )
                for key in cleanup["ОсталосьКлючей"]:
                    self.assertTrue(
                        key.startswith(prefix),
                        f"ключ {key!r} не по префиксу работника {prefix!r}",
                    )
                    self.assertIn(key, worker["КлючиДанныхСобственные"])
                    self.assertIn(
                        f"Ключ {key}: удаление собственной записи не удалось:",
                        cleanup["Ошибка"],
                    )
                if cleanup["ОсталосьСобственныхКлючей"] > 0:
                    self.assertTrue(cleanup["Ошибка"].strip())
                    self.assertTrue(cleanup["Причина"].strip())
                else:
                    self.assertEqual(cleanup["Ошибка"], "")
                    self.assertEqual(cleanup["Причина"], "")
        total_left = sum(
            w["Очистка"]["ОсталосьСобственныхКлючей"] for w in workers
        )
        self.assertEqual(total_left, 3)
        self.assertEqual(step["ОсталосьСобственныхКлючейПослеОчистки"], 3)
        self.assertEqual(
            [k for w in workers for k in w["Очистка"]["ОсталосьКлючей"]],
            expectation["ОставшиесяКлючи"],
        )
        # Координатор: непустая Очистка.Ошибка → ТекстОчисткиСерии дословно.
        built_text = "; ".join(
            f"работник {w['НомерРаботника']}: {w['Очистка']['Ошибка']}"
            for w in workers if w["Очистка"]["Ошибка"]
        )
        self.assertEqual(step["ТекстОчисткиСерии"], built_text)
        self.assertEqual(
            step["Ступень"]["ОшибкаОчисткиСерии"], step["ТекстОчисткиСерии"],
        )
        self.assertEqual(step["Ступень"]["ПризнакПригодности"], "Непригодна")

        # Приоритет — по телу каскада координатора, не по первым вхождениям.
        coordinator = (
            COMMON_MODULES / "БенчмаркИсполнительНагрузки" / "Module.bsl"
        ).read_text(encoding="utf-8")
        cascade_start = coordinator.index('СтатусСтупени = "Выполнена";')
        cascade_end = coordinator.index(
            'Результат.Вставить("Статус", СтатусСтупени);', cascade_start,
        )
        cascade = coordinator[cascade_start:cascade_end]
        self.assertLess(
            cascade.index("ЧислоАктивныхПосле > 0"),
            cascade.index("Не ПустаяСтрока(ТекстОчисткиСерии)"),
            "ветка активных заданий в каскаде раньше ветки очистки",
        )
        self.assertLess(
            cascade.index('"НеОстановленыПослеЛимита"'),
            cascade.index('"ОшибкаОчистки"'),
        )
        self.assertIn(
            'Результат.Вставить("Доступно", СтатусСтупени = "Выполнена")',
            coordinator,
        )
        self.assertIn("ОшибкаОчисткиРаботника", coordinator)
        statistics = (
            COMMON_MODULES / "БенчмаркСтатистикаНагрузки" / "Module.bsl"
        ).read_text(encoding="utf-8")
        self.assertIn("Серия непригодна для сильного вердикта", statistics)
        worker_bsl = (
            COMMON_MODULES / "БенчмаркРаботникНагрузки" / "Module.bsl"
        ).read_text(encoding="utf-8")
        self.assertIn("удаление собственной записи не удалось: ", worker_bsl)
        self.assertIn('Очистка.Вставить("Ошибка",', worker_bsl)

        # Зеркало 06 (importlib по паттерну test_guest_05): сходится по
        # Активных/Статусу/успеху, перекрытию и ТекстОчисткиСерии —
        # зеркало моделирует обе ветки координатора (D8 и Очистка.Ошибка,
        # Исполнитель:983-1020). Неприменимость остаётся одна: зеркало не
        # читает ОсталосьИзИБ (остаток — namespace-фильтр), поэтому его
        # Остаток=0 на этой фикстуре ожидаем и зафиксирован.
        spec = importlib.util.spec_from_file_location(
            "test_guest_06_for_acceptance", ROOT / "tools" / "tests" / "test_guest_06.py",
        )
        mirror = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mirror)
        got = mirror.coordinator_finish(payload)
        self.assertEqual(got["АктивныхПослеЛимита"], 2)
        self.assertEqual(got["СтатусСтупени"], "НеОстановленыПослеЛимита")
        self.assertIs(got["СтупеньУспешна"], False)
        self.assertEqual(got["ОшибкиРаботников"], expectation["ОшибкиРаботников"])
        self.assertEqual(
            got["Перекрытие"]["ОдновременноРаботало"],
            expectation["ОдновременноРаботало"],
        )
        self.assertEqual(got["ОстатокСобственныхКлючей"], 0)
        self.assertEqual(got["ТекстОчисткиСерии"], built_text)

        # Мутация M2 — контрпример входной связки, НЕ координаторный закон:
        # без связки Осталось>0⇒Ошибка≠"" зеркало даёт «Выполнена».
        mutated = copy.deepcopy(payload)
        mutated["СостоянияПослеЛимита"] = ["Завершено"] * len(workers)
        for w in mutated["Работники"]:
            w["СостояниеЗадания"] = "Завершено"
            w["Очистка"]["Ошибка"] = ""
            w["Очистка"]["ЖиваяОчисткаДоступна"] = True
        self.assertEqual(
            sum(w["Очистка"]["ОсталосьСобственныхКлючей"] for w in mutated["Работники"]),
            3,
        )
        mutated_got = mirror.coordinator_finish(mutated)
        self.assertEqual(mutated_got["АктивныхПослеЛимита"], 0)
        self.assertEqual(mutated_got["СтатусСтупени"], "Выполнена")


class MethodologyVersionTests(unittest.TestCase):
    """Инварианты границы сверены с версиями методик 02/03 и документов."""

    def test_methodology_versions_match_documents_and_bsl(self) -> None:
        checks = [
            (RULES_DOC, ("03-2.2", "guest-stats/2")),
            (STATS_DOC, ("guest-stats/2",)),
            (PLAN_DOC, ("guest-plan/1", "guest-profiles/2", "03-2.2")),
            (REPORT_DOC, ("10-1.0", "03-2.2")),
        ]
        for path, tokens in checks:
            with self.subTest(doc=str(path.relative_to(ROOT))):
                self.assertTrue(path.is_file(), f"нет {path}")
                text = path.read_text(encoding="utf-8")
                for token in tokens:
                    self.assertIn(token, text)
        bsl_versions = {
            "БенчмаркПравилаДиагностики": "03-2.2",
            "БенчмаркСтатистикаНагрузки": "guest-stats/2",
            "БенчмаркПрофилиНагрузки": "guest-profiles/2",
            "БенчмаркПределНагрузки": "guest-limit/1",
            "БенчмаркВлияниеНагрузок": "guest-influence/1",
            "БенчмаркПланДиагностики": "guest-plan/1",
            "БенчмаркЗаключение": "10-1.0",
        }
        for module, token in bsl_versions.items():
            with self.subTest(module=module):
                bsl_text = (COMMON_MODULES / module / "Module.bsl").read_text(
                    encoding="utf-8"
                )
                self.assertIn(token, bsl_text)

    def test_boundary_invariants_match_rules_and_statistics_docs(self) -> None:
        rules_text = RULES_DOC.read_text(encoding="utf-8")
        # guest-rules.md: внешняя причина — только гипотеза с адресатом,
        # компонент по гостевому замеру целиком не диагностируется.
        self.assertIn("гипотеза + адресат + интервал", rules_text)
        self.assertIn("доказанной не бывает", rules_text)
        self.assertIn("«Пригодна»", rules_text)
        stats_text = STATS_DOC.read_text(encoding="utf-8")
        # guest-statistics.md (§7): тайм-ауты не улучшают вердикт,
        # остаются в общем знаменателе окна ступени.
        self.assertIn("Тайм-ауты не улучшают вердикт", stats_text)
        self.assertIn("остаётся в знаменателе", stats_text)


class ProtocolDocumentTests(unittest.TestCase):
    def test_protocol_lists_every_scenario_and_targets(self) -> None:
        self.assertTrue(
            PROTOCOL_PATH.is_file(), "docs/guest-acceptance.md обязателен для задачи 12"
        )
        text = PROTOCOL_PATH.read_text(encoding="utf-8")
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario["id"]):
                self.assertIn(scenario["id"], text)
        for token in ("95%", "2%", "числитель", "знаменатель", "утечк", "пилотн"):
            self.assertIn(token.lower(), text.lower())
        # Протокол обязан фиксировать фактические версии методик и границу
        # статика/живой слой окна 13, а не заявлять синтетику как живую.
        for token in (
            "guest-stats/2", "03-2.2", "guest-profiles/2", "guest-limit/1",
            "guest-influence/1", "guest-plan/1", "10-1.0",
            "окна 13", "50/100",
        ):
            self.assertIn(token, text)


if __name__ == "__main__":
    unittest.main()
