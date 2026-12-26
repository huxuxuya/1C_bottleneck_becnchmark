"""Contract tests for EDT metadata integrity, references, and tech-debt ratchets.

Runs purely against repository files (no 1C/EDT required).
Tech-debt checks use ratchet assertions (`actual.issubset(BASELINE)`) so parallel
cleanup PRs can shrink violations without breaking this test, while any new
violation fails immediately.
"""

from collections import defaultdict
import json
from pathlib import Path
import re
import unittest
from unicodedata import normalize
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
EDT_ROOT = ROOT / "edt"
PROJECTS = ("benchmark", "BenchmarkTests")
YAXUNIT_CONFIG_DIR = ROOT / "tools" / "config"
SCRIPTS_DIR = ROOT / "tools" / "scripts"
MAKEFILE = ROOT / "Makefile"

OBJECT_DIRS = {
    "commonModules": ("CommonModules", "CommonModule"),
    "catalogs": ("Catalogs", "Catalog"),
    "documents": ("Documents", "Document"),
    "dataProcessors": ("DataProcessors", "DataProcessor"),
    "informationRegisters": ("InformationRegisters", "InformationRegister"),
    "accumulationRegisters": ("AccumulationRegisters", "AccumulationRegister"),
    "enums": ("Enums", "Enum"),
    "commonPictures": ("CommonPictures", "CommonPicture"),
    "commonTemplates": ("CommonTemplates", "CommonTemplate"),
    "roles": ("Roles", "Role"),
    "eventSubscriptions": ("EventSubscriptions", "EventSubscription"),
}

SINGULAR_RU_TO_DIR = {
    "Обработка": "DataProcessors",
    "Документ": "Documents",
    "Справочник": "Catalogs",
    "РегистрСведений": "InformationRegisters",
    "РегистрНакопления": "AccumulationRegisters",
    "Перечисление": "Enums",
    "ОбщийМодуль": "CommonModules",
    "ОбщаяКартинка": "CommonPictures",
    "ОбщийМакет": "CommonTemplates",
    "Роль": "Roles",
    "ПодпискаНаСобытие": "EventSubscriptions",
}

PLURAL_RU_TO_DIR = {
    "Обработки": "DataProcessors",
    "Документы": "Documents",
    "Справочники": "Catalogs",
    "РегистрыСведений": "InformationRegisters",
    "РегистрыНакопления": "AccumulationRegisters",
    "Перечисления": "Enums",
    "ОбщиеМодули": "CommonModules",
    "ОбщиеКартинки": "CommonPictures",
    "ОбщиеМакеты": "CommonTemplates",
    "Роли": "Roles",
    "ПодпискиНаСобытие": "EventSubscriptions",
}

ALL_RU_TO_DIR = {**SINGULAR_RU_TO_DIR, **PLURAL_RU_TO_DIR}

_IDENT_CHAR = r"[А-Яа-яЁёA-Za-z0-9_]"
_IDENT = rf"{_IDENT_CHAR}+"
_SINGULAR_ALT = "|".join(sorted(SINGULAR_RU_TO_DIR, key=len, reverse=True))
_PLURAL_ALT = "|".join(sorted(PLURAL_RU_TO_DIR, key=len, reverse=True))
_ALL_RU_ALT = "|".join(sorted(ALL_RU_TO_DIR, key=len, reverse=True))

STRING_META_REF_RE = re.compile(
    rf"(?<![А-Яа-яЁёA-Za-z0-9_.])({_SINGULAR_ALT})\.({_IDENT})"
)
MANAGER_META_REF_RE = re.compile(
    rf"(?<![А-Яа-яЁёA-Za-z0-9_.])({_PLURAL_ALT})\.({_IDENT})"
)
METADATA_TREE_REF_RE = re.compile(
    rf"(?<![А-Яа-яЁёA-Za-z0-9_.])Метаданные\.({_ALL_RU_ALT})\.({_IDENT})"
)
BARE_BM_MODULE_CALL_RE = re.compile(
    rf"(?<![А-Яа-яЁёA-Za-z0-9_.])((?:Бенчмарк|Проба){_IDENT})\.{_IDENT}\s*\("
)
TEST_MODULE_TOKEN_RE = re.compile(
    rf"(?<![А-Яа-яЁёA-Za-z0-9_])(Тест_{_IDENT}|ТестовыеУтилиты{_IDENT_CHAR}*)"
)
MODULES_ASSIGN_RE = re.compile(r"\bMODULES?=([^\s;]+)")
STRING_LITERAL_RE = re.compile(r'"((?:""|[^"])*)"')

# ---------------------------------------------------------------------------
# Tech-debt baselines (ratchets: only shrinking is allowed).
# ---------------------------------------------------------------------------

BASELINE_SYNONYM_DEBT_BENCHMARK = frozenset({
    "Catalogs/Склады",
    "Catalogs/Товары",
    "CommonModules/БенчмаркПроба002НезависимыеИнструкции",
    "CommonModules/БенчмаркПроба003АктивноеОжидание",
    "CommonModules/БенчмаркПроба004СервисноеВремяКороткихЗадач",
    "CommonModules/БенчмаркПроба005ПропускнаяСпособностьОкна",
    "CommonModules/БенчмаркПроба006ПараллельныеЦепочки",
    "CommonModules/БенчмаркПроба007РазбросВремениПорций",
    "CommonModules/БенчмаркПроба008ПервыйБлок",
    "CommonModules/БенчмаркПроба009УстойчиваяСкорость",
    "CommonModules/БенчмаркПроба010ВыбросыВремениПорций",
    "CommonModules/БенчмаркПроба011РасчетнаяЭффективностьvCPU",
    "CommonModules/БенчмаркПроба012CoStopESXi",
    "CommonModules/БенчмаркПроба013АсимметрияvCPU",
    "CommonModules/БенчмаркПроба014УдаленнаяNUMAПамять",
    "CommonModules/БенчмаркПроба015ПолосаNUMA",
    "CommonModules/БенчмаркПроба016ПервичноеРазмещение",
    "CommonModules/БенчмаркПроба017ВытеснениеПамятиХостом",
    "CommonModules/БенчмаркПроба018ЗадержкиКэшейDRAM",
    "CommonModules/БенчмаркПроба019ПолосаЧтенияDRAM",
    "CommonModules/БенчмаркПроба020ПолосаЗаписиDRAM",
    "CommonModules/БенчмаркПроба021ЗадержкаПамятиПодНагрузкой",
    "CommonModules/БенчмаркПроба022ДавлениеНаTLB",
    "CommonModules/БенчмаркПроба023ЛожноеСовместноеИспользование",
    "CommonModules/БенчмаркПроба024СинхронныйReclaim",
    "CommonModules/БенчмаркПроба025ВозвратИзSwap",
    "CommonModules/БенчмаркПроба026СкоростьBSL",
    "CommonModules/БенчмаркПроба027БазоваяЦенаСерверногоВызова",
    "CommonModules/БенчмаркПроба062УправляемаяБлокировкаПоКлючу",
    "CommonModules/БенчмаркПроба063ШиринаУправляемойБлокировки",
    "CommonModules/БенчмаркПроба078СерияСерверныхВызовов",
    "CommonModules/БенчмаркПробыВычисления",
})

BASELINE_SYNONYM_DEBT_BENCHMARK_TESTS = frozenset({
    "CommonModules/Тест_CPU_002_НезависимыеИнструкцииКлиент",
    "CommonModules/Тест_CPU_003_WakeLatencyКлиент",
    "CommonModules/Тест_CPU_004_ReadyQueueКлиент",
    "CommonModules/Тест_CPU_005_CPUQuotaКлиент",
    "CommonModules/Тест_CPU_006_SMTCompetitionКлиент",
    "CommonModules/Тест_CPU_007_CoreMigrationКлиент",
    "CommonModules/Тест_CPU_008_IdleRecoveryКлиент",
    "CommonModules/Тест_CPU_009_SustainedSpeedКлиент",
    "CommonModules/Тест_Проба012_CoStopESXi",
    "CommonModules/Тест_Проба013_АсимметрияvCPU",
    "CommonModules/Тест_Проба014_УдаленнаяNUMAПамять",
    "CommonModules/Тест_Проба015_МежузловаяПолосаNUMA",
    "CommonModules/Тест_Проба016_ПервичноеРазмещение",
    "CommonModules/Тест_Проба017_ВытеснениеПамятиХостом",
    "CommonModules/Тест_Проба018_ЗадержкиКэшейDRAM",
    "CommonModules/Тест_Проба019_ПолосаЧтенияDRAM",
    "CommonModules/Тест_Проба020_ПолосаЗаписиDRAM",
    "CommonModules/Тест_Проба021_ЗадержкаПодНагрузкой",
    "CommonModules/Тест_Проба022_ДавлениеНаTLB",
    "CommonModules/Тест_Проба023_ЛожноеСовместноеИспользование",
    "CommonModules/Тест_Проба024_СинхронныйReclaim",
    "CommonModules/Тест_Проба025_ВозвратИзSwap",
    "CommonModules/Тест_Проба026_СкоростьBSL",
    "CommonModules/Тест_Проба027_БазоваяЦенаСерверногоВызоваКлиент",
    "CommonModules/ТестовыеУтилитыНативнойКомпоненты",
    "CommonModules/ТестовыеУтилитыНативнойКомпонентыКлиент",
})

BASELINE_NAME_PREFIX_DEBT = frozenset({
    "ТестовыеУтилитыНативнойКомпоненты",
    "ТестовыеУтилитыНативнойКомпонентыКлиент",
})

BASELINE_CLIENT_SUFFIX_MISMATCH_BENCHMARK = frozenset()

BASELINE_CLIENT_SUFFIX_MISMATCH_BENCHMARK_TESTS = frozenset({
    "Тест_Проба078_КлиентскоеИзмерение",
    "Тест_Проба086_КлиентскоеИзмерение",
    "Тест_Проба087_КлиентскоеИзмерение",
})

BASELINE_ORDINARY_APP_BENCHMARK = frozenset({
    "БенчмаркВлияниеНагрузок",
    "БенчмаркВозможностиСреды",
    "БенчмаркГенераторДанных",
    "БенчмаркЗаключение",
    "БенчмаркИсполнительНагрузки",
    "БенчмаркИсторияНагрузки",
    "БенчмаркМаршрутДиагностики",
    "БенчмаркПланДиагностики",
    "БенчмаркПравилаДиагностики",
    "БенчмаркПределНагрузки",
    "БенчмаркПроба002НезависимыеИнструкции",
    "БенчмаркПроба003АктивноеОжидание",
    "БенчмаркПроба004СервисноеВремяКороткихЗадач",
    "БенчмаркПроба005ПропускнаяСпособностьОкна",
    "БенчмаркПроба006ПараллельныеЦепочки",
    "БенчмаркПроба007РазбросВремениПорций",
    "БенчмаркПроба008ПервыйБлок",
    "БенчмаркПроба009УстойчиваяСкорость",
    "БенчмаркПроба010ВыбросыВремениПорций",
    "БенчмаркПроба011РасчетнаяЭффективностьvCPU",
    "БенчмаркПроба012CoStopESXi",
    "БенчмаркПроба013АсимметрияvCPU",
    "БенчмаркПроба014УдаленнаяNUMAПамять",
    "БенчмаркПроба015ПолосаNUMA",
    "БенчмаркПроба016ПервичноеРазмещение",
    "БенчмаркПроба017ВытеснениеПамятиХостом",
    "БенчмаркПроба018ЗадержкиКэшейDRAM",
    "БенчмаркПроба019ПолосаЧтенияDRAM",
    "БенчмаркПроба020ПолосаЗаписиDRAM",
    "БенчмаркПроба021ЗадержкаПамятиПодНагрузкой",
    "БенчмаркПроба022ДавлениеНаTLB",
    "БенчмаркПроба023ЛожноеСовместноеИспользование",
    "БенчмаркПроба024СинхронныйReclaim",
    "БенчмаркПроба025ВозвратИзSwap",
    "БенчмаркПроба026СкоростьBSL",
    "БенчмаркПроба029РаспределениеРабочихПроцессов",
    "БенчмаркПроба034ОчередьФоновыхЗаданий",
    "БенчмаркПроба035СборСменыРабочегоПроцессаКлиентСервер",
    "БенчмаркПроба035СменаРабочегоПроцесса",
    "БенчмаркПроба042Хранилище",
    "БенчмаркПроба062УправляемаяБлокировкаПоКлючу",
    "БенчмаркПроба063ШиринаУправляемойБлокировки",
    "БенчмаркПроба070ПолосаОдногоСоединенияКлиентСервер",
    "БенчмаркПроба081КонкуренцияЗаИтоги",
    "БенчмаркПроба083ОграниченияДоступаКДанным",
    "БенчмаркПроба084ОбработчикРасширения",
    "БенчмаркПроба087ЗаполнениеМоделиФормыКлиент",
    "БенчмаркПроба088ГотовностьИнтерфейсаКлиент",
    "БенчмаркПроба089ПутьВебПубликацииКлиентСервер",
    "БенчмаркПробы",
    "БенчмаркПробыВычисления",
    "БенчмаркПрофилиНагрузки",
    "БенчмаркРаботникНагрузки",
    "БенчмаркРаннер",
    "БенчмаркРеестрПроб",
    "БенчмаркСвязиМаршрута",
    "БенчмаркСтатистикаНагрузки",
    "БенчмаркФормаДиагностикиСервер",
    "БенчмаркФормаМаршрутСервер",
    "БенчмаркФормаНативныеПробыСервер",
    "БенчмаркФормаПредставлениеКлиентСервер",
    "БенчмаркФормаПрогонСервер",
    "БенчмаркФормаСтартСервер",
    "БенчмаркХранилищеПрогонов",
    "БенчмаркЯдро",
})

BASELINE_ORDINARY_APP_BENCHMARK_TESTS = frozenset({
    "Тест_CPU_002_НезависимыеИнструкцииКлиент",
    "Тест_CPU_003_WakeLatencyКлиент",
    "Тест_CPU_004_ReadyQueueКлиент",
    "Тест_CPU_005_CPUQuotaКлиент",
    "Тест_CPU_006_SMTCompetitionКлиент",
    "Тест_CPU_007_CoreMigrationКлиент",
    "Тест_CPU_008_IdleRecoveryКлиент",
    "Тест_CPU_009_SustainedSpeedКлиент",
    "Тест_АдреснаяПараФиксации",
    "Тест_БенчмаркФормаПредставление_Клиент",
    "Тест_БенчмаркФормаПредставление_Сервер",
    "Тест_ВыполнитьТестовыйРасчет_КорректнаяСумма",
    "Тест_ВыполнитьТестовыйРасчет_НулевыеИтерации",
    "Тест_ВыполнитьТестовыйРасчет_ОтрицательныеИтерацииИсключение",
    "Тест_ГенераторИПроведениеДокумента_ДвиженияИОчистка",
    "Тест_Гость01_ПаспортСреды",
    "Тест_Гость02_Статистика",
    "Тест_Гость03_Правила",
    "Тест_Гость04_Профили",
    "Тест_Гость05_История",
    "Тест_Гость06_Исполнитель",
    "Тест_Гость07_Предел",
    "Тест_Гость08_Матрица",
    "Тест_Гость09_План",
    "Тест_Гость10_Заключение",
    "Тест_Гость13_Проводка",
    "Тест_ДиагностикиBSL_ИсполнениеПоКодам",
    "Тест_ДиагностикиBSL_ПсевдонимTXSplitCommit",
    "Тест_НативныйAPI_СистемныеМетодыКлиент",
    "Тест_ОбменJSON_БитыйJSON",
    "Тест_ОбменJSON_ВнешнийЭталон",
    "Тест_ОбменJSON_КруговойПеренос",
    "Тест_Проба001_СкоростьОдногоЯдра",
    "Тест_Проба002_НезависимыеИнструкции",
    "Тест_Проба003_АктивноеОжидание",
    "Тест_Проба004_СервисноеВремяКороткихЗадач",
    "Тест_Проба005_ПропускнаяСпособностьВременногоОкна",
    "Тест_Проба006_ПараллельныеЦепочки",
    "Тест_Проба007_РазбросВремениПорций",
    "Тест_Проба008_ПервыйБлокПослеПаузы",
    "Тест_Проба009_УстойчиваяСкорость",
    "Тест_Проба010011_НативныйCPUКлиент",
    "Тест_Проба010_ВыбросыВремениПорций",
    "Тест_Проба011_РасчетнаяЭффективностьvCPU",
    "Тест_Проба012_CoStopESXi",
    "Тест_Проба013_АсимметрияvCPU",
    "Тест_Проба014015_НативнаяNUMAКлиент",
    "Тест_Проба014_УдаленнаяNUMAПамять",
    "Тест_Проба015_МежузловаяПолосаNUMA",
    "Тест_Проба016_ПервичноеРазмещение",
    "Тест_Проба017_ВытеснениеПамятиХостом",
    "Тест_Проба018025_НативнаяПамятьКлиент",
    "Тест_Проба018_ЗадержкиКэшейDRAM",
    "Тест_Проба019_ПолосаЧтенияDRAM",
    "Тест_Проба020_ПолосаЗаписиDRAM",
    "Тест_Проба021_ЗадержкаПодНагрузкой",
    "Тест_Проба022_ДавлениеНаTLB",
    "Тест_Проба023_ЛожноеСовместноеИспользование",
    "Тест_Проба024_СинхронныйReclaim",
    "Тест_Проба025_ВозвратИзSwap",
    "Тест_Проба026_СкоростьBSL",
    "Тест_Проба027_БазоваяЦенаСерверногоВызоваКлиент",
    "Тест_Проба029_РаспределениеРабочихПроцессов",
    "Тест_Проба034_ОчередьФоновыхЗаданий",
    "Тест_Проба035_КонтрактСбораСмены",
    "Тест_Проба035_СменаРабочегоПроцесса",
    "Тест_Проба036046_НативноеХранилищеКлиент",
    "Тест_Проба042ФайловыйВводВывод",
    "Тест_Проба047_ТёплыйИндексныйПоиск",
    "Тест_Проба048_ПромахБуферногоКэша",
    "Тест_Проба049_СканированиеНабора",
    "Тест_Проба050_СелективностьЗапроса",
    "Тест_Проба051_ПовторноеИспользованиеЗапроса",
    "Тест_Проба052_ПодготовкаЗапроса",
    "Тест_Проба053_ИндексныйДоступИОбход",
    "Тест_Проба054_МасштабированиеСортировки",
    "Тест_Проба055_МасштабированиеГруппировки",
    "Тест_Проба056_ОжиданиеMemoryGrant",
    "Тест_Проба057_СтоимостьИндексируемойЗаписи",
    "Тест_Проба059_ОдиночнаяФиксация",
    "Тест_Проба060_ПакетнаяФиксация",
    "Тест_Проба061_ПодтверждениеРеплики",
    "Тест_Проба062_УправляемаяБлокировкаПоКлючу",
    "Тест_Проба063_ШиринаУправляемойБлокировки",
    "Тест_Проба064_БлокировкаСтрокиСУБД",
    "Тест_Проба065_РаботаВТранзакции",
    "Тест_Проба066_ЦепочкаОжиданий",
    "Тест_Проба068_ЗаписьОдногоКлюча",
    "Тест_Проба070_ПолосаОдногоСоединенияКлиент",
    "Тест_Проба071072_НативнаяСетьКлиент",
    "Тест_Проба074_ЧувствительностьРазмеруСообщенияКлиент",
    "Тест_Проба077_КонтекстФормыКлиент",
    "Тест_Проба078_КлиентскоеИзмерение",
    "Тест_Проба078_ПакетнаяИОдиночнаяОбработка",
    "Тест_Проба081_КонкуренцияЗаИтоги",
    "Тест_Проба083_RLS",
    "Тест_Проба083_ОграниченияДоступаКДанным",
    "Тест_Проба083_ПодготовкаRLS",
    "Тест_Проба084_СтоимостьОбработчикаРасширения",
    "Тест_Проба086_КлиентскоеИзмерение",
    "Тест_Проба087_КлиентскоеИзмерение",
    "Тест_Проба088_ГотовностьИнтерфейсаКлиент",
    "Тест_Проба089_ПутьВебПубликацииКлиент",
    "Тест_ПробаОдинПотокBSL_ДетерминированныйРезультат",
    "Тест_ПробаРабочийНаборКоллекции_КорректныеМетрики",
    "Тест_ПробаФиксацияТранзакции_ПакетИРаздельно",
    "Тест_ПробыЗапросовБД_ТочечныйИГруппировка",
    "Тест_Раннер_TXПараПовторыИМедиана",
    "Тест_Раннер_ОценкаПоказателяИБаллы",
    "Тест_Раннер_ПолныйПрогонСЗаписьюВРегистр",
    "Тест_СравнениеСохранённыхПрогонов",
    "Тест_ФормаЗапускБенчмарка_ОткрытиеИЗапускКлиент",
    "Тест_ФормаПодсказкаТриасса_КонтрактКлиент",
    "Тест_ХранилищеПрогонов_Контракт",
    "ТестовыеУтилитыНативнойКомпонентыКлиент",
})

BASELINE_SERVICE_STANDARD_COMMANDS = frozenset({
    "Catalogs/Проба083ДанныеДоступа",
    "DataProcessors/Проба070ПолосаОдногоСоединения",
    "DataProcessors/Проба074ЧувствительностьРазмеруСообщения",
    "DataProcessors/Проба077КонтекстФормы",
    "DataProcessors/Проба086РаспаковкаОтвета",
    "DataProcessors/Проба088ГотовностьИнтерфейса",
    "Documents/Проба084ОбработчикРасширения",
    "InformationRegisters/ПаспортаСистем",
    "InformationRegisters/ПоказателиПопыток",
    "InformationRegisters/ПопыткиПроб",
    "InformationRegisters/РезультатыПроб042",
    "InformationRegisters/РезультатыПрогонов",
    "InformationRegisters/РезультатыФайловойПроб042",
    "InformationRegisters/РядыИзмерений",
})


def _nfc(text: str) -> str:
    return normalize("NFC", text)


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _read_bool(elem: ET.Element, tag: str) -> bool:
    return (elem.findtext(f"{{*}}{tag}") or "").strip().lower() == "true"


def _project_src(project: str) -> Path:
    return EDT_ROOT / project / "src"


def _load_objects_by_dir(project: str) -> dict[str, set[str]]:
    src = _project_src(project)
    result: dict[str, set[str]] = {}
    for dirname, _prefix in OBJECT_DIRS.values():
        folder = src / dirname
        if folder.is_dir():
            result[dirname] = {_nfc(p.name) for p in folder.iterdir() if p.is_dir()}
        else:
            result[dirname] = set()
    return result


def _strip_bsl_comments(text: str) -> str:
    out_lines: list[str] = []
    for line in text.splitlines():
        in_str = False
        i = 0
        buf: list[str] = []
        while i < len(line):
            ch = line[i]
            if ch == '"':
                if in_str and i + 1 < len(line) and line[i + 1] == '"':
                    buf.append('""')
                    i += 2
                    continue
                in_str = not in_str
                buf.append(ch)
            elif not in_str and ch == "/" and i + 1 < len(line) and line[i + 1] == "/":
                break
            else:
                buf.append(ch)
            i += 1
        out_lines.append("".join(buf))
    return "\n".join(out_lines)


def _collect_synonym_debt(project: str) -> set[str]:
    src = _project_src(project)
    debt: set[str] = set()
    for mdo in sorted(src.rglob("*.mdo")):
        rel = mdo.relative_to(src)
        if len(rel.parts) != 3:
            continue
        root = ET.parse(mdo).getroot()
        raw_name = root.findtext("{*}name")
        if raw_name is None:
            continue
        name = _nfc(raw_name.strip())
        values = [
            _nfc((syn.findtext("{*}value") or "").strip())
            for syn in root.findall("{*}synonym")
        ]
        if not values or all(v == "" for v in values) or any(v == name for v in values):
            debt.add(f"{rel.parts[0]}/{name}")
    return debt


def _collect_client_suffix_mismatches(project: str) -> set[str]:
    mismatches: set[str] = set()
    modules_dir = _project_src(project) / "CommonModules"
    for mdo in sorted(modules_dir.glob("*/*.mdo")):
        root = ET.parse(mdo).getroot()
        name = _nfc((root.findtext("{*}name") or "").strip())
        is_client = _read_bool(root, "clientManagedApplication")
        is_server = _read_bool(root, "server")
        if is_client and is_server:
            ok = name.endswith("КлиентСервер")
        elif name.endswith("КлиентСервер"):
            ok = False
        else:
            ok = is_client == name.endswith("Клиент")
        if not ok:
            mismatches.add(name)
    return mismatches


def _collect_ordinary_app_modules(project: str) -> set[str]:
    cfg_root = ET.parse(_project_src(project) / "Configuration" / "Configuration.mdo").getroot()
    if (cfg_root.findtext("{*}defaultRunMode") or "").strip() != "ManagedApplication":
        return set()
    flagged: set[str] = set()
    modules_dir = _project_src(project) / "CommonModules"
    for mdo in sorted(modules_dir.glob("*/*.mdo")):
        root = ET.parse(mdo).getroot()
        if _read_bool(root, "clientOrdinaryApplication"):
            flagged.add(_nfc((root.findtext("{*}name") or "").strip()))
    return flagged


def _collect_service_standard_commands(project: str) -> set[str]:
    src = _project_src(project)
    flagged: set[str] = set()
    for mdo in sorted(src.rglob("*.mdo")):
        rel = mdo.relative_to(src)
        if len(rel.parts) != 3:
            continue
        root = ET.parse(mdo).getroot()
        name = _nfc((root.findtext("{*}name") or "").strip())
        is_service = name.startswith("Проба") or rel.parts[0] == "InformationRegisters"
        if is_service and _read_bool(root, "useStandardCommands"):
            flagged.add(f"{rel.parts[0]}/{name}")
    return flagged


class MetadataContractsTests(unittest.TestCase):
    def assertRatchet(self, actual: set[str], baseline: frozenset[str], label: str) -> None:
        added = sorted(actual - baseline)
        self.assertTrue(
            actual.issubset(baseline),
            f"{label}: найдены новые нарушения ({len(added)}): {added}",
        )

    def test_mdo_folders_match_configuration_mdo(self) -> None:
        for project in PROJECTS:
            with self.subTest(project=project):
                src = _project_src(project)
                cfg_root = ET.parse(src / "Configuration" / "Configuration.mdo").getroot()
                cfg_entries: dict[str, list[str]] = defaultdict(list)
                for child in cfg_root:
                    tag = _local_tag(child.tag)
                    if tag in OBJECT_DIRS and child.text:
                        cfg_entries[tag].append(_nfc(child.text.strip()))

                issues: list[str] = []
                for cfg_tag, (dirname, prefix) in OBJECT_DIRS.items():
                    disk_dir = src / dirname
                    disk_objects: set[str] = set()
                    if disk_dir.exists():
                        for entry in sorted(disk_dir.iterdir()):
                            if not entry.is_dir():
                                issues.append(f"non-dir in {dirname}: {entry.name}")
                                continue
                            folder_name = _nfc(entry.name)
                            disk_objects.add(folder_name)
                            mdo_path = entry / f"{entry.name}.mdo"
                            if not mdo_path.is_file():
                                issues.append(f"missing mdo: {mdo_path.relative_to(ROOT)}")
                                continue
                            mdo_root = ET.parse(mdo_path).getroot()
                            mdo_name = mdo_root.findtext("{*}name")
                            if mdo_name is None or _nfc(mdo_name.strip()) != folder_name:
                                issues.append(
                                    f"name mismatch in {mdo_path.relative_to(ROOT)}: "
                                    f"folder={folder_name!r}, name={mdo_name!r}"
                                )

                    cfg_list = cfg_entries[cfg_tag]
                    if len(cfg_list) != len(set(cfg_list)):
                        seen: set[str] = set()
                        dups = sorted({x for x in cfg_list if x in seen or seen.add(x)})
                        issues.append(f"duplicate entries in Configuration.mdo/{cfg_tag}: {dups}")

                    bad_prefix = [x for x in cfg_list if not x.startswith(f"{prefix}.")]
                    if bad_prefix:
                        issues.append(f"bad prefix in Configuration.mdo/{cfg_tag}: {bad_prefix}")

                    cfg_names = {x.split(".", 1)[1] for x in cfg_list if x.startswith(f"{prefix}.")}
                    only_disk = sorted(disk_objects - cfg_names)
                    only_cfg = sorted(cfg_names - disk_objects)
                    if only_disk:
                        issues.append(f"orphan on disk in {dirname}: {only_disk}")
                    if only_cfg:
                        issues.append(f"dead entry in Configuration.mdo/{cfg_tag}: {only_cfg}")

                self.assertEqual(issues, [], f"{project}: " + "; ".join(issues))

    def test_uuids_are_unique_within_each_project(self) -> None:
        for project in PROJECTS:
            with self.subTest(project=project):
                src = _project_src(project)
                locations: dict[str, list[str]] = defaultdict(list)
                for mdo in sorted(src.rglob("*.mdo")):
                    tree = ET.parse(mdo)
                    for elem in tree.iter():
                        uuid_val = elem.attrib.get("uuid")
                        if uuid_val:
                            locations[uuid_val.lower()].append(
                                f"{mdo.relative_to(src)}:{_local_tag(elem.tag)}"
                            )
                duplicates = {u: locs for u, locs in locations.items() if len(locs) > 1}
                self.assertEqual(duplicates, {}, f"{project}: duplicate UUIDs: {duplicates}")

    def test_benchmark_tests_references_to_benchmark_exist(self) -> None:
        bm_objects = _load_objects_by_dir("benchmark")
        bm_modules = bm_objects["CommonModules"]
        bt_modules = _load_objects_by_dir("BenchmarkTests")["CommonModules"]
        bad_refs: list[str] = []

        for bsl in sorted(_project_src("BenchmarkTests").rglob("*.bsl")):
            rel = bsl.relative_to(ROOT)
            clean = _strip_bsl_comments(bsl.read_text(encoding="utf-8-sig"))

            for lit_match in STRING_LITERAL_RE.finditer(clean):
                literal = lit_match.group(1)
                for m in STRING_META_REF_RE.finditer(literal):
                    kind, name = m.group(1), _nfc(m.group(2))
                    if name not in bm_objects[SINGULAR_RU_TO_DIR[kind]]:
                        line_no = clean.count("\n", 0, lit_match.start()) + 1
                        bad_refs.append(f"{rel}:{line_no}: {kind}.{name}")

            no_strings = STRING_LITERAL_RE.sub('""', clean)
            for rx, mapping in (
                (MANAGER_META_REF_RE, PLURAL_RU_TO_DIR),
                (METADATA_TREE_REF_RE, ALL_RU_TO_DIR),
            ):
                for m in rx.finditer(no_strings):
                    kind, name = m.group(1), _nfc(m.group(2))
                    if name not in bm_objects[mapping[kind]]:
                        line_no = no_strings.count("\n", 0, m.start()) + 1
                        bad_refs.append(f"{rel}:{line_no}: {kind}.{name}")

            for m in BARE_BM_MODULE_CALL_RE.finditer(no_strings):
                ident = _nfc(m.group(1))
                if ident not in bm_modules and ident not in bt_modules:
                    line_no = no_strings.count("\n", 0, m.start()) + 1
                    bad_refs.append(f"{rel}:{line_no}: CommonModule.{ident}")

        self.assertEqual(bad_refs, [], "Несуществующие ссылки BenchmarkTests -> benchmark:\n" + "\n".join(bad_refs))

    def test_yaxunit_configs_reference_existing_modules(self) -> None:
        bt_modules = _load_objects_by_dir("BenchmarkTests")["CommonModules"]
        configs = sorted(YAXUNIT_CONFIG_DIR.glob("yaxunit*.json"))
        self.assertGreaterEqual(len(configs), 7, f"Expected >=7 yaxunit*.json, got {len(configs)}")

        missing: list[str] = []
        for cfg_path in configs:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            for module in data.get("filter", {}).get("modules", []):
                name = _nfc(module)
                if name not in bt_modules:
                    missing.append(f"{cfg_path.relative_to(ROOT)}: {name}")
        self.assertEqual(missing, [], "Мёртвые модули в yaxunit*.json:\n" + "\n".join(missing))

    def test_scripts_and_makefile_reference_existing_modules(self) -> None:
        bt_modules = _load_objects_by_dir("BenchmarkTests")["CommonModules"]
        bad: list[str] = []

        # check_guest13_junit.py lists testcase names inside TARGET, not separate modules.
        guest13_script = SCRIPTS_DIR / "check_guest13_junit.py"
        guest13_allowed_methods: set[str] = set()
        if guest13_script.is_file():
            g_text = guest13_script.read_text(encoding="utf-8")
            target_m = re.search(r'TARGET\s*=\s*"([^"]+)"', g_text)
            if target_m:
                target_mod = _nfc(target_m.group(1))
                if target_mod in bt_modules:
                    target_bsl = _project_src("BenchmarkTests") / "CommonModules" / target_mod / "Module.bsl"
                    bsl_text = target_bsl.read_text(encoding="utf-8-sig")
                    for tok in TEST_MODULE_TOKEN_RE.findall(g_text):
                        tok_nfc = _nfc(tok)
                        if tok_nfc != target_mod and tok_nfc in bsl_text:
                            guest13_allowed_methods.add(tok_nfc)

        targets = [p for p in sorted(SCRIPTS_DIR.iterdir()) if p.is_file()] + [MAKEFILE]
        for path in targets:
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            rel = path.relative_to(ROOT)
            for line_no, line in enumerate(content.splitlines(), 1):
                for assign in MODULES_ASSIGN_RE.finditer(line):
                    rhs = assign.group(1)
                    if any(ch in rhs for ch in "$<>[]") or "..." in rhs:
                        continue
                    for item in rhs.split(","):
                        name = _nfc(item.strip())
                        if name and name not in bt_modules:
                            bad.append(f"{rel}:{line_no}: MODULES -> {name}")
                for tok in TEST_MODULE_TOKEN_RE.finditer(line):
                    name = _nfc(tok.group(1))
                    if name in bt_modules:
                        continue
                    if path == guest13_script and name in guest13_allowed_methods:
                        continue
                    bad.append(f"{rel}:{line_no}: {name}")

        self.assertEqual(bad, [], "Мёртвые ссылки на модули BenchmarkTests:\n" + "\n".join(sorted(set(bad))))

    def test_ratchet_synonym_not_empty_or_equal_to_name(self) -> None:
        self.assertRatchet(
            _collect_synonym_debt("benchmark"),
            BASELINE_SYNONYM_DEBT_BENCHMARK,
            "edt/benchmark synonym==name или пустой",
        )
        self.assertRatchet(
            _collect_synonym_debt("BenchmarkTests"),
            BASELINE_SYNONYM_DEBT_BENCHMARK_TESTS,
            "edt/BenchmarkTests synonym==name или пустой",
        )

    def test_ratchet_benchmark_tests_name_prefix(self) -> None:
        cfg_root = ET.parse(_project_src("BenchmarkTests") / "Configuration" / "Configuration.mdo").getroot()
        prefix = _nfc((cfg_root.findtext("{*}namePrefix") or "").strip())
        self.assertEqual(prefix, "Тест_")
        violations = {
            name
            for name in _load_objects_by_dir("BenchmarkTests")["CommonModules"]
            if not name.startswith(prefix)
        }
        self.assertRatchet(violations, BASELINE_NAME_PREFIX_DEBT, f"BenchmarkTests namePrefix {prefix!r}")

    def test_ratchet_client_managed_flag_matches_suffix(self) -> None:
        self.assertRatchet(
            _collect_client_suffix_mismatches("benchmark"),
            BASELINE_CLIENT_SUFFIX_MISMATCH_BENCHMARK,
            "edt/benchmark clientManagedApplication <=> Клиент/КлиентСервер",
        )
        self.assertRatchet(
            _collect_client_suffix_mismatches("BenchmarkTests"),
            BASELINE_CLIENT_SUFFIX_MISMATCH_BENCHMARK_TESTS,
            "edt/BenchmarkTests clientManagedApplication <=> Клиент/КлиентСервер",
        )

    def test_ratchet_no_ordinary_application_flag(self) -> None:
        self.assertRatchet(
            _collect_ordinary_app_modules("benchmark"),
            BASELINE_ORDINARY_APP_BENCHMARK,
            "edt/benchmark clientOrdinaryApplication=true",
        )
        self.assertRatchet(
            _collect_ordinary_app_modules("BenchmarkTests"),
            BASELINE_ORDINARY_APP_BENCHMARK_TESTS,
            "edt/BenchmarkTests clientOrdinaryApplication=true",
        )

    def test_ratchet_service_objects_standard_commands(self) -> None:
        self.assertRatchet(
            _collect_service_standard_commands("benchmark"),
            BASELINE_SERVICE_STANDARD_COMMANDS,
            "edt/benchmark useStandardCommands=true на служебных объектах",
        )


if __name__ == "__main__":
    unittest.main()
