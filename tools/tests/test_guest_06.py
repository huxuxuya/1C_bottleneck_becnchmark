"""Статические проверки исполнителя параллельной нагрузки (задача 06).

Проверяется только текст двух модулей BSL:
- БенчмаркИсполнительНагрузки/Module.bsl (координатор);
- БенчмаркРаботникНагрузки/Module.bsl (работник).

Зеркальные Python-модели логики и фикстурные прогоны удалены: они проверяли
собственную копию логики, а не BSL, и не могли поймать расхождение с кодом 1С.
Оставлены:
- чистые функции, которые импортирует test_guest_acceptance.py
  (coordinator_finish и его зависимости);
- статические guard'ы по маркерам, порядку фаз и структуре BSL.

Живой запуск 1С этим файлом не выполняется.
"""

import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COORD_BSL = (ROOT / "edt/benchmark/src/CommonModules"
             / "БенчмаркИсполнительНагрузки/Module.bsl")
WORKER_BSL = (ROOT / "edt/benchmark/src/CommonModules"
              / "БенчмаркРаботникНагрузки/Module.bsl")

SUCCESS_STATUSES = {"ОК", "OK", "УСПЕШНО"}


# --------------------------------------------------------------------------
# Чистая логика для test_guest_acceptance.py (не тестируется этим файлом)
# --------------------------------------------------------------------------

def is_number(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(float(v)))


def is_int(v):
    return is_number(v) and float(v) == int(float(v))


def compute_overlap(windows, requested=None):
    """Зеркало РассчитатьПерекрытиеОкон: общее пересечение валидных окон —
    ОдновременноРаботало, скользящий максимум — отдельным полем."""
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


def _obs_is_success(obs):
    status = str(obs.get("Статус") or "").strip().upper()
    return status in SUCCESS_STATUSES or status.startswith("ЗАВЕРШЕН")


def coordinator_finish(fx):
    """Зеркало завершения ЗапуститьСтупень по фикстуре состояний:
    окна → перекрытие, ошибки работников, активные после лимита, очистка.

    Используется test_guest_acceptance.py для сверки load-leaked-jobs.json.
    """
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
    early = any(w.get("ФазаОшибки") == "ДоБарьера"
                and w.get("СостояниеЗадания") == "Ошибка"
                and w.get("НачалоИзмеренияUtcМс") is None
                for w in fx["Работники"])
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


def segment(src, start_marker, end_marker):
    start = src.index(start_marker)
    end = src.index(end_marker, start)
    return src[start:end]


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
        # Тела ПолеСтруктуры/ЭтоЧисло/ЭтоЦелоеЧисло/НормализоватьРежимИБ/
        # ОбъединитьСтроки живут только в БенчмаркЯдро; локальных копий в
        # координаторе и работнике быть не должно, каждый вызов — через Ядро.
        for src in (self.coord, self.worker):
            for marker in ("Функция ПолеСтруктуры(", "Функция ЭтоЧисло(",
                           "Функция ЭтоЦелоеЧисло(",
                           "Функция ОбъединитьСтроки("):
                self.assertNotIn(marker, src, marker)
            for bare in ("ПолеСтруктуры", "ЭтоЧисло", "ЭтоЦелоеЧисло",
                         "ОбъединитьСтроки", "НормализоватьРежимИБ"):
                self.assertIsNone(
                    re.search(r"(?<![\w.])" + bare + r"\s*\(", src), bare)
            for fn in ("ЗначениеПоляСтруктуры", "ЭтоЧисло",
                       "ЭтоЦелоеЧисло", "ОбъединитьСтроки"):
                self.assertIn(f"БенчмаркЯдро.{fn}(", src, fn)
        self.assertNotIn("Функция НормализоватьРежимИБ(", self.coord)
        self.assertIn("БенчмаркЯдро.НормализоватьРежимИБ("
                      "БенчмаркЯдро.ЗначениеПоляСтруктуры("
                      'ПаспортСтруктура, "РежимИБ"))', self.coord)
        self.assertIn("БенчмаркЯдро.НормализоватьРежимИБ("
                      "БенчмаркЯдро.ОпределитьРежимИБ())", self.coord)
        # Делегаты работника в Исполнитель не сломаны.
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
        self.assertIn("БенчмаркИсполнительНагрузки.ПрефиксДанныхПрогона(",
                      self.worker)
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
