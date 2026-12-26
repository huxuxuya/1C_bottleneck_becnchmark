# Native API и подготовка релиза `.cf`

[← Runbook](../runbook.md) · [Главная](../../README.md) · [Native CPU probe](../native-cpu-probe.md)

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
| `tools/scripts/run-native-storage-integration.sh` | `Тест_Проба036046_НативноеХранилищеКлиент` (9) | `MeasureStorageProbe` 036–041,043,044,046 |
| `tools/scripts/run-native-network-integration.sh` | `Тест_Проба071072_НативнаяСетьКлиент` (2) | `MeasureTcpThroughput`/`MeasureLoadedRtt` через loopback endpoints |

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
2. Клиентский общий модуль не может объявлять `Перем`. В `ТестовыеУтилитыНативнойКомпонентыКлиент` признак повторного подключения перенесён на `ПроверитьПодключениеВнешнейКомпоненты`, иначе все тесты падали с `Данный модуль может содержать только определения процедур и функций`.
3. `MeasureStorageProbe` (метод 6) должен быть в `HasRetVal` Native API, иначе 1С трактует его как процедуру и выдаёт `Обращение к процедуре объекта как к функции (MeasureStorageProbe)`.
4. Клиент 1С кэширует извлечённую библиотеку в `~/.1cv8/1C/1cv8/ExtCompT/`. После пересборки компоненты удалите кэшированный `CpuFrequencyProbe_*_vX_Y_Z.dylib` (и `registry.xml`), иначе клиент продолжит вызывать старую сборку. Версионированные имена в `MANIFEST.XML` уменьшают, но не устраняют эффект при повторной сборке той же версии.
5. Аргументы диагностик имеют строгие диапазоны единиц (MiB, мс, нс). Например `Measure(-14, зависимые_загрузки, MiB)`, `Measure(-19, MiB, мс)`, `Measure(-22, загрузки, страницы)`. Неверный аргумент даёт `Ошибка при вызове метода контекста (Измерить)`. Проверить контракт и реальные поля JSON можно через CLI:

```bash
make native-core            # или cmake --build build/native/test
./build/native/test/cpu-frequency --diagnostic CPU_021_MEMORY_CONTENTION_LATENCY --arg1 300000 --arg2 8
./build/native/test/cpu-frequency --system-info
```

`--diagnostic` печатает полный JSON с фактическими именами полей `measurements` — используйте их в BSL-проверках вместо предположений. Несколько проб честно возвращают `available=false` (например 014/015/024/025 вне Linux NUMA/свопа); это ожидаемый контракт, тест не должен считать это ошибкой.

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

