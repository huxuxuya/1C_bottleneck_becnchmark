# CLI-запуск замеров (командный режим)

Режим командной строки позволяет запустить прогон бенчмарков без ручных кликов в интерфейсе, получить **один** валидный JSON-артефакт схемы `BenchmarkRun/1` и автоматически закрыть клиент 1С.

Реализация:
- Клиентский перехватчик: `edt/benchmark/src/Configuration/ManagedApplicationModule.bsl` (`ПриНачалеРаботыСистемы`).
- Серверный модуль: `edt/benchmark/src/CommonModules/БенчмаркCLIВызовСервера/Module.bsl` (`ВыполнитьПрогонДляCLI`).

## Параметр запуска `/C`

Передаётся строка пар `ключ=значение`, разделённых `;`:

| Ключ | Обязательность | Описание | По умолчанию |
|---|---|---|---|
| `mode` | Да | Для активации режима должно быть `bench` (без учёта регистра). Любые другие значения `/C` (например, YAxUnit `RunUnitTests=...`) не перехватываются. | — |
| `out` | Да | Путь к итоговому JSON-файлу (`UTF-8`). Запись выполняется **на стороне клиента** (удобно для схемы клиент на MacBook → сервер в Docker). | — |
| `label` | Нет | Метка стенда (`mac-docker-pg`, `mac-file`, `mac-client-docker-pg`, `ci-file`). | `cli` |
| `run_id` | Нет | Явный идентификатор прогона. Если не задан — формируется `<label>-<yyyyMMdd-HHmmss>`. | авто |
| `scale` | Нет | Масштаб нагрузки (`> 0`). | `1` |
| `probes` | Нет | `ALL` или список кодов проб через запятую (например, `CPU_FIXED_PACKAGE,BSL_SPEED`). | `ALL` |
| `client` | Нет | Подпись типа клиента в паспорте прогона. | `Тонкий клиент (CLI)` |

## Примеры запуска

### Файловая ИБ (macOS / Linux)
```bash
1cv8c ENTERPRISE /F "/path/to/ib" /DisableStartupDialogs /DisableStartupMessages \
  /C "mode=bench;label=mac-file;scale=1;probes=ALL;out=/path/to/mac-file.json"
```

### Файловая ИБ (Windows CI)
```powershell
& $clientPath ENTERPRISE /F "$ibDir" /DisableStartupDialogs /DisableStartupMessages `
  /C "mode=bench;label=ci-file;scale=1;probes=ALL;out=$outJson"
```

### Клиент-серверная ИБ (PostgreSQL в Docker или клиент MacBook → Docker)
```bash
1cv8c ENTERPRISE /S "server:1541/benchmark_ib" /DisableStartupDialogs /DisableStartupMessages \
  /C "mode=bench;label=mac-client-docker-pg;scale=1;probes=ALL;out=/path/to/mac-client-docker-pg.json"
```

## Формат итогового JSON

Артефакт сохраняет совместимость со схемой `BenchmarkRun/1` (принимается существующим импортом `БенчмаркРаннер.ЗагрузитьПрогонИзJSON`) и дополнительно содержит объект `МетаданныеCLI`:

- `МеткаСтенда`, `МасштабНагрузки`, `ФильтрПроб`, `ТипКлиента`
- `ВерсияКонфигурации`, `РежимИБ`, `ТипСУБД`
- `КоличествоПроб`, `ДлительностьСек`, `ВыходнойФайл`
- `ОбщийБалл`, `ГлавноеУзкоеМесто` (при успешном завершении)
- `Успешно`, `Ошибка`

При сбое во время прогона клиент всё равно записывает валидный JSON-файл со `СтатусПрогона: "ОшибкаCLI"` и текстом ошибки, после чего закрывается через `ЗавершитьРаботуСистемы(Ложь)`.
