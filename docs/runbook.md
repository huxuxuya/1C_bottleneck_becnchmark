# Практический runbook разработки

[Главная](../README.md) · [Подробная инструкция](development.md) · [Каталог проверок](tests/README.md) · [Native API CPU](native-cpu-probe.md)

Эта памятка фиксирует команды, расположение исходников и решения проблем, уже встречавшихся при разработке. Она дополняет [инструкцию по сборке и запуску](development.md): здесь отмечено, что реально проверено, что требует локальных дистрибутивов/лицензии и где прогон пока не завершён.

## Короткий маршрут

Для обычной правки BSL или конфигурации на машине с установленными EDT и 1С:

```bash
set -e
make export-xml
make test-local
```

`make export-xml` переносит проекты EDT в XML. `make test-local` пересоздаёт файловую ИБ в `build/ib-local-test`, устанавливает расширения тестов и запускает YAxUnit пакетно. Сейчас `tools/yaxunit.json` выбирает **216 тестов** и пропускает восемь `Тест_CPU_*` и один тест формы: эти девять сценариев явно вызывают установку Native API-компоненты и могут показывать интерактивное подтверждение. Отдельный Native API модуль 071/072 также запускается только focused-скриптом. Focused admin-bootstrap и restricted-user тест 083 тоже исключены из общего профиля; status-only контракт 083 остаётся в безопасном профиле. Offline-контракты 035 и 089 входят в общий пакет. Отчёты появятся в `build/reports/`. CS focused факт (14.12.2026): на клиент-серверной ИБ `benchmark_ib_guest2` focused-прогон Гость10+Гость13 (6 тестов) под `watch_1c.py` зелёный (`build/cs-guest06/cs-final-focused/junit-final-focused.xml`).

**12.12.2026, фактическое состояние Docker для серверного прогона:** проектный `make test-postgres` сейчас не готов к запуску. В `docker/dist/` нет пакетов 1С, образ `onec-benchmark-server:latest` отсутствует, а имеющийся `onec-benchmark-ibcmd` — ARM64 без `ibcmd` и клиента. Штатный Compose использует порт `5432`, уже занятый другим контейнером; без отдельного project name и переназначения портов запуск не изолирован. Кластер `cluster-lic-851` относится к отдельному стенду и не используется для записи/тестовых ИБ. Серверный прогон возобновлять после получения платформенных пакетов и лицензии либо выделения отдельного стенда; файловый `make test-local` проверяет BSL/YAxUnit, но не подтверждает отдельный `rphost`.

Порог `MIN_YAXUNIT_TESTS` в `tools/scripts/build-and-test.sh` равен числу зарегистрированных тестов в безопасном пакетном профиле. При добавлении тестов обновляйте конфигурацию фильтра, порог и проверку `tools/tests/test_yaxunit_safe_filter.py` вместе.

## Как запустить локальный YAxUnit-прогон — короткий рецепт

Чтобы сразу получить рабочий прогон без перебора вариантов, делать ровно это (проверено 04.12.2026 на 1С 8.5.1.1621, macOS x86_64):

```bash
set -e
PATH="/opt/1cv8/8.5.1.1621:$PATH" \
CLIENT_BIN="/opt/1cv8/8.5.1.1621/1cv8" \
WORKSPACE="$PWD" \
IB_DIR="$PWD/build/ib-$(date +%m%d)" \
REPORTS_DIR="$PWD/build/reports-$(date +%m%d)" \
./tools/scripts/build-and-test.sh --mode ibcmd
```

Скрипт сам создаёт ИБ, импортирует `build/xml/cf`, подключает расширения `BenchmarkTests` и `YAXUnit` (safe-mode=no), генерирует `yaxunit-run.json` из `tools/yaxunit.json` подстановкой путей и запускает клиента. **Не заменять скрипт ручным запуском клиента без необходимости**: если всё же запускаете вручную, главный источник прошлых ошибок — формат `/F`-подключения; подробности в «Запуск клиента вручную».


**Обязательный шаг после любой правки `edt/`:** запустить `./tools/scripts/export-edt-to-xml.sh`. Скрипт `build-and-test.sh` (и focused-прогон) импортируют XML из `build/xml/`, а не из `edt/` — без реэкспорта прогон молча тестирует старый код. Именно этим объясняются «исправления, которые не меняют время прогона»: в `build/xml/` лежит прежняя версия модуля, пока экспорт не выполнен.

## Где что находится

| Путь | Назначение |
|---|---|
| `edt/benchmark/` | Основная конфигурация 1С: метаданные, BSL, формы и общий макет Native API |
| `edt/BenchmarkTests/` | Расширение с тестами YAxUnit |
| `build/xml/cf/` | Сгенерированный XML основной конфигурации; вручную не редактировать |
| `build/xml/cfe/BenchmarkTests/` | Сгенерированный XML тестового расширения; вручную не редактировать |
| `build/deps/YAxUnit.cfe` | Скачиваемое расширение YAxUnit |
| `build/ib-*` | Временные файловые ИБ для сборки/тестов; это scratch-каталоги |
| `build/reports*/` | JUnit, журналы YAxUnit и сообщения платформы |
| `native/cpu-frequency/` | C++ код CPU-компоненты Native API и общего измерительного ядра |
| `build/native/` | Сгенерированные библиотеки, CLI и ZIP компоненты; не исходники |
| `docker/dist/` | Локальные дистрибутивы платформы 1С (`.deb`); файлы лицензий и дистрибутивы не коммитить |
| `docker/dist/edt/` | Локальный дистрибутив EDT для Docker-экспорта |
| `releases/` | Выпущенные `.cf`, манифесты и Native API ZIP |

## Найденное локальное окружение 1С

Снимок на 27.11.2026 для dev-хоста macOS ARM64. Установленные бинарники платформы и EDT имеют архитектуру x86_64 и запускаются через Rosetta. Это инвентаризация конкретной машины, а не требование к другим разработчикам.

| Где | Что доступно | Для чего использовать |
|---|---|---|
| `/opt/1cv8/8.5.1.1529/` | `ibcmd`, `1cv8`, `1cv8c`; также установлены app bundles в `/Applications/1cv8.localized/8.5.1.1529/`; бинарники x86_64 | Основная версия для локальной сборки и YAxUnit-прогонов; указывать клиент этой версии, если нужно зафиксировать версию явно |
| `/opt/1cv8/8.3.24.1342/` | `ibcmd`, `1cv8`, `1cv8c`; app bundles также есть в `/Applications/1cv8.localized/8.3.24.1342/`; бинарники x86_64 | Дополнительная установленная версия для совместимости; её `ibcmd` не читает XML-формат `2.21` |
| `/opt/1cv8/8.5.1.1621/` | `ibcmd`, `1cv8`, `1cv8c`; бинарники x86_64 | Использовать для focused Native API-прогонов: читает XML-формат `2.21` без правок. Пример команд в разделе «Focused запуск Native API-тестов из 1С» |
| `/opt/1cv8/8.3.20.1838/` | Каталог присутствует, но недоступен текущему пользователю | Не считать доступной установкой, пока не исправлены права |
| `/Applications/1C/1CE/components/1c-edt-2026.2.2+21-x86_64/` | 1C:EDT 2026.2.2+21 x86_64; CLI находится в `1cedt (2026.2.2+21).app/Contents/Eclipse/1cedtcli` | Экспорт EDT-проектов; `export-edt-to-xml.sh` находит этот CLI автоматически |

### Запуск клиента вручную: правильный формат `/F`

Если клиент запускается вручную (не через `build-and-test.sh`), для файловой ИБ используйте строку подключения **с завершающим обратным слэшем**:

```bash
# Правильно — с завершающим "\" в строке подключения:
/opt/1cv8/8.5.1.1621/1cv8 ENTERPRISE \
  "/F$PWD/build/ib-check-test\" \
  /Out "$PWD/build/reports-check/platform.log" -NoTruncate \
  /DisableStartupDialogs /DisableStartupMessages \
  "/CRunUnitTests=$PWD/build/reports-check/yaxunit-run.json"

# Неправильно — без завершающего "\" — клиент молча падает до аутентификации:
/opt/1cv8/8.5.1.1621/1cv8 ENTERPRISE "/F$PWD/build/ib-check-test" ...
```

Без завершающего `\` платформа **не сообщает** о проблеме синтаксиса: в `platform.log` появляется `Пользователь ИБ не идентифицирован`, клиент выходит с кодом 1, до YAxUnit дело не доходит. Симптом одинаков для всех вариантов `/N`, `/P`, `/S` и для `1cv8c`, и воспроизводится даже на заведомо рабочей ИБ — поэтому проверять надо не базу и не аргументы пользователя, а формат `/F`. Это же ограничение действует и в скриптах, которые собирают `CLIENT_CONN` вручную.

Дополнительно, если после успешного запуска остались интерактивные окна («информационная база не обнаружена» и т. п.) — это остатки убитых попыток; проверьте `ps aux | grep 1cv8` и завершите висящие процессы, чтобы не путать их с текущим прогоном.

### GUI-запуск на ноутбуке (macOS): окно, скриншоты, осмотр форм

Практический рецепт интерактивной проверки интерфейса на машине разработчика (проверено 06.12.2026 на 1С 8.5.1.1621, `/opt/1cv8/8.5.1.1621`, x86_64 через Rosetta). Цель — открыть конфигурацию в режиме предприятия, увидеть стартовую форму и снять скриншот реального результата.

**1. Создать и наполнить GUI-ИБ** (одноразово; та же схема, что и в «Подготовка релиза», без сохранения `.cf`):

```bash
set -e
make export-xml
GUI_IB="$PWD/build/ib-086-gui"
IBCMD=/opt/1cv8/8.5.1.1621/ibcmd

"$IBCMD" infobase create --db-path="$GUI_IB" --data="$GUI_IB/server-data" --locale=ru
"$IBCMD" infobase config import \
  --db-path="$GUI_IB" --data="$GUI_IB/server-data" \
  "$PWD/build/xml/cf"
"$IBCMD" infobase config apply \
  --db-path="$GUI_IB" --data="$GUI_IB/server-data" --force
```

Каталог `build/ib-*` — scratch: базу можно пересоздать в любой момент без потерь.

**2. Обновить конфигурацию в существующей GUI-ИБ** после правок EDT:

```bash
# Завершите именно тот GUI-клиент, который подключён к этой scratch-ИБ.
# Используйте сохранённый PID; не останавливайте все процессы 1cv8.
./tools/scripts/export-edt-to-xml.sh
IBCMD=/opt/1cv8/8.5.1.1621/ibcmd
"$IBCMD" infobase config import --db-path="$GUI_IB" --data="$GUI_IB/server-data" "$PWD/build/xml/cf"
"$IBCMD" infobase config apply --db-path="$GUI_IB" --data="$GUI_IB/server-data" --force
```

Два обязательных условия, каждое из которых отдельно ломает обновление:
- **Сначала остановить GUI-клиент.** Пока жив процесс `1cv8 ENTERPRISE`, `config apply` падает с `Ошибка исключительной блокировки информационной базы`.
- **Сначала реэкспорт EDT.** Импорт берёт XML из `build/xml/`, а не из `edt/` (то же правило, что для тестовых прогонов).

**3. Запустить GUI-клиент:**

```bash
/opt/1cv8/8.5.1.1621/1cv8 ENTERPRISE \
  "/F$PWD/build/ib-086-gui\\" \
  /DisableStartupDialogs /DisableStartupMessages &
```

Стартовая форма «Запуск бенчмарка» открывается сама — никакая ручная навигация не нужна. Кнопки запуска, выбор проб и таблица результатов работают сразу.

**4. Открыть конкретную обработку** через глобальный поиск платформы:

- `Cmd+Shift+F` (глобальный поиск) → набрать номер пробы, например `086`;
- в подсказке «Проба 086. Распаковка ответа» нажать `Option+Down` (перейти в строку подсказки) и `Enter` — форма обработки откроется примерно за 3 с.

**5. Автоматические скриншоты и клики (для отчётов и самопроверки агента):**

- Скриншот: минимальный бинарник на Swift + ScreenCaptureKit (`caps.app`, ad-hoc подпись, bundle id `local.opencode.caps`), запускать напрямую бинарник: `./caps.app/Contents/MacOS/caps <out.png>`. Путь лежит во временном каталоге сессии и в Git не коммитится.
- Клики и фокус — через `osascript`/System Events. **Перед любым кликом** обязательно `set frontmost of process "1cv8" to true` с `delay 0.5–0.8`, иначе клик уходит в другое окно (например, IDE).
- **Масштаб координат:** скриншоты шире логических точек экрана; при клике по координатам скриншота умножать их на `ширина_логическая / ширина_скрина` (на этом ноутбуке ×1512/1428 ≈ 1.059).

Ожидаемый результат: форма обработки (или стартовый бенчмарк) видна на скриншоте целиком, интерфейс отвечает, статус-бар без ошибок.

### Preflight перед UI-правкой: выбрать петлю скриншота

Цена пропуска этого шага — поиск того, чего на машине нет, и «правка не доехала». Проверить за минуту:

1. **EDT CLI для `make export-xml`.** На `PATH` его нет; `export-edt-to-xml.sh` находит сам (таблица «Найденное локальное окружение»). Smoke-test:
   ```bash
   "/Applications/1C/1CE/components/1c-edt-2026.2.2+21-x86_64/1cedt (2026.2.2+21).app/Contents/Eclipse/1cedtcli" -help
   ```
   Голый `find /Applications/1C -maxdepth 6` этот путь не находит — файл глубже (≈7 уровней от `/Applications/1C`); вручную не искать.
2. **Свежесть `build/xml`.** После правок `edt/` всегда `make export-xml`. Быстрая сверка mtime:
   ```bash
   stat -f '%Sm %N' \
     edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form \
     build/xml/cf/DataProcessors/ЗапускБенчмарка/Forms/Форма/Ext/Form.xml
   ```
   Если XML старше исходника — клиент и YAxUnit молча берут прежний код.
3. **Какая петля скриншота доступна здесь:**
   - macOS GUI (раздел «GUI-запуск на ноутбуке») — без Docker и кластера.
   - `make ui-screenshot-cluster` — только если подняты контейнеры `cluster-lic-851-*` и сеть (штатный способ для стенда).
   - Docker `make ui-screenshot` (файловая ИБ в `runner-ibcmd`) — нужен `.env` и непустой license volume; без них клиент падает до окна с `Файл программной лицензии не найден`.

### Тесты в Docker на этой машине: что работает и как правильно (09.12.2026)

**Работает без лицензии — Python-контракты:**
```bash
docker run --rm -v "$PWD":/workspace -w /workspace python:3-slim \
  python -m unittest discover -s tools/tests -p 'test_*.py' -v
```
09.12.2026 — 25/25 OK. BSL при этом не компилируется; для BSL нужен YAxUnit (ниже).

**`make test-ibcmd` здесь не работает** → `Ошибка: утилита ibcmd не найдена в PATH и /opt/1cv8`. Причина: локальный образ `onec-benchmark-ibcmd:latest` собран из `cluster-lic-client` — это тонкий клиент без `ibcmd`; бинарники/runtime лежат в volume `cluster-lic-851-client-runtime` (`/opt/1cv8`), который смонтирован только в работающий контейнер, а volume `docker_1c-licenses` пуст. Файловую ИБ в одноразовом контейнере так не собрать.

**Одноразовый клиент в сети стенда.** У образа `ENTRYPOINT ["/bin/bash"]` и `User=onec`; запускать как `docker run ... onec-benchmark-ibcmd:latest -c '<bash>'` (не `sh -c` — будет `cannot execute binary file`). Для файловой ИБ из `cluster-lic-client` нужно смонтировать `cluster-lic-851-client-runtime:/opt/1cv8` и выставить `LD_PRELOAD` системной `libstdc++` (иначе `GLIBCXX_3.4.29/30 not found`).

**YAxUnit против `Bench086` — порядок (когда есть совместимая версия):**
```bash
IBCMD=/opt/1cv8/arm64/8.5.1.1529/ibcmd        # внутри client851
DB=(--dbms=PostgreSQL --db-server="cluster-lic-851-postgres-1 port=5432" \
    --db-name=bench086 --db-user=onecadmin --db-pwd=lab-1c-pg-password --data=/tmp/ibdata)
# поставить BenchmarkTests: config extension create --name=BenchmarkTests --name-prefix=Тест_ --purpose=customization
#   → config import --extension=BenchmarkTests <build/xml/cfe/BenchmarkTests> → extension update --safe-mode=no → apply --extension --force
# поставить YAXUnit: config extension create --name=YAXUnit --name-prefix=ЮТ → config load --extension=YAXUnit <YAxUnit.cfe> → update → apply
# прогон (одноразовый контейнер в cluster-lic-851-net, репозиторий смонтирован в /workspace):
#   xvfb-run -a ... 1cv8c ENTERPRISE "/Scluster-lic-851-central-1\Bench086" \
#     /Out build/reports/platform.log -NoTruncate /DisableStartupDialogs /DisableStartupMessages \
#     "/CRunUnitTests=/workspace/build/reports/yaxunit-run.json"
# снять: config extension delete <DB> --name=<Имя>   (БЕЗ --force), затем config apply --force
```

**Стоп-точка (09.12.2026):** YAxUnit 25.04 на `8.5.1.1529` показывает модальное **«Неподдерживаемый тип платформы»** и тесты не начинаются. Нужна версия YAxUnit, совместимая с `8.5.1.1529`, либо платформа из подтверждённого прогона (`8.5.1.1621`).

**Чистка (обязательна после попытки, чтобы не оставить тестовые расширения в стенде).** `infobase config extension delete` **не принимает `--force`**; имя для `delete` — точное из `extension list` (у YAXUnit в списке встречается верхний регистр `YAXUNIT`). После удаления — `config apply --force`. Проверка: `ibcmd infobase config extension list <DB>` пуст.

### GUI-запуск и скриншоты в Docker (PostgreSQL + Rust-сервис лицензий)

Рецепт для автоматического визуального контроля формы 1С внутри Docker (`Xvfb` + `openbox` + `scrot` + `xdotool`) без привязки к окнам macOS. Проверено 06.12.2026 на Apple Silicon (`linux/arm64`) с клиентом `1cv8c` `8.5.1.1529`, кластером `cluster-lic-851-central-1` (PostgreSQL) и сервисом выдачи лицензий на Rust (`cluster-lic-851-license-1`) в сети `cluster-lic-851-net`.

**Состояние на 07.12.2026:** ручной вход в `Bench086` без `/N` и `/P` открыл форму как `DefUser`; RAC показал выдачу через `license:1561`, а `verify-issuance --allow-detached` подтвердил клиентскую и серверную выдачу. Автоматический `make ui-screenshot-cluster` снял форму `01-initial.png`. Интерактивный сценарий `--interactive` после исправления метода 7 и контроля сохранённых результатов прошёл: число строк выросло с 235 до 258, кадр показал индекс, семь обязательных проб имеют положительный индекс. Восстановление Rust-сервиса и ограничение `detached` описаны ниже.

Интерактивный режим делает одно нажатие и следит за числом строк `_inforg105` — это физическая таблица регистра результатов в конкретной базе `Bench086`, а не универсальный контракт 1С. После появления новых строк скрипт ждёт 15 секунд без изменения их количества; это признак стабилизации, но не доказательство завершения всех клиентских операций и не защита от параллельных прогонов. При изменении схемы БД требуется заново определить таблицу. Проверяйте кадр и сохранённые результаты. Не сочетать `--interactive` с `--run-benchmark`. Старый контроль кратковременной SQL-активности пропускал быстрый прогон и повторно нажимал кнопку.

**1. Собрать образ с GUI-утилитами** (однократно или после правки `docker/1c-ibcmd/Dockerfile`):

```bash
DOCKER_PLATFORM=linux/arm64 docker compose -f docker/docker-compose.yml --profile ibcmd build \
  --build-arg BASE_IMAGE=cluster-lic-client:8.5.1.1529-arm64 runner-ibcmd
```

*(Если используете собственные `.deb`-пакеты из `docker/dist/`, достаточно `make build-ibcmd`.)*

**2. Снять скриншот стартовой формы с кластера:**

```bash
make ui-screenshot-cluster
```

По умолчанию команда подключается к сети `cluster-lic-851-net`, серверу `cluster-lic-851-central-1` и базе `Bench086` (переопределяется через `CLUSTER_NETWORK`, `ONEC_SERVER_HOST`, `ONEC_IB_NAME`). Готовый полноэкранный PNG (`1440x900`) сохраняется в `build/screenshots/01-initial.png`.

**3. Снять скриншоты до и после нажатия кнопки по умолчанию («Полная диагностика + индекс»):**

```bash
make ui-screenshot-cluster SCREENSHOT_ARGS="--run-benchmark --run-wait 12"
```

Скрипт снимет `build/screenshots/01-initial.png`, отправит `Return` в активное окно 1С, подождёт `12` секунд и сохранит `build/screenshots/02-after-run.png`. Запуск прогона этой командой после восстановления сервиса не подтверждён: изображение само по себе не доказывает нажатие или завершение прогона.

**Проверка кнопки на стенде `Bench086`:**

```bash
SCREENSHOT_ARGS="--wait 90 --interactive --interact-wait 120" make ui-screenshot-cluster
```

07.12.2026 команда завершилась успешно и сохранила `01-initial.png` и `03-after-interact.png`; в регистре появились 23 строки, семь обязательных проб имели положительный индекс. Стабилизация количества строк — эвристика, а не идентификатор именно этой сессии: не запускать параллельные прогоны, сверять кадр и результаты. Файл `02-after-run.png` создаётся только отдельным режимом `--run-benchmark`, который не проверяет завершение прогона.

Для кадров вкладок добавьте `--capture-tabs`: `SCREENSHOT_ARGS="--wait 90 --capture-tabs" make ui-screenshot-cluster` (без `--interactive`). При разрешении `1440x900x24` снимки `04-details.png` и `05-files-native.png` показывают вкладки «Детали проверок» и «Файлы 042 и Native CPU».

Для проверки панели паспорта добавьте `--verify-passport --passport-wait 90`: скрипт раскрывает «Дополнительные замеры», запускает «Расширенный нативный замер CPU», ждёт записи в регистр паспортов (`_inforg207` на Bench086), раскрывает панель «Паспорт системы» и сохраняет кадры `08-passport-group-expanded.png` / `09-passport-panel.png`. Координаты кликов (группа, кнопка нативного замера, панель) задаются переменными `NATIVE_BTN_X/Y`, `PASSPORT_PANEL_X/Y` и привязаны к компоновке 1440x900 — при изменении шапки переснять и поправить.

**Координаты клика по вкладкам** зашиты в `capture-ui-screenshots.sh` и зависят от **высоты шапки/строки среды/строки статуса**. Сейчас (шапка в одну строку, среда + статус по строке) ряд вкладок на `y≈277` (`135 277` — «Детали проверок», `288 277` — «Файлы 042»). История сдвигов: `y≈244` (без строки статуса) и `y≈259`, `y≈367` (многострочная шапка). Если вкладки не переключаются (кадры совпали) — переснять и поправить `y`. Кнопка главного шага «Полная диагностика + индекс» на текущей компоновке находится в `(131, 465)` на обеих разрешениях (1440×900 и 1280×720); дефолт `PRIMARY_BTN_X/Y=157/561` в скрипте устарел — для режима `--primary-action` задавайте `PRIMARY_BTN_X=131 PRIMARY_BTN_Y=465`.

**Актуальный эталонный набор кадров формы (09.12.2026)** — по одной картинке на вкладку, хранится в `docs/screenshots/`:
- `2026-12-09-gui-form-diag-verdict-color.png` — «Диагноз» (цветной баннер вердикта + полоса звеньев);
- `2026-12-09-gui-form-details-tab.png` — «Детали проверок» (таблица + инспектор пробы);
- `2026-12-09-gui-form-files-native-tab.png` — «Файлы 042 и Native CPU».

Перегенерировать после доработок: `SCREENSHOT_ARGS="--wait 90 --capture-tabs" make ui-screenshot-cluster`, затем скопировать `build/screenshots/{01-initial,04-details,05-files-native}.png` в `docs/screenshots/` под именами выше.

**4. Быстрый цикл доработки интерфейса:**
1. Отредактировать `edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form` (или модуль формы).
2. Выполнить `make export-xml`.
3. Применить обновлённый `build/xml/cf` в целевую ИБ (если обновляете кластерную ИБ `Bench086` — через `ibcmd`/`Конфигуратор` при отсутствии активных сеансов).
4. Выполнить `make ui-screenshot-cluster` и просмотреть `build/screenshots/01-initial.png`.

**Что важно знать (уже учтено в `tools/scripts/capture-ui-screenshots.sh`):**
- **Файловый режим в клиентском контейнере не используется:** `cluster-lic-client` содержит только тонкий клиент `1cv8c` без локальных `.lic` файлов; лицензии выдаёт Rust-сервис внутри сети `cluster-lic-851-net`, поэтому используется `--mode postgres` (подключение `/Scluster-lic-851-central-1\Bench086`).
- **`LD_PRELOAD` системной `libstdc++.so.6`:** встроенная библиотека в `/opt/1cv8/arm64/8.5.1.1529/` старее требуемой системным `libwebkit2gtk`; скрипт автоматически подгружает `/lib/aarch64-linux-gnu/libstdc++.so.6` (или `x86_64` эквивалент).
- **Поиск окна по PID и растягивание на экран:** скрипт ждёт окно именно по `--pid` процесса `1cv8c` (иначе `xdotool` находит служебное окно `openbox` раньше старта 1С) и принудительно выставляет геометрию `1440x900` + `Alt+F10`.
- **Если клиент упал до появления окна:** смотрите `build/screenshots/client-stdout.log` и `build/screenshots/client.log`.

### Где запускается проект и где тестировать

- Исходники редактируются в проектах EDT `edt/benchmark` и `edt/BenchmarkTests`. После правок выполнить `make export-xml`; результат для запуска — `build/xml/`.
- Автоматические локальные прогоны используют отдельные файловые ИБ под `build/ib-*`. Например, `make test-local` пересоздаёт `build/ib-local-test`; команды полного и тонкого клиентов ниже создают свои базы и отчёты `build/reports-local-native06-full-after-export/` и `build/reports-local-native06-thin-after-export/`. Не направлять скрипт на пользовательскую ИБ: выбранный `IB_DIR` удаляется перед созданием.
- На 27.11.2026 EDT Designer AgentMode был подключён к существующей файловой ИБ пользователя. Для проверки уведомления использовалась отдельная база; исходная ИБ оставлена без изменений. Попытка прочитать `.dt` через `ibcmd infobase dump` завершилась отказом `Ошибка блокировки информационной базы для конфигурирования. Возможно, информационная база уже открыта Конфигуратором.`
- Отдельная локальная ИБ для Native API и YAxUnit: `build/ib-local-native-popup-check`; данные автономного сервера: `build/ibcmd-data-local-native-popup-check`. Создана `ibcmd` 8.5.1.1529 из свежего `build/xml/cf`; установлены расширения `BenchmarkTests` и `YAXUnit`. Полный пакет на `1cv8` 8.5.1.1529/macOS x86_64 прошёл **111/111 тестов, 0 failures, 0 errors**. Отчёты: `build/reports-local-native-popup-check/`.
- Для ручного запуска этой базы в режиме предприятия используйте:

  ```bash
  /opt/1cv8/8.5.1.1529/1cv8 ENTERPRISE \
    "/F$PWD/build/ib-local-native-popup-check"
  ```

  После открытия конфигурации вручную открыть обработку «Запуск бенчмарка» и нажать нативную CPU-кнопку. Этот визуальный smoke-check пока не выполнен.
- Чтобы заново подготовить эту же изолированную ИБ и прогнать YAxUnit, используйте шаблон ниже. Сценарий удаляет и создаёт заново именно заданный `IB_DIR`; сохранённые данные этой тестовой базы будут сброшены.

  ```bash
  set -e
  make export-xml
  make download-yaxunit
  PATH="/opt/1cv8/8.5.1.1529:$PATH" \
  CLIENT_BIN="/opt/1cv8/8.5.1.1529/1cv8" \
  WORKSPACE="$PWD" \
  IB_DIR="$PWD/build/ib-local-native-popup-check" \
  REPORTS_DIR="$PWD/build/reports-local-native-popup-check" \
  ./tools/scripts/build-and-test.sh --mode ibcmd
  ```

- Обычные BSL/YAxUnit-прогоны используют отдельные scratch-ИБ под `build/ib-*`. `make test-local` пересоздаёт только `build/ib-local-test`; для тестов, требующих сохранения отдельной базы, задавайте уникальные `IB_DIR` и `REPORTS_DIR`.

### Постоянная рабочая ИБ проекта

Для ручной работы и интерактивной проверки создана файловая ИБ `local/onec/benchmark` с отдельным каталогом данных `local/onec/benchmark-server-data`. Она подготовлена на 1С 8.5.1.1529 из текущего `build/xml/cf` и содержит расширения `BenchmarkTests` и `YAXUnit`. Каталог `/local/onec/` исключён из Git и не очищается командами сборки из `build/`.

На этой же постоянной ИБ выполнен полный YAxUnit-пакет: **111/111 тестов, 0 failures, 0 errors**. Отчёты: `build/reports-local-workbench/`. Это подтверждает подготовку конфигурации, но не проверяет вручную всплывающее уведомление: для него нужно открыть форму в интерфейсе и нажать нативную CPU-кнопку.

Открыть базу в режиме предприятия:

```bash
./tools/scripts/run-local-workbench.sh
```

Чтобы обновить её после изменения основной конфигурации, сначала закрыть все сеансы этой ИБ, затем экспортировать проект и загрузить XML:

```bash
make export-xml
IBCMD=/opt/1cv8/8.5.1.1529/ibcmd
"$IBCMD" infobase config import \
  --db-path="$PWD/local/onec/benchmark" \
  --data="$PWD/local/onec/benchmark-server-data" \
  "$PWD/build/xml/cf"
"$IBCMD" infobase config apply \
  --db-path="$PWD/local/onec/benchmark" \
  --data="$PWD/local/onec/benchmark-server-data" \
  --force
```

Эту постоянную ИБ не передавать как `IB_DIR` в `build-and-test.sh`: сценарий удаляет выбранный каталог и создаёт базу заново. Для автоматического пакета использовать отдельную ИБ в `build/`, как `build/ib-local-native-popup-check`.

Бинарники в `/opt/1cv8` не находятся через обычный `PATH`; скрипт сборки умеет искать их в этом каталоге. При автоматическом поиске `ibcmd` первым находится 8.3.24.1342, поэтому для теста на 8.5.1.1529 закрепите обе утилиты: поставьте каталог версии первым в `PATH` и задайте `CLIENT_BIN`. Блок ниже запускает полный и тонкий клиенты по очереди и останавливается при первой ошибке.

```bash
set -e
make export-xml
make download-yaxunit
PATH="/opt/1cv8/8.5.1.1529:$PATH" \
CLIENT_BIN="/opt/1cv8/8.5.1.1529/1cv8" \
WORKSPACE="$PWD" \
IB_DIR="$PWD/build/ib-local-native06-check" \
REPORTS_DIR="$PWD/build/reports-local-native06-check" \
./tools/scripts/build-and-test.sh --mode ibcmd

PATH="/opt/1cv8/8.5.1.1529:$PATH" \
CLIENT_BIN="/opt/1cv8/8.5.1.1529/1cv8c" \
WORKSPACE="$PWD" \
IB_DIR="$PWD/build/ib-local-native06-thin-check" \
REPORTS_DIR="$PWD/build/reports-local-native06-thin-check" \
./tools/scripts/build-and-test.sh --mode ibcmd
```

Для 8.3.24.1342 замените версию во всех путях `PATH` и `CLIENT_BIN`. Указывайте отдельные `IB_DIR`: скрипт очищает выбранную папку перед созданием тестовой базы.

На этом же хосте установлен Docker Engine 20.10.22 и работает отдельный стенд ARM64 с клиентом 1С 8.5.1.1529, сервером 1С, RAS, PostgreSQL, сервисом лицензирования и веб-сервером. Он не относится к Compose-конфигурации проекта в `docker/docker-compose.yml`; тесты этого репозитория в нём не запускались. Не регистрировать там тестовые ИБ и не менять данные стенда. Для отдельного `rphost` использовать изолированный тестовый кластер проекта или явно выделенный стенд.

ARM64 клиентский образ проверен в одноразовом контейнере без сети: архитектура `aarch64`, `1cv8c` находится в `/opt/1cv8/arm64/8.5.1.1529/`, `xvfb-run` установлен, `ibcmd` в образе нет. Runtime клиента и каталог `~/.1cv8` предоставлялись отдельными томами; в `ExtCompT` при read-only осмотре обнаружен только пустой `registry.xml`, без установленного `CpuFrequencyProbe`. В смонтированном каталоге лицензий найден `.lic` файл, но действительность лицензии и её получение клиентом не подтверждены.

Отдельный сервис лицензирования был доступен только внутри сети стенда. ARM64 клиент с локальной файловой ИБ запускался как без сети, так и в этой сети; в обоих случаях он завершился до YAxUnit с `Цифровая подпись конфигурации неверна`. Получение клиентской лицензии не подтверждено.

Серверный ARM64 образ предоставлял `ibcmd` 8.5.1.1529 по `/opt/1cv8/arm64/8.5.1.1529/ibcmd`; в клиентском образе этой утилиты нет. Одноразовый контейнер с серверным образом и read-only runtime-томами использовался с `--network none` для создания отдельных файловых ИБ, включая ИБ из актуального `make export-xml`, в `build/ib-linux-arm64-native06-*`. Импорт конфигурации и YAxUnit проходили, но клиент завершался до тестов; в `platform.log` записано `Цифровая подпись конфигурации неверна`. Повторный запуск на новой файловой ИБ дал тот же результат. Отчёты: `build/reports-linux-arm64-native06-after-export/` и `build/reports-linux-arm64-native06-with-license-proxy/`.

`xvfb-run` в одноразовом ARM64-контейнере завис на ожидании готовности Xvfb и не запускал `1cv8c`. Ручной запуск `Xvfb :99` позволил запустить клиента; в `platform.log` появилось сообщение о неверной цифровой подписи конфигурации. Источник сообщения не установлен. Если одноразовый контейнер запускает образ с подключёнными read-only томами через `--volumes-from`, переопределяйте его entrypoint: штатный entrypoint пытается менять владельца файлов этих томов и прекращает запуск.

Кэш внешних компонент полного клиента находится в `~/.1cv8/1C/1cv8/ExtCompT`. До диагностической проверки там были `CpuFrequencyProbe_MacOS64.dylib` и запись на это имя в `registry.xml`; после теста исходные файлы кэша восстановлены. Встроенный в проект пакет 0.6.0 использует версионированное имя `CpuFrequencyProbe_MacOS64_v0_6_0.dylib`. Подробности ошибки тонкого клиента — в [статусе Native API](native-cpu-probe.md).

Изменённые исходники сначала экспортируются в `build/xml`, и именно этот экспорт импортирует `ibcmd`. Если экспорт не повторить, тест может запускаться на предыдущем BSL-коде.

## Локальная файловая база

Нужны совместимые `ibcmd` и `1cv8`/`1cv8c`, доступные через `PATH` или `/opt/1cv8`, а также лицензия 1С для клиентского запуска.

```bash
set -e
make export-xml
make test-local
```

Обычная команда `make test-local` каждый раз удаляет и заново создаёт только `build/ib-local-test`. Если эту папку нужно сохранить или требуется изолированный прогон, задайте отдельные каталоги:

```bash
set -e
make export-xml
make download-yaxunit
WORKSPACE="$PWD" \
IB_DIR="$PWD/build/ib-local-cpu-check" \
REPORTS_DIR="$PWD/build/reports-local-cpu-check" \
./tools/scripts/build-and-test.sh --mode ibcmd
```

**Не задавайте `IB_DIR` на существующую пользовательскую ИБ:** скрипт в режиме `ibcmd` очищает заданный каталог перед созданием базы.

Если версия клиента не находится автоматически, укажите её явно:

```bash
set -e
make export-xml
make download-yaxunit
PATH="/opt/1cv8/8.5.1.1529:$PATH" \
CLIENT_BIN="/opt/1cv8/8.5.1.1529/1cv8" \
WORKSPACE="$PWD" \
IB_DIR="$PWD/build/ib-local-cpu-check" \
REPORTS_DIR="$PWD/build/reports-local-cpu-check" \
./tools/scripts/build-and-test.sh --mode ibcmd
```

Скрипт находит `ibcmd` и клиент через `PATH` или в `/opt/1cv8`. Клиент и `ibcmd` должны быть совместимы по версии. На macOS в этом окружении рабочие файлы платформы лежали в `/opt/1cv8/8.5.1.1529/`.

### Уже подготовленная ИБ

Если база уже содержит актуальную конфигурацию, `BenchmarkTests` и YAxUnit, `ibcmd` повторно не нужен. Создайте конфигурацию запуска YAxUnit и запускайте клиент напрямую; готовый пример есть в [development.md](development.md#запуск-в-уже-подготовленной-локальной-иб-без-ibcmd). Для видимых сообщений `Сообщить()` добавьте `/Out <файл> -NoTruncate`.

## Docker

В репозитории подготовлены два режима:

| Цель | Команда | Результат |
|---|---|---|
| Файловая ИБ | `make test-ibcmd` | `ibcmd` и клиент в контейнере, без отдельного `rphost` |
| PostgreSQL и кластер | `make test-postgres` | Клиент подключается к кластеру 1С, данные находятся в PostgreSQL |

Перед первым запуском подготовьте `.env` и выберите способ экспорта XML. Для EDT, установленной на этой машине:

```bash
cp .env.example .env
make export-xml
```

Для Docker-экспорта сначала положите дистрибутив EDT в `docker/dist/edt/`, затем соберите образ и экспортируйте проекты:

```bash
cp .env.example .env
make build-edt
make export-xml-docker
```

`docker/dist/` в Git пуст. Чтобы собирать штатные образы с Ubuntu, положите разрешённые к использованию пакеты платформы 1С `.deb` в `docker/dist/`; для экспорта EDT нужны её файлы в `docker/dist/edt/`. Альтернатива — заранее собранный образ с нужными бинарными файлами платформы. Одного изменения имени `ONEC_IBCMD_IMAGE` недостаточно, если Dockerfile всё ещё собирается от чистого Ubuntu без `.deb`.

После подготовки дистрибутивов:

```bash
make build-ibcmd
make test-ibcmd
```

Для клиент-серверного режима нужны подходящие образы раннера и сервера, PostgreSQL-образ с необходимым для 1С расширением `mchar`, рабочая лицензия и свободные порты `5432`, `1540–1541`, `1545`, `1560–1591`:

```bash
make build-ibcmd
make build-postgres
make up-postgres
make test-postgres
```

В Compose по умолчанию указан `postgres:16-bookworm`. В проведённой попытке этот образ не содержал `mchar`, поэтому создание базы 1С не завершилось. Перед повтором проверьте, что выбранный `POSTGRES_1C_IMAGE` предоставляет `mchar`; наличие PostgreSQL само по себе не означает совместимость с 1С.

Каждый новый запуск с `ibcmd --create-database` требует свободного имени `PG_DB`. Повтор с уже созданной БД может завершиться ошибкой. Для независимого прогона задайте новое значение `PG_DB`. `docker compose ... down -v` удаляет данные PostgreSQL, `srvinfo` и volume лицензий — используйте его только для одноразового стенда.

### Лицензия в контейнере

Compose создаёт volume `1c-licenses` и подключает его к раннеру и серверу. Сам факт существования volume не означает, что он заполнен лицензией. Проверяйте именно volume, связанный с тестовым Compose-проектом, и используйте только штатную лицензию, которую разрешено подключать к этому стенду. Не копируйте лицензии из других активных Docker-проектов и не добавляйте их в Git.

Подтверждённый симптом пустого volume: клиент 1С завершается до открытия базы с текстом `Файл программной лицензии не найден`; `junit.xml` и `exitcode.txt` не создаются. Это означает, что YAxUnit ещё не стартовал. Сначала настройте лицензию, затем повторяйте тест.

После проверки можно остановить тестовые сервисы без удаления volumes:

```bash
make down
```

Не используйте `down -v`, если данные тестовой БД или лицензии нужно сохранить.

## Native API: сборка и проверка

Изменения C++ вносятся в `native/cpu-frequency/`. Переносимое ядро и CLI собираются без SDK 1С; для библиотек Native API нужны официальные заголовки VNCOMPS в `NATIVEAPI_INCLUDE_DIR`.

```bash
make native-core
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-linux-arm64
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-linux-x86_64
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-windows-x86_64
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-macos-arm64
```

Переносимые CPU-диагностики можно проверить на текущей ОС без SDK 1С:

```bash
make native-test
```

Target собирает C++ ядро и CLI, запускает CTest для кодов `CPU_002_…`–`CPU_010_…` и проверяет JSON всего пакета. На текущей ОС тест проверяет и валидные ответы `Недоступно`, когда API этой платформы не предоставляет источник. После изменения BSL-интеграции дополнительно выполните `make export-xml && make test-local`.

Linux/Windows cross-build запускается через Docker; macOS собирается на macOS с Xcode SDK. Сборка бинарника не доказывает, что компонент загрузится в 1С: нужна runtime-проверка соответствующей ОС/архитектуры. На клиенте и сервере загружаются разные платформенные процессы, поэтому компоненту нужно проверить отдельно на клиенте и на каждом серверном узле, куда может попасть вызов.

Для измерений смотрите не только `yaxunit.log`: сообщения `Сообщить()` попадают в `platform.log`. В `build-and-test.sh` для этого включены `/Out` и очистка старого `platform.log` перед каждым запуском. Найти значения CPU-пробы можно так:

```bash
rg 'CPU_NATIVE_VALUES' build/reports/platform.log
```

Маркер имеет формат `CPU_NATIVE_VALUES|client=...|server=...`. Значения `client` и `server` в файловом режиме получены на одной машине: серверный вызов там не измеряет отдельный процесс кластера `rphost`.

### Focused запуск Native API-тестов из 1С

Native API-тесты вызывают `AddIn.CpuFrequencyProbe.CpuProbe` и не входят в общий безопасный профиль YAxUnit (могут показать диалог установки компоненты). Для них есть отдельные focused-раннеры, каждый создаёт одноразовую файловую ИБ, ставит расширения `BenchmarkTests` и `YAXUnit` и запускает только свой модуль:

| Раннер | Модуль (тестов) | Что проверяет |
|---|---|---|
| `tools/scripts/run-native-all-integration.sh` | системные + 010/011 + 014/015 + 018–025 + 036–046 + 071/072 (27) | Полный набор реализованных native-методов |
| `tools/scripts/run-native-storage-integration.sh` | `Тест_Проба036046_НативноеХранилище` (9) | `MeasureStorageProbe` 036–041,043,044,046 |
| `tools/scripts/run-native-network-integration.sh` | `Тест_Проба071072_НативнаяСеть` (2) | `MeasureTcpThroughput`/`MeasureLoadedRtt` через loopback endpoints |

`run-native-all-integration.sh` сам поднимает loopback endpoints (`tcp_receiver.py` на 8765, `loaded_rtt_endpoint.py` на 8766), проверяет свободность портов и убирает их в `trap EXIT`. Требуется `xvfb-run` **или** явный `ALLOW_VISIBLE_UI=1`; на macOS без X11 используйте `ALLOW_VISIBLE_UI=1` и открытое графическое окружение, чтобы диалог установки компоненты был виден.

Запуск на конкретной платформе (пример — 1С 8.5.1.1621, она импортирует актуальный XML-формат `2.21` без правок):

```bash
ALLOW_VISIBLE_UI=1 \
CLIENT_BIN="/opt/1cv8/8.5.1.1621/1cv8c" \
PATH="/opt/1cv8/8.5.1.1621:$PATH" \
MIN_YAXUNIT_TESTS=27 \
./tools/scripts/run-native-all-integration.sh
```

Скрипт печатает итог вида `YAxUnit progress: 28/28; JUnit cases: 28; failures: 0; errors: 0`. JUnit, `yaxunit.log`, `platform.log` и логи endpoints остаются в `build/native-all-run.*/`; ИБ удаляется.

Проверенные результаты на 1С 8.5.1.1621 / macOS x86_64 (файловая ИБ, 01.12.2026):

- `run-native-storage-integration.sh` — **10/10, 0 failures, 0 errors**, `exitcode=0`; в `platform.log` есть `NATIVE_STORAGE_RESULT|036…046|{...}` с реальными метриками (`available=true`, `status=Измерено`).
- `run-native-all-integration.sh` — **28/28, 0 failures, 0 errors**, `exitcode=0`; маркеры `NATIVE_SYSTEM_INFO`, `NATIVE_PROCESS_INFO`, `NATIVE_DNS_RESULT`, `NATIVE_ALL_DIAGNOSTICS` (массив 20 диагностик), `NATIVE_CPU_RESULT|010|011`, `NATIVE_NUMA_RESULT|014|015`, `NATIVE_MEM_RESULT|018…025`, `NATIVE_STORAGE_RESULT|036…046`, `NATIVE_NETWORK_RESULT|071|072`.

Что понадобилось, чтобы раннеры реально заработали (частые причины «зависания» и падений):

1. Синхронизировать `build/xml` с EDT (`make export-xml`). Устаревшая копия формы содержала `ТекущаяУниверсальнаяДата()` в клиентском контексте — клиент падал с `Процедура или функция с указанным именем не определена` ещё до YAxUnit. В EDT-исходнике уже используется `ПолучитьТекущуюУниверсальнуюДату()` (`&НаСервереБезКонтекста`).
2. Клиентский общий модуль не может объявлять `Перем`. В `ТестовыеУтилитыНативнойКомпоненты` признак повторного подключения перенесён на `ПроверитьПодключениеВнешнейКомпоненты`, иначе все тесты падали с `Данный модуль может содержать только определения процедур и функций`.
3. `MeasureStorageProbe` (метод 6) должен быть в `HasRetVal` Native API, иначе 1С трактует его как процедуру и выдаёт `Обращение к процедуре объекта как к функции (MeasureStorageProbe)`.
4. Клиент 1С кэширует извлечённую библиотеку в `~/.1cv8/1C/1cv8/ExtCompT/`. После пересборки компоненты удалите кэшированный `CpuFrequencyProbe_*_vX_Y_Z.dylib` (и `registry.xml`), иначе клиент продолжит вызывать старую сборку. Версионированные имена в `MANIFEST.XML` уменьшают, но не устраняют эффект при повторной сборке той же версии.
5. Аргументы диагностик имеют строгие диапазоны единиц (MiB, мс, нс). Например `Measure(-14, зависимые_загрузки, MiB)`, `Measure(-19, MiB, мс)`, `Measure(-22, загрузки, страницы)`. Неверный аргумент даёт `Ошибка при вызове метода контекста (Измерить)`. Проверить контракт и реальные поля JSON можно через CLI:

```bash
make native-core            # или cmake --build build/native/test
./build/native/test/cpu-frequency --diagnostic CPU_021_MEMORY_CONTENTION_LATENCY --arg1 300000 --arg2 8
./build/native/test/cpu-frequency --system-info
```

`--diagnostic` печатает полный JSON с фактическими именами полей `measurements` — используйте их в BSL-проверках вместо предположений. Несколько проб честно возвращают `available=false` (например 014/015/024/025 вне Linux NUMA/свопа); это ожидаемый контракт, тест не должен считать это ошибкой.

## Отчёты и критерии успешного прогона

| Файл | Что в нём |
|---|---|
| `junit.xml` | Количество выполненных проверок, failures и errors |
| `exitcode.txt` | Код завершения YAxUnit; `0` — успешное выполнение |
| `yaxunit.log` | Старт YAxUnit, перечень тестов, ошибки инициализации/сценариев |
| `platform.log` | Сообщения платформы, в том числе диагностические `Сообщить()` |

Считать запуск успешным только если клиент реально стартовал, `exitcode.txt` равен `0`, JUnit содержит ожидаемое число тестов, а `failures` и `errors` равны нулю. Отсутствие JUnit — не успех и не результат «0 ошибок»: ищите причину до запуска YAxUnit в `platform.log`, Docker logs и состоянии лицензии.

Для проверки BSL-компиляции нужен реальный запуск платформы с загрузкой конфигурации. Python-проверки связей формы и экспорт EDT сами по себе встроенный язык не компилируют.

`make clean` удаляет `build/ib`, `build/xml`, `build/edt-workspace`, `build/reports` и `build/techlog`. Целевые каталоги пользовательских прогонов вроде `build/ib-local-test` и `build/reports-local-cpu-check` этой командой не очищаются; `make test-local` пересоздаёт именно `build/ib-local-test` при следующем запуске.

### Какие тесты дольше всего выполняются

Замер по `junit.xml` успешного прогона 04.12.2026 после ускорения 086 (`build/reports-full/`, 142 теста, суммарно ~74 секунды, платформа 8.5.1.1621, macOS x86_64):

| Время | Тест | Комментарий |
|---|---|---|
| ~28 с | `Тест_Проба086_КлиентскоеИзмерение` | ~37% всего времени прогона; до ускорения было ~162 с (быстрая проверка 512 КБ + замер на 64 КБ) |
| ~9 с | `Тест_ДиагностикиBSL_ИсполнениеПоКодам.Тест_ПрогонДиагностик_ЗаписьВсехРезультатов` | Прогон всего каталога диагностик с записью |
| ~7 с | `Тест_Проба074_ЧувствительностьРазмеруСообщения` | Сетевые пробы разных размеров сообщений |
| ~5 с | `Тест_Проба078_КлиентскоеИзмерение`, `Тест_Диагностика_SESSION_COLD_CALL` | Клиентские измерения и холодный вызов сессии |
| ~3 с и меньше | Остальные ~137 тестов | Суммарно меньше, чем один 086 |

Практический вывод: самый длинный тест — 086, но теперь он занимает ~28 с, и полный прогон укладывается примерно в 1.5 минуты. Остаточное время прогона без 086 — около 45 секунд.

### Что буксовало на оптимизации 086 (04.12.2026)

Хронология тупиков — чтобы не повторять поиск:

1. **Три прогона подряд показывали те же ~162 с** после правок кода. Причина: прогон импортирует XML из `build/xml/`, а правки лежали в `edt/`. Пока не выполнен `./tools/scripts/export-edt-to-xml.sh`, прогон молча тестирует старый код. Это самый коварный пункт — ошибки нет, просто «ничего не изменилось».
2. **Падение `ОткрытьФорму` пробы 086** выглядело как проблема формы/открытия, а на самом деле это ошибка инициализации модуля формы: в генераторе использовался несуществующий в BSL метод `ЗначениеВСтроку(Массив)`. Лечится перепиской сборки ответа существующими средствами; текст ошибки виден только в `yaxunit.log`.
3. **`ОписаниеОшибки(true)`** для диагностики — не компилируется: у метода нет параметров. Для временной диагностики достаточно обёртки `Попытка/Исключение` с `ВызватьИсключение "..." + ОписаниеОшибки()`.
4. **Медленное время объясняли «сетью» и «распаковкой»**, а реальная причина была квадратичная: побайтовая BSL-нарезка с конкатенацией строки. На 512 КБ это минуты. Линейная сборка блоками по 64 КБ + `СтрСоединить` + контрольная сумма одним проходом дала ×5.9 ускорение (162 с → 27.5 с focused, прогон 142/142 за ~74 с) без изменения контракта.

Правило на будущее: перед любым выводом «правка не помогла» — сначала проверить свежесть `build/xml/` (`./tools/scripts/export-edt-to-xml.sh`), потом уже искать причину в коде.

## Уже встречавшиеся проблемы

| Симптом | Причина / проверенное решение | Статус |
|---|---|---|
| `Не найден ibcmd` в Docker | В `docker/dist/` не было `.deb`; базовый Ubuntu не содержит платформу. Добавить пакеты платформы или подготовить корректный образ с установленными `ibcmd` и клиентом | Причина подтверждена |
| `Configuration.xml` не найден | XML-экспорт не выполнен или устарел. Запустить `make export-xml` либо `make export-xml-docker` после изменения EDT | Решение подтверждено |
| При открытии формы не найдена функция `НайтиСтрокуРезультатаКлиентСМаркер` (вызовы строк 523/525) | Источник формы уже содержал helper `НайтиСтрокуРезультатаКлиентСМаркером`, но export final3 и стандартный `build/xml` остались до переименования. Свежий export final4 компилировался в 1С 8.5.1.1621; проблема была в загруженной версии, не в актуальном BSL. Переэкспортировать EDT и импортировать/применить эту версию к нужной тестовой ИБ. Проверку свежести XML перед YAxUnit выполняет `tools/scripts/check-edt-export-freshness.sh` | Причина подтверждена сравнением source, export и EXCP techlog; рабочий рецепт — свежий export плюс обновление конфигурации целевой ИБ |
| Тест завершился, но отчёт на хосте отсутствует | Пути в `yaxunit-run.json` указывали вне `/workspace`, каталога, примонтированного с хоста. Для контейнера задавать пути внутри `/workspace`; отчётный каталог должен быть в `build/` | Причина найдена и исправлена в настройке прогона |
| `xvfb-run` висит, `1cv8c` не появляется в процессах | В ARM64 runner наблюдалось зависание на ожидании готовности Xvfb. Ручной запуск Xvfb позволил запустить клиента; на свежей Linux-ИБ в `platform.log` записано `Цифровая подпись конфигурации неверна`, до YAxUnit | Источник сообщения и причина зависания wrapper не установлены; runtime не подтверждён |
| `Файл программной лицензии не найден` | Тестовый Docker volume `1c-licenses` был пуст. Клиент остановился до открытия ИБ | Причина подтверждена; требуется штатный license volume |
| Linux-клиент в docker не принимает смонтированный `.lic` ни в одном из путей (проверены `$HOME`-варианты для `/root` и `/home/onec`, `<platform>/conf`, `/var/1C/licenses`; MD5 файла совпадает с хостовым оригиналом; гипотеза `getpwuid` не помогла) — «Не найдена лицензия» | Причина не найдена (6 попыток задокументированы в `build/reports-live/platform.log`, 10.12.2026). Обход: сетевой рецепт `cluster-lic-851-net` / нативный macOS-клиент с `PATH=/opt/1cv8/8.5.1.1621` | Статус: причина не найдена; не пытаться монтировать `.lic` в docker вслепую |
| `rac infobase create` завершился `Ошибка формата потока` на уже работающем кластере | 27 ноября повторено на доступном Linux ARM64 кластере 1С 8.5.1.1529: RAS на `:1545` и `rac cluster list` работали, но создание отдельной тестовой ИБ через штатный RAS и временную роль PostgreSQL завершалось ошибкой. Запись кластера и тестовая база не остались. Причина неизвестна; продолжать регистрацию в этом кластере не следует. Проверять создание только в собственном изолированном кластере и сохранять журнал `ragent`/`rmngr`/`rphost` | Причина не установлена; повторяемо на этом окружении |
| Linux ARM64 `1cv8c` выводит `Цифровая подпись конфигурации неверна` | Сообщение повторилось на базе-копии и двух новых базах Linux ARM64 `ibcmd` 8.5.1.1529, включая свежий EDT-экспорт. Повторный file-mode запуск в отдельной сетевой среде тоже не помог. В смонтированном каталоге найден `.lic` файл, получение лицензии не подтверждено. JUnit/YAxUnit не стартовали | Источник сообщения неизвестен. Следующий вариант — отдельная клиент-серверная тестовая ИБ в выделенном стенде |
| `ragent`/`rmngr` не стартует в переиспользованном образе | В одном временном серверном образе не было `fontconfig`. В проектном `docker/1c-server/Dockerfile` уже установлены `fontconfig`, `libfreetype6` и нужные системные библиотеки. Для стороннего образа проверить зависимости и наличие `fc-list` | Причина подтверждена; штатный Dockerfile содержит зависимость |
| MinGW сборка не поддерживает `std::thread` / не находит `pthread_create` | В Docker-образе выбран вариант GCC MinGW с win32 threading runtime. Переключить Windows toolchain на `g++-posix`; после смены компилятора удалить старый `build/native/windows-*`, чтобы CMake не продолжил использовать закэшированный компилятор. Для статической DLL добавить `-static -static-libgcc -static-libstdc++` и проверить импорты через `x86_64-w64-mingw32-objdump -p` или `i686-w64-mingw32-objdump -p`; итог не должен требовать `libwinpthread-1.dll` | Проверено кросс-сборкой x86/x86_64; Windows runtime отдельно не прогонялся |
| Linux ARM64 диагностика 006 недоступна в контейнере | Виртуальная машина/контейнер не показывает SMT-соседа вместе с отдельным физическим ядром. Это ограничение доступной топологии, а не ошибка расчёта; проверить `/sys/devices/system/cpu/cpu*/topology/thread_siblings_list` и разрешённый CPU set на целевой машине | Повторено в ARM64 Docker: другие доступные тесты прошли, 006 сохранил ясный статус недоступности |
| Клиент 1С сообщает `Тип не определен` для второго класса Native API | В текущем стенде фабрика напрямую создавала оба имени, но клиентская платформа не регистрировала дополнительный `CpuDiagnostics`. Передача строкового кода диагностики в существующий `Measure` тоже не сработала: числовые значения по умолчанию Native API применялись до вызова C++. Для совместимости оставить один класс `CpuProbe`, а диагностики передавать внутренними отрицательными целыми `-2` … `-10`; `-1` означает комплект. Снаружи сохранять именованные коды `CPU_002_…` … `CPU_010_…`. Подтверждать именно интеграционным YAxUnit-тестом, который загружает компоненту в 1С | Практический обход для текущей платформы; отдельный класс не использовать без runtime-проверки |
| После обновления Native API клиент 1С продолжает вызывать старую сборку | Клиент хранит извлечённую библиотеку в `~/.1cv8/1C/1cv8/ExtCompT/`. Воспроизведено: пакет и свежая ИБ содержали новый x86_64-бинарник, но клиент вызвал закэшированный файл от 26 ноября. Замена именно `CpuFrequencyProbe_MacOS64.dylib` на собранную библиотеку дала успешный прогон. Затем восстановили старый кэш и проверили версионированные имена из `MANIFEST.XML` (`..._v0_3_0...`): свежая ИБ прошла 102/102 теста, и в таблице сохранились клиентские и серверные результаты. При выпуске обновления включать номер версии в имена библиотек, проверять `Template.bin` и тестировать обновление при сохранённом старом `ExtCompT` | Подтверждено на клиенте 1С 8.5.1.1529 с macOS x86_64; старый файл оставался в кэше во время успешного теста версии 0.3.0 |
| Клиентская Native API DLL отсутствует для macOS x86_64 | Установленная локальная платформа 1С — Mach-O x86_64 под Rosetta, даже на ARM-машине. В общий макет должны попасть одновременно `macos-x86_64` и `macos-arm64`; ориентироваться на архитектуру процесса 1С, не только на `uname -m` | Проверено по `file /opt/1cv8/.../1cv8c`; обе macOS архитектуры должны оставаться в EDT-пакете |
| Обычный `postgres:16` не создаёт базу 1С | В образе отсутствовало расширение `mchar`, требуемое схемой 1С | Причина подтверждена; выбрать Postgres-образ с `mchar` |
| Серверный CPU-замер проходит в файловой ИБ, но не в Docker-кластере | В файловом режиме директива `&НаСервере` не создаёт отдельный `rphost`. Для кластерного значения нужны клиент, действующая лицензия и серверный Native API бинарник | Ограничение архитектуры подтверждено; отдельное число `rphost` требует лицензированного стенда |
| Обращение к процедуре объекта как к функции (MeasureStorageProbe) | Native API метод 6 (`MeasureStorageProbe`) не был включён в `HasRetVal`, поэтому 1С считал его процедурой без результата. Добавить `method_number <= 6` в `HasRetVal`, пересобрать компоненту, очистить `~/.1cv8/.../ExtCompT` | Исправлено; 10/10 storage-тестов прошли из 1С на 8.5.1.1621 |
| `Процедура или функция с указанным именем не определена (ТекущаяУниверсальнаяДата)` при старте YAxUnit | `build/xml` содержал устаревшую копию формы с вызовом серверной `ТекущаяУниверсальнаяДата()` в клиентском контексте. Переэкспортировать EDT (`make export-xml`); в исходнике используется `ПолучитьТекущуюУниверсальнуюДату()` | Исправлено переэкспортом 01.12.2026 |
| `Данный модуль может содержать только определения процедур и функций` (`Перем` в клиентском общем модуле) | В `ТестовыеУтилитыНативнойКомпоненты` была переменная модуля. Заменить на повторную `ПроверитьПодключениеВнешнейКомпоненты` | Исправлено; native-набор 28/28 |
| `Ошибка при вызове метода контекста (Измерить)` для 010/011/014/015/018–025 | Аргументы диагностик в других единицах (MiB, мс, нс) и с другими диапазонами. Сверить контракт через `cpu-frequency --diagnostic <CODE> ...` | Исправлено подбором валидных аргументов; 28/28 |
| `Неизвестная версия формата 2.21` при `ibcmd config import` | `ibcmd` 8.3.24 не понимает формат 2.21. Использовать `ibcmd`/клиент 8.5.1.1621 либо понизить формат XML | 8.5.1.1621 импортирует 2.21 без правок |
| Focused native-раннер «висит» на старте 1cv8c | На macOS нет `xvfb-run`; без видимого UI диалог установки компоненты блокирует клиент. Задать `ALLOW_VISIBLE_UI=1` и открытое графическое окружение; либо запускать в Linux-образе с `xvfb-run` | Рабочий способ — `ALLOW_VISIBLE_UI=1` на macOS |
| `Неизвестная аннотация (НаКлиентеАсинх)` в модуле 089 | В общем модуле аннотации `&НаКлиентеАсинх` нет: асинхронность задаётся директивой `&НаКлиенте` и ключевым словом `Асинх` перед `Функция`/`Процедура` | Исправлено; модуль компилируется |
| `Процедура или функция с указанным именем не определена` в 089 | Директивы `&НаКлиентеНаСервере` не существует. Метод, вызываемый и с клиента, и с сервера в общем модуле, объявлять без директивы (не `&НаСервереБезКонтекста` — она только для модулей форм) | Исправлено; 4/4 теста 089 |
| `Метод объекта не обнаружен (СформироватьОтветОбработчика)` в 089 | Клиентский YAxUnit-тест вызывал `&НаСервере`-функцию общего модуля, клиент её не видит. Убрать директиву с этой функции | Исправлено; 4/4 |
| `Ожидали, что значение 61 равно 62` в `Тест_ПрогонДиагностик_ЗаписьВсехРезультатов` | После отмены пробы 076 в каталоге 61 диагностика, а тест ждал 62. Ожидание обновлено | Исправлено; безопасный профиль 142/142 |
| BSL-компиляция не выявляется статическими тестами | Статические проверки Python не загружают модули в платформу. Использовать `make test-local` или реальный Docker-прогон с лицензией | Решение подтверждено |
| `Пользователь ИБ не идентифицирован` (exit 1), YAxUnit не стартует | Ручной запуск клиента с `"/F<path>"` **без завершающего `\`**: строка подключения не парсится, аутентификация не происходит. Помогает не `/N`/`/P`/`/S`, не `1cv8c`, не почистка ИБ — только завершающий `\` в `/F`-строке. Правильный формат — в подразделе «Запуск клиента вручную: правильный формат `/F`» | Подтверждено 04.12.2026: та же команда падала на новой и на заведомо рабочей ИБ; с `\` — 142/142 |
| `Ошибка исключительной блокировки информационной базы` при `ibcmd config apply` к GUI-ИБ | Пока жив GUI-клиент `1cv8 ENTERPRISE`, он держит блокировку конфигурации. Сначала `pkill -f "1cv8 ENTERPRISE"`, затем import/apply; после — перезапустить клиента | Подтверждено 06.12.2026 на `build/ib-086-gui` |
| Правка формы «не доехала» до GUI-клиента | `config import` берёт XML из `build/xml/`. После правок EDT обязателен `./tools/scripts/export-edt-to-xml.sh` перед импортом в GUI-ИБ | Подтверждено 06.12.2026; то же правило, что для YAxUnit-прогонов |
| Правка кода «не влияет» на прогон: время и результаты те же | Про (--mode ibcmd) и focused-прогон импортируют XML из `build/xml/`, а не из `edt/`. После любой правки `edt/` обязателен `./tools/scripts/export-edt-to-xml.sh`. Без экспорта прогон молча тестирует старый код — «исправления не меняют время» объясняются именно этим | Подтверждено трижды на 086 (04.12.2026): пока `build/xml/` не был переэкспортирован, тест показывал те же ~162 с |
| `Процедура или функция с указанным именем не определена (ЗначениеВСтроку)` при `ОткрытьФорму` пробы 086 | В BSL нет метода `ЗначениеВСтроку(Массив)`: ошибка возникает при инициализации модуля формы, а симптом — падение `ОткрытьФорму` без внятного текста в тесте. Переписать сборку существующими средствами (`СтрСоединить`/блоки), не изобретать методов | Исправлено 04.12.2026; см. «Что буксовало на оптимизации 086» |
| `ОписаниеОшибки(true)` — ошибка компиляции | У `ОписаниеОшибки()` в BSL нет параметров; вызов с аргументом не компилируется | Исправлено; вызывать без аргументов |
| 512-КБ замер в BSL занимает минуты | Побайтовая BSL-нарезка с конкатенацией `Строка = Строка + Символ` квадратична: на 524288 символах это минуты чистого копирования, а не «распаковка». Собирать строки блоками (в 086 — по 64 КБ + `СтрСоединить`), контрольную сумму — одним линейным проходом | Подтверждено: 086 ускорен с ~162 с до ~28 с тем же контрактом 512 КБ |
| Скриншот GUI чёрный, «окно 1С не найдено» | На `cluster-lic-851` окно клиента не успевает подняться за дефолтные 25 с. Всегда запускать `SCREENSHOT_ARGS="--wait 90" make ui-screenshot-cluster`; при чёрном кадре — повторить один раз | Подтверждено 07.12.2026: при 25 с — чёрный кадр, при 90 с — окно и панель разделов видны |
| `Не найдена лицензия` или цикл соединения при GUI-запуске | Проверить состояние Rust-сервиса и выдачу через RAC по разделу «Восстановление лабораторного сервиса лицензий». Простое повторение запуска не гарантирует исправление | Повторный запуск ранее иногда помогал; причина тех случаев не установлена |
| `Ссылка на неизвестный цвет - {http://v8.1c.ru/8.1/data/ui/style}TextColor` при импорте | Платформа 8.5.1.1529 не принимает `style:TextColor` в `Form.form`. Убрать атрибут `textColor` у элементов формы, не подбирать другие стили | Подтверждено 07.12.2026 на форме 086 |
| Раздел ИР («Попытки проб», «Результаты прогонов»…) остался в панели разделов | У независимого информационного регистра раздел генерирует платформа, но команду можно скрыть так же, как у справочника: фрагмент `InformationRegister.<Имя>.StandardCommand.OpenList` в `edt/benchmark/src/Configuration/CommandInterface.cmi` + `make export-xml` + импорт. Не искать `SubsystemsVisibility` — для ИР он не нужен | Подтверждено 07.12.2026: скрыты все 7 ИР, панель осталась из деловых разделов |
| Зомби-сессии в ИБ, `rac session terminate` / `infobase connections` падают | На `cluster-lic-851` команды rac для terminate не работают. Убивать напрямую: `psql -U onecadmin -h 127.0.0.1 -d bench086 -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE ..."` | Подтверждено на стенде 07.12.2026 |
| `log_statement=all` раздувает журнал postgres на стенде | Вернуть `log_statement = 'ddl'` в `/var/lib/pgpro/1c-16/data/postgresql.conf` (`sed -i`) и `SELECT pg_reload_conf();` — reload, не рестарт | Выполнено 07.12.2026 |
| Импорт «ничего не изменился» на стенде, хотя `build/xml` свежий | `docker cp` в старый каталог контейнера мог смешать файлы. Копировать в свежий каталог: `docker cp build/xml/cf/. cluster-lic-851-client851-1:/tmp/cf-vN-tmp/` (повышать N), импорт из `/tmp/cf-vN-tmp` | Подтверждено 07.12.2026: рабочий рецепт `/tmp/cf-v4-tmp` |

## Быстрый путь: типовые операции стенда (без поиска)

Готовые последовательности для частых задач. Выполнять буквально, не изобретая вариантов.

**1. Скриншот GUI на `cluster-lic-851`:**
```
SCREENSHOT_ARGS="--wait 90" make ui-screenshot-cluster
```
При ошибке лицензии или соединения проверить сервис и RAC по разделу «Восстановление лабораторного сервиса лицензий». Проверочный файл — `build/screenshots/01-initial.png`; содержимое нужно проверить, поскольку окно ошибки тоже может попасть в кадр.

**2. Применить правки конфигурации в ИБ `Bench086` (БД `bench086`):**
```
make export-xml
docker cp build/xml/cf/. cluster-lic-851-client851-1:/tmp/cf-vN-tmp/   # свежий каталог, N++
docker exec cluster-lic-851-client851-1 /opt/1cv8/arm64/8.5.1.1529/ibcmd infobase config import \
  --dbms=PostgreSQL --db-server="cluster-lic-851-postgres-1 port=5432" \
  --db-name=bench086 --db-user=onecadmin --db-pwd=lab-1c-pg-password \
  --data=/tmp/ibdata /tmp/cf-vN-tmp
docker exec cluster-lic-851-client851-1 /opt/1cv8/arm64/8.5.1.1529/ibcmd infobase config apply \
  --dbms=PostgreSQL --db-server="cluster-lic-851-postgres-1 port=5432" \
  --db-name=bench086 --db-user=onecadmin --db-pwd=lab-1c-pg-password --force
```
Без `make export-xml` импорт молча берёт старый код. Перед импортом проверить, что `build/xml/cf/Ext/CommandInterface.xml` содержит ожидаемые `Command name=`.

**Важно про `/tmp/cf-vN-tmp`:** каждый раз берите **новый** каталог (`N++`), не переиспользуйте и не удаляйте старые. Старые каталоги от прежних `docker cp` со временем становятся неудаляемыми (`rm: Permission denied`, `chmod: Operation not permitted` даже через `docker exec -u root` — файлы остаются root/unmapped в userns). Удаление падает и `set -e` рвёт деплой. Обезопасить: `rm -rf /tmp/cf-vN-tmp >/dev/null 2>&1 || true` (для несуществующего — no-op), затем `docker cp build/xml/cf/. …:/tmp/cf-vN-tmp/`, и **проверить число файлов ~150** (`find … | wc -l`); если 0 — `cp` не сработал, повторите в следующем каталоге.

**3. Скрыть объект из панели разделов:**
Добавить в `edt/benchmark/src/Configuration/CommandInterface.cmi` фрагмент:
- Каталог/документ: `<command>Catalog.<Имя>.StandardCommand.OpenList</command>` / `Document.<Имя>...`
- Обработка: `DataProcessor.<Имя>.StandardCommand.Open`
- Независимый ИР: `InformationRegister.<Имя>.StandardCommand.OpenList`
Внутри — `<visible><common>false</common></visible>`. Дальше — рецепт 2.

**4. Убить зомби-сессию в ИБ:**
```
docker exec cluster-lic-851-postgres-1 psql -U onecadmin -h 127.0.0.1 -d bench086 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='bench086' AND pid <> pg_backend_pid();"
```

**5. Уменьшить шум логов postgres:** `log_statement` → `'ddl'` в `/var/lib/pgpro/1c-16/data/postgresql.conf` + `SELECT pg_reload_conf();`.

## Подготовка релиза `.cf`

Релиз собирается из EDT-исходников через свежий XML-экспорт и отдельную временную ИБ. Не сохранять `.cf` из пользовательской или старой рабочей ИБ.

**Обязательное правило для каждой доработки:** сначала определить, какие тесты покрывают новое поведение; если покрытия нет или оно неполное — добавить недостающие тесты и обновить фильтры/пороги. Затем выполнить подходящие тесты и сохранить фактический результат. Версию релиза поднимать, `.cf` собирать и manifest обновлять только после готовности изменений и их тестового покрытия. Если проверка требует недоступного внешнего стенда, прямо записать это как оставшуюся runtime-задачу и не выдавать прототип за подтверждённую реализацию.

1. Поднять версию конфигурации в `edt/benchmark/src/Configuration/Configuration.mdo`. Если менялась Native API, обновить `project(... VERSION ...)` в `native/cpu-frequency/CMakeLists.txt`, собрать нужные архитектуры через `make native-*` и создать ZIP через `make native-package`. Если Native API не менялась, оставить её версию и существующий проверенный ZIP без изменений.
2. Экспортировать EDT, создать пустую релизную ИБ, загрузить в неё основной XML и применить конфигурацию:

   ```bash
   make export-xml

   RELEASE_VERSION=0.0.6-alpha
   IBCMD=/opt/1cv8/8.5.1.1529/ibcmd
   RELEASE_IB="$PWD/build/ib-release-$RELEASE_VERSION"
   RELEASE_CF="$PWD/releases/1C-Bottleneck-Benchmark-$RELEASE_VERSION.cf"

   "$IBCMD" infobase create \
     --db-path="$RELEASE_IB" \
     --data="$RELEASE_IB/server-data" \
     --locale=ru
   "$IBCMD" infobase config import \
     --db-path="$RELEASE_IB" \
     --data="$RELEASE_IB/server-data" \
     "$PWD/build/xml/cf"
   "$IBCMD" infobase config apply \
     --db-path="$RELEASE_IB" \
     --data="$RELEASE_IB/server-data" \
     --force
   "$IBCMD" infobase config save \
     --db-path="$RELEASE_IB" \
     --data="$RELEASE_IB/server-data" \
     "$RELEASE_CF"
   ```

   Использовать новую пустую папку `RELEASE_IB` для каждой сборки. `ibcmd infobase create` не должен получать существующую ИБ; не направлять этот процесс на `local/onec/benchmark` или `InfoBase_empty`.
3. Посчитать SHA-256 для `.cf` и записать его sidecar-файлом:

   ```bash
   shasum -a 256 "$RELEASE_CF" > "$RELEASE_CF.sha256"
   ```

4. Создать `releases/<version>.json` по формату предыдущего манифеста: версия и канал, версия конфигурации, путь и SHA-256 `.cf`, версия/путь/SHA-256 Native API ZIP и версия платформы, которой сохранён `.cf`. Обновить ссылки на релиз в README.
5. Если исходники не закоммичены, не записывать фиктивный `sourceRevision`. После коммита можно добавить его hash в манифест. Не коммитить `.dt` и временную релизную ИБ.

### GUI-проверка формы и скрытие пробных разделов (07.12.2026)

Скриншоты GUI на стенде `cluster-lic-851` снимаются штатной целью:

```
SCREENSHOT_ARGS="--wait 90" make ui-screenshot-cluster
```

- `--wait 90` вместо дефолтных 25 с: за меньшее время окно клиента на этом стенде ранее не успевало подняться. При ошибке лицензии проверить сервис и RAC; повторный запуск сам по себе не подтверждает исправление.
- Проверочный кадр: `build/screenshots/01-initial.png` — форма «Запуск бенчмарка» с вкладками «Диагностика»/«Детали проверок»/«Файлы 042 и Native CPU», строкой паспорта среды и таблицей покрытия звеньев. Сохранённая копия эталона: `docs/screenshots/2026-12-07-gui-form-086-hidden-sections.png` (панель разделов: только «Движение товаров», «Прогоны испытаний», «Склады», «Товары»).
- Кадр с вердиктом диагностики (07.12.2026, ручная проверка в `ui-debug`): `docs/screenshots/2026-12-07-gui-form-diag-verdict.png` — вкладка «Диагноз», индекс стенда 332.5 из 100, узкое место BSL_ADAPTIVE_SPEED, таблица звеньев «Клиент / Клиент ↔ сервер / Сервер 1С / Сервер 1С ↔ СУБД / Не классифицировано».
- Импортировать правки конфигурации в ИБ `Bench086` через свежий каталог в контейнере: `make export-xml`, затем `docker cp build/xml/cf/. cluster-lic-851-client851-1:/tmp/cf-v4-tmp/` и `ibcmd infobase config import ... /tmp/cf-v4-tmp`, после чего `config apply --force`. Импорт берёт `build/xml/cf/`, а не `edt/` — пропущенный `make export-xml` молча применяет старый код.
- Ссылка на неизвестный цвет `style:TextColor` в `Form.form` не поддерживается платформой 8.5.1.1529 — атрибут `textColor` у элементов формы убран.

Скрытие пробных разделов из панели разделов сделано EDT-артефактом `edt/benchmark/src/Configuration/CommandInterface.cmi` (`commandsVisibility` → `visibilityFragments` → `command` + `visible.common=false`). `make export-xml` генерирует из него платформенный `build/xml/cf/Ext/CommandInterface.xml` (`xr:Common=false`), который применяется вместе с конфигурацией. Скрыто 14 команд: каталог Проба083, документ Проба084, обработки 070/074/077/086/088 и все семь независимых ИР (ПаспортаСистем, ПоказателиПопыток, ПопыткиПроб, РезультатыПроб042, РезультатыПрогонов, РезультатыФайловойПроб042, РядыИзмерений) — у независимого ИР раздел генерируется платформой, но команду `InformationRegister.<Имя>.StandardCommand.OpenList` для него можно скрывать так же, как для справочников. Результат подтверждён скриншотом: в панели остались только деловые разделы «Движение товаров», «Прогоны испытаний», «Склады», «Товары».

Побочно: в `cluster-lic-851-postgres-1` `log_statement` возвращён с `all` на `ddl` (`sed` по `/var/lib/pgpro/1c-16/data/postgresql.conf` + `pg_reload_conf()`), журнал СУБД снова не раздувается.

### Скрытая строка поиска (Ctrl+F) над таблицами (07.12.2026)

На первом экране формы «Запуск бенчмарка» платформы автоматически рисуют строку «Поиск (Ctrl+F)» над каждой таблицей. Полное решение:

- В EDT `Form.form` у каждой таблицы проставить три свойства (это прямые свойства `Table` в метамодели `com._1c.g5.v8.dt.form.model`, смотреть `model/Form.xcore`, а не вложенный `extInfo`):
  - `<searchOnInput>DontUse</searchOnInput>` — отключает автопоиск по вводу;
  - `<searchStringLocation>None</searchStringLocation>` — убирает строку поиска;
  - `<searchControlLocation>None</searchControlLocation>` — убирает кнопку поиска.
- Проставлено в 3 таблицах формы `ЗапускБенчмарка` (ТаблицаПокрытия, ТаблицаРезультатов, ТочкиПроб042) и 1 таблице `Проба086РаспаковкаОтвета`.

Тупики, чтобы не повторять:

- `searchOnInput=Disable` — невалидно: XDTO-enum платформы 8.5.1 принимает только `Auto`/`Use`/`DontUse` (проверено импортом; `Disable` и `AutoUse` падают с «Несоответствие свойства и элемента данных XDTO»). Валидные значения enum EDT — в `com._1c.g5.v8.dt.form.model.SearchOnInput` (`Auto`, `Use`, `DontUse`).
- `SearchOnInput=DontUse` сам по себе строку поиска не убирает (в экспортированном XML нет отдельного элемента строки поиска — она создаётся платформой автоматически). Убирает её именно `SearchStringLocation=None`.
- Пытаться проставлять через `<extInfo xsi:type="form:TableExtInfo">` — EDT молча игнорирует такой extInfo для таблиц, он не экспортируется.
- Пост-экспортный патч `Form.xml` в `export-edt-to-xml.sh` не понадобился — при корректных значениях в `Form.form` EDT сам печатает `DontUse`/`None`; функция `patch_search_on_input` удалена из скрипта.
- Свойства `SearchStringLocation`/`SearchControlLocation` — enum'ы: `Auto | Top | Bottom | CommandBar | FormCaption | PullFromTop | None` (для SearchControl только `Auto | CommandBar | None`).

### Вердикт-баннер и окрашивание decoration в рантайме (09.12.2026)

Первый экран «Диагноз» получил цветную плашку вердикта по статусу стенда и строку покрытия звеньев. Эталонный кадр — `docs/screenshots/2026-12-09-gui-form-diag-verdict-color.png` (стенд `Bench086`; форма показывает «Есть замедление · индекс к бюджету 253.1 …, самый узкий участок `DB_POINT_QUERY` индекс 64.1»).

**Проверенный способ красить `Надпись`-декорацию** без импортной ошибки `style:TextColor` (см. строку «Ссылка на неизвестный цвет …» в таблице проблем):
- В `Form.form` цвета **не объявлять**: платформа 8.5.1.1529 падает на `{style}TextColor` при импорте.
- Задавать в модуле формы (`&НаСервере`) конструктором `Новый Цвет(R, G, B)`:
  ```bsl
  Элементы.ПлашкаВердикт.ЦветФона = Новый Цвет(255, 245, 208);   // LabelDecorationExtInfo.backColor
  Элементы.ПлашкаВердикт.ЦветТекста = Новый Цвет(132, 92, 0);     // Decoration.textColor
  Элементы.ПлашкаВердикт.Шрифт = Новый Шрифт(, 12, Истина);        // Decoration.font: размер 12, жирный
  ```
- Метамодель (`com._1c.g5.v8.dt.form.model`, `model/Form.xcore`): `ЦветФона` → `LabelDecorationExtInfo.backColor`, `ЦветТекста` → `Decoration.textColor`, `Шрифт` → `Decoration.font`. Имя шрифта в `Новый Шрифт` не задавать (пусто → системный), чтобы не зависеть от наличия конкретного шрифта на Linux.
- Проверено в живом клиенте 8.5.1.1529: цвета и жирный шрифт отображаются, `config import`/`apply` проходят, `style:TextColor` в XML отсутствует.

**Логика вердикта.** `БенчмаркРаннер.РассчитатьСводкуПоРезультатам` дополнительно возвращает `СтатусСтенда` (`Сбалансирован` / `Есть замедление` / `Критическое узкое место` / `Неполный прогон`), `МинимальныйИндекс`, `ИндексУзкогоМеста`, `КодУзкогоМеста`, `НаименованиеУзкогоМеста`. Формулировка «из 100» убрана — индекс открытый (`100` = ровно в бюджете, выше — быстрее). Покрытие звеньев рисует `Форма.ОбновитьКарточкиЗвеньев()` — 4 цветные карточки `Клиент · Канал · Сервер 1С · СУБД`.

**Первый экран (09.12.2026):** главная кнопка «Полная диагностика + индекс» отдельно, а три инженерные пробы вынесены в сворачиваемую группу «Дополнительные замеры» (`behavior=Collapsible`, `collapsed=true`) — иерархия главного сценария; строка среды без технического хвоста (`… · ОС: Linux`); крупный цветной баннер вердикта «Статус · N% к бюджету»; отдельная строка деталей «слабейшее звено + полоса-шкала `[██████···]` + % к бюджету + момент прогона»; карточки звеньев как цепочка `Клиент → Канал → Сервер 1С → СУБД` с числом прямых и % (цвет в рантайме); подсказка «Что проверить дальше: …» человеческим языком без кодов; сворачиваемая группа «Подробное покрытие по звеньям» (`behavior=Collapsible`, раскрыта по умолчанию — `collapsed=false`) с колонкой «Прямых, %». Колонка «Балл» в деталях показывает значение или «—»; в «Деталях» видна колонка «Ед.» с единицами измерения; инспектор пробы — «Технические параметры (для инженера)» построчно `ключ: значение`. Под таблицей покрытия — легенда (пусто = 0, жёлтая строка = текущая). Прогон старше 7 дней помечается «данные устарели (N дн.), запустите заново»; на время полного прогона кнопки блокируются, а строка среды показывает «Идёт прогон диагностики…». То же (блокировка кнопок + «Идёт…») сделано для пакета BSL-диагностик и пробы 042. В шапке добавлена компактная строка статуса «Статус: … · N% к бюджету», видимая на всех вкладках. На Diagноз-странице есть сворачиваемая группа «Паспорт системы (железо, с которого получены результаты)» (`collapsed=true`): клиентский и серверный паспорта разбираются из JSON регистра `ПаспортаСистем` (`ОписатьПаспортСистемы`) и показываются как «ОС · CPU (N лог./M физ. ядер) · Память X ГБ (доступно Y ГБ) · Собрано: дата»; если паспортов нет — «Паспорт не собран — выполните „Расширенный нативный замер CPU“». Панель обновляется при открытии формы и после сохранения паспортов нативными CPU-пробами.

**Подводный камень форм EDT:** у каждого элемента формы `id` должен быть уникальным. Дубликат `id` (например, новый `<items>` получил `2303`, уже занятый `ПолеДеталиВыбраннойПробы`) — платформа **не падает** и импорт проходит, но поле молча не работает (значения пустые/0). Назначать свободный `id` и проверять: `grep -o "<id>NNN</id>" Form.form | wc -l` = 1.

### Восстановление лабораторного сервиса лицензий (07.12.2026)

**Детерминированный grant-шаблон (рабочий рецепт 07.12.2026).** Контейнер `cluster-lic-851-license-1` пересоздан вне docker-compose с монтированием `build/grant-capture/grant-template-243.bin` (243 байта, зафиксированный захваченный ответ) в `/run/grant:ro` и явными env:

```bash
docker run -d --name cluster-lic-851-license-1 \
  --network cluster-lic-851-net --hostname license \
  -v "$PWD/build/grant-capture:/run/grant:ro" \
  -v /tmp/licsrv-positive-context:/run/positive \
  -e LICSRV_LOG_LEVEL=debug \
  -e LICSRV_CENTRAL_MANAGER_GUID=66cbd5a4-9140-46ff-90de-525b595d2c9d \
  -e LICSRV_WORKING_SERVER_GUID=b6dcbdf4-5d34-44c7-bb9b-75212641f1b6 \
  -e LICSRV_SERVER_LICENSES=1 \
  -e LICSRV_MINIMAL_GRANT=false \
  -e LICSRV_USER_COUNT=5 \
  -e MANAGER_PID=7 \
  -e LICSRV_HEARTBEAT_AFTER_EXTERNAL_CHECK=true \
  -e LICSRV_ADVERTISE_HOST=license \
  --grant-file /run/grant/grant-template-243.bin \
  cluster-licsrv-rs:latest
```

- `LICSRV_CENTRAL_MANAGER_GUID` / `LICSRV_WORKING_SERVER_GUID` — GUID'ы рабочего сервера и менеджера кластера (на стенде 07.12: `66cbd5a4-…` / `b6dcbdf4-…`); при пересоздании кластера менять.
- Шаблон выдаёт один и тот же grant на любой запрос: handshakes проходят, `response 243 bytes` стабилен. Старый контейнер сохранён как `cluster-lic-851-license-1-old`. Исходники `/app/licsrv-rs/src` в образе СТАРЕЕ запущенного бинарника — не пересобирать при перезапуске.
- Скрипты и логи запуска хранятся только в `docker inspect` / `docker logs cluster-lic-851-license-1`; grant-шаблон не коммитится (файл 243 байта с лицензионными данными, лежит в `build/`, который в `.gitignore`).

История предыдущих попыток: ранее предложенный общий `--grant-file` возвращал один 243-байтный ответ на разные запросы. После него наблюдались обрывы и перезапуски `rphost`; причинная связь не установлена.

В соседнем проекте `../cluster_lic` использовать [runbook сервиса](../../cluster_lic/docs/RUNBOOK_VNC_1C_CLIENT.md) и его Compose overlay с провайдером без `--grant-file` и с `LICSRV_HEARTBEAT_AFTER_EXTERNAL_CHECK=false`. Локальный образ `sha256:483f64ba36f74142e24933f28feef5c6c28f891cdb4e48218333f92b3e97a4e8` от 01.12 не принимает `--manager-guid auto`; для него нужен явный GUID менеджера, полученный из RAC. На текущем стенде использовался `a2670662-a564-4f4f-a50c-543aff16e22f`. После обновления образа сверить поддержку `auto` с инструкциями проекта сервиса.

Образ от 01.12 также не отвечал на `IExtNotify::onCommitTransaction` (метод 7): вызов прогона ожидал ответа и зависал. 07.12 сервис пересобран из текущих исходников `cluster_lic`, где уже имелось незакоммиченное исправление метода 7; новый образ `cluster-licsrv-rs:method7` также назначен тегу `latest`, старый сохранён как `cluster-licsrv-rs:before-method7`. После замены журнал показал `IExtNotify method 7 handled`, и вызов формы завершился. Само завершение не подтверждает полноту результатов; в повторе были ошибки разрешения DNS и неполный набор проб.

Контроль: запустить `1cv8c ENTERPRISE /Scentral/Bench086` без `/N` и `/P`, проверить появление формы и активной сессии RAC, затем выполнить `verify-issuance` по runbook сервиса. 07.12.2026 клиент открыл форму как `DefUser`; RAC показал `issued-by-server: yes`, `license:1561`, PID 7; `verify-issuance --allow-detached` вернул код 0, `confirmed` для обеих лицензий и `matched` для маршрута и источника. Привязка сессии к процессу была `detached`; её совпадение эта проверка не доказывает. Это лабораторный синтетический провайдер.

Запуск сервиса на момент проверки выполнен Compose с временным `/tmp/cluster-lic-guid-override.yml`; этот файл временный и не является постоянным рецептом. Старый контейнер сохранён как `cluster-lic-851-license-pre-compose-20261207`.

## Гостевая диагностика (guest/1), этап-1 — проводка задачи 13, волна 1

Фактическая проводка на момент волны (файловая YAxUnit живая: 216/216, failures/errors=0, прогон 13.12.2026 20:04–20:06 по junit, ibcmd 8.5.1.1621; живой полный прогон с сохранением блока покрыт тестом `Тест_Гость13_Проводка`; CS/GUI-стенда нет — клиент-серверный и GUI-прогоны остаются отдельными):

- После обычного прогона (штатное завершение и завершение по стопу в `БенчмаркРаннер`) раннер собирает гостевой блок из уже сохранённых строк результатов и пишет его в реквизит `ДиагностикаГостяJSON` документа `ПрогонИспытаний` (строка без ограничения длины, синоним «Диагностика гостя (JSON guest/1)»). Паспорт — задача 01 по явному входу (снимок окружения документа + живой режим ИБ + каталог проб; флаги фона/Native/клиент-вызовов не передаются и остаются «Не определено» с причинами). Выводы — правила 03-2.1 по адаптеру плоских строк (код методики и метрики из хранилища, значение/бюджет/единица/статус из строки; TX-повторы восстанавливаются из `tx_repeat_data` Детали отдельными наблюдениями, точные начало/конец пробы не утверждаются). План — задача 09 в профиле `guest-fast-single` по умолчанию: сохраняется разделом `ПланДиагностики` и автоматически не исполняется. Сравнение — только при явной паре в документе (исходный прогон + код операции + намеренное изменение), иначе в блоке причина отсутствия сравнения. Заключение 10 при сборке проверяется на тех же выводах; форма выводит его из блока заново, копия модели в блок не пишется.
- Ошибка гостевого блока основной прогон не ломает, но не молчит: итог прогона получает поле `ДиагностикаГостя` (`Доступно`/`Сохранено`/`Причина`/`ОбщийСтатусЗаключения`/`РешениеПлана`).
- Разделы `ПределНагрузки`, `Матрица`, `ПаспортКлиентскогоКонтроля` в этап-1 не фабрикуются и отсутствуют до живого подключения задач 06/08 и клиентского паспорта; форма показывает их недоступность с объяснением.
- Экспорт `СформироватьJSONПрогона` добавляет `ДиагностикаГостя` только если блок сохранён и валиден; нет блока — поля нет (старая запись прежним путём); блок повреждён — экспорт прерывается исключением, а не теряет блок молча.
- Импорт `ЗагрузитьПрогонИзJSON` разбирает гостевой блок до записи строк: невалидный блок отклоняет импорт целиком (`Ошибка` в результате, ничего не записано). Валидный блок сохраняется после строк через хранилище 05; для него при необходимости создаётся документ-оболочка импортированного прогона (поля — из обмена и паспорта блока). Если сохранить блок не удалось, написанное откатывается (строки, паспорта, созданный документ). Импорт без блока — прежнее поведение без создания документа.
- Проверки волны: `make validate-edt` с отдельным `EDT_WS`. Живой прогон на файловой ИБ (13.12.2026): `make export-xml` + `build-and-test.sh --mode ibcmd` (PATH 8.5.1.1621) — exit 0, junit 216 tests / 0 failures / 0 errors, `Тест_Гость13_Проводка` зелёный (настоящий полный прогон сохраняет валидный гостевой блок).
- TX-хвост закрыт (волна 13-4): повторы TX восстанавливаются адаптером из `tx_repeat_data`; клиентский хвост 027/078 в блоке по-прежнему отсутствует на момент сборки (остаток живой CS-волны).

### Грабли стенда 13–14.12.2026 (docker/CS/YAxUnit): что стоило времени и как правильно

- **Сначала проверить, что Docker вообще запущен.** `docker info` до любых compose-команд: без запущенного Desktop все «docker недоступен» — ложный вывод сессии. После перезапуска Docker Desktop контейнеры без restart-policy остаются `Exited (255)` и сами не поднимаются — поднимать явно `docker compose up -d <нужные сервисы>` в рабочем каталоге проекта.
- **Вспомогательные контейнеры захватывают IP ядра.** После рестарта Docker контейнеры с `restart: unless-stopped` (`lic-vnc-guest`, `licsrv-admin-proxy`) заняли адреса postgres/ras. Перед подъёмом ядра их остановить, иначе postgres/ras/central не получат свои адреса, а лицензия не найдёт ras.
- **GUID менеджера лицензий меняется при restore.** `lab/rac-create-base.sh` создаёт новую запись LicenseService — GUID меняется (13.12.2026: `a2670662-…` → `f83a850a-06ba-49a2-abc6-1f2303603f1f`). При следующем подъёме обязательно обновить `LICSRV_MANAGER_GUID` в env сервиса, иначе старт падает с mismatch. Временный контекст `/tmp/licsrv-positive-context` после перезагрузки пропадает — восстановить из `lab/keys/stand_mode2_{key,iv}.bin` (см. `RUNBOOK_VNC_1C_CLIENT.md` проекта cluster_lic).
- **Официальный postgres-профиль этого репозитория — пустая оболочка.** В `docker/dist/` нет .deb платформы (в образе только `logcfg.xml`, запуск падает `exec: : not found`), а vanilla PostgreSQL непригоден: создание ИБ падает `extension "mchar" is not available` (нужен PostgresPro 1C). Рабочий стенд собран из образов проекта cluster_lic (PostgresPro 1C 16.14 + сервер 8.5.1.1529 + runtime-volume), пробный compose: `build/cs-docker/compose.probe.yml` (локальный build/, в git не входит).
- **Локальный (без docker) путь на macOS упирается в архитектуру libpq.** Платформа 1С в `/opt/1cv8/8.5.1.1621` — только x86_64, brew-libpq — только arm64. Сборка libpq x86_64 из исходников PostgreSQL 14 работает (`CC="clang -arch x86_64"`, только `src/interfaces/libpq`), но hardened `ibcmd` игнорирует `DYLD_LIBRARY_PATH`/`DYLD_FALLBACK` (есть только entitlement `disable-library-validation`): библиотеку надо класть в hardcoded fallback `/usr/local/lib/libpq.dylib` (нужен sudo). Не тратить время на DYLD-эксперименты — идти docker-путём.
- **YAxUnit 25.12 не поддерживает Linux ARM64 на платформе 8.5.1.1529.** Симптом: модальный диалог «Неподдерживаемый тип платформы», `yaxunit.log` не создаётся; в CS ошибка возникает и на сервере в `ЮТОкружениеСлужебныйКлиентСервер.ОписаниеСерверногоОкружения`. В 8.5.1.1529 значения `ТипПлатформы.Linux_aarch64` нет (поле не обнаружено), поэтому `download-yaxunit.sh` после скачивания вызывает `tools/scripts/patch-yaxunit-arm64.py`: скрипт через `ibcmd` экспортирует модуль `ЮТОкружениеСлужебныйКлиентСервер`, заменяет исключение в `Платформа()` на fallback `Linux`/`aarch64` и сохраняет пропатченный `.cfe` (рядом создаётся `.arm64-patched` с MD5 для пропуска повторного патча; `YAXUNIT_SKIP_ARM64_PATCH=1` отключает шаг). Проверено: локальный `make test-local` — 221/221; CS guest06 на Linux ARM64 8.5.1.1529 — 7/7. На всякий клиентский запуск без наблюдателя — жёсткий `timeout`.
- **Параллельные EDT-сессии делят workspace и падают.** Общий `build/edt-validate-ws` при одновременных validate/export даёт Error 202/204 и `Premature EOF`. Каждая сессия — свой `EDT_WS` в temp/build-подкаталоге; экспорт XML делать в «спокойном окне» (без параллельных правок `edt/`), иначе `check-edt-export-freshness.sh` отклонит снимок по ходу.
- **Пин платформы обязателен.** `find_1c_bin` без PATH выбирает ibcmd 8.3.24, который не импортирует экспорт EDT 2026.2.2 («Неизвестная версия формата 2.21»). Все живые команды — с `PATH="/opt/1cv8/8.5.1.1621:$PATH"` и явным `CLIENT_BIN`.
- **Живой прогон ловит то, что не ловит validate и Python-зеркала.** Найдено только первым живым YAxUnit: пропущенный `#` у `#КонецОбласти`; переменные с именами зарезервированных слов/менеджеров (`Экспорт`, `Константы`, `ФоновыеЗадания`); трёхаргументный `СтрНайти` (несоответствие типов параметра 3 — работает двухаргументный + `Сред` со сдвигом); обращение к структуре по ключу вместо `Пара.Ключ/Значение`; `Абс()` — EDT-модель её не знает (идиом `Макс(x-1, 1-x)`); конструкция `Для … По 1 Шаг -1` не существует (только `Пока` с ручным декрементом); опечатки переменных (`ЗаписьЗадание`, `ВидНагрузка`) — их видно в TSV validate по пустым check-id строкам, а не по слову «синтаксис». Урок: после первого живого прогона смотреть не только syntax-счётчик, но и empty-checkId по своим модулям, а compile-фиксы делать минимальными и перегонять весь набор.

## Как пополнять runbook

Когда находится решение повторяемой проблемы, добавить строку в таблицу выше: наблюдаемый текст ошибки, доказанная причина, минимальная рабочая команда/изменение, способ проверки и ограничения. Если причина не установлена, пометить её как неизвестную, как для `Ошибка формата потока`; не записывать догадку как исправление. Не сохранять в Git лицензии, пароли, приватные `.env` и пользовательские дампы.

## CS для Гостя

На локальном стенде используется сеть `cluster-lic-851-net`, сервер `central` и тонкий клиент 1С 8.5.1.1529. По умолчанию берётся linux/amd64: локальный базовый образ `pg-amd64-client:8.5.1.1529` должен быть установлен. Он не содержит Python. При отсутствии тега `8.5.1.1529-watch` скрипт собирает его из базового образа через docker/cs-watch/Dockerfile. Изменения Dockerfile для ibcmd сюда не попадают. Для Linux ARM64 клиент задаётся переменными `CS_CLIENT_IMAGE=onec-benchmark-ibcmd:latest`, `CS_CLIENT_PLATFORM=linux/arm64`, `CS_CLIENT_BIN=/opt/1cv8/arm64/8.5.1.1529/1cv8c`, `CS_CLIENT_LIBSTDCXX=/usr/lib/aarch64-linux-gnu/libstdc++.so.6`; проверено 16.12.2026: `guest06` — 7/7.

Из корня проекта на хосте выполни `bash tools/scripts/run-cs-guest.sh check`. Проверяются разрешение имени central, наличие 1cv8c, Python, Xvfb и запуск наблюдателя с /bin/true. Подключение к ИБ и лицензия проверяются только при живом запуске.

После успешного импорта в согласованную ИБ запускай `bash tools/scripts/run-cs-guest.sh ПРОФИЛЬ ИБ`. Доступны benchmark_ib_guest2 (по умолчанию) и benchmark_ib_guest. Сверяй базу с журналом apply. Команда запускает тесты на существующих данных, не создаёт ИБ и не обновляет её.

| Профиль | Что запускает | Тишина после старта |
|---|---|---|
| guest06 | 7 тестов исполнителя | 180 с |
| guest13 | 3 теста | 660 с |
| safe | tools/yaxunit.json, минимум 219 тестов | без лимита |

При изменении состава тестов обнови ожидаемые числа в tools/scripts/run-cs-guest.sh. Первая запись YAxUnit ожидается 120 с, общий предел клиента 1800 с. Путь к отдельному каталогу build/cs-* печатается перед стартом. Там остаются run.json, platform.log, yaxunit.log и при завершении exitcode.txt и junit.xml. При коде 65 смотри ошибку в логе, при 124 проверь, на каком этапе исчез вывод. Если клиент ждёт диалога, диагностируй окно отдельно. Скрипт не нажимает кнопки автоматически.

### Гость06 завис при записи DBPoint

**Блокировка Гостя06 снята 15.12.2026 (МСК).** На образе cluster-licsrv-rs `287e4eefebd7` в benchmark_ib_guest2 прошли два запуска подряд без рестарта. В обоих JUnit по 7 успешных тестов. Каталоги в build — `cs-guest06.uweMQBvQ` (39 с, DBPoint 0,638 с) и `cs-guest06.G6qzkHv9` (37 с, DBPoint 0,065 с). В техжурнале rphost_4838 за 21:10–21:11 UTC 14 декабря максимальная длительность завершённых SCALL callPutEventContext для guest2 составила 3,998 мс. Ниже описан прежний сбой и порядок действий при повторении.

Инцидент 14.12.2026, время UTC. В коммите e869850 профиль вырос с 4 до 7 тестов. Ранее успешный focused Гость10+13 не проверял новый шестой тест Гостя06. В нём запись ЧужойОбъект.Записать() запустила серверный вызов. На стенде central 8.5.1.1529 и cluster-licsrv-rs (образ 3ab4fa2aafee) после рестарта license зависание повторилось.

| Событие | Доказательство |
|---|---|
| 20:29:21.936 | В журнале license появился Unsupported binary RPC request, mode=4, iid=7f58f27d-5ad8-43a1-aa1e-c982f41bed5c, method=2 |
| Через 180 с тишины | Клиент завершён наблюдателем с 124, JUnit отсутствует. Сервер продолжал ждать |
| 20:39:24.982 | rphost_4838, guest2, SessionID=95, OSThread=14429, NetDataExchangeException для tcp://license:1561. SCALL IRemoteCreatorService.callPutEventContext занял 603,051 с |
| 20:39:29.197 | Внешний CALL завершился за 607,839 с |

1. Смотри stall.txt и launcher.status в каталоге прогона. Предупреждение общего сервиса само по себе не доказывает сбой. Сопоставь время, ИБ, SessionID и OSThread в техжурнале rphost. Длительность SCALL в микросекундах видна после его завершения.
2. При 124 проверь, остались ли вызов и открытая транзакция. Не запускай повторно guest06 или safe поверх зависания. Не перезапускай общий сервис. Независимые статические проверки можно продолжить.
3. Передай владельцу стенда версию образа и события выше. Для контрольного сравнения используй согласованный стенд со штатным совместимым сервисом лицензирования и той же версией 1С, снимком, расширениями и данными. Для своего сервиса проверь обработку ошибки неподдерживаемого запроса и завершение ожидания по контракту протокола. Не подменяй результат фиктивным успехом.
4. После устранения причины и завершения старой сессии выполни один согласованный запуск `bash tools/scripts/run-cs-guest.sh guest06 benchmark_ib_guest2`. Требуется новый JUnit с 7 успешными тестами, включая DBPoint и живую ступень, без пропусков и зависших транзакций. До этого статус проверки — заблокирована.

## Проверки EDT при разработке

Из корня выбери одну команду по цели проверки. Для исправления BSL формы начни с `make check-fast`. Если нужны правила EDT для формы, запусти `make edt-main`. При изменении тестового расширения сразу используй `make edt-both`.

| Команда | Что проверяет | Как читать результат |
|---|---|---|
| `make bsl-check` | Синтаксис всех файлов .bsl из edt | Номер строки и столбец с единицы, код 1 при ошибке |
| `make check-fast` | bsl-check и quick-route | При ошибке контракта полный текст в build/quick-route-*.log |
| `make quick-route` | Чтение XML формы и Python-тесты маршрута, Гостя 11 и 13 | Отдельно может найти старый TSV по исходникам, без подтверждения среды |
| `make edt-main` | Только edt/benchmark | Один запуск 1cedtcli с import и validate, без тестового расширения |
| `make edt-both` | Оба проекта | Один запуск 1cedtcli с двумя import и двумя отдельными validate, без конвертации YAxUnit |
| `make validate-edt` | Оба проекта в чистом workspace с попыткой подключения YAxUnit | Полная проверка без кэша, журнал показывает время и код каждого вызова |

Для приёмки запускай полный режим на согласованном снимке. Пример с WORKSPACE и YAXUNIT_CFE есть в AGENTS.md. Указанный EDT_WS должен быть новым каталогом. Код возврата 0 означает, что отчёт сформирован. Проверь сами замечания, статус подключения YAxUnit и обязательные живые сценарии. Если библиотека не подключилась, сообщения о неопределённых ЮТест и ЮТТесты останутся в отчёте. Не исключай весь BenchmarkTests из анализа.

### Результаты и повторный запуск

Быстрые режимы EDT используют `build/edt-dev/<ключ>/run-*/`. Внутри лежат копия исходников edt, inputs.json с параметрами, файл commands, validate.log, ws/.metadata/.log, TSV каждого проекта и общий result.tsv. Маркер complete.json создаётся после успешного выхода CLI, проверки структуры отчётов и повторной сверки исходников. При остановке без маркера следующий запуск сделает новую попытку. Одна блокировка на ключ предотвращает одновременный повтор. Для наблюдения за уже начатой работой смотри лог указанного каталога. Не удаляй рабочие каталоги других сессий.

Повтор той же команды сверяет SHA-256 исходников, скриптов, CLI, ini и выбранной Java, версию EDT, список и метаданные плагинов, параметры JVM и контрольную сумму отчёта. edt-main не зависит от правок тестового расширения. Изменения во внешних настройках, не отражённые в ключе, требуют `EDT_FRESH=1 make edt-main` либо `EDT_FRESH=1 make edt-both`. Для своего ini, EDT_WS или VALIDATE_OUTPUT используй полный режим. Пакетный запуск проверен на macOS с 1C:EDT 2026.2.2.21. EDT_TIMEOUT в пакетном режиме относится ко всему файлу команд.

На контрольном снимке 14.12.2026 основная конфигурация дала 1204 замечания в обоих режимах. В пакетной проверке тестового расширения отсутствовали два предупреждения bsl-legacy-check-expression-type по сравнению с полным запуском (Тест_ФормаПодсказкаТриасса_Контракт, строки 41 и 92). Не считай различие числа строк исправлением дефекта без проверки правила, модуля и положения.

### Локальный синтаксис BSL

Для одного файла выполни `python3 tools/scripts/bsl_syntax.py edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl`. Для нескольких передай пути через пробел. Без аргументов проверяются все BSL-файлы обоих проектов. Парсер читает текущие файлы на каждом запуске. Результаты разбора не кэшируются. Конфигурация, рабочая ИБ и EDT не открываются.

Нужны JDK 21+ и локальный исполняемый JAR BSL Language Server 1.0.7. На macOS скрипт ищет JDK через java_home и JAR в хранилище расширения VS Code 1c-syntax. Для других путей задай BSL_JAVA_HOME и BSL_LS_JAR. При первой сборке три зависимости с проверкой SHA-256 и класс проверки попадают в build/bsl-syntax. Загрузки из сети нет. При несовместимой версии используй EDT. Регрессионный тест запускается командой `TEST_BSL_SYNTAX=1 python3 -B -m unittest tools.tests.test_bsl_syntax`.

Парсер 0.37.2 сначала использует SLL, при ошибке повторяет разбор LL. Для переносов сразу после точки перед идентификатором во вложенных вызовах возможен повтор с обычным токеном точки. Такой случай отмечается в выводе, оригинал файла остаётся неизменным. Не делай вывод о доступности объекта, правильности API, запросов и поведении формы по синтаксису BSL.

## Повторные проверки BSL в одной сессии EDT

Режим разработки для нескольких правок существующих .bsl в edt/benchmark. Испытан на macOS с 1cedtcli 2026.2.2+21. Для единичной проверки подходит edt-main с кэшем. Для финальной приёмки оставь полный validate в чистой рабочей области.

1. В первом терминале из корня запусти `make edt-watch`. Он остаётся на переднем плане. Во время импорта можно работать над исходниками. На один корень запускай один процесс. Другие агенты пользуются той же сессией по очереди.
2. Во втором терминале после сохранения правок запусти `make edt-warm`. Команда ждёт окончания импорта, проверяет изменения и выводит путь к TSV. Код 0 обозначает получение отчёта, а не отсутствие ошибок. Проверь строки изменённых объектов. Первый отчёт сервера относится к снимку при старте, используй именно путь из ответа edt-warm.
3. Для очередной правки повторяй только `make edt-warm`. Если нужны лишь синтаксис и контракты, достаточно `make check-fast`.
4. Закончив, выполни `make edt-warm-stop`. Сервер завершится после текущей операции либо через 15 минут простоя. При штатном завершении временный ws удаляется. Снимок последнего состояния, журнал CLI и результаты остаются в build/edt-warm/run-*. Для сохранения ws запускай с EDT_KEEP_WS=1.

Сервер использует [интерактивный CLI 1С](https://its.1c.ru/db/content/edtdoc/src/topics/t000608.html) и [автообновление ресурсов Eclipse](https://help.eclipse.org/latest/rtopic/org.eclipse.platform.doc.isv/reference/api/org/eclipse/core/resources/ResourcesPlugin.html#PREF_AUTO_REFRESH) в отдельной рабочей области. Обычный validate после внешнего редактирования может вернуть старый результат. На копии каждого изменённого модуля скрипт временно добавляет процедуру с уникальным неопределённым именем, ждёт появления всех меток в диагностике, восстанавливает точное содержимое и ждёт двух одинаковых отчётов без меток. Проверяются хеши исходников и копии. Этот каталог нельзя использовать для экспорта в ИБ.

При изменении метаданных или состава файлов, расхождении хешей, сбое импорта или неподтверждённом обновлении отчёт не принимай. Используй `make edt-main`. При изменении расширения используй `make edt-both`. Метод проверяет обновление изменённых модулей, но не гарантирует пересчёт всех зависимых объектов и правил полной проверки.

## Серия кадров в одной сессии

В контейнере с Xvfb, openbox, xdotool, scrot, timeout и cmp можно последовательно снять несколько экранов без нового запуска клиента. Перед стартом согласуй ИБ и проверь разрешение. План открывает текущую форму существующей ИБ. Для каждого прохода создаётся подкаталог ui-plan.* с журналом steps.log. С другими режимами захвата план не совмещается.

Пример из корня проекта для согласованной benchmark_ib_guest2. Первый проход только прокручивает форму. Не меняй ИБ и параметры окружения работающего агента.

```bash
mkdir -p build/ui-navigation
printf 'wheel 5 5 - -\nwheel 5 3 - -\nwheel 4 12 - -\n' > build/ui-navigation/scroll.txt
ONEC_IB_NAME=benchmark_ib_guest2 SCREEN_RES=1440x900x24 \
  make ui-screenshot-cluster SCREENSHOT_ARGS="--ui-plan /workspace/build/ui-navigation/scroll.txt"
```

Строка плана содержит пять полей через пробел. PNG находятся рядом с планом, имена без пробелов из латинских букв, цифр, точки, дефиса и подчёркивания.

| Действие | Пример | Что проверяется |
|---|---|---|
| Прокрутка | `wheel 5 5 - tree.png` | Пять щелчков вниз из центра. После прокрутки ожидается tree.png. Для движения вверх укажи 4. Для обзорной съёмки вместо эталона допустим дефис |
| Навигация | `click 47 302 tree.png expanded.png` | Координаты только для примера. Нужны разные эталоны до и после действия. Клик выполняется один раз при точном совпадении первого кадра |

Используй клики только для проверенной навигации без побочных эффектов. Скрипт не распознаёт назначение кнопки. Он сравнивает целые PNG побайтово. Изменение даты, ID, фокуса или анимации может остановить проход. Проверь сохранённый кадр, не отключай защиту для клика. Сравнение после действия повторяется до пяти раз с паузой 350 мс, без повторного клика. Совпадение с эталоном не заменяет оценку корректности самого эталона.

Для адаптивного обхода подключи tools/scripts/lib-ui-fast.sh в текущий Bash-драйвер. Вызов ui_move проверяет фактическую позицию курсора. ui_wheel отправляет серию одной командой, UI_WHEEL_DELAY_MS задаёт интервал (45 мс по умолчанию). При пропуске прокрутки увеличь интервал и проверь итоговый кадр. Прямые сценарии со своими координатами требуют повторного замера при смене разрешения.
