"""Проверка фактических серверных тестов Гостя 13 в JUnit YAxUnit."""

import argparse
import xml.etree.ElementTree as ET

TARGET = "Тест_Гость13_Проводка"
EXPECTED = {
    TARGET: f"{TARGET}.{TARGET}",
    "Тест_Гость13_ЛестницаПределаЖивая": (
        f"{TARGET}.Тест_Гость13_ЛестницаПределаЖивая"),
    "Тест_Гость13_ФоновыйПрогонСохраняетБлок": (
        f"{TARGET}.Тест_Гость13_ФоновыйПрогонСохраняетБлок"),
}


def check(root):
    suites = [s for s in root.iter("testsuite") if s.get("classname") == TARGET]
    if len(suites) != 1:
        raise ValueError("Ожидался один набор Гостя 13")
    suite = suites[0]
    cases = suite.findall("testcase")
    if len(cases) != len(EXPECTED) or suite.get("tests") != str(len(EXPECTED)):
        raise ValueError(f"Ожидалось {len(EXPECTED)} теста Гостя 13")
    if {case.get("name") for case in cases} != set(EXPECTED):
        raise ValueError("Состав testcase Гостя 13 не совпадает с ожидаемым")
    for case in cases:
        if (case.get("context") != "Сервер"
                or case.get("classname") != EXPECTED[case.get("name")]):
            raise ValueError(
                "Содержимое testcase не соответствует серверному тесту Гостя 13")
    for tag in ("error", "failure", "skipped"):
        counter = tag if tag == "skipped" else tag + "s"
        if suite.get(counter) != "0" or suite.find(f".//{tag}") is not None:
            raise ValueError(f"Гость 13 не прошёл проверку {counter}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("junit")
    try:
        check(ET.parse(parser.parse_args().junit).getroot())
    except (OSError, ET.ParseError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{TARGET} OK")
