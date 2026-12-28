"""Contract tests for issue #196: Native API CPU results in the route tree.

Checks the BSL source contract for:
- catalog branches Client -> Processor (Native API) and Server 1C -> Processor -> Native API;
- route model placement of CPU_NATIVE_7ZIP/CPU_NATIVE_SERVER and NCPU*C/NCPU*S;
- paired native measurements merged into the base run without replacing its ID;
- client vs server pair summary in the node card (including file-IB note and reason);
- human names and exact Layer values on the "Comparison and references" tab;
- all edited .bsl files keep a UTF-8 BOM.
"""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

from form_helpers import find_form_element


ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "edt/benchmark/src/CommonModules/БенчмаркКаталогДиагностики/Module.bsl"
DIAGNOSTICS = ROOT / "edt/benchmark/src/CommonModules/БенчмаркТестыПодсистем/Module.bsl"
ROUTE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркМаршрутДиагностики/Module.bsl"
LINKS = ROOT / "edt/benchmark/src/CommonModules/БенчмаркСвязиМаршрута/Module.bsl"
MENU = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаМаршрутСервер/Module.bsl"
VIEW = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаПредставлениеКлиентСервер/Module.bsl"
START = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаСтартСервер/Module.bsl"
NATIVE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаТестПроцессораСервер/Module.bsl"
RUNNER = ROOT / "edt/benchmark/src/CommonModules/БенчмаркЗапуск/Module.bsl"
CAPABILITIES = ROOT / "edt/benchmark/src/CommonModules/БенчмаркВозможностиСреды/Module.bsl"
STORAGE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
FORM = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
FORM_XML = FORM.with_name("Form.form")

AFFECTED_BSL = [
    CATALOG, DIAGNOSTICS, ROUTE, LINKS, MENU, VIEW, START, NATIVE, RUNNER,
    CAPABILITIES, STORAGE, FORM,
]


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _callable_body(module: str, kind: str, name: str) -> str:
    end_kw = "КонецФункции" if kind == "Функция" else "КонецПроцедуры"
    pattern = rf"(?is){kind}\s+{re.escape(name)}\s*\(.*?\n{end_kw}"
    match = re.search(pattern, module)
    assert match is not None, f"не найден блок {kind} {name}"
    return match.group(0)


class NativeCpuRouteContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = _source(CATALOG)
        cls.diagnostics = _source(DIAGNOSTICS)
        cls.route = _source(ROUTE)
        cls.links = _source(LINKS)
        cls.menu = _source(MENU)
        cls.view = _source(VIEW)
        cls.start = _source(START)
        cls.native = _source(NATIVE)
        cls.runner = _source(RUNNER)
        cls.form = _source(FORM)
        cls.form_root = ET.fromstring(_source(FORM_XML))

    # ------------------------------------------------------------------
    # 1. Catalog branches and leaves
    # ------------------------------------------------------------------
    def test_catalog_has_two_native_cpu_branches(self):
        skeleton = _callable_body(self.catalog, "Процедура", "СобратьСкелет")
        self.assertRegex(
            skeleton,
            r'НовыйУзелКаталога\("node-section-client\.processor-native",\s*'
            r'"node-section-client",\s*"",\s*"Группа",\s*"СправочнаяГруппа",\s*'
            r'"Процессор \(компонента\)"\)',
        )
        self.assertRegex(
            skeleton,
            r'НовыйУзелКаталога\("node-section-server-1c\.processor\.native",\s*'
            r'"node-section-server-1c\.processor",\s*"",\s*"Группа",\s*'
            r'"СправочнаяГруппа",\s*"Аппаратный тест"\)',
        )

    def test_catalog_leaves_place_all_native_codes(self):
        leaves = _callable_body(self.catalog, "Процедура", "СоздатьЛистьяНативныхCPU")
        self.assertIn('"node-section-client.processor-native", "CPU_NATIVE_7ZIP"', leaves)
        self.assertIn('"node-section-server-1c.processor.native", "CPU_NATIVE_SERVER"', leaves)
        self.assertIn('"NCPU" + Проба.Номер + "C"', leaves)
        self.assertIn('"NCPU" + Проба.Номер + "S"', leaves)
        self.assertIn("БенчмаркТестыПодсистем.СписокНативныхCPUДиагностик()", leaves)

        leaf_builder = _callable_body(self.catalog, "Процедура", "ДобавитьНативныйЛистCPU")
        self.assertIn('Узел.КатегорияУзла = "NativeAPI"', leaf_builder)
        self.assertIn("Дополнительный замер вне общего балла", leaf_builder)
        self.assertIn("КодТочки = КодПробы", leaf_builder)

    def test_catalog_classifies_native_codes_as_extra_not_in_profile(self):
        steps = _callable_body(self.catalog, "Процедура", "ПрименитьШагиПрофиля")
        self.assertIn('Узел.КатегорияУзла = "NativeAPI"', steps)

        marks = _callable_body(self.catalog, "Процедура", "ЗаполнитьПометкиПустыхВетокКаталога")
        self.assertIn('Узел.ВидДоступности = "ДополнительныйЗамер"', marks)
        self.assertIn("общий индекс не меняется", marks)

        classify = _callable_body(self.catalog, "Функция", "КлассификацияДоступностиПоКоду")
        self.assertIn("БенчмаркТестыПодсистем.ЭтоНативныйCPUКод(Искомый)", classify)
        self.assertIn('Результат.Вставить("Вид", "ДополнительныйЗамер")', classify)

    def test_native_probe_list_has_exactly_twenty_codes(self):
        body = _callable_body(self.diagnostics, "Функция", "СписокНативныхCPUДиагностик")
        numbers = re.findall(r'Новый Структура\("Номер,Название",\s*"(\d{3})"', body)
        expected = [
            "002", "003", "004", "005", "006", "007", "008", "009", "010", "011",
            "014", "015", "018", "019", "020", "021", "022", "023", "024", "025",
        ]
        self.assertEqual(numbers, expected)

    # ------------------------------------------------------------------
    # 2. Route model placement
    # ------------------------------------------------------------------
    def test_route_creates_native_branches_under_client_and_server_processor(self):
        nodes = _callable_body(self.route, "Процедура", "СоздатьУзлыУчастков")
        self.assertRegex(
            nodes,
            r'(?s)НовыйУзел\("node-section-client\.processor-native",\s*'
            r'"node-section-client",.*?"Процессор \(компонента\)"\)',
        )
        self.assertRegex(
            nodes,
            r'(?s)НовыйУзел\("node-section-server-1c\.processor\.native",\s*'
            r'"node-section-server-1c\.processor".*?"Аппаратный тест"\)',
        )
        self.assertIn('ДополнительныйЗамерВнеОбщегоБалла', nodes)

    def test_route_sends_native_measurements_to_native_branches(self):
        operation = _callable_body(self.route, "Функция", "ПостроитьУзелОперацииИзмерения")
        native_check = operation.index("БенчмаркТестыПодсистем.ЭтоНативныйCPUКод")
        generic_input = operation.index("КодВходаДляИзмерения(Измерение)")
        self.assertLess(native_check, generic_input)
        self.assertIn("Возврат ПостроитьУзелНативногоЗамераCPU(Измерение, Узлы)", operation)

        native_node = _callable_body(self.route, "Функция", "ПостроитьУзелНативногоЗамераCPU")
        self.assertIn("БенчмаркТестыПодсистем.НативноеЗвеноКодаCPU(КодТочки)", native_node)
        self.assertIn('ИдентификаторРодителя = "node-section-client.processor-native"', native_node)
        self.assertIn(
            'ИдентификаторРодителя = "node-section-server-1c.processor.native"', native_node
        )
        self.assertIn('Узел.КатегорияУзла = "NativeAPI"', native_node)
        self.assertIn('Узел.Вставить("ДополнительныйЗамерВнеОбщегоБалла", Истина)', native_node)

    def test_native_zk_and_suffix_classification(self):
        code_check = _callable_body(self.diagnostics, "Функция", "ЭтоНативныйCPUКод")
        for token in ("CPU_NATIVE_7ZIP", "CPU_NATIVE_CLIENT", "CPU_NATIVE_SERVER", '"NCPU"'):
            self.assertIn(token, code_check)

        layer = _callable_body(self.diagnostics, "Функция", "НативноеЗвеноКодаCPU")
        self.assertIn('Возврат "Клиент"', layer)
        self.assertIn('Возврат "Сервер 1С"', layer)
        self.assertIn('Прав(Код, 1) = "C"', layer)

    def test_links_classify_and_merge_paired_native_measurements(self):
        merge = _callable_body(self.links, "Функция", "ПолучитьИзмеренияПрогонаСНативными")
        self.assertIn("ПолучитьИзмеренияПрогона(ИдентификаторПрогона)", merge)
        self.assertIn("БенчмаркТестыПодсистем.ЭтоНативныйCPUКод", merge)
        self.assertIn("Результат.Добавить(ИзмерениеПарное)", merge)

        builder = _callable_body(self.links, "Функция", "СформироватьИзмерениеИзСтроки")
        self.assertIn("БенчмаркТестыПодсистем.КлассифицироватьКод(КодТочки)", builder)
        self.assertIn('Измерение.Вставить("ДополнительныйЗамерВнеОбщегоБалла", ЭтоНативныйCPU)', builder)

    # ------------------------------------------------------------------
    # 3. Base run preservation and paired link
    # ------------------------------------------------------------------
    def test_single_probe_preserves_base_run_and_links_native_run(self):
        probe = _callable_body(self.form, "Процедура", "ПослеИзмеренияНативнойПробыCPU")
        self.assertIn("ИдентификаторБазовогоПрогона = СокрЛП(Строка(ИдентификаторПрогона))", probe)
        self.assertIn("Если ПустаяСтрока(ИдентификаторБазовогоПрогона) Тогда", probe)
        self.assertIn('"base_run_id=" + ИдентификаторБазовогоПрогона', probe)
        self.assertIn('"client_host=" + ХостКлиента', probe)
        self.assertRegex(
            probe,
            r"(?s)Если ПустаяСтрока\(ИдентификаторБазовогоПрогона\) Тогда"
            r".*?ИдентификаторПрогона = ИдентификаторНативногоПрогона;"
            r".*?Иначе.*?ОбновитьСводкуПоРезультатамНаСервере\(\)",
        )
        base_branch = probe[probe.index("Иначе\n\t\t\t// Базовый прогон"):]
        base_branch = base_branch[:base_branch.index("КонецЕсли;")]
        self.assertNotIn("ИдентификаторПрогона =", base_branch)
        self.assertIn(
            "ВыполнитьНативнуюПробуCPUНаСервере(\n\t\t\t"
            "ИдентификаторНативногоПрогона, 1000000, 1, 7,\n\t\t\t"
            "ИдентификаторБазовогоПрогона)",
            probe,
        )

    def test_extended_diagnostics_preserve_base_run(self):
        finish = _callable_body(self.form, "Процедура", "ЗавершитьСборНативныхДиагностикИПаспортаCPU")
        self.assertIn("ИдентификаторБазовогоПрогона = СокрЛП(Строка(ИдентификаторПрогона))", finish)
        self.assertIn(
            "ВыполнитьИЗаписатьНативныеДиагностикиCPUНаСервере(\n"
            "\t\t\tИдентификаторНативногоПрогонаЦП,\n"
            "\t\t\tДанныеНативныхДиагностикЦП,\n"
            "\t\t\tИдентификаторБазовогоПрогона)",
            finish,
        )
        self.assertRegex(
            finish,
            r"(?s)Если ПустаяСтрока\(ИдентификаторБазовогоПрогона\) Тогда"
            r".*?ИдентификаторПрогона = ИдентификаторНативногоПрогонаЦП;"
            r".*?Иначе.*?ОбновитьСводкуПоРезультатамНаСервере\(\)",
        )
        base_branch = finish[finish.index("Иначе\n\t\t\t// Базовый прогон"):]
        base_branch = base_branch[:base_branch.index("КонецЕсли;")]
        self.assertNotIn("ИдентификаторПрогона =", base_branch)

    def test_server_native_save_writes_base_link_and_runner_finds_it(self):
        self.assertIn("base_run_id=", self.native)
        self.assertIn("Функция ПрефиксДеталейНативногоЗамера", self.native)
        self.assertIn("ИдентификаторБазовогоПрогона", self.native)

        paired = _callable_body(self.runner, "Функция", "ПолучитьПарныеНативныеПрогоны")
        self.assertIn("ПОДОБНО &Шаблон", paired)
        self.assertIn('"%base_run_id=" + ИдБазовый + "%"', paired)
        self.assertIn("РезультатыПрогонов.ИдентификаторПрогона <> &Базовый", paired)
        self.assertIn("Результат.Добавить(ИдПарного)", paired)

        last = _callable_body(self.runner, "Функция", "НайтиПоследнийПарныйНативныйПрогон")
        self.assertIn("ПолучитьПарныеНативныеПрогоны(ИдентификаторБазовогоПрогона)", last)

    def test_results_loader_merges_linked_native_rows_without_reindexing(self):
        loader = _callable_body(self.form, "Процедура", "ЗагрузитьРезультатыПрогонаНаСервере")
        self.assertIn("БенчмаркЗапуск.ПолучитьПарныеНативныеПрогоны(ИдБазового)", loader)
        self.assertIn("БенчмаркТестыПодсистем.ЭтоНативныйCPUКод(КодПарной)", loader)
        self.assertIn("СтрокиДляЗагрузки.Добавить(СтрокаПарная)", loader)
        self.assertNotIn("ОбщийБалл =", loader)
        self.assertNotIn("ОбновитьОценкиСлоевИОбщийИндексНаСервере", loader)

    def test_route_uses_paired_native_runs_and_results_keep_base(self):
        build_route = _callable_body(self.menu, "Функция", "ПостроитьМаршрутДиагностики")
        self.assertIn("Знач ПарныеНативныеПрогоны = Неопределено", build_route)
        self.assertIn(
            "БенчмаркСвязиМаршрута.ПолучитьИзмеренияПрогонаСНативными(\n"
            "\t\t\tИдентификаторПрогона, ПарныеНативныеПрогоны)",
            build_route,
        )
        fill = _callable_body(self.form, "Процедура", "ЗаполнитьМаршрутНаСервере")
        self.assertIn("БенчмаркЗапуск.ПолучитьПарныеНативныеПрогоны(", fill)
        self.assertIn("ПарныеНативныеПрогоны);", fill)

    # ------------------------------------------------------------------
    # 4. Pair summary in the node card
    # ------------------------------------------------------------------
    def test_pair_summary_formatter_has_required_template(self):
        formatter = _callable_body(self.view, "Функция", "СформироватьПарнуюСводкуCPU")
        self.assertIn('"Клиент (" + ХостКлиента + "): "', formatter)
        self.assertIn('" экв. МГц"', formatter)
        self.assertIn('" · " + ТекстСервера', formatter)
        self.assertIn('"Сервер 1С: "', formatter)
        self.assertIn('"Сервер 1С: недоступно ("', formatter)
        self.assertIn('РежимИБ = "Файловый"', formatter)
        self.assertIn('" · одна машина"', formatter)

    def test_card_displays_pair_summary_and_marks_extra_measurement(self):
        question = _callable_body(self.view, "Функция", "СформироватьВопросИДействиеУзла")
        self.assertIn('ГостьПолеСтруктуры(Вход, "ПарнаяСводкаCPU", "")', question)
        self.assertIn("РемаркаКонтекста = ПарнаяСводкаCPU", question)
        self.assertIn("РемаркаЧасти.Добавить(РемаркаКонтекста)", question)

        context = _callable_body(self.view, "Функция", "ОпределитьКонтекстУзлаМаршрута")
        self.assertIn('NODE-SECTION-CLIENT.PROCESSOR-NATIVE', context)
        self.assertIn('NODE-SECTION-SERVER-1C.PROCESSOR.NATIVE', context)
        self.assertIn("дополнительный замер вне общего балла", context)
        self.assertIn("CPU_NATIVE_", context)
        self.assertIn("NCPU", context)

    def test_menu_builds_pair_summary_from_native_result_rows(self):
        summary = _callable_body(self.menu, "Функция", "СформироватьПарнуюСводкуCPU")
        self.assertIn('"CPU_NATIVE_7ZIP"', summary)
        self.assertIn('"CPU_NATIVE_SERVER"', summary)
        self.assertIn('"client_host"', summary)
        self.assertIn("БенчмаркФормаПредставлениеКлиентСервер.СформироватьПарнуюСводкуCPU(ДанныеПары)", summary)
        self.assertIn('Возврат "Файловый"', self.menu)

        route_map = _callable_body(self.menu, "Функция", "ПостроитьКартуДанныхМаршрута")
        self.assertIn('Знач ХостКлиента = ""', route_map)
        self.assertIn("СформироватьПарнуюСводкуCPU(ТаблицаРезультатов, ХостКлиента)", route_map)

        node_data = _callable_body(self.menu, "Функция", "ПостроитьДанныеУзлаМаршрута")
        self.assertIn("БенчмаркТестыПодсистем.ЭтоНативныйCPUКод(КодПробыУзла)", node_data)
        self.assertIn('Данные.Вставить("ПарнаяСводкаCPU", ПарнаяСводкаCPUУзла)', node_data)
        self.assertIn('Данные.Вставить("ДополнительныйЗамерВнеОбщегоБалла", ЭтоНативныйCPUУзел)', node_data)

        catalog_data = _callable_body(self.menu, "Функция", "ПостроитьДанныеУзлаКаталога")
        self.assertIn("Знач ПарнаяСводкаCPU = \"\"", catalog_data)
        self.assertIn('ДанныеКаталога.Вставить("ПарнаяСводкаCPU"', catalog_data)

    def test_form_copies_pair_summary_into_tree_rows(self):
        rows = _callable_body(self.form, "Процедура", "МаршрутДобавитьСтрокиУзлов")
        self.assertIn("СтрокаУзла.ПарнаяСводкаCPU = Данные.ПарнаяСводкаCPU", rows)
        self.assertIn(
            "СтрокаУзла.ДополнительныйЗамерВнеОбщегоБалла =\n"
            "\t\t\tДанные.ДополнительныйЗамерВнеОбщегоБалла",
            rows,
        )
        self.assertIn("СтартКлиентХост);", self.form)

    def test_form_tree_columns_declare_all_assigned_node_fields(self):
        rows = _callable_body(self.form, "Процедура", "МаршрутДобавитьСтрокиУзлов")
        assigned = set(re.findall(r"СтрокаУзла\.(\w+)\s*=", rows))
        self.assertIn("ПарнаяСводкаCPU", assigned)
        self.assertIn("ДополнительныйЗамерВнеОбщегоБалла", assigned)

        tree_attribute = find_form_element(self.form_root, "МаршрутДерево")
        self.assertIsNotNone(tree_attribute, "нет реквизита МаршрутДерево")
        columns = {
            column.findtext("name") for column in tree_attribute.findall("columns")
        }
        missing = sorted(assigned - columns)
        self.assertEqual(
            missing,
            [],
            f"колонки МаршрутДерево не объявлены в Form.form: {missing}",
        )

    def test_context_action_button_bound_to_command(self):
        button = find_form_element(self.form_root, "КнопкаМаршрутКонтекстноеДействие")
        self.assertIsNotNone(button, "нет кнопки КнопкаМаршрутКонтекстноеДействие")
        self.assertEqual(
            button.findtext("commandName"),
            "Form.Command.ВыполнитьКонтекстноеДействиеУзла",
        )

    # ------------------------------------------------------------------
    # 5. Human names and exact layer on the comparison tab
    # ------------------------------------------------------------------
    def test_short_name_maps_native_codes_and_contexts(self):
        names = _callable_body(self.view, "Функция", "КраткоеИмяОперацииСтарта")
        self.assertIn("Знач КодПробы = \"\"", names)
        self.assertIn('Код = "CPU_NATIVE_7ZIP"', names)
        self.assertIn('Код = "CPU_NATIVE_SERVER"', names)
        self.assertIn("Процессор клиента (компонента)", names)
        self.assertIn("Процессор сервера 1С (компонента)", names)
        self.assertIn('Лев(Код, 4) = "NCPU"', names)
        self.assertIn("НативноеЗвеноСтартаПоКоду(Код, Низ)", names)
        self.assertIn('" · " + Контекст', names)

        native_name = _callable_body(self.view, "Функция", "ЧеловеческоеИмяНативнойCPUПробы")
        self.assertIn("НазваниеНативнойCPUПробыПоНомеру(Номер)", native_name)
        self.assertIn('"Независимые инструкции"', native_name)

    def test_start_comparison_uses_native_layer_and_human_names(self):
        body = _callable_body(self.start, "Функция", "СтрокиСравненияЭталонаНаСервере")
        self.assertIn("СлойНативногоЗамераПоКодуНаСервере(КодПробы)", body)
        self.assertIn(
            "БенчмаркФормаПредставлениеКлиентСервер.КраткоеИмяОперацииСтарта(\n"
            "\t\t\t\t\tОперацияСтрокой, КодПробы)",
            body,
        )
        self.assertIn('СтрокаСравнения.Вставить("Слой", СлойСтроки)', body)

        layer = _callable_body(self.start, "Функция", "СлойНативногоЗамераПоКодуНаСервере")
        self.assertIn('Возврат "Клиент"', layer)
        self.assertIn('Возврат "Сервер 1С"', layer)
        self.assertIn('Код = "CPU_NATIVE_7ZIP"', layer)
        self.assertIn('Код = "CPU_NATIVE_SERVER"', layer)
        self.assertIn('Лев(Код, 4) = "NCPU"', layer)
        self.assertIn('Прав(Код, 1) = "C"', layer)

    # ------------------------------------------------------------------
    # 6. Issue #207: CPU recheck explanation, refresh/restore, copy output
    # ------------------------------------------------------------------
    def test_cpu_recheck_explanation_in_card_and_dialog(self):
        context = _callable_body(self.view, "Функция", "ОпределитьКонтекстУзлаМаршрута")
        for token in (
            "Проверим, воспроизводится ли замедление на клиенте и на сервере 1С",
            "запуск на этом клиенте и сервере 1С без нагрузки на СУБД",
            "Только сервер 1С → проверить загрузку CPU и ограничения vCPU",
            "обе стороны → сравнить железо и среду",
            "мало данных → вопрос стороны остаётся открытым",
        ):
            self.assertIn(token, context)

        dialog = _callable_body(self.form, "Процедура", "ВыполнитьКонтекстноеДействиеУзла")
        for token in (
            "Проверим, воспроизводится ли замедление на клиенте и на сервере 1С",
            "Замер запустится на этом клиенте и на сервере 1С",
            "Медленно только на сервере 1С → проверить загрузку CPU и ограничения vCPU",
            "на обеих сторонах → сравнить железо и среду",
            "мало данных → вопрос стороны остаётся открытым",
        ):
            self.assertIn(token, dialog)

    def test_card_highlights_existing_pair_summary(self):
        question = _callable_body(self.view, "Функция", "СформироватьВопросИДействиеУзла")
        self.assertIn('"Дозамер CPU уже выполнялся: " + ПарнаяСводкаCPU', question)

    def test_native_cpu_completion_refreshes_route_and_restores_node(self):
        for proc_name in (
            "ЗавершитьСборНативныхДиагностикИПаспортаCPU",
            "ПослеИзмеренияНативнойПробыCPU",
        ):
            with self.subTest(proc=proc_name):
                body = _callable_body(self.form, "Процедура", proc_name)
                self.assertIn("ОбновитьГостевойБлокНаСервере();", body)
                self.assertIn("МаршрутВосстановитьВыбраннуюВетвьНаКлиенте();", body)
                self.assertLess(
                    body.index("ОбновитьГостевойБлокНаСервере();"),
                    body.index("МаршрутВосстановитьВыбраннуюВетвьНаКлиенте();"),
                )

    def test_copy_component_summary_wired_and_exported(self):
        button = find_form_element(self.form_root, "КнопкаМаршрутСкопироватьВывод")
        self.assertIsNotNone(button, "нет кнопки КнопкаМаршрутСкопироватьВывод")
        self.assertEqual(
            button.findtext("commandName"),
            "Form.Command.СкопироватьВыводПоКомпоненту",
        )
        field = find_form_element(self.form_root, "ПолеМаршрутВыводКомпонента")
        self.assertIsNotNone(field, "нет поля ПолеМаршрутВыводКомпонента")
        command = find_form_element(self.form_root, "СкопироватьВыводПоКомпоненту")
        self.assertIsNotNone(command, "нет команды СкопироватьВыводПоКомпоненту")
        attribute = find_form_element(self.form_root, "МаршрутВыводКомпонента")
        self.assertIsNotNone(attribute, "нет реквизита МаршрутВыводКомпонента")

        self.assertRegex(
            self.view,
            r"Функция\s+ТекстПоляСтрокиУзла\s*\([^)]*\)\s*Экспорт",
        )
        formatter = _callable_body(self.view, "Функция", "СформироватьВыводПоКомпоненту")
        for token in ("Компонент: ", "Прогон: ", "Измерение:", "Ориентир:", "источник ориентира:", "Границы вывода:"):
            self.assertIn(token, formatter)

        prepare = _callable_body(self.form, "Функция", "ПодготовитьВыводПоКомпонентуНаСервере")
        self.assertIn("БенчмаркФормаПредставлениеКлиентСервер.ТекстПоляСтрокиУзла(", prepare)
        self.assertNotRegex(prepare, r"(?<!\.)ТекстПоляСтрокиУзла\(")

        copy_proc = _callable_body(self.form, "Процедура", "СкопироватьВыводПоКомпоненту")
        self.assertIn("СредстваБуфераОбмена.ИспользованиеДоступно()", copy_proc)
        self.assertIn("СредстваБуфераОбмена.ПоместитьДанныеАсинх(", copy_proc)
        self.assertIn("Элементы.ПолеМаршрутВыводКомпонента.Видимость = Истина", copy_proc)

    # ------------------------------------------------------------------
    # 7. UTF-8 BOM of changed BSL sources
    # ------------------------------------------------------------------
    def test_changed_bsl_keep_utf8_bom(self):
        for path in AFFECTED_BSL:
            with self.subTest(path=path.name):
                self.assertTrue(
                    path.read_bytes().startswith(b"\xef\xbb\xbf"),
                    f"потерян UTF-8 BOM: {path}",
                )


if __name__ == "__main__":
    unittest.main()
