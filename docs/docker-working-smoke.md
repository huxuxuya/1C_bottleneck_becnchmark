# Docker: рабочая схема

Проверено 18.12.2026 на ARM64. Проект использует один Compose-стенд, один контейнер PostgreSQL for 1C, один кластер 1С и одну тестовую ИБ `benchmark_ib`.

## Состав стенда

- `postgres` — PostgreSQL 15.20 for 1C, `linux/arm64`, образ `onec-benchmark-postgres:15-1c-arm64`.
- `1c-server` — кластер 1С на ARM64. Он подключён к PostgreSQL по адресу `postgres:5432`.
- `licsrv` — Rust LicenseService, зарегистрированный в этом кластере RAC-ом как `issue8-licsrv:1561`.
- `runner-postgres` — одноразовый runner, использует общий образ 1С и сеть Compose.
- `benchmark_ib` — единственная серверная тестовая ИБ проекта. Раннер удаляет и создаёт заново только её.

Сеть проекта называется `docker_default`. Для неё отключены IPv6 и IP masquerading. Контейнер 1С взаимодействует с PostgreSQL и LicenseService внутри сети, исходящий TCP в интернет заблокирован. Публикация порта 1540 для локального клиента остаётся доступной.

## Запуск

Команды выполняются из корня репозитория и последовательно.

```bash
make export-xml
make build-postgres
make up-postgres
bash tools/scripts/check-docker-egress-policy.sh
make test-postgres
```

Для клиент-серверного прогона используй только `benchmark_ib` и внутренние адреса Compose. Не задавай отдельный `COMPOSE_PROJECT_NAME`, `PG_DB` или `PG_DATA_DIR`. UI-smoke, гостевые CS-прогоны и полный `make test-postgres` используют общую ИБ, поэтому выполняй их по очереди. Не направляй runner на отдельные стенды `cluster-lic-851`, `route-ui-i15` и `route-ui-diag`.

До YAxUnit проверь фактическую выдачу лицензий через `verify-issuance`. Сам статус контейнера или регистрация менеджера выдачу не подтверждают. Клиент 1С на ноутбуке в серверном режиме подключается к кластеру Docker, файловый режим использует локальную лицензию разработчика.

## Данные и очистка

PGDATA хранится в `build/data/pg-data-arm64-15` на хосте и переживает `make down`. В нём находится одна тестовая ИБ `benchmark_ib` и служебная БД `postgres`. `make down -v` удаляет состояние кластера `docker_1c-srvinfo`, но сохраняет PGDATA.

Не удаляй общий Docker cache или volumes других Compose-проектов для освобождения места.

## Фактический результат

- Образ PostgreSQL 15.20 имеет архитектуру `linux/arm64` и размер 571586782 байт. Проверены `UTF8`, `ru_RU.UTF-8`, `max_prepared_transactions=100` и `mchar` 2.2.2.
- У `benchmark_ib` включена выдача клиентских лицензий параметром RAC `--license-distribution=allow`. Проверка `verify-issuance` подтвердила серверную и клиентскую лицензии с маршрутом и источником `issue8-licsrv:1561`. RAC показал `session_binding=detached`.
- `make test-postgres` запустил все 223 теста. 219 завершились успешно, 4 завершились с runtime-ошибками, JUnit содержит 0 failures и 4 errors. В активной конфигурации не найдены методы `ЧислоИзПараметраДеталей` и `ЧислоИзПараметраДеталейКлиент`, хотя исходник и XML экспорт их содержат. Причина отсутствия методов в runtime ещё требует исправления.
- JUnit: [junit.xml](../build/runs/arm64-live-retry/reports/junit.xml). Журнал YAxUnit: [yaxunit.log](../build/runs/arm64-live-retry/reports/yaxunit.log). Вывод клиента: [platform.log](../build/runs/arm64-live-retry/reports/platform.log). Журнал запуска: [run.log](../build/runs/arm64-live-retry/run.log).
- Проверка egress прошла: сервер 1С не имеет исходящего TCP в интернет, опубликованный порт 1540 доступен с хоста.

## Сборочные особенности ALT Linux p10

Dockerfile использует HTTPS-зеркало Yandex, потому что FTP-зеркало не доступно из build-сети. Минимальный ALT образ не содержит CA bundle, он копируется из ARM64 Alpine и явно передаётся APT при обновлении индексов и установке пакетов. Для `ru_RU.UTF-8` нужен пакет `glibc-i18ndata`. Процессы PostgreSQL запускаются через `runuser`, поскольку `su postgres` в минимальном образе завершается ошибкой PAM-сессии.
