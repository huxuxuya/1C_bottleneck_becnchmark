"""Статические контракты гостевого блока формы (задача 11).

Проверяется только аддитивная область «ГостевойБлок11» модуля формы и
элементы Form.form: первый экран по модели 10, раздельные ход плана и
покрытие, профиль по умолчанию, гейт подтверждённого предела,
клиентский контроль без имитации, экспорт только через предпросмотр.
Существующее поведение формы (запуск/стоп/история/TX-пара) этими
проверками не переписывается и не оценивается.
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
    "ГруппаГость",
    "ГруппаГостьПервыйЭкран",
    "ПолеГостьОбщийСтатус",
    "ПолеГостьИдентификаторПрогона",
    "ПолеГостьКраткийОтвет",
    "ПолеГостьОперацияФактБюджет",
    "ПолеГостьПодтверждение",
    "ПолеГостьСледующееДействие",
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
    "ЗаписатьЭкспортГостя",
    "ПодтвердитьГостевойТяжёлыйПрофиль",
]

GUEST_ATTRIBUTES = [
    "ГостьКодПрофиля",
    "ГостьПодтвержденаИзолированнаяИБ",
    "ГостьКодПрофиляЗапрошенный",
    "ГостьОперацияДействия",
    "ГостьУчастокДействия",
    "ГостьПредпросмотрЭкспорта",
    "ГостьПодтверждённыйКодПрофиля",
]


def procedure_body(module_text: str, name: str) -> str:
    start = module_text.index(f"Процедура {name}(")
    end = module_text.index("КонецПроцедуры", start)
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
        order = [
            "ГруппаГость",
            "ПолеГостьОбщийСтатус",
            "ПолеГостьИдентификаторПрогона",
            "ПолеГостьКраткийОтвет",
            "ПолеГостьОперацияФактБюджет",
            "ПолеГостьПодтверждение",
            "ПолеГостьСледующееДействие",
            "КнопкаГостьОткрытьДетали",
            "ГруппаВердиктРядомТаблицаПокрытия",
        ]
        positions = [self.form_text.index(f"<name>{n}</name>") for n in order]
        self.assertEqual(positions, sorted(positions), order)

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
        for group in ("ГруппаГостьПрофильПределМатрица",
                      "ГруппаГостьСравнениеЗаявкаЭкспорт"):
            at = self.form_text.index(f"<name>{group}</name>")
            self.assertIn("<collapsed>true</collapsed>",
                          self.form_text[at:at + 1200], group)

    def test_model10_fields_shown_verbatim(self) -> None:
        for field in (
            "КраткийОтвет",
            "Измерения",
            "ВыводыПоУчасткам",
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
        self.assertIn('"Статус: " + ОбщийСтатус', self.guest)
        for banned in ("Новый Цвет", "ПалитраСостояния",
                       "УстановитьЦветаВердикта"):
            self.assertNotIn(banned, self.guest, banned)

    def test_two_deviations_stay_separate_lines(self) -> None:
        self.assertIn("Для Каждого Вывод Из Выводы Цикл", self.guest)
        self.assertIn("СтрСоединить(СтрокиПодтверждения, Символы.ПС)",
                      self.guest)
        self.assertIn("СтрСоединить(СтрокиФакта, Символы.ПС)", self.guest)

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
        # D3: модель 10 не отдаёт КодПробы — строка автоматически не
        # выбирается ни по коду, ни по подстроке; ложная строка исключена.
        self.assertIn("без выбора строки", body)
        code_only = "\n".join(
            line for line in body.splitlines()
            if not line.strip().startswith("//"))
        self.assertNotIn("КодПробы", code_only)
        self.assertNotIn("ТекущаяСтрока", code_only)
        self.assertNotIn("ГостьОперацияДействия", code_only)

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
            "без выбора строки",
            "КлиентскиеВызовыДоступны",
            "КодПричиныСтоп",
            "ГостьПодтверждённыйКодПрофиля",
        ):
            self.assertIn(needle, self.ui_design, needle)


if __name__ == "__main__":
    unittest.main()
