# Документация проекта

Индекс живой документации репозитория (история итераций, архивы и датированные протоколы доступны в истории Git).

| Тема | Документ | Содержание |
|---|---|---|
| **Архитектура** | [architecture.md](architecture.md) | Устройство диагностической конфигурации и модулей |
| **Справочник 90 проб** | [probes.md](probes.md) | Протокол, границы BSL/Native API, триаж и таблица всех проб `001–090` |
| **Гостевая диагностика (ВМ)** | [guest-diagnostics.md](guest-diagnostics.md) | Контракт `guest/1`, статистика, правила, планировщик, заключение, дерево проверок |
| **Интерфейс и приёмка формы** | [ui.md](ui.md) | Визуальный стандарт Такси 1С 8.5 (v15), типографика, палитра, иконки, матрица приёмки A01–A12 / B01–B08 / V01 |
| **Runbook разработки** | [runbook.md](runbook.md) | Матрица запусков, EDT, YAxUnit, UI-скриншоты (`#ui-first`), Docker/PostgreSQL, Native API, решение проблем |
| **Модель данных** | [data-model.md](data-model.md) | Регистры, документы и формат хранения замеров |
| **Методика оценки** | [scoring.md](scoring.md) | Расчёт баллов, весов и связей между пробами |
| **CLI-раннер** | [cli-runner.md](cli-runner.md) | Запуск замеров из командной строки (`/C`) |
| **Встроенные эталоны** | [embedded-baselines.md](embedded-baselines.md) | Единый источник эталонов в `CommonTemplates/` и проверка `sync_baselines.py` |
| **Нативные CPU-диагностики** | [native-cpu-probe.md](native-cpu-probe.md) | Компонента Native API `CpuFrequencyProbe` |

Превью интерфейса v15 хранятся в `docs/forms/preview/` (`start-1280x720.png`, `start-1440x900.png`), схемы стенда — в `docs/forms/stand/` и `docs/images/`.
