# Встроенные эталонные замеры

Эталонные замеры хранятся в одном месте — в общих макетах `edt/benchmark/src/CommonTemplates/Эталон*/Template.txt` (схема `BenchmarkRun/1`) — и автоматически (идемпотентно) загружаются в ИБ при открытии обработки `ЗапускБенчмарка` через `БенчмаркЭталоны.ОбеспечитьЭталоныВИБ()`.

## Состав

| # | Код | Макет (`CommonTemplates`) | Режим ИБ | Платформа | Общий балл |
|---|---|---|---|---|---|
| 1 | `mac-docker-pg` | `ЭталонMacDockerPG` | Клиент-серверный (PostgreSQL) | `8.5.1.1529 Linux ARM64` | `354` |
| 2 | `mac-file` | `ЭталонMacFile` | Файловый | `8.5.1.1621 MacOS x86-64` | `721.7` |
| 3 | `mac-host-docker-pg` | `ЭталонMacHostDockerPG` | Клиент-серверный (PostgreSQL) | `8.5.1.1529 macOS → Linux ARM64` | `459.6` |
| 4 | `ci-file` | `ЭталонCIFile` | Файловый | `8.5.4.2072 Windows x86-64` | `839.9` |

## Проверка и обновление

- **Проверка (вызывается из `make quick-route` / `make check-fast`):**
  ```bash
  python3 tools/scripts/sync_baselines.py --check
  ```
  Проверяет наличие всех 4 макетов, валидность JSON, поле `СхемаОбмена` и отсутствие локальных путей (`/Users/`, `C:\Users\`).
- **Экспорт копий JSON (при необходимости для внешних утилит):**
  ```bash
  python3 tools/scripts/sync_baselines.py --export build/baselines
  ```
- **Контракт `CommonTemplates`:** имя `CpuFrequencyProbe` не переименовывается (связано с `AddIn.CpuFrequencyProbe.CpuProbe` и `MANIFEST.XML`).
- **Обновление эталона:** соберите свежий JSON через CLI-раннер ([cli-runner.md](cli-runner.md)) или workflow `baseline-ci-file.yml`, замените `edt/benchmark/src/CommonTemplates/<ИмяМакета>/Template.txt`, обновите `ИдентификаторПрогона` в `БенчмаркЭталоны` и выполните `sync_baselines.py --check`.
