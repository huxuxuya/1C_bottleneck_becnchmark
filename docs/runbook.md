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
### Как выбрать кадры и сравнить версии

- **Windows CI.** В запуске [ci-1c.yml](../.github/workflows/ci-1c.yml) проверь SHA, скачай артефакт `1c-windows-reports` и открой `screenshots/form-1280x720-start.png` и `form-1440x900-start.png`. Сохрани кадры до правки отдельно. Если рабочее дерево изменено, зафиксируй также `git status --short` и локальный diff. Кадр CI показывает только собранную ревизию.
- **Тонкий клиент Linux.** Команды выше печатают `UI_RUN` для каждого разрешения. Начни с `01-initial.png`. При ошибке запуска проверь `client.log` и `client-stdout.log` в том же каталоге. Для обхода вкладок есть `SCREENSHOT_ARGS="--capture-tabs"`. Съёмка после явного запуска нагрузки — отдельный сценарий `make ui-run ENV=docker`.
- **Веб-клиент.** Для проверки браузерной вёрстки и нескольких состояний одной формы используй пример ниже. Клиенты по-разному отображают шрифты и элементы 1С. Сравнивай «до» и «после» в одном клиенте при одинаковых данных, масштабе, размере окна, выборе A/B и положении прокрутки.

<a id="ui-web-capture"></a>
### Веб-клиент 1С через Playwright

Для просмотра достаточно URL опубликованной тестовой ИБ (см. раздел 5). Для проверки **новой сборки** сначала выполни `make check-fast` и `make ui-export` в свежем workspace. Запиши путь `UI_RUN` из вывода экспорта. Экспорт создаёт `$UI_RUN/xml/cf`, саму ИБ он не обновляет.

При параллельной работе я использую отдельную ИБ в проектном кластере. Выбираю уникальное имя и каталог, создаю ИБ через `ibcmd infobase create --create-database` на PostgreSQL for 1C, переношу туда экспорт через `docker cp`, выполняю `ibcmd infobase config import` и `config apply`. Регистрирую созданную базу через `rac infobase create` с идентификатором из `rac cluster list`. Для публикации запускаю отдельный контейнер из образа раздела 5 с `ONEC_IB_NAME` этой базы и свободным портом на `127.0.0.1`. Чужие ИБ и публикации не обновляю. После проверки останавливаю только свой временный веб-контейнер. Остановка контейнера сохраняет ИБ.

Пример из корня проекта для уже опубликованной формы с автоматическим входом. Нужны Python, пакет `playwright` и Chromium (`python3 -m pip install playwright` и `python3 -m playwright install chromium` в виртуальном окружении). Подставь URL своей базы, включая завершающий слеш. Скрипт открывает форму, меняет размер видимой области и сохраняет два кадра без нажатия кнопок.

```bash
UI_URL=http://127.0.0.1:8088/benchmark_ib/ python3 - <<'PY'
import os
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path("build/ui")
root.mkdir(parents=True, exist_ok=True)
out = Path(tempfile.mkdtemp(prefix="web-", dir=root))
print(out.resolve(), flush=True)

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(locale="ru-RU", device_scale_factor=1,
                            viewport={"width": 1280, "height": 720})
    page.goto(os.environ["UI_URL"], timeout=90000)

    def capture(state, width, height):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(1000)  # дать 1С завершить перекомпоновку
        name = f"{state}-{width}x{height}"
        page.screenshot(path=out / f"{name}.png", full_page=False)
        (out / f"{name}.txt").write_text(page.locator("body").inner_text(), encoding="utf-8")

    try:
        page.get_by_text("Запустить диагностику", exact=True).first.wait_for(timeout=90000)
    except Exception:
        capture("unexpected", 1280, 720)
        raise
    capture("start", 1280, 720)
    capture("start", 1440, 900)
    browser.close()
PY
```

При первом входе могут открыться настройки или предупреждение. Проверь, что именно попало в кадр. Если нужна форма со свёрнутыми настройками, подготовь это состояние в своей тестовой ИБ и повтори съёмку. Для просмотра деталей перед `browser.close()` можно нажать ссылку через `page.get_by_text("Подробнее о стендах", exact=True).first.click()`, дождаться появления строк с данными и вызвать `capture("details", ...)` для обоих размеров. Координаты кликов с другого разрешения ненадёжны. При переходе по дереву проверь, что меняется правая панель, а ID прогона и состояние нагрузки остаются прежними.

### Что смотреть на снимках

1. Открой оба исходных PNG при 100% масштабе. В чате агент открывает локальный PNG через `view_image`. Уменьшенная копия удобна для обзора, но сглаживает дефекты иконок и текста. TXT рядом с веб-кадром помогает найти подпись или сообщение об ошибке. По нему нельзя определить, обрезан ли текст на экране.
2. Начни с [V01 и матрицы приёмки](ui.md). Проверь границу первого экрана без прокрутки, заголовки, кнопки, выравнивание строк и контраст выделения. На пустой базе отметь отсутствие замера. Для проверки вердикта нужен отдельный кадр с результатом.
3. Для иконок сначала собери обзорный лист из `edt/benchmark/src/CommonPictures/*/Picture.png`. Например, в Pillow размести оригинал каждого значка рядом с увеличенной вдвое копией на белом фоне, сохраняя прозрачность при вставке. Сравни толщину линий, цвет и читаемость силуэтов. Затем проверь в клиенте значки на кнопках, в обычной и выделенной строках. По обзорному листу нельзя проверить, что форма подставила нужную картинку.
4. В отчёте укажи сборку, клиент, состояние ИБ, действия и ссылки на PNG каждого размера. Отдельно запиши результаты статики, EDT с путём к TSV и YAxUnit. Укажи, какие сценарии не запускались. Черновики, текст формы и логи оставляй в `build/`. Перед публикацией проверь имена хостов, адреса, заметки и персональные данные. Правила обновления снимка клиент-серверной базы для README приведены в [docs/ui.md](ui.md).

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
