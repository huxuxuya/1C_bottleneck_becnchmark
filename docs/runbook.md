# Практический runbook разработки

> Единый runbook (объединяет `development.md`, `docker-working-smoke.md` и `docs/runbook/*`). Лицензирование: локальная лицензия разработчика — только для файловой ИБ; серверная ИБ в Docker — только через Rust LicenseService в проектном кластере.

## 1. Матрица основных команд (`ENV=local` или `ENV=docker`)

| Задача | Команда | Примечание |
|---|---|---|
| Быстрая статика BSL + XML + эталоны | `make check-fast` | `bsl_syntax.py` + `quick-route.py` (`sync_baselines.py --check`) |
| Только XML формы + эталоны | `make quick-route` | Без запуска EDT и 1С |
| Семантика EDT (кэш) | `make edt-main` / `make edt-both` | `edt-watch` + `edt-warm` для серии правок BSL |
| Финальная проверка EDT | `make validate-edt` | Свежий workspace без кэша |
| Экспорт EDT → XML | `make export [ENV=local\|docker]` | Только `cf` для UI: `make ui-export` |
| Полный YAxUnit | `make test [ENV=local\|docker]` | Порог `MIN_YAXUNIT_TESTS` в `tools/scripts/build-and-test.sh` (сейчас `188`) |
| Быстрый адресный YAxUnit | `make test-fast [ENV=...] UPDATE=none\|tests\|all MODULE=Тест_...` | Отчёты в `build/runs/reports-fast/` |
| Гостевые сценарии (CS) | `make guest [ENV=docker] PROFILE=safe\|check\|guest06\|guest13` | `tools/scripts/run-cs-guest.sh` |
| UI-скриншоты | `make ui [ENV=local\|docker]` / `make ui-screenshot-cluster` | Снимки в `build/ui/route-ui/` |
| Нативные тесты C++ | `make native-test` / `make native-core` | CMake + CTest + валидаторы JSON |
| Очистка | `make clean-runs` / `make clean-run RUN_DIR=... [APPLY=1]` | Не трогает `build/data` и `build/cache` |

## 2. Расположение ключевых путей

- `edt/benchmark/` — основная конфигурация 1С; `edt/BenchmarkTests/` — расширение YAxUnit.
- `build/exports/xml/{cf,cfe}` — сгенерированный XML (вручную не редактировать).
- `build/cache/deps/YAxUnit.cfe` — скачивается через `make download-yaxunit`.
- `build/runs/` — одноразовые ИБ и отчёты (`junit.xml`, `yaxunit.log`).
- `native/cpu-frequency/` — C++ ядро и Native API компонента; `releases/` — артефакты релизов.

<a id="ui-first"></a>
## 3. Проверка формы и скриншоты (`#ui-first`)

1. Для PR сначала открой готовые кадры из `ci-1c.yml` (`1c-windows-reports` → `screenshots/`).
2. Для локальной проверки правки UI на подготовленной `benchmark_ib` в Docker (4 команды):
   ```bash
   make check-fast
   make ui-export                                          # выведет UI_RUN=...
   docker cp "$UI_RUN/xml/cf" 1c-server:/tmp/ui-cf && \
     docker exec 1c-server ibcmd infobase config import /tmp/ui-cf ... && \
     docker exec 1c-server ibcmd infobase config apply --force ...
   SCREEN_RES=1440x900x24 make ui-screenshot-cluster
   SCREEN_RES=1280x720x24 make ui-screenshot-cluster
   ```
3. Интерактивная пошаговая навигация: `python3 tools/scripts/ui_step.py КОНТЕЙНЕР [N click X Y | N wheel 5 3 X Y]`. Повторяемые маршруты — `--ui-plan` (`capture-ui-screenshots.sh`). Скриншоты README обновляются через `make docs-screenshots`.

<a id="запуск-клиента-вручную-правильный-формат-f"></a>
## 4. Локальная файловая ИБ и YAxUnit

- Строка `/F` при ручном запуске клиента должна заканчиваться обратным слэшем: `CLIENT_CONN="/F${IB_DIR}\\"` (без него клиент молча падает до аутентификации).
- Быстрый стенд разработчика: `tools/scripts/run-local-workbench.sh`. Проверка RLS (083): `tools/scripts/run-rls083-test.sh`.
- При добавлении/удалении тестов YAxUnit синхронизируй `tools/config/yaxunit*.json` и `MIN_YAXUNIT_TESTS` в `tools/scripts/build-and-test.sh`.

<a id="postgresql-иб-создание-только-через-1с"></a>
## 5. Docker, PostgreSQL-ИБ и egress

- Используй только образ PostgreSQL for 1C (`mchar`, локаль `ru_RU.UTF-8`); создавай ИБ исключительно средствами 1С (`ibcmd` / `rac --create-database`), не через `createdb`.
- Единый Compose-стек: `make build-postgres && make up-postgres`. Проверка сетевой политики Docker: `tools/scripts/check-docker-egress-policy.sh`.
- **Веб-сервер 1С (`1c-web`, Apache 2.4 + `wsap24.so`):**
  1. Из дистрибутива `Сервер 1С:Предприятия (64-bit ARM) для DEB-based Linux-систем` распакуй в `docker/dist/` пакеты `1c-enterprise-*-ws_*.deb` и `1c-enterprise-*-ws-nls_*.deb`.
  2. Подними сервис поверх готового `onec-benchmark:latest` (`docker/1c-web/Dockerfile` и `start-web.sh`, публикация через `webinst` в `/var/www/1c/benchmark_ib`):
     ```bash
     docker compose -f docker/docker-compose.yml --profile web up -d --build --no-deps 1c-web
     ```
  3. Открывай в браузере `http://127.0.0.1:8088/benchmark_ib/` (с `/` идёт редирект `302`). Порт и имя базы меняются через `ONEC_WEB_PORT`, `ONEC_IB_NAME`, `ONEC_WEB_BASE`.

<a id="гость06-завис-при-записи-dbpoint"></a>
## 6. CS-прогоны гостевой диагностики

- Запуск с хоста: `bash tools/scripts/run-cs-guest.sh {check|safe|guest06|guest13} benchmark_ib`.
- При тишине YAxUnit > 45 с `cs_stall.py` проверяет журнал лицензий/RPC (`stall.txt`, `launcher.status`). Для `guest13` обязательна сверка `python3 tools/scripts/check_guest13_junit.py build/reports/junit-cs.xml`.
- Если живой прогон `Гость06` прерван по тишине (допустима ступень до 120 с), проверь фоновые задания, журнал клиента и техлог `EXCP` до повторного запуска.

## 7. EDT и тёплая сессия BSL

- `make bsl-check` требует `BSL_JAVA_HOME` (JDK 21+).
- Для серии правок BSL основной конфигурации: запусти `make edt-watch` в одном терминале, затем вызывай `make edt-warm` и завершай `make edt-warm-stop`. Никогда не экспортируй из `build/edt-warm`.
- Повторный `validate` в открытом workspace EDT без копии снимка не гарантирует свежесть — используй `make edt-main` / `make edt-both` / `make validate-edt`.

<a id="focused-запуск-native-api-тестов-из-1с"></a>
## 8. Native API и релиз `.cf`

- Сборка ядра/библиотек: `make native-core`, `make native-test`, целевые `make native-{linux,windows,macos}-*`, упаковка `make native-package NATIVE_TARGETS=...`.
- Focused-интеграция из 1С: `tools/scripts/run-native-integration.sh`.
- Выпуск релиза: `tools/scripts/bump_version.py` + workflow `.github/workflows/release.yml`.

<a id="уже-встречавшиеся-проблемы"></a>
## 9. Частые проблемы и обходы

| Симптом | Причина | Решение |
|---|---|---|
| Клиент 1С падает до входа на файловой ИБ | Нет завершающего `\` в `/F` | Передавать `/F${IB_DIR}\\` |
| Ложный `diff` при `make ui-export` на macOS | Finder обновляет `.DS_Store` | Сверять с `--exclude=.DS_Store` |
| В Linux 8.5.1.1529 не рисуются иконки | Сырой SVG в `Картинка` | Использовать только PNG в `CommonPictures` |
| Ошибка `Запрос` на `SELECT version()` | 1С `Запрос` не исполняет сырой SQL | Брать СУБД из `DBMS=` строки соединения |
| `xdotool mousemove --sync` зависает | Курсор уже в целевой точке | Использовать `lib-ui-fast.sh` (`ui_move`/`ui_click`) |
| `CommandBar`-кнопки стали жёлтыми | Поведение Такси для `CommandBar` | Использовать `UsualButton` с `buttonImportance=Normal` |
| На Windows 8.5.4 при старте не видно вкладок | Автопрокрутка к `ДеревоМаршрута` | `capture-form-windows.ps1` прокручивает вверх через `WM_MOUSEWHEEL` |
| Предупреждение `Microsoft Core Fonts` в веб-клиенте | В `1c-server` нет MS Core Fonts (только `DejaVu`/`Liberation`) | Скопировать `.ttf` (на macOS есть в `/System/Library/Fonts/Supplemental/`) в `/usr/share/fonts/truetype/msttcorefonts/` контейнера `onec-benchmark-1c-server-1` и выполнить `fc-cache -fv`, либо поставить `ttf-mscorefonts-installer` в `docker/1c/Dockerfile` |
