"""Static guard for the TX probe's post-timer readback boundary.

Runtime behavior is exercised by the YAxUnit address-pair test. These checks
only pin down that persisted-data verification remains outside the timed write
interval and that the result exposes separately named expected/actual fields.
"""

from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркПробы/Module.bsl"
YAX_TEST = ROOT / "edt/BenchmarkTests/src/CommonModules/Тест_АдреснаяПараФиксации/Module.bsl"


def function_body(source: str, signature: str, next_signature: str) -> str:
    start = source.index(signature)
    end = source.index(next_signature, start)
    return source[start:end]


class TxReadbackRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.probe_source = PROBE.read_text(encoding="utf-8")
        cls.probe = function_body(
            cls.probe_source,
            "Функция ПробаФиксацияТранзакции(",
            "Функция ПодтвердитьСохранённыеДокументыTX(",
        )
        cls.verifier = function_body(
            cls.probe_source,
            "Функция ПодтвердитьСохранённыеДокументыTX(",
            "// Проба 6",
        )
        cls.yax_test = YAX_TEST.read_text(encoding="utf-8")

    def test_readback_happens_after_the_timer_stops(self) -> None:
        timer_stop = self.probe.index("КонецМс = ТекущаяУниверсальнаяДатаВМиллисекундах();")
        readback = self.probe.index("ПодтвердитьСохранённыеДокументыTX(", timer_stop)
        self.assertLess(timer_stop, readback)

    def test_result_keeps_expected_and_actual_metrics_separate(self) -> None:
        self.assertIn('"ОжидаемаяКонтрольнаяСумма", КонтрольнаяСумма', self.probe)
        self.assertIn('"ФактическаяКонтрольнаяСумма",', self.probe)
        self.assertIn('"ФактическоеЧислоДокументов",', self.probe)
        self.assertIn('"ФактическоеЧислоСтрок",', self.probe)

    def test_verifier_uses_exact_refs_and_checks_each_saved_row(self) -> None:
        self.assertIn("ОжидаемыйДокумент.Ссылка.ПолучитьОбъект()", self.verifier)
        self.assertIn("ОжидаемыеДокументы.Количество() <> ПлановоеЧислоДокументов", self.verifier)
        for field in ("Товар", "Количество", "Цена", "Сумма"):
            self.assertIn(f"ФактическаяСтрокаДокумента.{field} <> ОжидаемаяСтрокаДокумента.{field}", self.verifier)
        self.assertIn("ФактическаяКонтрольнаяСумма <> ОжидаемаяКонтрольнаяСумма", self.verifier)
        self.assertIn("ОжидаемыеДокументы[ИндексДокумента].Ссылка = Документ.Ссылка", self.probe)

    def test_yaxunit_exercises_both_commit_modes_and_checks_readback(self) -> None:
        self.assertIn('"Тест_АдреснаяПараФиксации_ПодтверждаетЗаписанныеДанные"', self.yax_test)
        self.assertIn("СправочникиБазы.Склады[0], 2, Ложь, ИдентификаторСерии", self.yax_test)
        self.assertIn("СправочникиБазы.Склады[0], 2, Истина, ИдентификаторСерии", self.yax_test)
        for field in (
            "ФактическоеЧислоДокументов",
            "ФактическоеЧислоСтрок",
            "ФактическаяКонтрольнаяСумма",
        ):
            self.assertIn(field, self.yax_test)


if __name__ == "__main__":
    unittest.main()
