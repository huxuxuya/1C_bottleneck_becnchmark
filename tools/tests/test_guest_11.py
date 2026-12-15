"""Статические контракты гостевого блока формы (задачи 11, UI04, T2/V01).

Проверяется область «ГостевойБлок11» модуля формы и элементы Form.form.
После UI04 первый экран — дерево маршрута UI02 с панелью выбранного
узла вместо прежнего текстового блока по модели 10; T2 (V01) убрал
постоянную шапку из UUID и полного КраткогоОтвета (они — в свёрнутых
«Подробностях»), дерево строится без технического route-root от
участков, слитая пара показывается одной строкой с каноническим ID
ребёнка-операции (.operation, Б1). Сохранностные пины функций
(запуск/стоп/история/TX, ход плана, покрытие, профиль, предел,
клиентский контроль, экспорт через предпросмотр) не ослаблены.
Correspondences старое→новое for the changed pins are documented in the
UI04 report; deleted textual fields are asserted absent.
"""

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
FORM_PATH = (
    ROOT
    / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
)
MODULE_PATH = (
    ROOT
    / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
)
UI_DESIGN_PATH = ROOT / "docs/ui-design.md"

GUEST_ELEMENTS = [
    "ГруппаПервыйВход",
    "ПолеПервыйВходЧтоИзмерено",
    "ПолеПервыйВходМасштабИУсловия",
    "ГруппаГость",
    "ГруппаГостьПервыйЭкран",
    "ПолеГостьОбщийСтатус",
    "ПолеГостьИдентификаторПрогона",
    "ПолеГостьГлавноеОтклонение",
    "ПолеГостьКраткийОтвет",
    "ГруппаМаршрутДвеПанели",
    "ГруппаМаршрутДерево",
    "ГруппаГостьПодробностиШапки",
    "КнопкаОткрытьИсториюПрогонов",
    "КнопкаМаршрутСравнить",
    "ДеревоМаршрута",
    "МаршрутПредставление",
    "МаршрутРезультат",
    "МаршрутИдентификаторУзлаПоле",
    "МаршрутИдентификаторРодителяПоле",
    "МаршрутКодПробыПоле",
    "МаршрутУчастокПоле",
    "МаршрутСостояниеПоле",
    "МаршрутФактБюджетПоле",
    "МаршрутВопросПоле",
    "МаршрутОснованиеПоле",
    "МаршрутДействиеПоле",
    "МаршрутСледующееПоле",
    "МаршрутДеталиПоле",
    "МаршрутТипДействияПоле",
    "МаршрутДействиеПодписьПоле",
    "МаршрутДействиеДоступноПоле",
    "МаршрутГлавноеПоле",
    "МаршрутПолнотаПоле",
    "МаршрутЭтоГруппаПоле",
    "МаршрутСводкаПоле",
    "МаршрутРекомендацияКомандаПоле",
    "МаршрутРекомендацияТекстПоле",
    "МаршрутРекомендацияПроверяемПоле",
    "МаршрутРекомендацияОзначаетПоле",
    "МаршрутРекомендацияДеталиПоле",
    "КнопкаМаршрутПовторитьКаталог",
    "КнопкаМаршрутКГлавномуОтклонению",
    "ГруппаМаршрутПанель",
    "ПолеМаршрутНазваниеУзла",
    "ПолеМаршрутСводкаГруппы",
    "ПолеМаршрутФактБюджетЕдиница",
    "ПолеМаршрутСтатусТекстом",
    "ПолеМаршрутВопрос",
    "ПолеМаршрутОснование",
    "ПолеМаршрутДействие",
    "ПолеМаршрутСледующееДействие",
    "ПолеМаршрутДетали",
    "КнопкаМаршрутВыполнитьДействие",
    "КнопкаГостьОткрытьДетали",
    "ГруппаГостьХодПлана",
    "ПолеГостьПрогрессВыполнения",
    "ПолеГостьХодПлана",
    "ПолеГостьСрезыПлана",
    "ГруппаГостьПокрытие",
    "ПолеГостьПокрытие",
    "ГруппаГостьПрофильПределМатрица",
    "ПолеГостьПрофиль",
    "ПолеГостьПределНагрузки",
    "ПолеГостьМатрица",
    "ПолеГостьКлиентскийКонтроль",
    "ПолеГостьПаспорт",
    "ГруппаГостьСравнениеЗаявкаЭкспорт",
    "ПолеГостьСравнение",
    "ПолеГостьГраницы",
    "ПолеГостьЗаявка",
    "КнопкаГостьПредпросмотрЭкспорта",
    "КнопкаГостьПредпросмотрПакета",
    "ПолеГостьПредпросмотрЭкспорта",
    "КнопкаГостьЗаписатьЭкспорт",
    "ГруппаГостьПрофильВыбора",
    "ПолеГостьКодПрофиля",
    "КнопкаГостьПодтвердитьТяжёлыйПрофиль",
    "ПолеГостьПрофильКратко",
]

GUEST_COMMANDS = [
    "ОткрытьГостевыеДетали",
    "ПоказатьПредпросмотрЭкспортаГостя",
    "ПоказатьПредпросмотрПакетаГостя",
    "ЗаписатьЭкспортГостя",
    "ПодтвердитьГостевойТяжёлыйПрофиль",
    "ВернутьсяКГлавномуОтклонению",
    "ВыполнитьДействиеВыбраннойВетви",
    "ОткрытьИсториюПрогонов",
    "СравнитьВыбраннуюМетрику",
    "ПовторитьЗагрузкуКаталога",
]

GUEST_ATTRIBUTES = [
    "ГостьКодПрофиля",
    "ГостьПодтвержденаИзолированнаяИБ",
    "ГостьКодПрофиляЗапрошенный",
    "ГостьОперацияДействия",
    "ГостьУчастокДействия",
    "ГостьПредпросмотрЭкспорта",
    "ГостьПодтверждённыйКодПрофиля",
    "МаршрутДерево",
    "МаршрутВыбранныйУзел",
    "МаршрутГлавныйУзел",
    "МаршрутИдентификаторПрогона",
    "МаршрутНедоступностьПричина",
    "МаршрутКодКаталогаПостроенного",
]


def procedure_body(module_text: str, name: str) -> str:
    start = module_text.index(f"Процедура {name}(")
    end = module_text.index("КонецПроцедуры", start)
    return module_text[start:end]


def function_body(module_text: str, name: str) -> str:
    start = module_text.index(f"Функция {name}(")
    end = module_text.index("КонецФункции", start)
    return module_text[start:end]


class GuestForm11Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.form_text = FORM_PATH.read_text(encoding="utf-8-sig")
        cls.module = MODULE_PATH.read_text(encoding="utf-8-sig")
        cls.ui_design = UI_DESIGN_PATH.read_text(encoding="utf-8")
        guest_start = cls.module.index("#Область ГостевойБлок11")
        guest_end = cls.module.index("#КонецОбласти", guest_start)
        cls.guest = cls.module[guest_start:guest_end]

    def test_form_xml_is_well_formed_and_guest_ids_are_new(self) -> None:
        ET.parse(FORM_PATH)
        head = self.form_text.split("<attributes>")[0]
        ids = dict()
        for name, element_id in re.findall(
            r"<name>([^<]+)</name>\s*<id>(\d+)</id>", head
        ):
            ids.setdefault(element_id, []).append(name)
        guest_ids = [i for n, i in re.findall(
            r"<name>([^<]+)</name>\s*<id>(\d+)</id>", head) if n in GUEST_ELEMENTS]
        self.assertEqual(len(guest_ids), len(GUEST_ELEMENTS))
        self.assertEqual(len(set(guest_ids)), len(guest_ids),
                         "guest element ids must be unique")
        for guest_id in guest_ids:
            self.assertGreaterEqual(int(guest_id), 9100)

    def test_guest_elements_exist_once(self) -> None:
        for name in GUEST_ELEMENTS:
            self.assertEqual(
                self.form_text.count(f"<name>{name}</name>"), 1, name)

    def test_guest_commands_wired_to_client_handlers(self) -> None:
        for command in GUEST_COMMANDS:
            self.assertIn(f"<name>{command}</name>", self.form_text)
            self.assertIn(
                f"<name>{command}</name></handler>", self.form_text)
            self.assertRegex(
                self.guest,
                rf"Процедура {re.escape(command)}\(Команда\) Экспорт",
                f"handler {command} must be a client exported handler",
            )

    def test_guest_attributes_declared(self) -> None:
        attrs = re.findall(r"<attributes>\s*<name>([^<]+)</name>",
                           self.form_text)
        for name in GUEST_ATTRIBUTES:
            self.assertIn(name, attrs)

    def test_first_screen_order(self) -> None:
        # M3/M01: командная строка (кнопка состояния + История + Ещё▾),
        # профиль-код и условия — внутри свёрнутой «Ещё», UUID и полный
        # КраткийОтвет — в свёрнутых «Подробностях» после дерева/панели;
        # дерево+панель раньше хода плана/покрытия и старой колонки.
        order = [
            "КнопкаВыполнитьПрогон",
            "КнопкаОткрытьИсториюПрогонов",
            "ГруппаДополнительныеЗамеры",
            "ПолеГостьКодПрофиля",
            "ВкладкиПульта",
            "ГруппаПервыйВход",
            "ПолеПервыйВходЧтоИзмерено",
            "ГруппаГость",
            "ПолеГостьОбщийСтатус",
            "ПолеГостьГлавноеОтклонение",
            "ГруппаМаршрутДвеПанели",
            "ГруппаМаршрутДерево",
            "ДеревоМаршрута",
            "КнопкаМаршрутКГлавномуОтклонению",
            "ГруппаМаршрутПанель",
            "ПолеМаршрутНазваниеУзла",
            "КнопкаМаршрутВыполнитьДействие",
            "КнопкаГостьОткрытьДетали",
            "КнопкаМаршрутСравнить",
            "ПолеМаршрутДетали",
            "ГруппаГостьПодробностиШапки",
            "ПолеГостьИдентификаторПрогона",
            "ПолеГостьКраткийОтвет",
            "ГруппаГостьХодПлана",
            "ГруппаГостьПокрытие",
            "ГруппаВердиктРядомТаблицаПокрытия",
        ]
        positions = [self.form_text.index(f"<name>{n}</name>") for n in order]
        self.assertEqual(positions, sorted(positions), order)
        # «Ещё» свёрнута: код профиля и условия — внутри неё, не на
        # постоянном экране; «Подробности» свёрнуты так же.
        for group in ("ГруппаДополнительныеЗамеры",
                      "ГруппаГостьПодробностиШапки"):
            at = self.form_text.index(f"<name>{group}</name>")
            self.assertIn("<collapsed>true</collapsed>",
                          self.form_text[at:at + 1600], group)
        self.assertLess(
            self.form_text.index("<name>ДеревоМаршрута</name>"),
            self.form_text.index("<name>ПолеГостьИдентификаторПрогона</name>"))
        self.assertLess(
            self.form_text.index("<name>ДеревоМаршрута</name>"),
            self.form_text.index("<name>ПолеГостьКраткийОтвет</name>"))
        # Дерево/панель 45/55 явными ширинами групп.
        tree_at = self.form_text.index("<name>ГруппаМаршрутДерево</name>")
        self.assertIn("<width>45</width>", self.form_text[tree_at:tree_at + 800])
        panel_at = self.form_text.index("<name>ГруппаМаршрутПанель</name>")
        self.assertIn("<width>55</width>", self.form_text[panel_at:panel_at + 800])
        # Колонки дерева — «Операция»/«Состояние».
        self.assertIn("<value>Операция</value>", self.form_text)
        self.assertIn("<value>Состояние</value>", self.form_text)
        self.assertNotIn("<value>Операция и ветви</value>", self.form_text)

    def test_minimal_percent_and_one_verdict_source(self) -> None:
        # Процент: только факт+цель>0 одной единицы; время — «выше/ниже
        # цели», операции — по своей метрике; компакт — со знаком.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        for needle in ("Время выше цели на ", "Время ниже цели на ",
                       "по операциям в секунду", "БюджетФакта > 0",
                       "% времени"):
            self.assertIn(needle, build_body, needle)
        # Один источник главного вывода: старая плашка скрыта в конце
        # ОтобразитьВердикт, покрытие/инженерные не форсятся на экран.
        verdict_body = procedure_body(self.module, "ОтобразитьВердикт")
        for element in ("ПлашкаВердикт", "ВердиктДетали", "ПодсказкаВердикт",
                        "КнопкаПроверитьГипотезуФиксации",
                        "КнопкаОткрытьУзкоеЗвеноОсновная"):
            self.assertIn(
                f"Элементы.{element}.Видимость = Ложь;", verdict_body, element)
        self.assertIn("Элементы.ГруппаПокрытиеПодробно.Видимость = Ложь;",
                      verdict_body)
        self.assertIn("Элементы.ГруппаИнженерныеДетали.Видимость = Ложь;",
                      verdict_body)
        # Статус словами + человеческое имя профиля по фактическим полям.
        self.assertIn('Возврат "Быстрая проверка · один сеанс";', self.guest)
        self.assertIn("МаршрутТекстСтатусаШапки(ОбщийСтатусЗначение,",
                      build_body)

    def test_minimal_history_compare_paths(self) -> None:
        # История — существующий механизм открытия последнего прогона;
        # Сравнить — UI03-подбор по явному списку ID из панели.
        history_body = procedure_body(self.module, "ОткрытьИсториюПрогонов")
        self.assertIn("ОткрытьПоследнийПрогонНаСервере();", history_body)
        server_history = procedure_body(
            self.module, "ОткрытьПоследнийПрогонНаСервере")
        self.assertIn("ПолучитьПоследнийИдентификаторПрогона()", server_history)
        self.assertIn("ЗагрузитьРезультатыПрогонаНаСервере(", server_history)
        cmp_start = self.module.index(
            "Функция ПодготовитьСравнениеВыбраннойМетрикиНаСервере(")
        compare_body = self.module[cmp_start:self.module.index(
            "КонецФункции", cmp_start)]
        self.assertIn("ПодобратьПоСпискуПрогонов(", compare_body)
        self.assertIn("ИсходныйПрогонДляСравнения", compare_body)
        self.assertIn("ПросматриваемыйПрогонДляСравнения", compare_body)
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            self.assertIn("Элементы.КнопкаМаршрутСравнить.Видимость =",
                          body, panel)

    def test_plan_progress_and_coverage_are_separate_areas(self) -> None:
        plan_at = self.form_text.index("<name>ГруппаГостьХодПлана</name>")
        cuts_at = self.form_text.index("<name>ПолеГостьСрезыПлана</name>")
        coverage_group_at = self.form_text.index(
            "<name>ГруппаГостьПокрытие</name>")
        coverage_at = self.form_text.index("<name>ПолеГостьПокрытие</name>")
        self.assertLess(plan_at, cuts_at)
        self.assertLess(cuts_at, coverage_group_at)
        self.assertLess(coverage_group_at, coverage_at)
        # Детали по запросу: профиль/предел/матрица и сравнение/заявка
        # свёрнуты по умолчанию.
        for group in ("ГруппаГостьПодробностиШапки",
                      "ГруппаГостьПрофильПределМатрица",
                      "ГруппаГостьСравнениеЗаявкаЭкспорт"):
            at = self.form_text.index(f"<name>{group}</name>")
            self.assertIn("<collapsed>true</collapsed>",
                          self.form_text[at:at + 1200], group)

    def test_model10_fields_shown_verbatim(self) -> None:
        for field in (
            "КраткийОтвет",
            "Измерения",
            '"Сравнение"',
            "ГраницыПрименимости",
            "ЗаявкаВнешнемуСпециалисту",
            "ОбщийСтатус",
            "СледующаяПроверка",
            "УверенностьЛокализации",
            "СтатусВнешнейГипотезы",
            "Покрытие",
        ):
            self.assertIn(field, self.guest, field)
        self.assertIn("СформироватьЗаключениеИзБлока(", self.guest)
        self.assertIn("ПрочитатьДиагностикуГостяПрогона(", self.guest)
        self.assertIn("ПодготовитьЭкспортЗаключения(", self.guest)

    def test_status_is_text_not_colour(self) -> None:
        # M3: статус шапки — человеческие слова (M1-triage), без жаргона
        # «Статус модели 10»; норма — только при полном покрытии.
        self.assertIn("Причина пока не установлена", self.guest)
        self.assertIn("Нет результата", self.guest)
        self.assertIn("Есть отклонение", self.guest)
        self.assertIn("Неполный результат", self.guest)
        self.assertIn('"СтатусПрогона"', self.guest)
        self.assertNotIn('"Статус модели 10: "', self.guest)
        self.assertNotIn('" · статус прогона: "', self.guest)
        for banned in ("Новый Цвет", "ПалитраСостояния",
                       "УстановитьЦветаВердикта"):
            self.assertNotIn(banned, self.guest, banned)

    def test_each_deviation_is_separate_tree_row(self) -> None:
        # UI04: прежние две текстовые строки (факт и подтверждение,
        # склеенные через СтрСоединить) заменены отдельными строками
        # дерева: каждое отклонение — свой узел со своим состоянием.
        self.assertIn("Для Каждого Узел Из Узлы Цикл", self.guest)
        self.assertIn(
            "МаршрутДобавитьСтрокиУзлов(СтрокаУзла.ПолучитьЭлементы(), ИдентификаторУзла,",
            self.guest)
        self.assertNotIn("СтрСоединить(СтрокиПодтверждения, Символы.ПС)",
                         self.guest)
        self.assertNotIn("СтрСоединить(СтрокиФакта, Символы.ПС)", self.guest)
        self.assertNotIn("ПолеГостьОперацияФактБюджет", self.form_text)
        self.assertNotIn("ПолеГостьПодтверждение", self.form_text)
        self.assertNotIn("ПолеГостьСледующееДействие", self.form_text)

    def test_fast_profile_default_and_heavy_gate(self) -> None:
        init_body = procedure_body(self.guest,
                                   "ИнициализироватьГостевойБлокНаСервере")
        self.assertIn('ГостьКодПрофиля = "guest-fast-single";', init_body)
        change_body = procedure_body(
            self.guest, "ПолеГостьКодПрофиляПриИзменении")
        self.assertIn("Сведения.РежимТяжёлый = Истина", change_body)
        # D2: подтверждение привязано к конкретному коду профиля.
        self.assertIn("ГостьПодтверждённыйКодПрофиля <> КодЗапрошенный",
                      change_body)
        self.assertIn("ГостьПодтверждённыйКодПрофиля = КодЗапрошенный",
                      change_body)
        self.assertIn('ГостьКодПрофиля = "guest-fast-single";', change_body)
        self.assertIn(
            "КнопкаГостьПодтвердитьТяжёлыйПрофиль.Видимость = Истина",
            change_body)
        confirm_body = procedure_body(
            self.guest, "ПодтвердитьГостевойПрофильПослеОтвета")
        # D2: непустота кода раньше установки флага; флаг хранит код.
        self.assertLess(
            confirm_body.index('ПустаяСтрока(СокрЛП(Строка(КодПрофиля)))'),
            confirm_body.index("ГостьПодтвержденаИзолированнаяИБ = Истина"))
        self.assertIn("КодВозвратаДиалога.Да", confirm_body)
        self.assertIn("ГостьПодтверждённыйКодПрофиля = КодПрофиля;",
                      confirm_body)
        # D2: новый запуск снимает подтверждение (хук ВыполнитьПрогон).
        run_body = procedure_body(self.module, "ВыполнитьПрогон")
        self.assertIn("ГостьПодтвержденаИзолированнаяИБ = Ложь;", run_body)
        self.assertIn('ГостьПодтверждённыйКодПрофиля = "";', run_body)
        self.assertIn('ГостьКодПрофиля = "guest-fast-single";', run_body)

    def test_no_heavy_launch_or_network_in_guest_region(self) -> None:
        for banned in (
            "guest-mixed",
            "guest-posting",
            "СформироватьМатрицуВлияния",
            "НайтиГраницуНагрузки",
            "СформироватьПланДиагностики",
            "БенчмаркИсполнительНагрузки",
            "ФоновыеЗадания.Выполнить",
            "ВыполнитьПрогонВФоне",
            "ИзмеритьБазовуюЦенуСерверногоВызова",
            "HTTP",
            "Отправить",
            "ПроанализироватьАдреснуюПаруДляПоказа",
        ):
            self.assertNotIn(banned, self.guest, banned)
        # Профиль читается только чистой проверкой 04.
        self.assertIn("БенчмаркПрофилиНагрузки.ПолучитьПрофиль(", self.guest)
        self.assertIn("БенчмаркПрофилиНагрузки.ПроверитьПрофиль(",
                      self.guest)

    def test_confirmed_limit_wording_is_gated(self) -> None:
        gate_at = self.guest.index('"ГраницаПодтверждена", Ложь) = Истина')
        wording_at = self.guest.index("Подтверждённый предел:")
        self.assertLess(gate_at, wording_at)
        self.assertIn("НижняяГраницаЕслиНеДостигнута", self.guest)
        self.assertIn("Подтверждённого предела нет:", self.guest)

    def test_client_control_requires_srvr_and_never_imitates(self) -> None:
        # D1: гейт дословно по 08 — Доступно, затем явное
        # КлиентскиеВызовыДоступны, затем токен SRVR на границе слова.
        fill_body = procedure_body(
            self.guest, "ЗаполнитьГостьПределМатрицуКлиентКонтрольНаСервере")
        self.assertLess(
            fill_body.index('"Доступно", Ложь) <> Истина'),
            fill_body.index('"КлиентскиеВызовыДоступны", Ложь) <> Истина'))
        self.assertLess(
            fill_body.index('"КлиентскиеВызовыДоступны", Ложь) <> Истина'),
            fill_body.index("БенчмаркВлияниеНагрузок.МаршрутСодержитТокенSRVR(МаршрутВРег)"))
        self.assertNotIn('СтрНайти(ВРег(Маршрут), "SRVR") > 0', self.guest)
        # Simplify: копия гейта убрана, форма зовёт экспорт матрицы 08.
        self.assertNotIn("Функция ГостьМаршрутСодержитТокенSRVR", self.guest)
        self.assertIn("БенчмаркВлияниеНагрузок.МаршрутСодержитТокенSRVR(", self.guest)
        self.assertIn("Клиентский контроль пропущен:", self.guest)
        self.assertIn("Серверная имитация не выполняется", self.guest)

    def test_open_details_preserves_current_run(self) -> None:
        body = procedure_body(self.guest, "ОткрытьГостевыеДетали")
        self.assertNotIn("Очистить", body)
        self.assertIsNone(
            re.search(r"ИдентификаторПрогона\s*=", body),
            "guest navigation must not reassign the current run id")
        self.assertIn("ПрименитьФильтрРезультатов(Неопределено);", body)
        self.assertIn("Элементы.СтраницаПроверки", body)
        self.assertIn('СтрРазделить(Участок, " / ")', body)
        # UI07 дефект 3: выбор строки вынесен в общую клиентскую
        # процедуру (кнопка панели и ручной переход на вкладку);
        # тело кнопки только ставит фильтр/страницу и зовёт её.
        self.assertIn("МаршрутВыбратьСтрокуВДеталяхНаКлиенте();", body)
        helper = procedure_body(
            self.module, "МаршрутВыбратьСтрокуВДеталяхНаКлиенте")
        # UI04: маршрут UI02/UI03 даёт плоский код пробы выбранного
        # измерения. Строка выбирается только при однозначном коде;
        # при дубле — фильтр не трогается, объяснение в поле деталей.
        self.assertIn("КодСтроки = СокрЛП(ГостьОперацияДействия);", helper)
        self.assertIn("Если СовпаденияКода = 1 Тогда", helper)
        self.assertIn("Элементы.ТаблицаРезультатов.ТекущаяСтрока =", helper)
        self.assertIn("ИначеЕсли СовпаденияКода > 1 Тогда", helper)
        self.assertIn("не выбрана, показан текущий фильтр", helper)
        self.assertIn("ДеталиВыбраннойПробы = ТекстНеоднозначности;",
                      helper)
        self.assertIn("Элементы.ПолеДеталиВыбраннойПробы.Видимость = Истина;",
                      helper)
        # Гард чужого прогона и запрет сброса фильтра в общей процедуре.
        self.assertIn(
            "МаршрутИдентификаторПрогона <> ИдентификаторПрогона", helper)
        self.assertNotIn("ФильтрЗвена =", helper)
        self.assertNotIn("ПрименитьФильтрРезультатов", helper)

    def test_header_fact_budget_from_filled_measurement_fields(
            self) -> None:
        # UI07 дефект 2 (противоречивая шапка завершённого прогона):
        # факт/бюджет узла берутся из заполненных полей измерения —
        # сначала узла/измерения карты, плоских алиасов и только затем
        # строки результатов того же прогона по коду пробы; карта
        # измерений дополняется нормализованными измерениями UI02
        # (Маршрут.Измерения), на которые ссылаются узлы.
        body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        map_at = body.index(
            'ГостьМассивПоля(Маршрут,\n\t\t"Измерения")')
        self.assertLess(body.index("КартаИзмерений = Новый Соответствие;"),
                        map_at)
        node_field_at = body.index(
            'ГостьПолеСтруктуры(ИзмерениеУзла, "Значение",')
        alias_at = body.index('"ЗначениеМетрики", Неопределено);')
        row_at = body.index("СтрокаРезультатаУзла.ЗначениеМетрики")
        self.assertLess(node_field_at, alias_at)
        self.assertLess(alias_at, row_at)
        for needle in (
            'ГостьПолеСтруктуры(Узел, "Значение", Неопределено)',
            'ГостьПолеСтруктуры(ИзмерениеУзла, "Бюджет",',
            '"ЦелевоеЗначение", Неопределено);',
            '"ЕдиницаИзмерения");',
            "СтрокаРезультатаУзла.ЦелевоеЗначение",
            "СтрокаРезультатаУзла.ЕдиницаИзмерения",
            "СтрокаРезультатаУзла.ЗначениеМетрики > 0",
        ):
            self.assertIn(needle, body, needle)
        # Шапка главного отклонения и панель читают ту же строку
        # дерева: заполненный ФактБюджетТекстом узла.
        self.assertIn("ВыбраннаяСтрока.ФактБюджетТекстом", body)
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            panel_body = procedure_body(self.module, panel)
            self.assertIn("СтрокаУзла.ФактБюджетТекстом", panel_body)
        # Статус шапки: человеческая формулировка от модели 10.
        self.assertIn("МаршрутТекстСтатусаШапки(ОбщийСтатусЗначение,", body)
        self.assertIn('"СтатусПрогона", ""', body)

    def test_package_preview_calls_adapter_and_shows_key(self) -> None:
        # B06: кнопка «Предпросмотр пакета обмена» по клику вызывает
        # серверную подготовку; та зовёт UI03 СформироватьПакет для
        # текущего прогона ровно один раз во всём гостевом регионе
        # (не при открытии/смене ветви), показывает каноническое
        # представление и ключ повторной подачи дословно в том же
        # поле предпросмотра; файл не пишется, старый экспорт заявки
        # не меняется.
        self.assertEqual(
            self.guest.count(
                "БенчмаркСвязиМаршрута.СформироватьПакет("), 1)
        fn_start = self.module.index(
            "Функция ПодготовитьПредпросмотрПакетаНаСервере(")
        server_body = self.module[fn_start:self.module.index(
            "КонецФункции", fn_start)]
        self.assertIn(
            "БенчмаркСвязиМаршрута.ПолучитьИзмеренияПрогона(", server_body)
        self.assertIn(
            "БенчмаркСвязиМаршрута.СформироватьПакет(", server_body)
        self.assertIn("ИдентификаторПрогона);", server_body)
        self.assertIn('"КлючПовторнойПодачиПакета"', server_body)
        # UI03-отказ (Доступно=Ложь): гейт до печати ключа, причина
        # адаптера в результат, доступного предпросмотра нет.
        self.assertIn('ГостьПолеСтруктуры(Пакет, "Доступно", Ложь)', server_body)
        self.assertIn('"пакет недоступен: "', server_body)
        self.assertLess(
            server_body.index('ГостьПолеСтруктуры(Пакет, "Доступно", Ложь)'),
            server_body.index("Ключ повторной подачи пакета:"))
        self.assertIn('"ПубличныйИдентификаторПакета"', server_body)
        self.assertIn("route-package/1", server_body)
        self.assertNotIn(".Записать(", server_body)
        build_body = procedure_body(
            self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertNotIn("СформироватьПакет(", build_body)
        client_body = procedure_body(
            self.module, "ПоказатьПредпросмотрПакетаГостя")
        self.assertIn("ПодготовитьПредпросмотрПакетаНаСервере()",
                      client_body)
        self.assertNotIn("БенчмаркСвязиМаршрута.", client_body)
        self.assertNotIn(".Записать(", client_body)
        # Все исходы — в существующем поле; запись заявки скрыта,
        # пока показан текст пакета.
        self.assertGreaterEqual(
            client_body.count("ГостьПредпросмотрЭкспорта ="), 4)
        self.assertGreaterEqual(
            client_body.count(
                "Элементы.ПолеГостьПредпросмотрЭкспорта.Видимость = Истина"),
            4)
        self.assertGreaterEqual(
            client_body.count(
                "Элементы.КнопкаГостьЗаписатьЭкспорт.Видимость = Ложь"),
            4)
        self.assertIn('"Предпросмотр пакета недоступен: "', client_body)
        self.assertIn('"Предпросмотр пакета не подготовлен: "',
                      client_body)
        # Кнопка и команда wired в Form.form.
        self.assertIn("<name>КнопкаГостьПредпросмотрПакета</name>",
                      self.form_text)
        self.assertIn(
            "Form.Command.ПоказатьПредпросмотрПакетаГостя", self.form_text)
        self.assertIn("Предпросмотр пакета обмена", self.form_text)
        # Старый экспорт заявки не тронут: единственный Записать в
        # регионе по-прежнему в обработчике записи заявки.
        self.assertEqual(self.guest.count(".Записать("), 1)

    def test_application_prints_all_present_model_fields(self) -> None:
        body = procedure_body(self.guest,
                              "ЗаполнитьГостьСравнениеЗаявкуНаСервере")
        for field in ("Факты", "УсловиеПроведения", "ИнтерпретацияИсходов",
                      "ОпровергающееНаблюдение", "КритерийПовторногоЗамера",
                      "КодДоступнойПроверки"):
            self.assertIn(f'"{field}"', body, field)

    def test_plan_stop_shows_reason_and_code(self) -> None:
        body = procedure_body(self.guest, "ЗаполнитьГостьХодПланаНаСервере")
        self.assertIn('"Решение", "")) = "Стоп"', body)
        self.assertIn('"Причина", ""', body)
        self.assertIn('"КодПричиныСтоп"', body)

    def test_run_status_shown_in_coverage_area(self) -> None:
        body = procedure_body(self.guest, "ЗаполнитьГостьПокрытиеНаСервере")
        self.assertIn('"СтатусПрогона"', body)
        self.assertIn('"Статус прогона: "', body)

    def test_export_only_from_sanitized_preview(self) -> None:
        preview_body = procedure_body(
            self.guest, "ПоказатьПредпросмотрЭкспортаГостя")
        self.assertIn("Подготовка.ТекстПредпросмотра", preview_body)
        self.assertNotIn(".Записать(", preview_body)
        write_body = procedure_body(self.guest, "ЗаписатьЭкспортГостя")
        self.assertIn("ПоказатьВопрос", write_body)
        self.assertIn("ГостьПредпросмотрЭкспорта", write_body)
        self.assertNotIn("ПодготовитьЭкспортЗаключения", write_body)
        self.assertEqual(self.guest.count(".Записать("), 1)

    def test_preview_handler_writes_reason_into_field_on_all_failures(
        self,
    ) -> None:
        body = procedure_body(self.guest, "ПоказатьПредпросмотрЭкспортаГостя")
        # Успех: ровно ТекстПредпросмотра модели 10 в поле, поле видимо.
        self.assertIn("ТекстПредпросмотра = Строка(Подготовка.ТекстПредпросмотра)",
                      body)
        self.assertIn("ГостьПредпросмотрЭкспорта = ТекстПредпросмотра;", body)
        # Исключение серверного вызова не глотается молча: причина пишется
        # в реквизит поля и поле показывается, запись файла недоступна.
        exc_at = body.index("Исключение")
        exc_segment = body[exc_at:body.index("КонецПопытки", exc_at)]
        self.assertIn("ГостьПредпросмотрЭкспорта = ТекстОтказа;", exc_segment)
        self.assertIn("ПолеГостьПредпросмотрЭкспорта.Видимость = Истина",
                      exc_segment)
        self.assertIn("КнопкаГостьЗаписатьЭкспорт.Видимость = Ложь",
                      exc_segment)
        # Недоступность подготовки и пустой текст успеха — тоже в поле.
        self.assertIn('"Предпросмотр недоступен: "', body)
        self.assertIn('"Предпросмотр не подготовлен: "', body)
        self.assertIn('"подготовка вернула доступный результат с пустым текстом."',
                      body)
        self.assertGreaterEqual(
            body.count("ГостьПредпросмотрЭкспорта ="), 4)

    def test_record_guard_rejects_reason_text(self) -> None:
        body = procedure_body(self.guest, "ЗаписатьЭкспортГостя")
        self.assertIn('Лев(ТекстЗаписи, 25) = "Предпросмотр недоступен: "',
                      body)
        self.assertIn('Лев(ТекстЗаписи, 29) = "Предпросмотр не подготовлен: "',
                      body)

    def test_real_progress_is_mirrored_additively(self) -> None:
        progress_body = procedure_body(
            self.module, "ОбновитьПрогрессПрогонаНадписи")
        self.assertIn("ТекстПрогрессаОсновногоПлана", progress_body)
        self.assertIn("ПолеГостьПрогрессВыполнения.Заголовок = ТекстПрогресса",
                      progress_body)

    def test_existing_verdict_hooks_are_additive_calls(self) -> None:
        self.assertIn("ОбновитьГостевойБлокНаСервере();", self.module)
        self.assertIn("Элементы.ГруппаГость.Видимость = Ложь;",
                      self.module)
        self.assertIn("ИнициализироватьГостевойБлокНаСервере();",
                      self.module)

    def test_route_tree_uses_value_tree_representation(self) -> None:
        # ValueTree (ДеревоЗначений): FormDataTree ломает импорт XDTO,
        # поэтому тип реквизита дерева возвращён в ValueTree, а доступ
        # к коллекциям строк — только через ПолучитьЭлементы()
        # (МаршрутДерево.ПолучитьЭлементы() / СтрокаУзла.ПолучитьЭлементы()),
        # без .Строки.
        self.assertIn("<name>МаршрутДерево</name>", self.form_text)
        self.assertIn("<types>ValueTree</types>", self.form_text)
        self.assertNotIn("<types>FormDataTree</types>", self.form_text)
        tree_at = self.form_text.index("<name>ДеревоМаршрута</name>")
        tree_chunk = self.form_text[tree_at:tree_at + 4000]
        self.assertIn("<representation>Tree</representation>", tree_chunk)
        self.assertIn("<segments>МаршрутДерево</segments>", tree_chunk)
        self.assertIn("ДеревоМаршрутаПриАктивизацииСтроки", tree_chunk)
        self.assertIn(
            "<segments>МаршрутДерево.Представление</segments>", tree_chunk)
        self.assertIn(
            "<segments>МаршрутДерево.РезультатТекстом</segments>", tree_chunk)

    def test_route_built_through_ui02_ui03_contract_only(self) -> None:
        # contract.md UI00: UI02 СформироватьМаршрут/ПолучитьВетвь, UI03
        # ПолучитьИзмеренияПрогона/СформироватьВходПары059060/
        # НайтиСвязанныйКонтроль. UI06: сырой НайтиПару059060 заменён
        # сборкой входа адаптера (явные ID сторон + токены исхода).
        # Форма не пересоздаёт поиск связей второй реализацией.
        for needle in (
            "БенчмаркМаршрутДиагностики.СформироватьМаршрут(ВходМаршрута)",
            "БенчмаркМаршрутДиагностики.ПолучитьВетвь(Маршрут,",
            "БенчмаркСвязиМаршрута.ПолучитьИзмеренияПрогона(",
            "БенчмаркСвязиМаршрута.СформироватьВходПары059060(",
            "БенчмаркСвязиМаршрута.НайтиСвязанныйКонтроль(",
            'ВходМаршрута.Вставить("Модель10", Модель)',
            'ВходМаршрута.Вставить("Блокguest1", Блок)',
            'ВходМаршрута.Вставить("ИзмеренияМаршрута", ИзмеренияМаршрута)',
            'ВходМаршрута.Вставить("ПарыИз", ПарыИз)',
            'ВходМаршрута.Вставить("ГлавнаяОперацияСводки"',
        ):
            self.assertIn(needle, self.guest, needle)
        self.assertIn("ЗаполнитьМаршрутНаСервере(Модель, Блок);", self.module)
        self.assertNotIn("ЗаполнитьГостьПервыйЭкран", self.module)

    def test_route_unavailable_states_are_explicit(self) -> None:
        for needle in (
            "модуль маршрута UI02 (БенчмаркМаршрутДиагностики) ещё не подключён",
            "адаптер связей UI03 (БенчмаркСвязиМаршрута) ещё не подключён",
            "ПоказатьПанельУзлаМаршрутаНаСервере(Неопределено);",
            "маршрут диагностики не построен",
        ):
            self.assertIn(needle, self.guest, needle)

    def test_branch_switch_launches_nothing(self) -> None:
        body = procedure_body(self.guest,
                              "ДеревоМаршрутаПриАктивизацииСтроки")
        self.assertIn("ПоказатьПанельУзлаМаршрутаНаКлиенте(ТекущиеДанные);",
                      body)
        self.assertIn("МаршрутВыбранныйУзел", self.guest)
        for banned in (
            "СформироватьМаршрут",
            "ПолучитьИзмеренияПрогона",
            "ПроверитьГипотезуФиксации",
            "ВыполнитьПрогон",
            "ВыполнитьПоКоду",
            "НайтиСвязанныйКонтроль",
        ):
            self.assertNotIn(banned, body, banned)

    def test_main_deviation_expanded_by_default_and_return(self) -> None:
        build_body = procedure_body(self.guest, "ЗаполнитьМаршрутНаСервере")
        # T2/Б1: главный узел — канонический ребёнок-операция из
        # ПутиКГлавномуУзлу; слитая группа резолвится в ребёнка по
        # карте исходных ID, панель строится по строке ребёнка.
        self.assertIn(
            "БенчмаркМаршрутДиагностики.ПутьКГлавномуУзлу(Маршрут)",
            build_body)
        self.assertIn("КартаВидимогоПоИсходному", build_body)
        self.assertIn(
            "МаршрутГлавныйУзел = Строка(ВыбраннаяСтрока.ИдентификаторУзла);",
            build_body)
        # D1-fix сохранён по сути: первая строка дерева главным не
        # подставляется (фолбэка [0] больше нет).
        self.assertNotIn("МаршрутДерево.ПолучитьЭлементы()[0]", build_body)
        self.assertIn("ИдентификаторыПредков", build_body)
        # МаршрутДерево — ValueTree: у её строк свойства «Раскрыт» нет
        # (это API FormDataTree-строк); живой дым поколения 483498ec дал
        # на нём «Поле объекта не обнаружено (Раскрыт)». Подъём к предкам
        # разворачивает ветви через элемент дерева формы Развернуть()
        # с идентификатором строки (тот же ПолучитьИдентификатор(), что
        # уже работает рядом для ТекущаяСтрока).
        # Запрет (.Раскрыт у ValueTree-строк сервера) сужен до серверных
        # тел: клиентский защитный рид в обработчике клавиатуры — в Попытка.
        self.assertNotIn(".Раскрыт", build_body)
        self.assertNotIn(
            ".Раскрыт",
            procedure_body(self.module, "МаршрутДобавитьСтрокиУзлов"))
        # T4R2: серверный Развернуть() элемента дерева на клиенте не
        # применяется (живой smoke: ветви остались свёрнуты) — на сервере
        # только ТекущаяСтрока и панель; раскрывает клиентская процедура.
        self.assertNotIn("Элементы.ДеревоМаршрута.Развернуть(", build_body)
        self.assertIn("Элементы.ДеревоМаршрута.ТекущаяСтрока =", build_body)
        expand_body = procedure_body(
            self.module, "МаршрутРаскрытьГлавныйУзелНаКлиенте")
        self.assertIn("Элементы.ДеревоМаршрута.Развернуть(", expand_body)
        self.assertIn("ТекущаяСтрокаДерева.ПолучитьИдентификатор()",
                      expand_body)
        # Родитель-фикс (живой smoke 589adde9, шаг «К главному»):
        # у ValueTree-строк свойства Родитель нет («Поле объекта не
        # обнаружено (Родитель)») — подъём методом ПолучитьРодителя().
        self.assertNotIn("ТекущаяСтрокаДерева.Родитель", self.module)
        self.assertIn(
            "ТекущаяСтрокаДерева = ТекущаяСтрокаДерева.ПолучитьРодителя();",
            expand_body)
        return_body = procedure_body(self.guest,
                                     "ВернутьсяКГлавномуОтклонению")
        self.assertIn("Элементы.ДеревоМаршрута.Развернуть(", return_body)
        self.assertIn("ТекущаяСтрокаДерева.ПолучитьИдентификатор()",
                      return_body)
        self.assertIn(
            "ТекущаяСтрокаДерева = ТекущаяСтрокаДерева.ПолучитьРодителя();",
            return_body)
        self.assertNotIn("ТекущаяСтрокаДерева.Родитель;", return_body)
        self.assertIn("МаршрутНайтиСтрокуПоИдентификатору(", return_body)
        self.assertIn("ПоказатьПанельУзлаМаршрутаНаКлиенте(СтрокаГлавного);",
                      return_body)
        # D1 (ревью triage): главное — только операция сводки. Первое
        # отклонение главным не продвигается: фолбэка на Держатель.*Отклонения
        # нет, кнопка возврата зависит от НайденГлавныйУзел, а при отсутствии
        # узла сводной операции шапка показывает сводку с ограничением.
        self.assertIn("НайденГлавныйУзел", build_body)
        self.assertIn("Главное отклонение по сводке: ", build_body)
        self.assertIn("узел главного отклонения не найден", build_body)
        self.assertIn("Элементы.КнопкаМаршрутКГлавномуОтклонению.Видимость = "
                      "НайденГлавныйУзел;", build_body)
        self.assertNotIn("ИдентификаторОтклонения", self.guest)
        self.assertNotIn("СтрокаОтклонения", self.guest)
        self.assertNotIn(
            "МаршрутГлавныйУзел = Держатель.ИдентификаторОтклонения",
            self.guest)
        for banned in ("ВыполнитьПрогон", "ПроверитьГипотезуФиксации",
                       "СформироватьМаршрут"):
            self.assertNotIn(banned, return_body, banned)

    def test_new_run_resets_route_state(self) -> None:
        run_body = procedure_body(self.module, "ВыполнитьПрогон")
        self.assertIn("МаршрутДерево.ПолучитьЭлементы().Очистить();", run_body)
        self.assertIn('МаршрутВыбранныйУзел = "";', run_body)
        self.assertIn('МаршрутГлавныйУзел = "";', run_body)
        self.assertIn('МаршрутИдентификаторПрогона = "";', run_body)
        # U2: новый запуск — каталог-план быстрого профиля вместо
        # голого сброса (фолбэк-очистка при сбое серверного вызова
        # каталога запуск не блокирует).
        self.assertIn(
            "ПостроитьДеревоКаталогаНаСервере(ГостьКодПрофиля);",
            run_body)

    def test_first_entry_shows_measurements_scale_and_conditions(self) -> None:
        init_body = procedure_body(self.guest,
                                   "ИнициализироватьГостевойБлокНаСервере")
        self.assertIn("ПолеПервыйВходЧтоИзмерено.Заголовок", init_body)
        self.assertIn("семь основных операций", init_body)
        self.assertIn("Масштаб нагрузки: ", init_body)
        self.assertIn("МасштабНагрузки", init_body)
        self.assertIn("Не запускалось", init_body)
        # U2: ГруппаПервыйВход больше не постоянный первый экран при
        # нуле результатов — её тексты по-прежнему заполняются выше,
        # но группа скрыта, а пустой вход показывает каталог с
        # существующей стартовой командой в шапке. Непустая ветка
        # инициализации прежний сброс маршрута сохраняет.
        self.assertNotIn("Элементы.ГруппаПервыйВход.Видимость = Истина;",
                         self.module)
        self.assertIn("Элементы.ГруппаПервыйВход.Видимость = Ложь;",
                      self.module)
        self.assertIn("ПостроитьДеревоКаталогаНаСервере(", init_body)
        self.assertIn("МаршрутДерево.ПолучитьЭлементы().Очистить();",
                      init_body)

    def test_human_state_texts_cover_contract_codes(self) -> None:
        for code, text in (
            ('"ВБюджете"', '"В бюджете"'),
            ('"НеЗапускалось"', '"Не запускалось"'),
            ('"Предложено"', '"Предложено"'),
            ('"Недоступно"', '"Недоступно"'),
            ('"Прервано"', '"Прервано"'),
            ('"Измерено"', '"Измерено"'),
            ('"Отклонение"', '"Отклонение"'),
        ):
            self.assertIn(code, self.guest, code)
            self.assertIn(text, self.guest, text)
        # D4: пустой код состояния — «Состояние не указано», а не
        # «Не запускалось» (последнее UI02 передаёт явным кодом).
        self.assertIn('"Состояние не указано"', self.guest)

    def test_panel_tx_action_guarded_by_worst_tx_code(self) -> None:
        body = procedure_body(self.guest, "ВыполнитьДействиеВыбраннойВетви")
        guard_at = body.index("НайтиКодОтклоненияФиксации()")
        compare_at = body.index("КодПробы <> КодДоступногоОтклонения")
        launch_at = body.index("ПроверитьГипотезуФиксации(Команда);")
        self.assertLess(guard_at, compare_at)
        self.assertLess(compare_at, launch_at)
        self.assertIn('ТекущиеДанные.ТипДействия <> "ПараTX"', body)

    def test_panel_action_button_only_for_tx_pair_ui06(self) -> None:
        # D2 (ревью triage) + UI06: кнопка действия видна только для
        # ПараTX; прочие действия — текст-инструкция на панели, а
        # запуск TX-пары дополнительно проходит серверный гард.
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            self.assertIn('СтрокаУзла.ТипДействия = "ПараTX"', body, panel)
            self.assertIn("UI06", body, panel)
            self.assertNotIn("До UI05/UI06", body, panel)
            # D1 (ревью comparison): видимость и доступность кнопки —
            # одна конъюнкция ДействиеДоступно И ПараTX в обеих копиях
            # панели; иначе после сброса новым прогоном (A06 same-session)
            # кнопка остаётся серой навсегда.
            self.assertIn(
                "ДействиеВидимо = (СтрокаУзла.ДействиеДоступно = Истина)",
                body, panel)
            self.assertIn(
                "Элементы.КнопкаМаршрутВыполнитьДействие.Видимость = "
                "ДействиеВидимо;", body, panel)
            self.assertIn(
                "Элементы.КнопкаМаршрутВыполнитьДействие.Доступность = "
                "ДействиеВидимо;", body, panel)
        self.assertNotIn(
            'СтрокаУзла.ТипДействия <> "НетДействия"', self.guest)

    def test_branch_details_include_addressee_and_expected_outcomes(
        self,
    ) -> None:
        # D3 (ревью triage): адресат, код исполнителя и ожидаемые исходы
        # берутся структурно из Итог/Действие ветви UI02; для внешней
        # проверки отсутствие адресата — ограничение, а не пустой успех.
        fn_start = self.guest.index("Функция МаршрутТекстыВетви(")
        body = self.guest[fn_start:self.guest.index("КонецФункции",
                                                     fn_start)]
        for needle in (
            '"Адресат"',
            "Адресат внешней проверки: ",
            '"КодИсполнителя"',
            '"ОжидаемыеИсходы"',
            '"КодИсхода"',
            '"ВлияниеНаВывод"',
            '"ВидУзла") = "ВнешняяПроверка"',
            "Адресат внешней проверки не указан",
            "Недостающее свидетельство:",
        ):
            self.assertIn(needle, body, needle)

    def test_pary_iz_built_by_links_adapter_with_sides_in_map(self) -> None:
        # UI06 главный риск load: ПарыИз собирает адаптер UI03, а не
        # сырой результат раннера; triage-стороны прикладываются в
        # ИзмеренияМаршрута до входа UI02 (стороны разрешаются только
        # через карту источника: МаршрутДиагностики 63-72,94).
        body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn(
            "БенчмаркСвязиМаршрута.СформироватьВходПары059060(", body)
        self.assertNotIn("НайтиПару059060(", body)
        self.assertIn('"ПараИзЭлемент"', body)
        self.assertIn('"ИзмеренияСторон"', body)
        self.assertIn("ИзмеренияМаршрута.Добавить(СторонаПары05);", body)
        self.assertIn('ВходМаршрута.Вставить("ПарыИз", ПарыИз)', body)
        adapter_at = body.index("СформироватьВходПары059060(")
        sides_at = body.index("ИзмеренияМаршрута.Добавить(СторонаПары05);")
        entry_at = body.index('ВходМаршрута.Вставить("ПарыИз", ПарыИз)')
        self.assertLess(adapter_at, sides_at)
        self.assertLess(sides_at, entry_at)

    def test_tx_guard_before_launch_and_already_done_is_saved(self) -> None:
        # UI06: гард раннера для выбранной ветви — между проверкой
        # худшего TX-кода и запуском; ПараУжеВыполнена показывается
        # сохранённым результатом с диагностическим ID, второй
        # контроль не запускается; кнопка на время вызовов недоступна.
        body = procedure_body(self.guest, "ВыполнитьДействиеВыбраннойВетви")
        disable_at = body.index(
            "Элементы.КнопкаМаршрутВыполнитьДействие.Доступность = Ложь;")
        worst_at = body.index("НайтиКодОтклоненияФиксации()")
        guard_at = body.index("ПроверитьДоступностьПарыФиксацииНаСервере(")
        launch_at = body.index("ПроверитьГипотезуФиксации(Команда);")
        # D3: дизейбл — до первого серверного вызова и до гарда.
        self.assertLess(disable_at, worst_at)
        self.assertLess(worst_at, guard_at)
        self.assertLess(guard_at, launch_at)
        # D3: показ результата после запуска — под Попытка.
        self.assertIn("Попытка", body[guard_at:launch_at + 30])
        self.assertGreater(
            body.index("КонецПопытки", launch_at), launch_at)
        self.assertGreaterEqual(
            body.count(
                "Элементы.КнопкаМаршрутВыполнитьДействие.Доступность = Истина;"),
            4)
        self.assertIn("ГардПары.ПараУжеВыполнена = Истина", body)
        self.assertIn("сохранённый диагностический прогон", body)
        self.assertIn("второй контроль не создаётся", body)
        # D2: сверка источника — ID исходного прогона гарда против
        # текущего; тавтологичного сравнения кодов больше нет.
        self.assertIn(
            'ГардПары.Свойство("ИдентификаторИсходногоПрогона"', body)
        self.assertIn("не совпадает с текущим прогоном", body)
        self.assertNotIn("ГардПары.КодИсходнойПробы", body)
        self.assertIn(
            "ОтобразитьРезультатПроверкиГипотезы(СохранённаяПара)", body)
        self.assertIn("ПолучитьАдреснуюПаруНаСервере(", body)
        wrapper_start = self.module.index(
            "Функция ПроверитьДоступностьПарыФиксацииНаСервере(")
        wrapper = self.module[wrapper_start:self.module.index(
            "КонецФункции", wrapper_start)]
        self.assertIn(
            "БенчмаркРаннер.ПроверитьДоступностьАдреснойПарыФиксации(",
            wrapper)

    def test_transitions_without_server_calls_and_branch_restore(
            self) -> None:
        # UI06 переходы: смена ветви/возврат к главному/детали/восстановление
        # после «Проверок» — только локальные данные формы; серверных
        # вызовов, пересборки маршрута и перечитывания истории нет.
        banned = (
            "НаСервере(",
            "СформироватьМаршрут",
            "ПолучитьИзмеренияПрогона",
            "ЗаполнитьМаршрут",
            "ОбновитьГостевойБлок",
            "СформироватьВходПары059060",
            "НайтиПару059060",
        )
        for proc in (
            "ДеревоМаршрутаПриАктивизацииСтроки",
            "ВернутьсяКГлавномуОтклонению",
            "ОткрытьГостевыеДетали",
            "МаршрутВосстановитьВыбраннуюВетвьНаКлиенте",
            "МаршрутВыбратьСтрокуВДеталяхНаКлиенте",
            "ВкладкиПультаПриСменеСтраницы",
        ):
            body = procedure_body(self.module, proc)
            for needle in banned:
                self.assertNotIn(needle, body, f"{proc}: {needle}")
        restore = procedure_body(
            self.module, "МаршрутВосстановитьВыбраннуюВетвьНаКлиенте")
        self.assertIn("МаршрутВыбранныйУзел", restore)
        self.assertIn("МаршрутНайтиСтрокуПоИдентификатору(", restore)
        self.assertIn("МаршрутДерево.ПолучитьЭлементы()", restore)
        self.assertIn("ПоказатьПанельУзлаМаршрутаНаКлиенте(", restore)
        self.assertIn("МаршрутИдентификаторПрогона <> ИдентификаторПрогона",
                      restore)
        # Родитель-фикс: подъём в восстановлении — тоже
        # ПолучитьРодителя(), свойства Родитель у ValueTree-строк нет.
        self.assertIn(
            "ТекущаяСтрокаДерева = ТекущаяСтрокаДерева.ПолучитьРодителя();",
            restore)
        self.assertNotIn("ТекущаяСтрокаДерева.Родитель;", restore)
        page_body = procedure_body(
            self.module, "ВкладкиПультаПриСменеСтраницы")
        self.assertIn("СтраницаДиагноз", page_body)
        self.assertIn(
            "МаршрутВосстановитьВыбраннуюВетвьНаКлиенте();", page_body)
        # UI07 дефект 3: ручной переход на «Детали проверок» применяет
        # тот же выбор строки по коду выбранной ветви, без серверных
        # вызовов и без сброса фильтра; возврат на «Диагноз» выше не
        # тронут.
        self.assertIn("СтраницаПроверки", page_body)
        self.assertIn("МаршрутВыбратьСтрокуВДеталяхНаКлиенте();",
                      page_body)
        self.assertIn("ВкладкиПультаПриСменеСтраницы", self.form_text)
        self.assertIn("<event>OnCurrentPageChange</event>", self.form_text)
        back = procedure_body(self.module, "ВернутьсяКГлавномуОтклонению")
        self.assertIn(
            "ТекущийЭлемент = Элементы.КнопкаМаршрутКГлавномуОтклонению;",
            back)

    def test_new_context_resets_branch_action(self) -> None:
        # UI06: новый прогон/стоп/потеря связи исключают действие
        # прежней ветви из доступности с явной причиной (не старое действие).
        helper = procedure_body(
            self.module, "СброситьДействиеВыбраннойВетвиНаКлиенте")
        self.assertIn('ГостьОперацияДействия = "";', helper)
        self.assertIn('ГостьУчастокДействия = "";', helper)
        self.assertIn(
            "Элементы.КнопкаМаршрутВыполнитьДействие.Видимость = Ложь;",
            helper)
        self.assertIn("Действие ветви недоступно: ", helper)
        for proc in (
            "ВыполнитьПрогон",
            "ВыполнитьПрогонСинхронно",
            "ОстановитьПрогонПослеОтвета",
            "ПоказатьНеподтвержденноеСостояниеПрогона",
        ):
            body = procedure_body(self.module, proc)
            self.assertIn(
                "СброситьДействиеВыбраннойВетвиНаКлиенте(", body, proc)
        lock = procedure_body(
            self.module, "ЗаблокироватьДействияПокаСостояниеНеПодтверждено")
        self.assertIn('ГостьОперацияДействия = "";', lock)
        self.assertIn(
            "Элементы.КнопкаМаршрутВыполнитьДействие.Видимость = Ложь;",
            lock)
        self.assertIn("Действие ветви недоступно: ", lock)
        # Существующие блокировки не ослаблены: неподтверждённое
        # состояние по-прежнему блокирует повторный запуск.
        run_body = procedure_body(self.module, "ВыполнитьПрогон")
        self.assertIn("СостояниеПрогонаНеПодтверждено Тогда", run_body)
        self.assertIn("повторный запуск заблокирован", run_body)

    def test_panel_shows_factual_pair_result_after_completion(
            self) -> None:
        # UI06 итог: после завершённой пары панель ветви показывает
        # фактический результат (состояние ветви UI02 + эффект
        # до/после сторон) вместо предложения; то же — из результата
        # только что измеренной пары в том же сеансе.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn("Фактический результат сохранённой пары 059/060",
                      build_body)
        self.assertIn("До (одиночная фиксация)", build_body)
        self.assertIn("После (пакетная фиксация)", build_body)
        self.assertIn("ТекстыВетви.СостояниеВетви", build_body)
        self.assertIn("ДоступноУзла = Ложь;", build_body)
        # D4: фактический итог — только при пригодном результате
        # элемента (Состояние=Измерено и обе стороны числовые);
        # иначе ограничение без «Фактический результат». Единица
        # пакетной стороны не приписывается молча: пустая — одна
        # строка ограничения в деталях.
        self.assertIn("ПригоднаДляИтогаПары", build_body)
        self.assertIn(
            'МаршрутТекстПоля(ПараЭлементДляФормы, "Состояние") '
            '= "Измерено"', build_body)
        self.assertIn(
            'ТипЗнч(ЗначениеSingleПары) = Тип("Число")', build_body)
        self.assertIn(
            'ТипЗнч(ЗначениеBatchПары) = Тип("Число")', build_body)
        self.assertIn(
            "сохранён, результат не измерен или непригоден",
            build_body)
        self.assertIn("единица пакетной стороны", build_body)
        self.assertIn("не передана адаптером", build_body)
        fn_start = self.module.index("Функция МаршрутТекстыВетви(")
        fn_body = self.module[fn_start:self.module.index(
            "КонецФункции", fn_start)]
        self.assertIn('Результат.Вставить("СостояниеВетви", "");', fn_body)
        self.assertIn("Результат.СостояниеВетви = СостояниеВетвиТекст;",
                      fn_body)
        shown = procedure_body(
            self.module, "ОтобразитьРезультатПроверкиГипотезы")
        self.assertIn("Фактический результат сохранённой пары 059/060",
                      shown)
        self.assertIn(
            "Элементы.КнопкаМаршрутВыполнитьДействие."
            "Видимость = Ложь;", shown)

    def test_route_tree_cleared_via_get_elements_only(self) -> None:
        # ValueTree: у корня дерева нет метода Очистить(), а доступ к
        # коллекции строк — только ПолучитьЭлементы(). Сброс — через
        # МаршрутДерево.ПолучитьЭлементы().Очистить(); прямых обращений
        # МаршрутДерево.<метод> вне ПолучитьЭлементы()/.Строки в форме
        # быть не должно (аудит: ПолучитьЭлементы().Количество() и
        # ПолучитьЭлементы()[0] — методы коллекции). .Строки запрещён:
        # FormDataTree-свойство ломало импорт XDTO.
        self.assertNotIn("МаршрутДерево.Очистить", self.module)
        self.assertNotIn(".Строки", self.module)
        self.assertGreaterEqual(
            self.module.count("МаршрутДерево.ПолучитьЭлементы().Очистить();"), 5)
        self.assertEqual(
            self.module.count("СтрокаУзла.ПолучитьЭлементы()"), 2)
        self.assertIsNone(
            re.search(r"МаршрутДерево\.(?!ПолучитьЭлементы)", self.module),
            "direct ValueTree method calls bypassing ПолучитьЭлементы()")
        self.assertNotIn("МаршрутДерево.Количество", self.module)

    def test_visible_tree_without_route_root_sections_first(self) -> None:
        # T2/V01 + T1: route-root только технический в данных; видимые
        # строки верхнего уровня — дети корня в порядке Маршрут.Участки,
        # «Прочие наблюдения» — только при фактах под ними.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn('СкрытыеУзлы.Вставить("route-root", Истина)', build_body)
        self.assertIn('ГостьМассивПоля(Маршрут, "Участки")', build_body)
        self.assertIn('"node-section-" + КодУчастка', build_body)
        self.assertIn("ЕстьДетиПрочихНаблюдений", build_body)
        self.assertIn('"node-other-observations"', build_body)
        # Старт рекурсии по-прежнему от видимого корня "" дерева формы,
        # но route-root как строка в него не попадает (скрыта выше).
        self.assertIn(
            "МаршрутДобавитьСтрокиУзлов(МаршрутДерево.ПолучитьЭлементы(), \"\", КартаДетей,",
            build_body)

    def test_merged_row_canonical_id_is_child_operation_b1(self) -> None:
        # Б1 (ревью probes по T1): канонический ID слитой строки — ребёнок
        # (.operation), не родитель-группа. Группа-слияние скрыта, её
        # обратный резолв и резолв главного — в ребёнка по массиву
        # ИдентификаторыИсходныхУзлов; панель по ID родителя не строится.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn("КаноническийРебёнок =", build_body)
        self.assertIn('Прав(ДанныеРебёнкаПары.ИдентификаторУзла, 10)', build_body)
        self.assertIn('= ".operation" Тогда', build_body)
        self.assertIn("ПризнакСлиянияУзла", build_body)
        self.assertIn("ИдентификаторыИсходныхУзлов", build_body)
        self.assertIn(
            "КартаВидимогоПоИсходному.Вставить(\n\t\t\t\tДанныеГруппы.ИдентификаторУзла, КаноническийРебёнок);",
            build_body)
        # Выбор главного и панель — по видимому ID ребёнка.
        self.assertIn("ВидимыйИдентификаторГлавного", build_body)
        self.assertIn(
            "МаршрутНайтиСтрокуДереваНаСервере(\n\t\t\tМаршрутДерево.ПолучитьЭлементы(), ВидимыйИдентификаторГлавного);",
            build_body)
        self.assertIn("ПоказатьПанельУзлаМаршрутаНаСервере(ВыбраннаяСтрока);",
                      build_body)
        # Родитель-группа остаётся в предках данных главной операции:
        # поле T1 кладётся в данные строки, а клиентский подъём идёт по
        # видимым предкам (ПолучитьРодителя) в процедуре раскрытия.
        self.assertIn('Данные.Вставить("ИдентификаторыПредков",', build_body)
        expand_body = procedure_body(
            self.module, "МаршрутРаскрытьГлавныйУзелНаКлиенте")
        self.assertIn("ТекущаяСтрокаДерева.ПолучитьРодителя()", expand_body)
        # Прочие дети скрытой группы — под каноническим ребёнком.
        self.assertIn("КаноническийРодитель", build_body)
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            self.assertIn(
                "МаршрутВыбранныйУзел = Строка(СтрокаУзла.ИдентификаторУзла);",
                body, panel)

    def test_client_expands_main_path_on_open_t4r2(self) -> None:
        # T4R2-фикс: раскрытие пути главного — на клиенте после
        # серверного построения маршрута. Серверный Развернуть() на
        # клиенте не применяется; выбор группы-предка скрытым листом
        # больше не воспроизводится. Фолбэк — только операция.
        self.assertIn(
            "&НаКлиенте\nПроцедура МаршрутРаскрытьГлавныйУзелНаКлиенте()",
            self.module)
        body = procedure_body(self.module,
                              "МаршрутРаскрытьГлавныйУзелНаКлиенте")
        # Поиск канонического листа существующим клиентским путём.
        self.assertIn("МаршрутНайтиСтрокуПоИдентификатору(", body)
        self.assertIn("МаршрутДерево.ПолучитьЭлементы()", body)
        self.assertIn("МаршрутГлавныйУзел", body)
        # Обратный порядок: сначала лист в свёрнутом дереве, затем
        # строгие предки, затем колонка и панель (idle удалён, T4R10).
        leaf_at = body.index("СтрокаВыбора.ПолучитьИдентификатор()")
        expand_at = body.index("Элементы.ДеревоМаршрута.Развернуть(")
        climb_at = body.index(
            "ТекущаяСтрокаДерева = ТекущаяСтрокаДерева.ПолучитьРодителя();")
        panel_at = body.index(
            "ПоказатьПанельУзлаМаршрутаНаКлиенте(СтрокаВыбора);")
        self.assertLess(leaf_at, expand_at)
        self.assertLess(expand_at, climb_at)
        self.assertLess(climb_at, panel_at)
        # D1: нет главного — ничего не выбираем; группа листом не становится.
        self.assertIn("Если СтрокаГлавногоУзла.ЭтоГруппа = Истина Тогда", body)
        self.assertLess(body.index("Если СтрокаГлавногоУзла.ЭтоГруппа = Истина Тогда"),
                        expand_at)
        # T4R3: главный узел данных может быть повторением (...repN);
        # канонический выбор — предок-операция .operation (колонки
        # категории у строк нет — суффикс видимого ID), раскрываются
        # только строгие предки операции, сама операция не раскрывается.
        self.assertIn('Прав(Строка(СтрокаВыбора.ИдентификаторУзла), 10)', body)
        self.assertIn('= ".operation");', body)
        self.assertIn("СтрокаВыбора.ПолучитьРодителя()", body)
        self.assertLess(
            body.index("ТекущаяСтрокаДерева = СтрокаВыбора.ПолучитьРодителя();"),
            body.index("Элементы.ДеревоМаршрута.Развернуть("))
        # Автовыбор открытия фокус дереву не передаёт: ни одного
        # ТекущийЭлемент в процедуре раскрытия (восстановление после
        # деталей фокус на дерево сохраняет отдельно, UI06).
        self.assertNotIn("ТекущийЭлемент =", body)
        restore_body = procedure_body(
            self.module, "МаршрутВосстановитьВыбраннуюВетвьНаКлиенте")
        self.assertIn("ТекущийЭлемент = Элементы.ДеревоМаршрута;", restore_body)
        # Сервер канонизирует выбранную строку тем же подъёмом до .operation.
        self.assertIn('НайденаОперацияКаноническая = (Прав(Строка(',
                      procedure_body(self.module, "ЗаполнитьМаршрутНаСервере"))
        # H01: двухшага первой строки в автовыборе больше нет; idle-
        # механизма, флага и меток диагностики нет вовсе (T4R10).
        self.assertNotIn("ПерваяСтрокаДерева", body)
        self.assertNotIn("МаршрутОтложенныйВыборЛистаНаКлиенте", self.module)
        self.assertNotIn("МаршрутВыборЛистаОтложен", self.module)
        self.assertNotIn("МаршрутВыборЛистаОтложен", self.form_text)
        self.assertNotIn("[idle-", self.module)
        self.assertNotIn("УДАЛИТЬ ПОСЛЕ ДИАГНОСТИКИ", self.module)
        # Восстановление после деталей двухшаг сохраняет как есть
        # (выбор восстановленной строки там же, фокус не трогаем).
        restore_body2 = procedure_body(
            self.module, "МаршрутВосстановитьВыбраннуюВетвьНаКлиенте")
        self.assertLess(
            restore_body2.index("ПерваяСтрокаДерева.ПолучитьИдентификатор()"),
            restore_body2.index(
                "СтрокаВосстановления.ПолучитьИдентификатор()"))
        self.assertNotIn("ПодключитьОбработчикОжидания", restore_body2)
        # Возврат к главному: лист -> строгие предки, без idle и двухшага.
        return_body2 = procedure_body(
            self.module, "ВернутьсяКГлавномуОтклонению")
        self.assertLess(
            return_body2.index("СтрокаГлавного.ПолучитьИдентификатор()"),
            return_body2.index("Элементы.ДеревоМаршрута.Развернуть("))
        self.assertIn(
            "ТекущаяСтрокаДерева = СтрокаГлавного.ПолучитьРодителя();",
            return_body2)
        self.assertNotIn("МаршрутОтложенныйВыборЛистаНаКлиенте", return_body2)
        self.assertNotIn("ПерваяСтрокаДерева", return_body2)
        # D1 (T5): сначала наверх, затем раскрытие, в конце прохода —
        # компенсация обратно наверх; явный текущий элемент — шапка.
        self.assertIn(
            "&НаКлиенте\nПроцедура МаршрутУстановитьВерхФормыНаКлиенте()",
            self.module)
        top_body = procedure_body(
            self.module, "МаршрутУстановитьВерхФормыНаКлиенте")
        self.assertIn("Элементы.ПолеГостьОбщийСтатус", top_body)
        self.assertIn("ТекущийЭлемент =", top_body)
        self.assertIn("Попытка", top_body)
        self.assertEqual(body.count("МаршрутУстановитьВерхФормыНаКлиенте();"), 2)
        self.assertLess(body.index("МаршрутУстановитьВерхФормыНаКлиенте();"),
                        expand_at)
        self.assertGreater(
            body.rindex("МаршрутУстановитьВерхФормыНаКлиенте();"), panel_at)
        # ПриОткрытии фокус больше не уводит кнопками вердикта вниз.
        open_body = procedure_body(self.module, "ПриОткрытии")
        self.assertNotIn(
            "ТекущийЭлемент = Элементы.КнопкаОткрытьУзкоеЗвеноОсновная;",
            open_body)
        self.assertNotIn(
            "ТекущийЭлемент = Элементы.КнопкаПроверитьГипотезуФиксации;",
            open_body)
        self.assertLess(
            open_body.index("МаршрутРаскрытьГлавныйУзелНаКлиенте();"),
            open_body.index("МаршрутУстановитьВерхФормыНаКлиенте();"))
        # D3: фокус дерева — на колонке операций после программного
        # выбора (автовыбор, возврат к главному); восстановление после
        # деталей колонку ставит и фокус на дерево сохраняет (UI06).
        self.assertIn(
            "Элементы.ДеревоМаршрута.ТекущаяКолонка =\n\t\t\tЭлементы.МаршрутПредставление;",
            body)
        for proc in ("МаршрутВосстановитьВыбраннуюВетвьНаКлиенте",
                     "ВернутьсяКГлавномуОтклонению"):
            proc_body = procedure_body(self.module, proc)
            self.assertIn(
                "Элементы.ДеревоМаршрута.ТекущаяКолонка =", proc_body, proc)
            self.assertIn("Элементы.МаршрутПредставление;", proc_body, proc)
        # Ошибка раскрытия — явное ограничение в панель, не модал и не падение.
        self.assertIn("Попытка", body)
        self.assertIn("Ограничение раскрытия дерева на клиенте: ", body)
        self.assertNotIn("ВывестиСообщениеПользователю", body)
        self.assertNotIn("НаСервере(", body)
        # Вызовы из клиентских точек после серверного обновления сводки
        # (ПриОткрытии и остальные клиентские пути обновления маршрута).
        self.assertGreaterEqual(
            self.module.count("МаршрутРаскрытьГлавныйУзелНаКлиенте();"), 6)
        open_body = procedure_body(self.module, "ПриОткрытии")
        # U2: первый вызов раскрытия в ПриОткрытии — каталоговый
        # (пустой ID); завершённый путь остаётся лист→предки после
        # серверного обновления сводки (rindex — именно он).
        self.assertLess(
            open_body.index("ОбновитьСводкуПоРезультатамНаСервере();"),
            open_body.rindex("МаршрутРаскрытьГлавныйУзелНаКлиенте();"))
        # Сервер главного больше не «раскрывает» и не выбирает группу:
        # фолбэк Держателя — только узел операции с признаком главного.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertNotIn("Элементы.ДеревоМаршрута.Развернуть(", build_body)
        add_body = procedure_body(self.module, "МаршрутДобавитьСтрокиУзлов")
        self.assertIn('Данные.ВидУзла = "Операция"', add_body)
        self.assertIn("Держатель.СтрокаГлавного.ЭтоГруппа <> Истина",
                      build_body)

    def test_completeness_shown_with_state_and_group_summary(self) -> None:
        # T1 ПолнотаГруппы + уникальные счётчики — вместе с состоянием
        # узла в строке дерева и в панели; группа — сводка с проблемными
        # потомками, операция — факт·бюджет.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        for needle in (
            '"ПолнотаГруппы"',
            '"УникальныхИзмеренийВсего"',
            '"УникальныхИзмеренийДоступно"',
            "МаршрутТекстПолнотыГруппы(КодПолнотыУзла,",
            '" · полнота: "',
            "МаршрутСобратьПроблемныеПотомки(",
            '"Проблемные дочерние операции: "',
            '"Полнота группы: "',
        ):
            self.assertIn(needle, build_body, needle)
        self.assertIn("<name>ПолнотаТекстом</name>", self.form_text)
        self.assertIn("<segments>МаршрутДерево.ПолнотаТекстом</segments>",
                      self.form_text)
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            self.assertIn('" · полнота группы: "', body, panel)
            self.assertIn("СтрокаУзла.ПолнотаТекстом", body, panel)
            self.assertIn("СтрокаУзла.СводкаТекстом", body, panel)
            self.assertIn("Элементы.ПолеМаршрутСводкаГруппы.Видимость",
                          body, panel)

    def test_same_reason_unavailable_collapsed_with_counter(self) -> None:
        # Одинаковые причины недоступности соседей — одна строка со
        # счётчиком; перечень свёрнутых — в деталях панели строки.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        for needle in (
            "ПричинаНедоступностиПерваяТекстом",
            '"Недоступно"',
            "Свёрнуто одинаковых недоступностей: ",
            '" · недоступно с той же причиной: "',
            "ПереченьНедоступныхТекстом",
            '"Причины недоступности (уникальных: "',
            '"КоличествоПричинНедоступности"',
            '"ВхожденийПричинНедоступностиВсего"',
        ):
            self.assertIn(needle, build_body, needle)

    def test_panel_no_stubs_hides_empty_fields(self) -> None:
        # V01 п.5: никаких «Вопрос ветви не задан» / «Действие не требуется»
        # рядом с отклонением; пустое поле прячется, смысл результата —
        # одним предложением из состояния, технические основания — в деталях.
        for banned in ("Действие не требуется", "не задано маршрутом",
                       "Вопрос ветви не задан", "Основание выбора не задано",
                       "Действие ветви не задано",
                       "Одно следующее действие не задано"):
            self.assertNotIn(banned, self.guest, banned)
        self.assertIn("Что это значит:", self.module)
        self.assertIn('Данные.Вставить("ОснованиеТекстом",', self.module)
        self.assertIn(
            "МаршрутПредложениеЧтоОзначает(КодСостояния, ЭтоГруппаУзла, ЕдиницаФакта)",
            self.module)
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            for field in ("ПолеМаршрутВопрос", "ПолеМаршрутОснование",
                          "ПолеМаршрутДействие",
                          "ПолеМаршрутСледующееДействие",
                          "ПолеМаршрутДетали", "ПолеМаршрутСводкаГруппы"):
                self.assertIn(f"Элементы.{field}.Видимость =", body,
                              f"{panel}: {field}")

    def test_header_is_compact_status_and_main_only(self) -> None:
        # V01 п.1: в постоянной шапке только статус (1 строка) и главное
        # отклонение; длинные прежние формулировки и концы с пояснениями
        # убраны, полный ответ/ID живут в свёрнутых «Подробностях».
        for banned in (
            "Выбранная ветвь по умолчанию — эта же; смена ветви",
            ". Отклонением не является; смена ветви её не меняет.",
            "Главное отклонение: неизвестно без сохранённого гостевого блока (",
            '"Главное отклонение: маршрут недоступен — "',
        ):
            self.assertNotIn(banned, self.module, banned)
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn('"Главное отклонение: " + ВыбраннаяСтрока.Представление',
                      build_body)
        self.assertIn("ВыбраннаяСтрока.ФактБюджетТекстом", build_body)
        # Полный КраткийОтвет не потерян: пишется в поле «Подробностей».
        self.assertIn("Элементы.ПолеГостьКраткийОтвет.Заголовок =",
                      self.module)
        self.assertIn("Элементы.ПолеГостьИдентификаторПрогона.Заголовок =",
                      self.module)

    def test_kratkiy_otvet_printed_verbatim_from_model10_d2(self) -> None:
        # D2 (T5): дубль «bsl_iteration_mean_ns: 620/640» собирает не
        # форма, а генерация модели 10 из двух выводов сохранённого
        # блока (БенчмаркЗаключение: КраткийОтвет — join по Выводам,
        # ФактСтрокой на каждый вывод). Форма печатает КраткийОтвет
        # дословно одним присвоением и текст не фильтрует.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertEqual(
            build_body.count("Элементы.ПолеГостьКраткийОтвет.Заголовок ="), 1)
        self.assertIn("Элементы.ПолеГостьКраткийОтвет.Заголовок = ?(ПустаяСтрока(",
                      build_body)
        self.assertIn('Строка(ГостьПолеСтруктуры(Модель, "КраткийОтвет", ""))',
                      build_body)
        for banned in ("СтрЗаменить(КраткийОтвет", "СтрРазделить(КраткийОтвет",
                       "УникальныеСтрокиКраткогоОтвета"):
            self.assertNotIn(banned, self.guest, banned)

    def test_tree_no_key_event_hint_kpadd_t4r6(self) -> None:
        # T4R6: у ПолеФормыДерево события клавиатуры нет — OnKeyDown при
        # импорте не загружается (живой WARN поколения 50f3b721).
        # Привязка и обработчик удалены целиком; KP_Add никто не
        # перехватывает; подсказка раскрытия — в деталях панели узла
        # с детьми (обе копии симметрично).
        tree_at = self.form_text.index("<name>ДеревоМаршрута</name>")
        chunk = self.form_text[tree_at:tree_at + 4000]
        self.assertNotIn("<event>OnKeyDown</event>", chunk)
        self.assertNotIn("ДеревоМаршрутаНажатиеКлавиатуры", self.form_text)
        self.assertNotIn("ДеревоМаршрутаНажатиеКлавиатуры", self.module)
        self.assertNotIn("КодВправо = 39;", self.module)
        self.assertNotIn("Элементы.ДеревоМаршрута.Свернуть(", self.module)
        # Активация строки (мышь/KP_Add платформенно) не тронута.
        act_body = procedure_body(
            self.module, "ДеревоМаршрутаПриАктивизацииСтроки")
        self.assertIn("ПоказатьПанельУзлаМаршрутаНаКлиенте(ТекущиеДанные);",
                      act_body)
        self.assertIn("<event>OnActivateRow</event>", chunk)
        # Подсказка собирается на сервере при построении маршрута
        # (по КартаДетей), панели её только печатают: клиентская панель
        # коллекцию строки дерева не трогает (T4R7-диагностика final7).
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn(
            "Раскрыть узел: + на цифровой клавиатуре или клик по ⊕.",
            build_body)
        self.assertIn("ДетиСтрокиПодсказки.Количество() > 0", build_body)
        self.assertIn("ДанныеПодсказки.ДеталиТекстом", build_body)
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            self.assertNotIn(
                "Раскрыть узел: + на цифровой клавиатуре", body, panel)
            self.assertNotIn("СтрокаУзла.ПолучитьЭлементы()", body, panel)
        # Прошлый фикс колонки операций после программного выбора цел.
        expand_body = procedure_body(
            self.module, "МаршрутРаскрытьГлавныйУзелНаКлиенте")
        self.assertIn(
            "Элементы.ДеревоМаршрута.ТекущаяКолонка =", expand_body)

    def test_header_profile_segment_absent_when_unavailable_m4(self) -> None:
        # M4-smoke: код baseline/недоступный не печатает техническую
        # ошибку в шапке — человеческое имя только при Доступно=Истина.
        helper_at = t.index("Функция МаршрутЧеловеческоеИмяПрофиля(") \
            if False else self.module.index(
                "Функция МаршрутЧеловеческоеИмяПрофиля(")
        helper = self.module[helper_at:self.module.index(
            "КонецФункции", helper_at)]
        self.assertIn(
            'Если ГостьПолеСтруктуры(Сведения, "Доступно", Ложь) <> Истина Тогда',
            helper)
        self.assertIn('Возврат "";', helper)
        self.assertNotIn("Профиль недоступен", helper)
        self.assertIn("Быстрая проверка · один сеанс", helper)

    def test_percent_units_atomicity_norm_profile_compare_load(self) -> None:
        # P-1/P-2: точный белый список единиц классификатора (итераций/с
        # не время, МиБ/с и запросов/с не ops), строгий факт > 0,
        # направление по сырому знаку, округлённый ноль без процента,
        # атомарность источника факт+цель+единица.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        seg = build_body[build_body.index("ПроцентПолныйТекстом = \"\";"):
                         build_body.index("ФактБюджетТекстом =")]
        self.assertIn("ЗначениеФакта > 0", seg)
        self.assertIn("ИсточникФакта = ИсточникБюджета", seg)
        self.assertIn("ИсточникФакта = ИсточникЕдиницы", seg)
        self.assertIn("ЗначениеПроцента <> 0", seg)
        self.assertIn("ЗначениеФакта > БюджетФакта", seg)
        self.assertNotIn("ЗначениеПроцента >= 0", seg)
        self.assertNotIn('"/С"', seg)
        helper_at = self.module.index(
            "Функция МаршрутКлассификацияЕдиницы(")
        helper = self.module[helper_at:self.module.index(
            "КонецФункции", helper_at)]
        for literal in ('"ОПЕРАЦИЙ В СЕКУНДУ"', '"ОПЕРАЦИЙ/С"',
                        '"ИТЕРАЦИЙ/С"', '"OPS/S"', '"OPS_PER_S"',
                        '"НС/ИТЕРАЦИЮ"', '"НС/ИТЕР"', '"NS/ITERATION"',
                        '"МС"', 'ВерхЕдиницы = "С"'):
            self.assertIn(literal, helper, literal)
        self.assertIn("МаршрутКлассификацияЕдиницы(ЕдиницаУзла)", self.module)
        self.assertIn("МаршрутКлассификацияЕдиницы(ЕдиницаФакта)", seg)
        # S-1: норма только по явному литералу производителя + полное
        # покрытие; отклонение при неполном покрытии — с оговоркой.
        self.assertIn('"В пределах бюджета в этом опыте"', self.guest)
        self.assertIn("Есть отклонение · неполный результат", self.guest)
        # S-2: профиль из загруженного блока, не из поля формы.
        self.assertIn("КодПрофиляЗагруженного", build_body)
        self.assertIn("ПолучитьСведенияПрофиляГостяНаСервере(\n\t\t\tКодПрофиляЗагруженного)",
                      build_body)
        self.assertNotIn(
            "ПолучитьСведенияПрофиляГостяНаСервере(\n\t\tГостьКодПрофиля);",
            build_body)
        # M-1/M-2: причина/«остановлен» видны в гостевой шапке, не в плашке.
        incomp_body = procedure_body(self.module, "ПоказатьНеполныйПрогон")
        self.assertIn(
            'Элементы.ПолеГостьОбщийСтатус.Заголовок =\n\t\t\t"Неполный результат: " + ПричинаКоротко',
            incomp_body)
        self.assertIn(
            'Элементы.ПолеГостьОбщийСтатус.Заголовок =\n\t\t\t\t\t"Остановлен пользователем · неполный прогон."',
            procedure_body(self.module, "ПриОткрытии"))
        # C-1/C-2: Сравнить только для измеренной операции; ось по участку;
        # сервер отсекает непригодное значение до подбора.
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            self.assertIn('СтрокаУзла.СостояниеТекстом <> "Недоступно"',
                          body, panel)
            self.assertIn('СтрокаУзла.СостояниеТекстом <> "Не запускалось"',
                          body, panel)
        cmp_start = self.module.index(
            "Функция ПодготовитьСравнениеВыбраннойМетрикиНаСервере(")
        compare_body = self.module[cmp_start:self.module.index(
            "КонецФункции", cmp_start)]
        self.assertIn("ЗначениеВыбранногоИзмерения <= 0", compare_body)
        self.assertIn("значение выбранного измерения не пригодно",
                      compare_body)
        self.assertIn('"Сервер 1С"', compare_body)
        self.assertIn('"Конфигурация"', compare_body)
        self.assertIn("ОсьСравнения", compare_body)
        # Load D1: История гардится неподтверждённым состоянием и скрыта
        # в нём; доступность восстанавливает общий тоггл кнопок.
        history_body = procedure_body(
            self.module, "ОткрытьИсториюПрогонов")
        self.assertIn("СостояниеПрогонаНеПодтверждено", history_body)
        self.assertIn("Элементы.КнопкаОстановитьПрогон.Видимость",
                      history_body)
        for proc in ("ПоказатьНеподтвержденноеСостояниеПрогона",
                     "ЗаблокироватьДействияПокаСостояниеНеПодтверждено"):
            self.assertIn(
                "Элементы.КнопкаОткрытьИсториюПрогонов.Видимость = Ложь;",
                procedure_body(self.module, proc), proc)
        toggle_body = procedure_body(
            self.module, "УстановитьКнопкиПрогонаДоступны")
        self.assertIn(
            "Элементы.КнопкаОткрытьИсториюПрогонов.Видимость = Доступны",
            toggle_body)
        # Load D2: кандидаты A/C очищаются при смене прогона Историей и
        # обычным новым запуском (не при явной паре A→C).
        self.assertIn(
            'ИсходныйПрогонДляСравнения = "";',
            procedure_body(self.module, "ОткрытьПоследнийПрогонНаСервере"))
        run_body = procedure_body(self.module, "ВыполнитьПрогон")
        self.assertIn("Если НЕ ЭкспериментДоПослеЗапрошен Тогда", run_body)
        self.assertIn('ИсходныйПрогонДляСравнения = "";', run_body)
        # Load D3: мёртвой кнопки повтора в форме нет.
        self.assertNotIn("<name>КнопкаПовторитьДиагностику</name>",
                         self.form_text)

    def test_finish_clears_unconfirmed_before_toggle_and_import_clears_ac(self) -> None:
        # D1b (load-перепроверка): выход опросом из неподтверждённого
        # состояния — флаг снимается ДО тоггла кнопок, иначе формула
        # Истории (Доступны И НЕ флаг) оставит её скрытой до цикла.
        fin_body = procedure_body(self.module, "ЗавершитьПрогонПослеФона")
        self.assertLess(
            fin_body.index("СостояниеПрогонаНеПодтверждено = Ложь;"),
            fin_body.index("УстановитьКнопкиПрогонаДоступны(Истина);"))
        # Импорт JSON: смена прогона очищает кандидатов A/C тем же
        # условным паттерном, что История/обычный запуск (не явная пара).
        import_body = procedure_body(
            self.module, "ИмпортироватьПрогонИзJSON")
        self.assertLess(
            import_body.index(
                "ИдентификаторПрогона = РезультатИмпорта.ИдентификаторПрогона;"),
            import_body.index(
                "Если НЕ ЭкспериментДоПослеЗапрошен Тогда"))
        self.assertIn(
            'ИсходныйПрогонДляСравнения = "";', import_body)
        self.assertIn(
            'ПросматриваемыйПрогонДляСравнения = "";', import_body)

    def test_no_string_literal_array_constructor_m4(self) -> None:
        # Живой M4: Новый Массив("...") — конструктор размерности, строки
        # не принимает («Несоответствие типов» при открытии формы).
        # EDT/check-fast перегрузку не ловят — запрет на весь модуль.
        self.assertIsNone(
            re.search(r"Новый Массив\(\s*[\"']", self.module),
            "string-literal Массив constructor in form module")
        # Оба исправленных места: списки полей собраны Добавить.
        self.assertIn('ИменаПолейПланаШапки.Добавить("ПланДиагностики");',
                      self.module)
        self.assertIn('ИменаПолейЗначенияИзмерения.Добавить("ЗначениеМетрики");',
                      self.module)

    def test_panel_details_no_probe_codes_and_yetche_vertical_m5(self) -> None:
        # D3: коды входа/пробы/вида/правила не печатаются в панель;
        # основание и причины недоступности сохранены.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        for banned in ("Вход диагностики: ", "Код пробы: ", "Вид узла: ",
                       "Правило: "):
            self.assertNotIn(banned, build_body, banned)
        self.assertIn("Основание выбора ветви: ", build_body)
        self.assertIn("Причины недоступности (уникальных: ", build_body)
        # D2: «Ещё» вертикальна (не одна горизонтальная строка блоков),
        # у поля профиля нет фиксированной ширины.
        group_at = self.form_text.index(
            "<name>ГруппаДополнительныеЗамеры</name>")
        group_chunk = self.form_text[group_at:group_at + 1600]
        self.assertIn("<group>Vertical</group>", group_chunk)
        field_at = self.form_text.index("<name>ПолеГостьКодПрофиля</name>")
        field_chunk = self.form_text[field_at:field_at + 1200]
        self.assertNotIn("<width>24</width>", field_chunk)

    def test_catalog_at_zero_results_instead_of_hidden_group(self) -> None:
        # U2 (P0): пустой вход = видимый каталог плана. Нулевая ветка
        # ОтобразитьВердикт строит каталог одним серверным вызовом по
        # подтверждённому профилю, а не скрывает ГруппаГость/чистит
        # дерево. Инициализация делает то же (один вызов на создание:
        # ключ построенного каталога гасит второй проход).
        verdict_body = procedure_body(self.module, "ОтобразитьВердикт")
        zero_segment = verdict_body[
            verdict_body.index("Если Результаты.Количество() = 0 Тогда"):]
        zero_segment = zero_segment[
            :zero_segment.index("Сводка = БенчмаркРаннер")]
        self.assertIn("ПостроитьДеревоКаталогаНаСервере(", zero_segment)
        self.assertIn("МаршрутКодПрофиляДляКаталогаНаСервере()",
                      zero_segment)
        self.assertNotIn("Элементы.ГруппаГость.Видимость = Ложь;",
                         zero_segment)
        self.assertNotIn("МаршрутДерево.ПолучитьЭлементы().Очистить();",
                         zero_segment)
        helper = function_body(
            self.module, "МаршрутКодПрофиляДляКаталогаНаСервере")
        self.assertIn("ГостьПодтверждённыйКодПрофиля", helper)
        self.assertNotIn(
            "Возврат СокрЛП(Строка(ГостьКодПрофиляЗапрошенный))", helper)
        builder = procedure_body(
            self.module, "ПостроитьДеревоКаталогаНаСервере")
        call_at = builder.index(
            "БенчмаркКаталогДиагностики.КаталогПоПрофилю(Код)")
        self.assertLess(builder.index("Попытка"), call_at)
        self.assertLess(call_at, builder.index("Исключение"))
        self.assertIn("МаршрутКодКаталогаПостроенного", builder)
        self.assertIn('"Замеров пока нет · "', builder)
        self.assertIn("Элементы.ГруппаПервыйВход.Видимость = Ложь;",
                      builder)
        self.assertIn("Элементы.ГруппаГость.Видимость = Истина;",
                      builder)
        self.assertIn("node-bsl-adaptive-speed.operation", builder)
        # Статус-строка пустого входа и стартовая команда в шапке:
        # КнопкаВыполнитьПрогон нулевой веткой остаётся видимой.
        self.assertIn(
            'Элементы.КнопкаВыполнитьПрогон.Заголовок = "Запустить диагностику"',
            zero_segment)
        # Сбросы по точкам M1: 6733 и 7800 сохранены как Очистить(),
        # после 6733 каталог строится с причиной фактов; 7800 —
        # перед наполнением маршрута результатов (первичная ветка).
        reset_body = procedure_body(
            self.module, "СброситьТекстыГостевогоБлокаНаСервере")
        self.assertIn("МаршрутДерево.ПолучитьЭлементы().Очистить();",
                      reset_body)
        self.assertLess(
            reset_body.index("МаршрутДерево.ПолучитьЭлементы().Очистить();"),
            reset_body.index("ПостроитьДеревоКаталогаНаСервере("))
        self.assertIn("факты гостевого блока недоступны", reset_body)
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn("МаршрутДерево.ПолучитьЭлементы().Очистить();",
                      build_body)

    def test_catalog_merge_by_point_code_and_no_plan_measurements(
            self) -> None:
        # U2-слияние: результат накладывается на узел каталога по
        # КодТочки (затем КодМетодики) для операций каталога, включая
        # секционные листья, которые UI02 иначе синтезирует как
        # node-unmapped; первичная ветка UI02 при доступных
        # результатах не тронута (TX_TRIAGE_* синтезирует она).
        builder = procedure_body(
            self.module, "ПостроитьДеревоКаталогаНаСервере")
        self.assertIn("КартаНакладки.Получить(", builder)
        self.assertIn("ВРег(КодТочкиКаталога)", builder)
        self.assertIn("ВРег(КодМетодикиКаталога)", builder)
        self.assertIn("И Не ЭтоГруппаКаталога", builder)
        self.assertIn("(бюджет измерения)", builder)
        # План не становится измерением: построитель не добавляет
        # строки результатов и не считает сводку/знаменатель.
        self.assertNotIn("Результаты.Добавить", builder)
        self.assertNotIn("РассчитатьСводкуПоРезультатам", builder)
        self.assertNotIn("ОжидаемоеКоличествоПроб", builder)
        # Fallback-точка: только недоступный маршрут результатов в
        # ЗаполнитьМаршрут; карта строится по ИдентификаторТочки UI03,
        # профиль — загруженного прогона или подтверждённый формы.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        fallback_at = build_body.index("КартаНакладкиКаталога")
        self.assertIn("ПостроитьДеревоКаталогаНаСервере(", build_body)
        self.assertGreater(
            build_body.index("ПостроитьДеревоКаталогаНаСервере("),
            fallback_at)
        self.assertIn("TX_TRIAGE_SINGLE", build_body)
        self.assertIn("БенчмаркМаршрутДиагностики.СформироватьМаршрут(",
                      build_body)

    def test_recommendations_precomputed_server_client_pure(self) -> None:
        # U3/load: Рекомендация() вызывается ровно в одном месте —
        # серверном предвычислении в строку дерева (обёртка
        # Узел+Измерение+Вывод+Шаг+Действие из собранных данных).
        # Клиентская панель модулей не вызывает: только читает поля
        # Рекомендация* строки (обе копии).
        self.assertEqual(
            self.module.count(
                "БенчмаркРекомендацииДиагностики.Рекомендация("), 1)
        helper = function_body(
            self.module, "МаршрутПредвычислитьРекомендациюНаСервере")
        for field in ('Вставить("Узел"', 'Вставить("Измерение"',
                      'Вставить("Вывод"', 'Вставить("Шаг"',
                      'Вставить("Действие"'):
            self.assertIn(field, helper, field)
        self.assertLess(helper.index("Попытка"),
                        helper.index("БенчмаркРекомендацииДиагностики."
                                     "Рекомендация("))
        self.assertIn("СостояниеВызовов.Ошибка = ПричинаОшибки", helper)
        self.assertIn('"ГраницаВывода"', helper)
        self.assertIn('"ПричинаЧеловеческая"', helper)
        self.assertIn('"РучнойШаг"', helper)
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn("МаршрутПредвычислитьРекомендациюНаСервере(Узел,",
                      build_body)
        add_body = procedure_body(self.module, "МаршрутДобавитьСтрокиУзлов")
        for column in ("РекомендацияКоманда", "РекомендацияТекст",
                       "РекомендацияЧтоПроверяем",
                       "РекомендацияЧтоОзначает", "РекомендацияДетали"):
            self.assertIn(f"Данные.{column}", add_body, column)
            self.assertIn(f"<name>{column}</name>", self.form_text, column)
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            self.assertNotIn("БенчмаркРекомендацииДиагностики", body, panel)
            for column in ("РекомендацияЧтоПроверяем",
                           "РекомендацияЧтоОзначает",
                           "РекомендацияКоманда", "РекомендацияТекст"):
                self.assertIn(column, body, f"{panel}: {column}")
        # Клиентская копия сервер не вызывает вовсе (имя серверной
        # копии само содержит «НаСервере(» — это её объявление).
        client_panel = procedure_body(
            self.module, "ПоказатьПанельУзлаМаршрутаНаКлиенте")
        self.assertNotIn("НаСервере(", client_panel)
        # Одна команда на постоянном экране — без исполняемых кодов
        # проверки: колонки кода рекомендации в дереве нет.
        self.assertNotIn("<name>КодДоступнойПроверки</name>",
                         self.form_text.split("<attributes>")[1])

    def test_budget_source_printed_in_fact_line(self) -> None:
        # U3/statistics S1/S12: цель в строке факт печатается с
        # источником по трёхуровневому трекингу формы; без бюджета
        # подписи нет.
        build_body = procedure_body(self.module, "ЗаполнитьМаршрутНаСервере")
        self.assertIn('" (бюджет измерения)"', build_body)
        self.assertIn('" (строка результатов этого прогона)"', build_body)
        self.assertLess(
            build_body.index('" (строка результатов этого прогона)"'),
            build_body.index('ФактБюджетТекстом = "Факт: "'))
        self.assertIn("Если БюджетФакта <> Неопределено Тогда",
                      build_body)
        self.assertIn('ИсточникБюджета = "Строка"', build_body)

    def test_catalog_error_reason_and_retry_reads_only(self) -> None:
        # Ошибка каталога (исключение/Доступно=Ложь до регистрации
        # модуля в U4) — причина в панели и кнопка повтора; повтор
        # только читает каталог, нагрузку не запускает.
        builder = procedure_body(
            self.module, "ПостроитьДеревоКаталогаНаСервере")
        self.assertIn('"Каталог диагностики недоступен: "', builder)
        self.assertIn("Повторить загрузку каталога", builder)
        self.assertIn("ПоказатьПанельУзлаМаршрутаНаСервере(Неопределено);",
                      builder)
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            self.assertIn("КАТАЛОГ ДИАГНОСТИКИ НЕДОСТУПЕН", body, panel)
            self.assertIn("КнопкаМаршрутПовторитьКаталог.Видимость =",
                          body, panel)
        retry_server = function_body(
            self.module, "ПовторитьЗагрузкуКаталогаНаСервере")
        self.assertIn("ПостроитьДеревоКаталогаНаСервере(", retry_server)
        self.assertIn("Истина)", retry_server)
        self.assertNotIn("ЗапуститьПрогонВФонеНаСервере", retry_server)
        self.assertNotIn("ФоновыеЗадания", retry_server)
        retry_client = procedure_body(
            self.module, "ПовторитьЗагрузкуКаталога")
        self.assertIn("ПовторитьЗагрузкуКаталогаНаСервере();",
                      retry_client)

    def test_catalog_start_selection_and_client_expand(self) -> None:
        # U2-автовыбор каталога: сервер выбирает лист BSL в свёрнутом
        # дереве, клиент раскрывает строгих предков тем же обратным
        # порядком; МаршрутГлавныйУзел каталогом не подменяется.
        builder = procedure_body(
            self.module, "ПостроитьДеревоКаталогаНаСервере")
        self.assertIn(
            "ПоказатьПанельУзлаМаршрутаНаСервере(ВыбраннаяСтрокаКаталога);",
            builder)
        self.assertIn('МаршрутГлавныйУзел = "";', builder)
        expand_body = procedure_body(
            self.module, "МаршрутРаскрытьГлавныйУзелНаКлиенте")
        self.assertIn("ИдентификаторЦелиРаскрытия", expand_body)
        self.assertIn("МаршрутВыбранныйУзел", expand_body)
        self.assertIn(
            "Если ИдентификаторЦелиРаскрытия = МаршрутГлавныйУзел Тогда",
            expand_body)
        open_body = procedure_body(self.module, "ПриОткрытии")
        self.assertLess(
            open_body.index("МаршрутРаскрытьГлавныйУзелНаКлиенте();"),
            open_body.index("Возврат;\n\tКонецЕсли;\n\n\tПопытка"))

    def test_catalog_overlay_claim_first_and_panel_reset_stale_op(self) -> None:
        # U2/probes: второй узел той же методики не притягивает тот же
        # факт повторно (claim-first в поиске накладки каталога).
        catalog_body = procedure_body(
            self.module, "ПостроитьДеревоКаталогаНаСервере")
        self.assertIn("ПритянутыеКлючиНакладки = Новый Соответствие;",
                      catalog_body)
        self.assertLess(
            catalog_body.index("ПритянутыеКлючиНакладки.Получить(КлючПоТочкеНакладки)"),
            catalog_body.index("ПритянутыеКлючиНакладки.Получить(КлючПоМетодикеНакладки)"))
        self.assertIn("ПритянутыеКлючиНакладки.Вставить(", catalog_body)
        self.assertIn("КлючПоМетодикеНакладки, Истина", catalog_body)
        # Пустая панель сбрасывает stale-код операции (обе копии).
        for panel in ("ПоказатьПанельУзлаМаршрутаНаКлиенте",
                      "ПоказатьПанельУзлаМаршрутаНаСервере"):
            body = procedure_body(self.module, panel)
            undef_at = body.index("Если СтрокаУзла = Неопределено Тогда")
            reset_at = body.index('ГостьОперацияДействия = "";', undef_at)
            self.assertLess(reset_at, body.index("Возврат;", undef_at), panel)

    def test_terminal_progress_label_and_catalog_visible_during_run(self) -> None:
        # D-U5-1: финальная подпись — в единственной процедуре надписей
        # по терминальному статусу; все пути завершения её вызывают.
        progress_body = procedure_body(
            self.module, "ОбновитьПрогрессПрогонаНадписи")
        self.assertIn('"Прогон завершён · "', progress_body)
        self.assertIn('"Прогон остановлен · записано "', progress_body)
        self.assertIn('СтатусПрогресса = "Остановлен пользователем"',
                      progress_body)
        poll_body = procedure_body(self.module, "ОбработчикОжиданияПрогона")
        self.assertLess(
            poll_body.index("ОбновитьПрогрессПрогонаНадписи(Прогресс);"),
            poll_body.index("ЗавершитьПрогонПослеФона("))
        sync_body = procedure_body(self.module, "ВыполнитьПрогонСинхронно")
        self.assertIn(
            "ОбновитьПрогрессПрогонаНадписи(ПрогрессСинхронногоПрогона);",
            sync_body)
        open_body = procedure_body(self.module, "ПриОткрытии")
        self.assertIn("ОбновитьПрогрессПрогонаНадписи(Прогресс);", open_body)
        import_body = procedure_body(
            self.module, "ИмпортироватьПрогонИзJSON")
        self.assertIn("ОбновитьПрогрессПрогонаНадписи(Новый Структура(",
                      import_body)
        # D-U5-2: каталог виден на время замера до первых результатов.
        run_body = procedure_body(self.module, "ВыполнитьПрогон")
        self.assertLess(
            run_body.index("ПостроитьДеревоКаталогаНаСервере(ГостьКодПрофиля);"),
            run_body.index("Элементы.ВкладкиПульта.Видимость = Истина;"))
        self.assertIn("Элементы.ГруппаГость.Видимость = Истина;", run_body)
        self.assertIn("Элементы.ГруппаГость.Видимость = Истина;", poll_body)
        self.assertIn("Элементы.ГруппаГость.Видимость = Истина;", open_body)

    def test_ui_design_documents_guest_block_and_photo_pair(self) -> None:
        for needle in (
            "Гостевая диагностика (задача 11",
            "ПолеГостьИдентификаторПрогона",
            "одного и того же run ID",
            "1280×720",
            "1440×900",
            "живьём в задаче 11 не проверено",
            "ГраницаПодтверждена",
            "серверная имитация не выполняется",
            "только если код пробы однозначен",
            "ДеревоМаршрута",
            "ГруппаПервыйВход",
            "К главному отклонению",
            "КлиентскиеВызовыДоступны",
            "КодПричиныСтоп",
            "ГостьПодтверждённыйКодПрофиля",
            "Замыкание маршрута (UI06)",
            "Статус модели 10",
            "КнопкаГостьПредпросмотрПакета",
            "МаршрутВыбратьСтрокуВДеталяхНаКлиенте",
            "КлючПовторнойПодачиПакета",
            "СформироватьВходПары059060",
            "ПараУжеВыполнена",
            "МаршрутВосстановитьВыбраннуюВетвьНаКлиенте",
            "СброситьДействиеВыбраннойВетвиНаКлиенте",
            "ГруппаГостьПодробностиШапки",
            "ПолеМаршрутСводкаГруппы",
            "ПолнотаГруппы",
            "каноническим ID ребёнка",
            "ИдентификаторыИсходныхУзлов",
            "Маршрут.Участки",
            "без технического `route-root`",
            "Переработка первого экрана (T2, V01",
            "МаршрутРаскрытьГлавныйУзелНаКлиенте",
            "T4R2",
            "T4R3",
            "МаршрутУстановитьВерхФормыНаКлиенте",
            "сначала лист в свёрнутом дереве",
            "Ещё: условия, дополнительные проверки и обмен",
            "половина вверх",
            "поле масштаба формы всегда 1",
            "Время выше цели на",
            "сначала лист в свёрнутом дереве",
            "ТекущаяКолонка",
            "Раскрыть узел: + на цифровой клавиатуре",
        ):
            self.assertIn(needle, self.ui_design, needle)


if __name__ == "__main__":
    unittest.main()
