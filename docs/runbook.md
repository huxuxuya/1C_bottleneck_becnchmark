# Практический runbook разработки

[Главная](../README.md) · [Подробная инструкция](development.md) · [Docker: рабочая схема и текущее состояние](docker-working-smoke.md)

Эта памятка фиксирует команды, расположение исходников и решения проблем, уже встречавшихся при разработке. Она дополняет [инструкцию по сборке и запуску](development.md). Для лицензирования действует одна схема: локальная лицензия разработчика только для файловой ИБ на ноутбуке; серверная ИБ — только через Rust LicenseService, зарегистрированный в целевом кластере.

## Тематические разделы (`docs/runbook/`)

| Раздел | Файл | Содержание |
|---|---|---|
| **Локальная файловая база и YAxUnit** | [runbook/local-and-yaxunit.md](runbook/local-and-yaxunit.md) | Рецепт YAxUnit, очистка `build/`, окружение 1С, формат `/F`, постоянная ИБ, отчёты, оптимизация 086 |
| **UI-проверка, скриншоты и формы** | [runbook/ui-verification.md](runbook/ui-verification.md) | Кадры из PR/CI и Docker (`#ui-first`), 4-командный маршрут, macOS GUI, Xvfb `--ui-plan`, скрытие разделов/поиска, вердикт-баннер |
| **Docker, PostgreSQL-ИБ и лицензирование** | [runbook/docker-and-postgres.md](runbook/docker-and-postgres.md) | Тесты в Docker, Compose/egress, создание PostgreSQL-ИБ через 1С, схема лицензирования, быстрые операции стенда |
| **Native API и подготовка релиза `.cf`** | [runbook/native-and-release.md](runbook/native-and-release.md) | Сборка C++ ядра и библиотек, focused Native API-тесты из 1С, выпуск `.cf` и манифеста |
| **Уже встречавшиеся проблемы** | [runbook/troubleshooting.md](runbook/troubleshooting.md) | Сводная таблица симптомов, доказанных причин и проверенных обходов |
| **CS-прогоны и гостевая диагностика** | [runbook/cs-guest.md](runbook/cs-guest.md) | Проводка `guest/1` этап-1, грабли стенда, `run-cs-guest.sh`, инцидент Гость06 DBPoint |
| **Проверки EDT и тёплая сессия BSL** | [runbook/edt.md](runbook/edt.md) | `bsl-check`, `check-fast`, `edt-main`, `edt-both`, `validate-edt`, `edt-watch`/`edt-warm` |

## Короткий маршрут и матрица всех запусков

### Универсальная матрица запуска (`ENV=local` или `ENV=docker`)

Любой сценарий теперь вызывается единой командой — переключается только `ENV=local` (по умолчанию) или `ENV=docker`:

| Сценарий | Универсальная команда | Локально (`ENV=local`) | В Docker (`ENV=docker`) | Когда использовать |
|---|---|---|---|---|
| **Экспорт EDT → XML** | `make export [ENV=...]` | ~1 мин 36 с | Docker EDT | После правок в `edt/` |
| **Статика + Python-тесты** | `make check [ENV=...]` | **20.6 с** (`check-fast` + `pytest`) | **~8 с** (`quick-route` + `unittest`) | После правок скриптов, формы, `.bsl` |
| **Нативные C++ тесты** | `make native-test` | **28.2 с** (macOS CMake + CTest) | `make native-core` (Linux Docker) | После правок `native/cpu-frequency/` |
| **YAxUnit: 1 модуль без импорта** | `make test-fast [ENV=...] UPDATE=none MODULE=Тест_...` | **~8 с** | **7.8 с** | Быстрая отладка теста без пересборки |
| **YAxUnit: обновить тесты + 1 модуль** | `make test-fast [ENV=...] UPDATE=tests MODULE=Тест_...` | **24.5 с** | **24.0 с** | После правки тестов в `BenchmarkTests` |
| **YAxUnit: обновить `cf` + тесты (202)** | `make test-fast [ENV=...] UPDATE=all` | ~3–4 мин | ~4 мин | После правки `cf` без пересоздания БД |
| **YAxUnit: полный прогон с нуля (202)** | `make test [ENV=...]` | **6 мин 14 с** (с `export`) | **8 мин 26 с** (с `export`) | Финальная проверка перед коммитом / релизом |
| **Проверка формы / UI** | [Кадры CI или Docker](#ui-first) | `screenshots/form-*.png` или `$UI_RUN/01-initial.png` | Зависит от стенда | Сверить сборку и активную вкладку |
| **UI со снятием кадра после теста** | `make ui-run [ENV=...]` | `01-initial.png` + `02-after-run.png` | ~25 с | Проверка вердикта и таблиц после прогона |
| **Гостевые сценарии** | `make guest [ENV=...] [PROFILE=safe\|guest06\|guest13]` | Контракты локально | `run-cs-guest.sh` на кластере | Проверка гостевых сценариев и CS-нагрузки |

> В таблице приведены фактические замеры на dev-хосте (19.12.2026). Время `make export-xml` составляет ~1 мин 36 с и нужно только при изменении файлов в `edt/`.

`make export-xml` переносит проекты EDT в XML (`build/exports/xml/`). `make test-local` пересоздаёт файловую ИБ в `build/runs/ib-local-test`, устанавливает расширения и запускает YAxUnit пакетно. Сейчас `tools/config/yaxunit.json` выбирает **202 теста** и пропускает восемь `Тест_CPU_*` и один тест формы (эти девять сценариев вызывают установку Native API-компоненты и могут показывать диалог подтверждения). Отдельные focused-профили (`083`, `071/072`) запускаются своими скриптами. Отчёты сохраняются в `build/runs/reports/` (для `test-fast` локально — в `build/runs/reports-fast/`).

Порог `MIN_YAXUNIT_TESTS` в `tools/scripts/build-and-test.sh` равен числу зарегистрированных тестов в безопасном пакетном профиле (`202`). При добавлении или удалении тестов обновляйте конфигурацию фильтра, порог и проверку `tools/tests/test_yaxunit_safe_filter.py` вместе.

## Где что находится

| Путь | Назначение |
|---|---|
| `edt/benchmark/` | Основная конфигурация 1С: метаданные, BSL, формы и общий макет Native API |
| `edt/BenchmarkTests/` | Расширение с тестами YAxUnit |
| `build/exports/xml/cf/` | Сгенерированный XML основной конфигурации; вручную не редактировать |
| `build/exports/xml/cfe/BenchmarkTests/` | Сгенерированный XML тестового расширения; вручную не редактировать |
| `build/cache/deps/YAxUnit.cfe` | Скачиваемое расширение YAxUnit |
| `build/runs/ib*` | Временные файловые ИБ для сборки/тестов; это scratch-каталоги |
| `build/runs/reports/` | JUnit, журналы YAxUnit и сообщения платформы |
| `native/cpu-frequency/` | C++ код CPU-компоненты Native API и общего измерительного ядра |
| `build/native/` | Сгенерированные библиотеки, CLI и ZIP компоненты; не исходники |
| `docker/dist/` | Локальные дистрибутивы платформы 1С (`.deb`); файлы лицензий и дистрибутивы не коммитить |
| `docker/dist/edt/` | Локальный дистрибутив EDT для Docker-экспорта |
| `releases/` | Выпущенные `.cf`, манифесты и Native API ZIP |

## Быстрые переходы (сохранённые якоря)

Раздел сохраняет внешние якоря, на которые ссылаются `AGENTS.md`, `.agents/skills/`, `.opencode/` и документация проекта.

<a id="ui-first"></a>
### Как посмотреть форму из PR (`#ui-first`)

Сначала открой готовые кадры CI (`ci-1c.yml`, артефакт `1c-windows-reports`) или выполни 4-командный маршрут на `benchmark_ib` (`make check-fast` → `make ui-export` → `docker cp` + `ibcmd import/apply --force` → `make ui-screenshot-cluster` на 1440×900 и 1280×720). Полная инструкция: [runbook/ui-verification.md#ui-first](runbook/ui-verification.md#ui-first).

<a id="гость06-завис-при-записи-dbpoint"></a>
### Гость06 завис при записи DBPoint

Блокировка снята 15.12.2026 (МСК). Разбор инцидента 14.12.2026, диагностика `stall.txt` / `launcher.status` и порядок действий при повторении: [runbook/cs-guest.md#гость06-завис-при-записи-dbpoint](runbook/cs-guest.md#гость06-завис-при-записи-dbpoint).

<a id="запуск-клиента-вручную-правильный-формат-f"></a>
### Запуск клиента вручную: правильный формат `/F`

Для файловой ИБ строка подключения `/F` должна заканчиваться обратным слэшем (`CLIENT_CONN="/F${IB_DIR}\\"`). Подробности и примеры: [runbook/local-and-yaxunit.md#запуск-клиента-вручную-правильный-формат-f](runbook/local-and-yaxunit.md#запуск-клиента-вручную-правильный-формат-f).

<a id="postgresql-иб-создание-только-через-1с"></a>
### PostgreSQL-ИБ: создание только через 1С

Используй PostgreSQL for 1C с `mchar` и локалью `ru_RU.UTF-8`; создавай БД только через `ibcmd` / `rac` (`--create-database`). Подробности и обход object-lock race: [runbook/docker-and-postgres.md#postgresql-иб-создание-только-через-1с](runbook/docker-and-postgres.md#postgresql-иб-создание-только-через-1с).

<a id="уже-встречавшиеся-проблемы"></a>
### Уже встречавшиеся проблемы

Сводная таблица симптомов, доказанных причин и проверенных обходов: [runbook/troubleshooting.md#уже-встречавшиеся-проблемы](runbook/troubleshooting.md#уже-встречавшиеся-проблемы).

<a id="focused-запуск-native-api-тестов-из-1с"></a>
### Focused запуск Native API-тестов из 1С

Отдельные раннеры для `AddIn.CpuFrequencyProbe.CpuProbe` (`run-native-all-integration.sh`, `run-native-storage-integration.sh`, `run-native-network-integration.sh`): [runbook/native-and-release.md#focused-запуск-native-api-тестов-из-1с](runbook/native-and-release.md#focused-запуск-native-api-тестов-из-1с).

## Как пополнять runbook

Когда находится решение повторяемой проблемы, добавить строку в таблицу в [runbook/troubleshooting.md](runbook/troubleshooting.md): наблюдаемый текст ошибки, доказанная причина, минимальная рабочая команда/изменение, способ проверки и ограничения. Если причина не установлена, пометить её как неизвестную, как для `Ошибка формата потока`; не записывать догадку как исправление. Не сохранять в Git лицензии, пароли, приватные `.env` и пользовательские дампы.
