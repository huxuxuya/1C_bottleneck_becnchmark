# Docker: рабочая схема и текущее состояние

Проверено 18.12.2026. Таблица ниже сохраняет результаты отдельных исторических стендов. Поддерживаемая схема проекта сведена к одному PostgreSQL-контейнеру, одному кластеру 1С и ИБ `benchmark_ib` (раздел «Единственный поддерживаемый клиент-серверный запуск»). Единственная схема лицензирования серверной ИБ — Rust LicenseService, зарегистрированный через RAC в целевом проектном кластере. Успешное открытие `Bench086` на другом кластере не подтверждает готовность проектного кластера или текущего XML.

## Где какие стенды

| Стенд | Сеть / узлы | Назначение | Последняя проверка |
|---|---|---|---|
| `cluster-lic-851` | `cluster-lic-851-net`; `cluster-lic-851-central-1`, `cluster-lic-851-ras-1`, `cluster-lic-851-postgres-1`, `cluster-lic-851-license-1` | Исторический внешний UI-smoke на `Bench086`; не использовать как проектную ИБ | ARM64-клиент открыл `Bench086` в 07:41 UTC. Скриншот: [`01-initial.png`](../build/route-ui/2026-12-18-acceptance.jSTZOeC5/ui/current-startup-20261218/01-initial.png). Сейчас PostgreSQL этого стенда `Exited (1)`. |
| Проектный Compose | `docker_default` (IP masquerading и IPv6 выключены); `docker-1c-server-1`, `docker-postgres-1`, одноразовый `runner-postgres` | Единственный поддерживаемый клиент-серверный путь проекта; контейнеры не получают исходящий NAT в интернет, опубликованные порты сохраняются | 18.12.2026 прогон создал историческую ИБ `issue8_20261218_review1`, импортировал конфигурацию и расширения, затем завершился с RAC-кодом 255: `ClusterConfigService`. Эта ИБ не является текущей фиксированной тестовой ИБ `benchmark_ib`; очистка старых БД не выполнялась. |
| Стенд issue #15 | `route-ui-i15-net`; `route-ui-i15-central`, `route-ui-i15-ras`, `route-ui-i15-postgres`, `route-ui-i15-licsrv` | Отдельная приёмка issue #15 | RAC-регистрация там возвращала код 255 «Ошибка формата потока». Причина не установлена; не повторять регистрацию вслепую. PostgreSQL был `Exited (1)`. Не считать этот сбой доказательством проблемы проектной PostgreSQL-ИБ. |
| Изолированный диагностический кластер | отдельные `route-ui-diag-*` контейнеры и volumes | Узкий эксперимент регистрации | Регистрация тестовой ИБ прошла в чистом кластере. Это подтверждает только этот конкретный RAC-маршрут, не UI, не PostgreSQL-проект и не YAxUnit. |

Не подменяй endpoints между стендами. Совпадающий номер порта или одинаковый тег образа не означает общие ИБ, файлы `srvinfo` или сеть.

## Исторический внешний UI-smoke

Исторический кадр был снят одноразовым ARM64 Linux-контейнером с полным клиентским runtime 1С 8.5.1.1529 и Xvfb. Он был подключён к сети `cluster-lic-851-net`, открыл `/S` → `cluster-lic-851-central-1` → `Bench086`, а лицензирование шло через `cluster-lic-851-license-1`.

```text
ARM64 UI container + Xvfb
  ├─ 1cv8c 8.5.1.1529 + полный client runtime (включая imageui.so)
  └─ cluster-lic-851-net
       ├─ /S → cluster-lic-851-central-1 → cluster-lic-851-postgres-1
       └─ сетевое лицензирование → cluster-lic-851-license-1
```

Кадр лежит в `build/route-ui/2026-12-18-acceptance.jSTZOeC5/ui/current-startup-20261218/01-initial.png`. Это подтверждает запуск клиента и открытие той ИБ на том снимке стенда. Это не подтверждает, что в `Bench086` импортирован свежий XML, и не подтверждает запуск YAxUnit.

Старый тег `onec-benchmark-ibcmd:latest` сейчас имеет платформу `linux/amd64` и не содержит полный UI runtime. Не используй его в UI-target и не подменяй `/opt/1cv8` серверным runtime. Отдельный UI image создаётся `make build-ui-client` из `cluster-lic-client:8.5.1.1529-arm64`; текущий UI smoke на этом отдельном образе не подтверждён.

Снимок выше — только историческое подтверждение запуска ARM64-клиента на внешнем стенде. Текущий `make ui-screenshot-cluster` запускает UI-клиент в Xvfb, подключает его к `docker_default` и открывает `1c-server\\benchmark_ib`; он требует лицензии на проектном кластере.

## Проектный PostgreSQL-тест

В штатном `make test-postgres` runner не должен ходить через опубликованные хостовые порты. Он использует внутренние адреса Compose:

```text
runner-postgres
  ├─ postgres:5432 внутри Compose-сети
  │    └─ PGDATA на хостовом каталоге build/pg-data
  ├─ 1c-server:1545 (RAS) и 1c-server:1540 (ragent)
  │    └─ 1c-server → PostgreSQL и project-scoped srvinfo
       └─ Rust LicenseService должен быть зарегистрирован в этом кластере через RAC
```

Compose проекта пока не запускает и не регистрирует Rust LicenseService. Поэтому серверный тест и UI-smoke остаются заблокированы до подключения сервиса именно к этому кластеру и подтверждения выдачи через `verify-issuance`. Исторические сведения о внешнем `cluster-lic-851` и его GUID не переносятся в проектный кластер.

Текущий `docker/docker-compose.yml` использует единый тег `${ONEC_IMAGE}` (по умолчанию `onec-benchmark:latest`) для `1c-server` и `runner-postgres`. Образ сервера собирает `docker/1c/Dockerfile`; у `runner-postgres` отдельной секции `build` нет, а `make test-postgres` только запускает runner. Поэтому перед тестом нужен `make build-postgres` (он собирает PostgreSQL и `1c-server`, который создаёт общий тег) либо совместимая заранее собранная версия `${ONEC_IMAGE}`.

`PG_PUBLISH_PORT` (по умолчанию 15432) нужен только для соединения с PostgreSQL с хоста. Для runner он не используется. Расширение `BenchmarkTests` и YAxUnit устанавливает `build-and-test.sh`; БД создаётся через `ibcmd --create-database`, затем регистрируется через RAC. `psql CREATE DATABASE` не создаёт служебную ИБ 1С.

Проверка портов 18.12.2026: контейнер `tgnavigator-postgres` занимает хостовый `0.0.0.0:5432`; проектный `docker-postgres-1` публикует контейнерный `5432` на хостовый `15432` и находится в статусе `healthy`. Поэтому `PG_PORT=5432` внутри Compose корректен (`postgres:5432`), а `PG_PUBLISH_PORT` оставляем `15432`. Не переназначай публикацию проекта на хостовый `5432`.

### Единственный поддерживаемый клиент-серверный запуск

В проекте используется только Compose-проект `onec-benchmark`, его сеть `docker_default` с выключенными IP masquerading и IPv6, сервисы `postgres` и `1c-server`, а также одна тестовая ИБ `benchmark_ib` на постоянном `build/pg-data`. Сеть разрешает межконтейнерные соединения и доступ через опубликованные порты, но не NAT-ит исходящий трафик в интернет; не подключай 1С-сервер ко второй сети и не используй `network_mode: host`. PostgreSQL-контейнер и ИБ не создаются заново под разными именами для каждого сценария.

После `make up-postgres` проверь фактически созданную сеть командой `bash tools/scripts/check-docker-egress-policy.sh`. На 18.12.2026 проверка прошла на проектных контейнерах: option `com.docker.network.bridge.enable_ip_masquerade=false`, IPv6 выключен, `1c-server` подключён только к `docker_default`, внешний TCP `1.1.1.1:443` заблокирован, TCP-порт 1540 доступен с хоста, соединение `1c-server → postgres:5432` доступно. При изменении Compose-параметров Docker не меняет уже созданную сеть на месте. Для пересоздания сети сначала заверши активные прогоны и отключи только проектный внешний LicenseService от старой сети (`docker network disconnect docker_default <контейнер-LicService>`), затем выполни `make down` без `-v`, `make up-postgres`, верни LicenseService в новую сеть (`docker network connect docker_default <контейнер-LicService>`) и повтори аудит.

Последняя попытка `make test-postgres` 18.12.2026 дошла до запуска клиента, но остановилась до тестов: `build/reports/platform.log` содержит «На сервере 1С:Предприятия не найдена лицензия». Новых `yaxunit.log`, `junit.xml` и `exitcode.txt` нет; YAxUnit не подтверждён. Перед этой попыткой RAC показывал только главный manager и стандартный `LicenseService`, назначенный ему; Rust LicenseService не был подтверждён как отдельный manager. Не повторяй тест до регистрации Rust-сервиса в этом кластере и успешного `verify-issuance` для фактической клиентской сессии.

```text
make test-postgres / UI-smoke / CS-гостевой тест
  ├─ 1c-server:1545 → один проектный кластер 1С
  ├─ postgres:5432 → один PostgreSQL for 1C (PostgresPro)
  └─ benchmark_ib → общая серверная ИБ проекта
```

Полный `make test-postgres` последовательно снимает старую регистрацию `benchmark_ib`, удаляет только эту БД с принудительным завершением её сессий, создаёт ИБ заново через `ibcmd`, импортирует основной XML и расширения, регистрирует ИБ через RAC и запускает YAxUnit. Остальной каталог `build/pg-data`, служебная БД `postgres` и любые другие базы не удаляются. UI-smoke и CS-гостевые прогоны подключаются к той же `benchmark_ib` и не должны выполняться одновременно с полным прогоном.

Запуск из корня репозитория:

```bash
make export-xml
make build-postgres
make up-postgres
# До тестов подтвердить регистрацию и выдачу Rust LicenseService через verify-issuance.
make test-postgres
```

Для UI-smoke используется `make ui-screenshot-cluster`; он запускает клиентский контейнер в `docker_default` и подключается к `1c-server\benchmark_ib`. Гостевые сценарии запускаются командами:

```bash
bash tools/scripts/run-cs-guest.sh guest06 benchmark_ib
bash tools/scripts/run-cs-guest.sh guest13 benchmark_ib
bash tools/scripts/run-cs-guest.sh safe benchmark_ib
```

Не задавай отдельные `COMPOSE_PROJECT_NAME`, `PG_DB`, `PG_DATA_DIR` или другие порты для ещё одного стенда. Не направляй клиент или runner на `cluster-lic-851`, `route-ui-i15` или `route-ui-diag`: это отдельные исторические эксперименты, не второй путь проверки проекта. Не подключай один `build/pg-data` к двум контейнерам. Для параллельной независимой разработки используй файловый режим на ноутбуке, но клиент-серверные проверки одной общей ИБ запускай по очереди.

Отчёты и журналы могут иметь отдельные каталоги прогона; PostgreSQL и имя ИБ остаются общими. `make down` останавливает только проектный Compose, а `down -v` удаляет `docker_1c-srvinfo`, не очищая `build/pg-data`. Не применяй `docker system prune`, `docker volume prune` или удаление каталога данных как способ сбросить тестовую ИБ.

Проверяй каждый этап: `docker compose --profile postgres ps`, PostgreSQL health, RAC-кластер и регистрацию ИБ, затем выпуск лицензии через `verify-issuance`. Для результата YAxUnit обязательны свежие exit code, JUnit, ожидаемые завершённые testcase и нулевые failures/errors. Один `Up`, наличие базы или регистрация сервиса не подтверждают успех теста.

## Фактический результат и открытые блокеры

- PostgreSQL for 1C использует образ с `mchar`, `ru_RU.UTF-8` и `max_prepared_transactions`; он сейчас healthy на host bind mount `build/pg-data`. Старые данные не удалялись.
- Во время последнего прогона RAC не смог зарегистрировать новую ИБ: сервер ответил `ClusterConfigService` отсутствует. Отдельная read-only команда `rac cluster list` после этого не вернулась за 20 секунд и была прервана, поэтому её результат неизвестен.
- Последний `make test-postgres` сначала успешно создал ИБ в PostgreSQL, импортировал основной XML и оба расширения (`BenchmarkTests`, `YAXUnit`). Регистрация через RAC упала с кодом 255: `Ошибка операции администрирования / Не найдено ни одного сервера с размещенным сервисом / serviceName=ClusterConfigService`. Клиент YAxUnit не запускался. Наблюдение записано в [`run-observation.txt`](../build/docker-runs/issue8_20261218_review1/run-observation.txt); контейнер runner удалён параметром `--rm`, так что это excerpt из сохранённого вывода, не сырой container log.
- Проектный кластер не имеет подключённого Rust LicenseService. Из-за более ранней ошибки RAC выдача лицензии для серверной ИБ в последнем запуске вообще не проверялась. Не повторяй прогон до исправления RAC и подтверждения выдачи через `verify-issuance`.
- Для созданной БД `issue8_20261218_review1` подтверждены `max_prepared_transactions=100`, `lc_collate=ru_RU.UTF-8`, `listen_addresses=*`, `mchar` доступен и установлен версии 2.3. Trust-подключение подтвердилось созданием БД через `ibcmd` и импортом конфигурации из runner. PostgreSQL-часть issue #8 проходит до регистрации кластера.
- После ошибки историческая БД `issue8_20261218_review1` осталась в `build/pg-data`, а `SERVER_DATA_DIR` — в `build/docker-runs/issue8_20261218_review1/server-data`. Новый штатный путь использует только `benchmark_ib` и сбрасывает только её; не удаляй старую диагностическую БД или весь каталог данных без отдельного решения владельца.
- В предыдущем контейнере `1c-server` были повторные `qemu: uncaught target signal 4 (Illegal instruction)`. Во время последнего запуска Compose пересоздал серверный контейнер вместе с обновлённым единым образом. После этого контейнер `Up`, но снимок процессов показывал только `ragent` и `ras`; `rmngr`/`rphost` не было. Связь между QEMU-сигналами предыдущего контейнера и отсутствием `ClusterConfigService` не доказана.
- Старый `build/reports/platform.log` с текстом «На сервере 1С:Предприятия не найдена лицензия» имеет время 11:41 MSK и предшествует последнему запуску (каталог отчётов нового запуска создан в 12:27 MSK). Это раннее наблюдение до исправления политики и не результат последнего прогона. Для последнего запуска новых `junit.xml`, `exitcode.txt`, `yaxunit.log` и `platform.log` нет, потому что YAxUnit-клиент не запускался.
- При сборке runner образа выяснилось, что `ibcmd` и `rac` находятся в server `.deb`, поэтому одного набора client/common недостаточно. Пакеты ставятся в порядке зависимостей `common → server → client`; `dpkg -i *.deb` не разрешает этот порядок автоматически. Перед сборкой проверь наличие нужных пакетов и их единую архитектуру. Успешная сборка образа и наличие процессов в контейнере ещё не подтверждают запуск YAxUnit.
- В трассе issue #8 собрался legacy-тег `onec-benchmark-ibcmd:latest`, но текущий Compose запрашивает `onec-benchmark:latest`. Поэтому проверка наличия `ibcmd` в первом image ещё не проверяет образ runner, который вызовет `make test-postgres`. Сверяй `docker compose config` и `image inspect` именно для тега `${ONEC_IMAGE}` перед тестом.
- Ранее Docker сообщал `No space left on device`: WAL recovery проектного PostgreSQL тогда завершался ошибкой, а `make build-ui-client` остановился на нехватке места apt cache. Позднее проектный PostgreSQL запустили с host bind mount. Текущее значение `docker system df` не показывает причину прежнего заполнения Docker VM; глобально чистить образы/volumes нельзя без сверки владельцев.
- Текст про отсутствие лицензии в `build/reports/platform.log` относится к более раннему запуску (11:41 MSK), не к последнему прогону. У последнего запуска отдельный пустой каталог `build/docker-runs/issue8_20261218_review1/reports`; свежие JUnit/exitcode/yaxunit/platform файлы не появились.

## Что не делать

- Не подключать runner, UI-клиент или гостевые CS-тесты к `cluster-lic-851`, `route-ui-i15` или `route-ui-diag` вместо единственных сервисов `docker_default`.
- Не создавать отдельные Compose-проекты, `PG_DB` или `PG_DATA_DIR` для проектных клиент-серверных сценариев.
- Не монтировать один PostgreSQL data directory одновременно в несколько контейнеров.
- Не использовать AMD64 ibcmd runner как ARM64 UI client; не заменять client runtime на server runtime.
- Не повторять RAC-регистрацию issue #15 после «Ошибка формата потока» без новой диагностики.
- Не считать сборку старого `onec-benchmark-ibcmd:latest` доказательством готовности текущего `runner-postgres`; сначала сверь фактический `image:` в активном Compose.
- Не удалять файлы лицензий, PG data, volumes или большие writable layers для освобождения места без проверки владельца и сохранности.
- Не нажимать клавиши или мышь на Mac ради UI-проверки; для UI использовать контейнерный Xvfb.

## Остаточные замечания по инструкциям

- `README.md`, `docs/development.md`, `docs/runbook.md`, `AGENTS.md` и Compose теперь описывают один контракт: локальный file-mode с лицензией разработчика либо server-mode через Rust LicenseService, зарегистрированный в целевом кластере. Docker file-mode и mounts локальных лицензий удалены.
- Проектный Compose всё ещё не запускает и не регистрирует Rust LicenseService. Последний прогон остановился раньше запуска клиента на RAC `ClusterConfigService`; выдача лицензии и YAxUnit для проектного кластера не проверены. Поэтому успешный UI-smoke на `cluster-lic-851` не закрывает блокер проектного Compose.
- Историческая сборка отдельного Docker file-mode runner не относится к текущему Compose: для `1c-server` и `runner-postgres` используется общий `${ONEC_IMAGE}`. Перед серверным прогоном сверяй `docker compose config --images` и `docker image inspect`.
- В `docker/1c/Dockerfile` комментарий перед установкой `.deb` перечисляет `client → server → common`, а проверенная команда ставит пакеты `common → server → client`. Исправить комментарий при следующем согласованном изменении Dockerfile.
