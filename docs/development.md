# Проверки и запуск

[Главная](../README.md) · [Команды Make](../Makefile) · [Настройки Docker](../.env.example) · [Практический runbook и решения проблем](runbook.md)

## Как устроен прогон

Исходники конфигурации и расширения тестов лежат в `edt/`. Перед выполнением они экспортируются из EDT в XML-каталоги `build/xml/cf` и `build/xml/cfe/BenchmarkTests`. Затем сценарий создаёт или подключает информационную базу, устанавливает расширение `BenchmarkTests` и YAxUnit, запускает тесты через `/CRunUnitTests` и сохраняет отчёты.

| Команда | Где работает 1С | Тип базы | Для чего подходит |
|---|---|---|---|
| `make test-local` | На машине разработчика | Файловая ИБ `build/ib-local-test` | Файловый режим с установленной локальной лицензией разработчика |
| `make test-postgres` | В Docker: клиент, кластер 1С и PostgreSQL | Клиент-серверная ИБ в PostgreSQL | Серверный прогон; кластер должен быть подключён к Rust LicenseService до запуска теста |

Поддерживаются только два режима: локальная файловая ИБ на ноутбуке, использующая лицензию разработчика, и серверная ИБ в Docker, лицензируемая Rust LicenseService, зарегистрированным в этом же кластере 1С. Не монтируйте файлы лицензий в Docker и не используйте локальную лицензию ноутбука для серверной ИБ. Во всех прогонах тестируется конфигурация из XML-экспорта, а не исходники EDT напрямую. После изменения `.bsl`, `.mdo` или `.form` повторите экспорт. YAxUnit запускается пакетно; вручную открывать форму бенчмарка и нажимать кнопку запуска не нужно.

## Обязательное правило завершения доработки

Для каждой доработки сначала определить затронутое поведение и проверить, что автоматические тесты покрывают его, включая важные ошибки и граничные случаи. Если покрытия нет или оно неполное, добавить или расширить тест до сборки релиза. Экспортировать EDT и запустить тесты, непосредственно проверяющие изменение, вместе со статическими проверками; для BSL/платформенного поведения выполнить целевые YAxUnit-тесты. Запускать полный пакет, когда окружение позволяет сделать это изолированно и без интерактивных побочных действий; если он недоступен, явно записать ограничение и фактически выполненные проверки. После достаточного покрытия и успешных целевых проверок поднять версию конфигурации, собрать `.cf` из свежего XML в новой временной ИБ, обновить SHA-256 и манифест, затем коммитить и отправлять готовое изменение.

## 1. Экспорт из EDT в XML

Экспорт нужен перед первым прогоном и после изменения проектов EDT.

Локально, если установлена 1C:EDT:

```bash
make export-xml
```

В Docker:

```bash
make build-edt      # один раз, если образ EDT ещё не собран
make export-xml-docker
```

Для Docker-экспорта положите дистрибутив EDT в `docker/dist/edt/` либо используйте образ, в котором доступна `1cedtcli` или `ring`. Для тестов в Docker нужны установленные бинарные файлы платформы 1С: положите необходимые `.deb`-пакеты в `docker/dist/`. Эти дистрибутивы и лицензии в Git не хранятся.

На Apple Silicon используется нативный arm64-образ 1С (`.deb`-пакеты в `docker/dist/` — arm64-набор 8.5.1.1529). Это убирает qemu-эмуляцию x86_64 и SIGILL-краш-луп rphost. PostgreSQL for 1C остаётся amd64 под qemu (стабилен). Compose читает `.env` из каталога compose-файла (`docker/.env`), а не из корня репозитория — локальные overrides кладите именно туда:

```dotenv
DOCKER_PLATFORM=linux/arm64
PG_PLATFORM=linux/amd64
```

Для локального EDT CLI на macOS можно указать путь явно. Если EDT запущена через Rosetta, передайте отдельный ini с путём к совместимой JVM:

```bash
EDT_CLI="/путь/к/1cedtcli" \
EDT_INI_FILE="/путь/к/1cedt-x86.ini" \
make export-xml
```

## 2. Локальный прогон на файловой ИБ

Требуются локальные `ibcmd` и клиент платформы 1С (`1cv8` или `1cv8c`), доступные через `PATH` или каталог `/opt/1cv8`. Если установлены оба клиента, сценарий предпочитает толстый `1cv8`. Версии `ibcmd` и клиента должны быть совместимы. Клиент использует установленную на ноутбуке лицензию разработчика.

```bash
make export-xml
make test-local
```

`make test-local` использует локальные бинарные файлы, Docker не запускается. Команда каждый раз пересоздаёт **только** `build/ib-local-test`; ранее существовавшую `build/ib` она не использует. Она также скачает YAxUnit в `build/deps/YAxUnit.cfe`, если файла ещё нет. Итоговые отчёты находятся в `build/reports/`.

### Запуск в уже подготовленной локальной ИБ без `ibcmd`

Это ручной вариант для файловой базы, в которой уже установлены актуальная конфигурация, расширение `BenchmarkTests` и расширение YAxUnit. Он не обновляет конфигурацию и расширения. Клиент использует локальную лицензию разработчика.

Сначала создайте локальный файл настроек запуска YAxUnit, чтобы отчёты записывались в `build/reports/`:

```bash
mkdir -p build/reports
sed \
  -e "s|/workspace/build/reports|$PWD/build/reports|g" \
  -e "s|/workspace|$PWD|g" \
  tools/config/yaxunit.json > build/reports/yaxunit-existing-run.json
```

Затем укажите установленный клиент 1С и путь к готовой файловой ИБ:

```bash
CLIENT_BIN="/путь/к/1cv8"
IB_DIR="/путь/к/файловой/ИБ"
CLIENT_CONN="/F${IB_DIR}\\"
printf 'Строка подключения: <%s>\n' "$CLIENT_CONN"
"$CLIENT_BIN" ENTERPRISE "$CLIENT_CONN" \
  /Out "$PWD/build/reports/platform.log" -NoTruncate \
  /DisableStartupDialogs /DisableStartupMessages \
  "/CRunUnitTests=$PWD/build/reports/yaxunit-existing-run.json"
```

После запуска проверьте `build/reports/exitcode.txt` и `build/reports/junit.xml`. Если локальных `ibcmd` и подготовленной файловой ИБ нет, подготовьте совместимую локальную установку 1С либо используйте серверный режим через кластер Docker с подключённым Rust LicenseService. Docker-вариант файловой ИБ удалён.

Для файловой ИБ фактический аргумент должен выглядеть как `/F/путь/к/ИБ\`. В Bash внутри двойных кавычек этот завершающий обратный слэш записывается двумя символами (`\\` в присваивании `CLIENT_CONN` выше); не пишите один `\` перед закрывающей кавычкой. Если после проверки фактического аргумента ошибка остаётся, проверьте пользователя и режим аутентификации по разделу [запуска клиента вручную в runbook](runbook.md#запуск-клиента-вручную-правильный-формат-f).

## 3. PostgreSQL и кластер 1С в Docker

Это единственный клиент-серверный маршрут проекта: один Compose-проект `onec-benchmark`, один PostgreSQL-контейнер `postgres`, один кластер `1c-server` и одна тестовая ИБ `benchmark_ib`. Runner, UI-smoke и CS-гостевые прогоны подключаются к тем же сервисам в сети `docker_default`. Для этой сети Compose выключает IP masquerading и IPv6; это блокирует исходящий интернет-egress контейнера 1С, сохраняя межконтейнерные соединения и опубликованные порты для клиента на хосте. Не подключай сервер 1С к дополнительной сети и не запускай с `network_mode: host`; тестовые и UI-контейнеры должны использовать только `docker_default`. После `make up-postgres` выполни `bash tools/scripts/check-docker-egress-policy.sh`; он проверяет настройки живой сети, отсутствие egress и доступность опубликованного порта. Сценарии на `cluster-lic-851`, `route-ui-i15` и `route-ui-diag` — отдельные исторические стенды, не альтернативные базы проекта. Кластер проекта должен использовать Rust LicenseService, зарегистрированный через RAC именно в `1c-server`; до подтверждения выдачи через `verify-issuance` YAxUnit запускать нельзя. Последняя попытка 18.12.2026 завершилась до YAxUnit сообщением «На сервере 1С:Предприятия не найдена лицензия»; свежих YAxUnit/JUnit-отчётов нет. В актуальном RAC виден только главный менеджер, а `LicenseService` назначен ему; подтверждённой регистрации Rust-менеджера и выдачи пока нет. Поэтому новый прогон запрещён до исправления регистрации и успешного `verify-issuance`. См. [Docker: рабочая схема и текущее состояние](docker-working-smoke.md) и [runbook Rust LicenseService](../../cluster_lic/docs/RUNBOOK_VNC_1C_CLIENT.md).

В `docker/.env` (каталог compose-файла) задаются архитектура, PostgreSQL credentials, порты единственного кластера и настройки образа. Имя тестовой ИБ и внутренние адреса фиксированы: `benchmark_ib`, `postgres:5432` и `1c-server`. Не задавай отдельный `COMPOSE_PROJECT_NAME`, `PG_DB` или `PG_DATA_DIR`.

```dotenv
DOCKER_PLATFORM=linux/arm64
PG_PLATFORM=linux/amd64
PG_USER=postgres
PG_PASSWORD=postgres
PG_PUBLISH_PORT=15432
ONEC_RAGENT_PORT=1540
ONEC_RMGR_PORT=1541
ONEC_RAS_PORT=1545
ONEC_RPHOST_PORT_RANGE=1560-1591:1560-1591
```

Запускай последовательно из корня репозитория:

```bash
make export-xml                  # или make export-xml-docker
make build-postgres              # образы единственной СУБД и общего образа 1С
make up-postgres                 # единственные postgres и 1c-server
make test-postgres               # ИБ benchmark_ib и YAxUnit
```

`make` закрепляет Compose project `docker`; не меняй его имя и не запускай параллельно UI-smoke, CS-гостевые тесты и `make test-postgres`: все они используют одну ИБ `benchmark_ib`. Полный прогон через `make test-postgres` снимает её старую регистрацию, удаляет только БД `benchmark_ib` и создаёт её заново из свежего XML; каталог `build/pg-data`, служебная БД `postgres` и прочие данные PostgreSQL не удаляются. Отчёты можно разнести через `REPORTS_DIR`.

Пакеты 1С в `docker/dist/` и `DOCKER_PLATFORM` должны иметь одну архитектуру. Перед запуском проверь, что Rust LicenseService зарегистрирован в проектном кластере через RAC, и подтверди выдачу штатным `verify-issuance`. Не копируй GUID или параметры из внешнего кластера: регистрацию нужно выполнить для `1c-server`.

### Образ PostgreSQL for 1C (mchar)

Контейнер PostgreSQL собирается из `docker/postgres/Dockerfile` на базе PostgreSQL for 1C (PostgresPro), в котором расширение `mchar` уже включено — `.so` из vanilla PostgreSQL не копируется (ABI mismatch). Образ добавляет `docker-entrypoint.sh`, который при первом старте выполняет `initdb` с `--locale=ru_RU.UTF-8 --encoding=UTF8` (из `POSTGRES_INITDB_ARGS`), настраивает trust-auth (`POSTGRES_HOST_AUTH_METHOD=trust`) и `max_prepared_transactions` (по умолчанию 100, `MAX_PREPARED_TRANSACTIONS`); при повторных стартах существующего тома он лишь выравнивает владельца данных и обеспечивает эти параметры. База для 1С при этом создаётся только через 1С (`ibcmd`/`rac` с `--create-database`), не через `psql CREATE DATABASE`.

Данные PostgreSQL хранятся в единственном host bind mount `build/pg-data`, а не в томе Docker. Каталог инициализируется entrypoint'ом с `ru_RU.UTF-8`: сервер 1С отвергает том с порядком сортировки `en_US.utf8` («Порядок сортировки не поддерживается базой данных»). Порядок сортировки задаётся один раз при `initdb` и не меняется на существующих данных; старые Docker volumes `pg-data`/`pg-data-ru` сохранены, но Compose их не использует.

Управление образом:

- `POSTGRES_1C_IMAGE` — тег результата (по умолчанию `onec-benchmark-postgres:16-mchar`). Если вы задали этот тег и образ уже есть локально, Compose использует его без сборки; ваш образ приоритетнее.
- `POSTGRES_1C_BASE_IMAGE` — базовый образ для сборки (по умолчанию `cluster-lic-postgrespro-1c:16.14-amd64`); должен содержать `mchar` (например, официальный `postgrespro/postgres-pro`).
- `PG_PUBLISH_PORT` — хостовый порт публикации PostgreSQL для отладки (по умолчанию `15432`; раннер подключается по внутренней сети Compose).
- `ONEC_RAGENT_PORT`, `ONEC_RMGR_PORT`, `ONEC_RAS_PORT`, `ONEC_RPHOST_PORT_RANGE` — постоянные опубликованные порты единственного проектного кластера.
- `PG_PLATFORM` — платформа контейнера (по умолчанию `linux/amd64`).

Сборка вручную (эквивалент `make build-postgres` для этого сервиса):

```bash
docker build --platform "${PG_PLATFORM:-linux/amd64}" \
  -f docker/postgres/Dockerfile \
  --build-arg POSTGRES_1C_BASE_IMAGE=cluster-lic-postgrespro-1c:16.14-amd64 \
  -t onec-benchmark-postgres:16-mchar .
```

Последний запуск 18.12.2026: `make build-postgres` собрал PostgreSQL и единый 1С-образ, затем `make test-postgres` создал БД `issue8_20261218_review1`, импортировал основную конфигурацию, `BenchmarkTests` и YAxUnit, но остановился на регистрации через RAC с кодом 255: «Не найдено ни одного сервера с размещенным сервисом», `serviceName=ClusterConfigService`. YAxUnit-клиент не запускался; JUnit и `exitcode.txt` не созданы. В созданной БД read-only проверкой подтверждены `max_prepared_transactions=100`, `lc_collate=ru_RU.UTF-8`, `listen_addresses=*`, `mchar` доступен и установлен (2.3). Ошибка лицензии в `build/reports/platform.log` датирована 11:41 MSK, раньше этого запуска, и не является его результатом. Подробности, команда и остаточное состояние — в [Docker: рабочая схема и текущее состояние](docker-working-smoke.md).

Состояние кластера хранится в named volume `docker_1c-srvinfo`; данные PostgreSQL — в `build/pg-data`. Они переживают `make down`. `down -v` удаляет `srvinfo`, но сохраняет PGDATA. ИБ проекта всегда называется `benchmark_ib`; раннер сбрасывает только её перед `ibcmd --create-database`. Ручное удаление всего `build/pg-data` не является способом сброса тестовой ИБ.

```bash
docker compose -f docker/docker-compose.yml --profile postgres down -v
```

Команда с `-v` удаляет только volume `docker_1c-srvinfo`; она не удаляет `build/pg-data`. Флаг `--create-database` создаёт базу только при её отсутствии; повторное создание существующей базы завершается ошибкой. Поэтому штатный runner сначала удаляет регистрацию `benchmark_ib` через RAC и только эту БД через PostgreSQL, затем создаёт ИБ заново через `ibcmd`. Это поведение `--create-database` описано в [официальном руководстве администратора 1С](https://1c-dn.com/library/tutorials/1c_enterprise_administrator_guide_file_mode_8_3_27/).

### Политика лицензирования

- Файловая ИБ на ноутбуке: запускай локальные `ibcmd`/`1cv8` и используй установленную лицензию разработчика.
- Клиент на ноутбуке или в UI-контейнере в серверном режиме: подключайся по `/S` к серверу 1С в Docker; лицензия выдаётся только Rust LicenseService, зарегистрированным в целевом кластере.
- Серверная ИБ в Docker: единственный допустимый источник лицензии — Rust LicenseService, подключённый к этому кластеру через RAC. Файловые лицензии и общие Docker volumes не используются.

Для локального клиентского подключения к опубликованному порту Docker-кластера строка ИБ имеет вид `/Slocalhost\ИмяИБ`. Это серверный режим: лицензия должна быть выдана Rust LicenseService в Docker-кластере.

Compose проекта не запускает и не регистрирует Rust LicenseService. Перед запуском `make test-postgres` проверь RAC-конфигурацию и подтверждённую выдачу через `verify-issuance`. `Up` контейнера и факт регистрации сервиса сами по себе не подтверждают выдачу. Если проверка не проходит, исправь подключение сервиса; не переходи на файловые лицензии.

### Чек-лист `test-postgres`

Перед прогоном проверьте по пунктам:

1. `POSTGRES_1C_IMAGE` указывает на PostgreSQL for 1C (PostgresPro) с расширением `mchar`; проектный Compose использует `onec-benchmark-postgres:16-mchar`, собираемый из локального base image.
2. Используется только проектная ИБ `benchmark_ib` на единственном сервисе `postgres`; полный прогон сбрасывает и заново создаёт её.
3. Проектные порты свободны. Не поднимай параллельный Compose-кластер; если порт занят, останови владельца порта перед запуском.
4. В целевом кластере зарегистрирован Rust LicenseService и `verify-issuance` подтвердил выдачу для тестовой сессии. Если клиент сообщает об отсутствии лицензии, YAxUnit ещё не стартовал: проверь регистрацию и логи Rust-сервиса/RAC, не добавляй файловые лицензии.
5. После любых правок `edt/` выполнен `make export-xml`.
6. Внутри server image найдены `ragent`, `ras`, `rac`, `ibcmd` выбранной версии и архитектуры.
7. Перед YAxUnit сверены `pg_database`, RAC-регистрация и адрес PostgreSQL; после запуска проверены exit code, JUnit и завершённые testcase.

При `extension "mchar" is not available` или ABI mismatch (`Server has ABI "PostgreSQL", library has "PostgreSQL for 1C 16"`) не копируйте `.so` между образами и не создавайте базу через `psql`: это признак неверного образа или прямого создания БД. Требования, команды создания и обход object-lock race — в [runbook, раздел «PostgreSQL-ИБ: создание только через 1С»](runbook.md#postgresql-иб-создание-только-через-1с).

## Локальные дистрибутивы 1С и EDT

Фактическое наличие на dev-хосте, проверено 18.12.2026. Это инвентаризация одной машины, а не требование к другим разработчикам; перед использованием проверяйте пути командой `ls`.

| Путь | Содержимое | Архитектура | Для чего |
|---|---|---|---|
| `~/Downloads/server/` | 1С 8.5.1.1529: `common`, `server`, `ws`, `crs` + nls (`.deb`) | arm64 | Серверный образ только при `DOCKER_PLATFORM=linux/arm64` |
| `~/Downloads/client/` | 1С 8.5.1.1529: `client`, `thin-client` + nls (`.deb`) | arm64 | Клиентский образ (`cluster-lic-client:8.5.1.1529-arm64`), тонкий клиент |
| `~/Downloads/client_8_5_1_1529/` | 1С 8.5.1.1529: `client`, `thin-client` + nls, `v8-install-deps.sh` | amd64 | Образ раннера для `linux/amd64` |
| `docker/dist/` | На 18.12.2026: `common`, `client`, `server` и nls `.deb` | arm64 | `make build-postgres`; соответствует `DOCKER_PLATFORM=linux/arm64` |
| `~/Downloads/client_8_3_25_1286/` | 1С 8.3.25.1286: `client`, `thin-client` + nls, `v8-install-deps.sh` | amd64 | Старая версия платформы; совместимость `ibcmd` с форматом XML проверяйте до использования |
| `~/Downloads/1c_edt_distr_offline_2026.2.2_21_macos_x86_64.dmg` | 1C:EDT 2026.2.2+21 | macOS x86_64 (через Rosetta) | Локальная EDT для `make export-xml`; для Linux-контейнера `export-xml-docker` не подходит — там нужен EDT `.deb`/`.tar.gz` |

В более ранних отчётах встречался путь `~/Downloads/server-2/` — на 18.12.2026 его нет; полный arm64-набор (включая `server`-`.deb`) лежит в `~/Downloads/server/`.

Правила работы с дистрибутивами:

- **Сверяйте реальные пакеты `docker/dist/` и платформу Compose.** На этом хосте в каталоге сейчас AMD64 набор; arm64 пакеты из `~/Downloads/server/` нельзя смешать с ним или собирать под `linux/amd64`.
- **`thin-client` конфликтует с `common` в dpkg**: не кладите оба в один `docker/dist/`. Серверному образу проекта нужны `common`, `server` и `client`; UI-клиент собирается отдельно из готового полного клиентского образа.
- **Архитектура всех 1С `.deb` должна совпадать с `DOCKER_PLATFORM`**: arm64-`.deb` требуют `DOCKER_PLATFORM=linux/arm64`, amd64-`.deb` — `linux/amd64`. PostgreSQL задаётся отдельно через `PG_PLATFORM`.
- **Бинарники не коммитьте**: `docker/dist/` целиком покрыт `.gitignore` (правило `/docker/dist/`), в Git остаются только `.gitkeep`. Workflow: скопировать `.deb` → собрать образ (`make build-postgres` / `make build-edt`) → не добавлять бинарники в индекс.

## Результаты и диагностика

После запуска проверяйте. Для `make test-postgres` по умолчанию отчёты лежат в `build/reports/`; если задан `REPORTS_DIR`, он должен быть путём внутри `/workspace`:

- `junit.xml` — результаты тестов в JUnit;
- `exitcode.txt` — код завершения YAxUnit (`0` означает успешный прогон);
- `yaxunit.log` — журнал запуска, список тестов и текст ошибок;
- `platform.log` — сообщения платформы из `/Out`;
- при стандартной настройке все четыре файла находятся в `build/reports/`;
- для `make test-local` смотри настроенный `REPORTS_DIR` (по умолчанию `build/reports`); серверный Docker-прогон использует свой каталог `REPORTS_DIR`.

Дополнительные Python-проверки связей формы запускаются отдельно:

```bash
python3 -m unittest discover -s tools/tests -p 'test_*.py' -v
```

GitHub Actions запускает проверку EDT/XML/JSON и эти Python-тесты на обычном runner. Они не компилируют BSL. YAxUnit назначен на self-hosted runner с метками `linux` и `1c`; если такой runner не подключён, job остаётся в очереди. Для проверки встроенного языка используйте локальный прогон или Docker-вариант, который действительно запускает платформу 1С.

## Разработка в 1C:EDT

1. Откройте 1C:EDT и выполните **File → Import… → General → Existing Projects into Workspace**.
2. Выберите корень репозитория или каталог `edt/` — EDT подхватит оба проекта:
   - `benchmark` — основная конфигурация (`V8ConfigurationNature`);
   - `BenchmarkTests` — расширение тестов YAxUnit (`V8ExtensionNature`).
3. Служебные каталоги `.settings/`, `.build/`, `.metamodel/` исключены в `.gitignore`; в Git хранятся `.project`, `DT-INF/PROJECT.PMF` и исходники `.mdo`, `.bsl`, `.form`.

## Нативная компонента CPU в Docker

Код Native API измерителя расположен в `native/cpu-frequency/`. Контейнер сборки содержит CMake и кросс-компиляторы для Linux x86/x86_64/ARM64 и Windows x86/x86_64. Сам SDK 1С контейнер и репозиторий не содержат: каталог `include` из официального архива VNCOMPS монтируется в контейнер только для чтения. Для macOS x86_64 и ARM64 нужна сборка на macOS с Xcode SDK. Частотный алгоритм и CLI можно собрать без SDK.

```bash
make native-core
```

Команда создаёт `build/native/core/` и запускает сборку внутри Docker. Для Native API задайте путь к официальным заголовкам SDK:

Проверить нативные CPU-пробы на текущей ОС можно без SDK 1С:

```bash
make native-test
```

Команда собирает диагностическое ядро и CLI, выполняет CTest для десяти кодов 002–011, затем проверяет JSON-контракты `--all-diagnostics` и `--system-info`. Это не загружает Native API в 1С и не заменяет `make test-local`, который дополнительно проверяет BSL, кнопку обработки и исполнение в клиентском/серверном контекстах.

```bash
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-linux-arm64
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-linux-x86_64
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-linux-i386
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-windows-x86_64
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-windows-i386
```

Для macOS x86_64 используйте Xcode SDK на macOS-хосте:

```bash
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-macos-x86_64
NATIVEAPI_INCLUDE_DIR="/путь/к/VNCOMPS/include" make native-macos-arm64
```

Эльбрус требует совместимый E2K компилятор и sysroot; в общий Docker-образ они не включены. Windows cross-build проверяет компоновку, но итоговый DLL нужно запускать в соответствующей Windows 1С. Для Linux цель x86_64 можно собрать кросс-компилятором в контейнере; выполнение и замеры нужно подтверждать на Linux x86_64. Сборка для платформ, которые пользователь не предоставил как runner, не считается runtime-проверкой.

Соберите нужные архитектуры, затем упакуйте только уже существующие бинарные файлы в ZIP с `manifest.xml`:

```bash
make native-package NATIVE_TARGETS="linux-arm64 linux-i386 linux-x86_64 windows-i386 windows-x86_64 macos-x86_64 macos-arm64"
```

Команда создаёт `build/native/CpuFrequencyProbe.zip`; пакет Native API 0.9.0 добавляет к возможностям 0.8.0 (TCP throughput 071, loaded RTT 072) storage-пробы 036–041, 043, 044, 046. Проверки C++-ядра и binder не подтверждают вызов новых методов из runtime 1С. Безопасный профиль YAxUnit пропускает девять сценариев установки компоненты, поэтому интерактивную Native API-интеграцию проверяют отдельно. Подробно о CPU-диагностиках, паспорте, process info, DNS и новых сетевых методах: [Native API](native-cpu-probe.md).
