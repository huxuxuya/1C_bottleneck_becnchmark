# Встроенные эталонные замеры

Эталонные замеры вшиваются прямо в конфигурацию как общие макеты (`TextDocument`) схемы `BenchmarkRun/1` и автоматически (идемпотентно) загружаются в ИБ при первом открытии обработки `ЗапускБенчмарка` через `БенчмаркЭталоны.ОбеспечитьЭталоныВИБ()`.

## Текущий состав

| # | Код | Макет | Режим ИБ | Платформа | Общий балл | Статус |
|---|---|---|---|---|---|---|
| 1 | `mac-docker-pg` | `ЭталонMacDockerPG` | Клиент-серверный (PostgreSQL) | `8.5.1.1529 Linux ARM64` | `354` | Встроен (#62) |
| 2 | `mac-file` | `ЭталонMacFile` | Файловый | `8.5.1.1621 MacOS x86-64` | `938.8` | Встроен (#63) |
| 3 | `mac-host-docker-pg` | `ЭталонMacHostDockerPG` | Клиент-серверный (PostgreSQL) | `8.5.1.1529 macOS → Linux ARM64` | `459.6` | Встроен (#64, #66, PR #89); исходного JSON нет в `tools/baselines/` |
| 4 | `ci-file` | `ЭталонCIFile` | Файловый | `8.5.4.2072 Windows x86-64` | `924.9` | Встроен (#65) |

Исходные JSON-файлы в `tools/baselines/` присутствуют для 3 из 4 эталонов: `ci-file.json`, `mac-docker-pg.json`, `mac-file.json`.
Для 4-го макета `ЭталонMacHostDockerPG` (`mac-host-docker-pg-20261225-161649`) JSON-исходник в `tools/baselines/` отсутствует: макет встроен коммитом `1b4ad66` (PR #89) из временного файла `build/baselines/mac-host-docker-pg.json`, зафиксированного в `МетаданныеCLI.ВыходнойФайл` внутри `Template.txt`.

## Контракт `CommonTemplates`

- `CommonTemplate.CpuFrequencyProbe` (`AddIn`) **не переименовывается** (#123): имя жёстко связано с контрактом Native API `AddIn.CpuFrequencyProbe.CpuProbe`, проектом и именем библиотеки в `native/cpu-frequency/CMakeLists.txt` (`CpuFrequencyProbe`), а также именем бандла и файлов в `MANIFEST.XML`, формируемом `native/cpu-frequency/package_component.py`.
- Четыре макета эталонов (`ЭталонCIFile`, `ЭталонMacDockerPG`, `ЭталонMacFile`, `ЭталонMacHostDockerPG`) имеют тип `TextDocument` и используются только через `CommonModules/БенчмаркЭталоны/Module.bsl`.

## Как обновить эталон

1. Соберите свежий JSON с помощью CLI-раннера (см. [cli-runner.md](cli-runner.md)).
   - Для Windows CI: запустите workflow `.github/workflows/baseline-ci-file.yml` и скачайте артефакт `baseline-ci-file`.
2. Обновите соответствующий файл в `tools/baselines/` и `edt/benchmark/src/CommonTemplates/<ИмяМакета>/Template.txt`.
3. Обновите `ИдентификаторПрогона` в `edt/benchmark/src/CommonModules/БенчмаркЭталоны/Module.bsl`.
