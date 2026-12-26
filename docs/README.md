# Документация проекта

Единый индекс документации репозитория с явным разделением на **актуальные контракты**, **проектные / переходные спецификации** и **архивные снимки**.

---

## Актуальные контракты и руководства

| Тема | Канонический документ | Назначение |
|---|---|---|
| **Визуальный стандарт формы (Такси, 1С 8.5)** | [forms/visual-system.md](forms/visual-system.md) | Единая типографика, палитра, иконки и ограничения платформы (v15) |
| **Приёмка формы** | [guest-diagnostics/route-ui/acceptance.md](guest-diagnostics/route-ui/acceptance.md) | Обязательные сценарии и разрешения 1280×720 / 1440×900 |
| **Первый экран формы** | [guest-diagnostics/route-ui/first-screen.md](guest-diagnostics/route-ui/first-screen.md) | Критерий V01: первый экран без прокрутки и ручного раскрытия |
| **Инструменты работы с формами** | [forms/tools.md](forms/tools.md) | Сравнение `Form.form` / `Form.xml` и применимые утилиты |
| **Эксплуатация и команды (Runbook)** | [runbook.md](runbook.md) | Индекс и матрица запусков; [локальная ИБ и YAxUnit](runbook/local-and-yaxunit.md), [UI (CI/Docker)](runbook/ui-verification.md#ui-first), [Docker и PostgreSQL](runbook/docker-and-postgres.md), [Native API и релиз `.cf`](runbook/native-and-release.md), [проблемы](runbook/troubleshooting.md), [CS и гостевая диагностика](runbook/cs-guest.md), [EDT и `edt-warm`](runbook/edt.md) |
| **Архитектура** | [architecture.md](architecture.md) | Общая архитектура решения |
| **Модель данных** | [data-model.md](data-model.md) | Хранение результатов и структура данных |
| **Методика оценки** | [scoring.md](scoring.md) | Расчёт индексов и оценок по слоям |
| **Сборка и запуск** | [development.md](development.md) | Подготовка стенда и локальных проверок |
| **CLI-раннер** | [cli-runner.md](cli-runner.md) | Запуск сценариев из командной строки |
| **Docker-схема** | [docker-working-smoke.md](docker-working-smoke.md) | Рабочая схема контейнеров и текущее состояние |
| **Встроенные эталоны** | [embedded-baselines.md](embedded-baselines.md) | Формат и состав базовых ориентиров |
| **Нативные CPU/OS/Storage-диагностики** | [native-cpu-probe.md](native-cpu-probe.md) | Описание Native API компоненты и ссылки на детали |
| **Замысел проекта** | [idea.md](idea.md) | Постановка задачи и границы измерений |
| **Каталог 90 проб** | [probes/README.md](probes/README.md) | Индекс методик, [протокол](probes/protocol.md), [статус реализации](probes/implementation-status.md), [триаж](probes/triage.md) |
| **Диагностика внутри ВМ** | [guest-diagnostics/README.md](guest-diagnostics/README.md) | План, [контракты](guest-diagnostics/guest-contracts.md), [правила](guest-diagnostics/guest-rules.md), [статистика](guest-diagnostics/guest-statistics.md), [дерево проверок](guest-diagnostics/test-tree.md) |

### Превью интерфейса

В [forms/preview/](forms/preview/) хранятся актуальные кадры первой вкладки стандарта v15 (`start-1280x720.png`, `start-1440x900.png`).

---

## Проектные и переходные документы

Эти документы сохраняются для контекста решений и совместимости ссылок из `AGENTS.md` и `.agents/skills/`, но **при расхождениях приоритет у канонических контрактов выше**.

| Документ | Статус | Каноническая замена / назначение |
|---|---|---|
| [forms/benchmark-form-spec.md](forms/benchmark-form-spec.md) | Проектная SDD-спецификация | Визуальный стандарт — [forms/visual-system.md](forms/visual-system.md) |
| [forms/design.md](forms/design.md) | Снимок задачи B (#16, 18.12.2026) | Реестр форм и текстовые макеты; стандарт — [forms/visual-system.md](forms/visual-system.md) |
| [forms/benchmark-form-gap-map.md](forms/benchmark-form-gap-map.md) | Историческая карта расхождений (Фаза 0) | Стандарт — [forms/visual-system.md](forms/visual-system.md) |
| [forms/start.md](forms/start.md) | Проектная заметка вкладки «Старт» | Стандарт — [forms/visual-system.md](forms/visual-system.md) |
| [forms/icons-guide.md](forms/icons-guide.md) | Справочник пиктограмм | Иконки стандарта v15 описаны в [forms/visual-system.md](forms/visual-system.md) |
| [forms/stand-topology-specs.md](forms/stand-topology-specs.md) | Спецификация топологии стенда | Справочный документ для схемы стенда |
| [ui-design.md](ui-design.md) | Переходный обзор формы (до v15) | Визуальный стандарт — [forms/visual-system.md](forms/visual-system.md) |
| [ux-acceptance.md](ux-acceptance.md) | Переходный протокол приёмки формы | Приёмка формы — [guest-diagnostics/route-ui/acceptance.md](guest-diagnostics/route-ui/acceptance.md) |
| [guest-diagnostics/route-ui/README.md](guest-diagnostics/route-ui/README.md) | Индекс итераций route-ui | Содержит [design.md](guest-diagnostics/route-ui/design.md), [minimal.md](guest-diagnostics/route-ui/minimal.md), [ux-release.md](guest-diagnostics/route-ui/ux-release.md) |
| [guest-diagnostics/guest-acceptance.md](guest-diagnostics/guest-acceptance.md) | Исторический протокол сборки 13 | Более свежий срез — [guest-diagnostics/acceptance-2026-12-14.md](guest-diagnostics/acceptance-2026-12-14.md) |
| [guest-diagnostics/acceptance-2026-12-14.md](guest-diagnostics/acceptance-2026-12-14.md) | Срез приёмки от 14.12.2026 | Актуальная точка отсчёта гостевой диагностики этапа 1 |
| [ci-audit-boards-plan.md](ci-audit-boards-plan.md) | Рабочий план CI/аудита | Справочная заметка планирования |

---

## Исторические отчёты и архив (`docs/archive/`)

В `docs/archive/` оставлены только текстовые разборы и протоколы прошлых итераций. Бинарные `.lst`-бэкапы кластера, разовый скрипт-пробник и исторические PNG-скриншоты удалены из рабочего дерева для разгрузки репозитория (доступны в истории Git).

- [archive/issue8-rmngr-findings.md](archive/issue8-rmngr-findings.md) — разбор блокера `rmngr` и несовпадения hostname контейнера (`#8`)
- [archive/issue18-analysis.md](archive/issue18-analysis.md) — анализ по `#18`
- [archive/iteration-comparison-review.md](archive/iteration-comparison-review.md) — обзор сравнения итераций
- [archive/iteration-probes-review.md](archive/iteration-probes-review.md) — обзор проб итераций
- [archive/iteration-qa.md](archive/iteration-qa.md) — QA-отчёт прошлых итераций
- [archive/iteration-triage-review.md](archive/iteration-triage-review.md) — обзор триажа итераций
- [archive/ux-acceptance-2026-12-13.md](archive/ux-acceptance-2026-12-13.md) — снимок приёмки UX от 13.12.2026
