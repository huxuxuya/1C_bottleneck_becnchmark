"""Regression tests for top-bar profile selection, heavy-profile confirmation, and runner wiring."""

import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
FORM_MODULE = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
PROFILES_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркПрофилиНагрузки/Module.bsl"
PLAN_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркПланДиагностики/Module.bsl"
EXECUTOR_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркИсполнительНагрузки/Module.bsl"
CATALOG_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркКаталогДиагностики/Module.bsl"
ROUTE_SERVER_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаМаршрутСервер/Module.bsl"
RUN_SERVER_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаПрогонСервер/Module.bsl"
RUNNER_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"
BG_RUNNER_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннерФоновыеЗадания/Module.bsl"
PROFILES_CONFIG_DIR = ROOT / "tools/config/profiles"


def _extract_proc(text: str, kind: str, name: str) -> str:
    end_kw = "КонецФункции" if kind == "Функция" else "КонецПроцедуры"
    match = re.search(
        rf"(?is){kind}\s+{re.escape(name)}\s*\([^)]*\)(?:\s+Экспорт)?(.*?){end_kw}",
        text,
    )
    if not match:
        raise AssertionError(f"{kind} {name} not found")
    return match.group(1)


class ProfileSelectionContractTests(unittest.TestCase):
    def test_every_form_dropdown_profile_is_defined_in_bsl_and_json(self):
        form_text = FORM_MODULE.read_text(encoding="utf-8-sig")
        profiles_text = PROFILES_MODULE.read_text(encoding="utf-8-sig")
        plan_text = PLAN_MODULE.read_text(encoding="utf-8-sig")

        dropdown_codes = re.findall(
            r'Элементы\.ПолеГостьКодПрофиля\.СписокВыбора\.Добавить\(\s*"([^"]+)"',
            form_text,
        )
        self.assertGreaterEqual(len(dropdown_codes), 4)
        self.assertIn("guest-fast-single", dropdown_codes)
        self.assertIn("guest-full-single", dropdown_codes)
        self.assertIn("guest-posting", dropdown_codes)
        self.assertIn("guest-mixed", dropdown_codes)

        get_profile_body = _extract_proc(profiles_text, "Функция", "ПолучитьПрофиль")
        for code in dropdown_codes:
            self.assertIn(
                f'"{code.upper()}"',
                get_profile_body,
                f"Profile {code} from dropdown missing in БенчмаркПрофилиНагрузки.ПолучитьПрофиль",
            )
            self.assertIn(
                f'"{code.upper()}"',
                plan_text,
                f"Profile {code} from dropdown missing in БенчмаркПланДиагностики",
            )
            cfg_path = PROFILES_CONFIG_DIR / f"{code}.json"
            self.assertTrue(cfg_path.is_file(), f"Missing JSON config mirror: {cfg_path}")
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(cfg.get("КодПрофиля"), code)
            self.assertEqual(cfg.get("ВерсияКонтракта"), "guest/1")
            self.assertEqual(cfg.get("ВерсияПрофилей"), "guest-profiles/2")
            ops = cfg.get("Операции", [])
            self.assertGreater(len(ops), 0)
            share_sum = sum(float(op["ДоляСмеси"]) for op in ops)
            self.assertAlmostEqual(share_sum, 1.0, places=6, msg=f"Invalid mix sum for {code}")

    def test_guest_full_single_is_single_worker_non_parallel_everywhere(self):
        profiles_text = PROFILES_MODULE.read_text(encoding="utf-8-sig")
        executor_text = EXECUTOR_MODULE.read_text(encoding="utf-8-sig")

        check_body = _extract_proc(profiles_text, "Функция", "ПроверитьПрофиль")
        self.assertIn("GUEST-FULL-SINGLE", check_body)
        self.assertIn("GUEST-FULL-SINGLE", executor_text)

        cfg = json.loads((PROFILES_CONFIG_DIR / "guest-full-single.json").read_text(encoding="utf-8"))
        self.assertFalse(cfg["РежимТяжёлый"])
        self.assertFalse(cfg["СоздаватьПараллельнуюНагрузку"])
        self.assertEqual(cfg["ЗапрошеноРаботников"], 1)
        self.assertEqual(cfg["ПределЧислаЗаданийПрофиля"], 1)

    def test_heavy_profile_selection_reaches_confirmation_dialog(self):
        form_text = FORM_MODULE.read_text(encoding="utf-8-sig")

        info_body = _extract_proc(form_text, "Функция", "ПолучитьСведенияПрофиляГостяНаСервере")
        self.assertIn("ТребуетПодтверждения", info_body)
        self.assertIn("ТолькоОжиданиеПодтверждения", info_body)
        self.assertIn('ПрофильСПодтверждением.Вставить("ПодтвержденаИзолированнаяТестоваяИБ", Истина)', info_body)
        self.assertIn("Результат.Доступно = Истина;", info_body)

        change_body = _extract_proc(form_text, "Процедура", "ПолеГостьКодПрофиляПриИзменении")
        self.assertIn("ПолучитьСведенияПрофиляГостяНаСервере(КодЗапрошенный, ПодтверждёнТекущий)", change_body)
        self.assertIn("ПодтвердитьГостевойТяжёлыйПрофиль(Неопределено);", change_body)

        answer_body = _extract_proc(form_text, "Процедура", "ПодтвердитьГостевойПрофильПослеОтвета")
        self.assertIn("ПолучитьСведенияПрофиляГостяНаСервере(ГостьКодПрофиля, Истина)", answer_body)
        self.assertIn("Элементы.ПолеСтартПредполёт.Заголовок =", answer_body)

    def test_confirmation_flag_is_forwarded_to_catalog_and_background_runner(self):
        form_text = FORM_MODULE.read_text(encoding="utf-8-sig")
        catalog_text = CATALOG_MODULE.read_text(encoding="utf-8-sig")
        route_text = ROUTE_SERVER_MODULE.read_text(encoding="utf-8-sig")
        run_server_text = RUN_SERVER_MODULE.read_text(encoding="utf-8-sig")
        runner_text = RUNNER_MODULE.read_text(encoding="utf-8-sig")
        bg_text = BG_RUNNER_MODULE.read_text(encoding="utf-8-sig")

        run_body = _extract_proc(form_text, "Процедура", "ВыполнитьПрогон")
        idx_capture = run_body.index("ТяжёлыйПрофильПодтверждёнНаЗапуск =")
        idx_reset = run_body.index("ГостьПодтвержденаИзолированнаяИБ = Ложь;")
        self.assertLess(idx_capture, idx_reset, "Must capture confirmation before resetting one-time flag")
        self.assertIn("ЗапуститьПрогонВФонеНаСервере(\n", run_body)
        self.assertIn("ТяжёлыйПрофильПодтверждёнНаЗапуск", run_body)

        self.assertIn("Знач ПодтвержденаИзолированнаяИБ = Ложь", catalog_text)
        self.assertIn("Знач ПодтвержденаИзолированнаяИБ = Ложь", route_text)
        self.assertIn("Знач ПодтвержденаИзолированнаяИБ = Ложь", run_server_text)
        self.assertIn("Знач ПодтвержденаИзолированнаяИБ = Ложь", runner_text)
        self.assertIn("Знач ПодтвержденаИзолированнаяИБ = Ложь", bg_text)

        bg_body = _extract_proc(bg_text, "Процедура", "ВыполнитьПрогонВФоне")
        self.assertIn('КодПрофиляНорм = "guest-mixed" И ПодтвержденаИзолированнаяИБ = Истина', bg_body)
        self.assertIn('ПрофильНагрузки.Вставить("ПодтвержденаИзолированнаяТестоваяИБ", Истина)', bg_body)
        self.assertIn('ЗначениеПоляСтруктуры(СнимокПрофиля, "Доступно", Ложь) = Истина', bg_body)

    def test_sync_fallback_forwards_profile_and_supports_full_single(self):
        form_text = FORM_MODULE.read_text(encoding="utf-8-sig")
        run_server_text = RUN_SERVER_MODULE.read_text(encoding="utf-8-sig")

        form_sync_body = _extract_proc(form_text, "Процедура", "ВыполнитьПрогонНаСервере")
        self.assertIn("ГостьКодПрофиля", form_sync_body)

        server_sync_body = _extract_proc(run_server_text, "Функция", "ВыполнитьПрогонНаСервере")
        self.assertIn('"guest-full-single"', server_sync_body)
        self.assertIn("БенчмаркДиагностикиBSL.ВыполнитьПрогон(ИдентификаторПрогона)", server_sync_body)


if __name__ == "__main__":
    unittest.main()
