<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme-hero-dark.svg">
  <img alt="1C Bottleneck Benchmark — диагностический отчёт" src="docs/images/readme-hero.svg">
</picture>

<p align="center">
  <a href="https://github.com/huxuxuya/1C_bottleneck_becnchmark/releases/latest"><img alt="Latest Release" src="https://img.shields.io/github/v/release/huxuxuya/1C_bottleneck_becnchmark?style=flat-square&label=release&color=0055A4"></a>
  <a href="https://github.com/huxuxuya/1C_bottleneck_becnchmark/releases"><img alt="Downloads" src="https://img.shields.io/github/downloads/huxuxuya/1C_bottleneck_becnchmark/total?style=flat-square&color=0F766E"></a>
  <a href="https://github.com/huxuxuya/1C_bottleneck_becnchmark/actions/workflows/ci-1c.yml"><img alt="1C CI" src="https://img.shields.io/github/actions/workflow/status/huxuxuya/1C_bottleneck_becnchmark/ci-1c.yml?branch=main&style=flat-square&label=1C%20CI"></a>
  <a href="https://github.com/huxuxuya/1C_bottleneck_becnchmark/actions/workflows/sonar.yml"><img alt="Sonar BSL" src="https://img.shields.io/github/actions/workflow/status/huxuxuya/1C_bottleneck_becnchmark/sonar.yml?branch=main&style=flat-square&label=Sonar%20BSL"></a>
  <img alt="1C:Enterprise 8.3/8.5" src="https://img.shields.io/badge/1C%3AEnterprise-8.3%20%2F%208.5-F59E0B?style=flat-square">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/huxuxuya/1C_bottleneck_becnchmark?style=flat-square"></a>
  <img alt="Last Commit" src="https://img.shields.io/github/last-commit/huxuxuya/1C_bottleneck_becnchmark?style=flat-square&color=475569">
</p>

> [!WARNING]
> **Статус проекта: `alpha` (активная разработка).** Интерфейс, структура отчётов, состав проб и форматы данных могут меняться без обратной совместимости.

## Кратко: зачем это нужно

Когда пользователи говорят **«1С тормозит»**, обычно начинают гадать — виноват диск, процессор, SQL или код. **1C Bottleneck Benchmark** ставит проверяемый эксперимент прямо внутри виртуальной машины и простым языком показывает: **какое звено реально просело, что осталось в норме и кому передавать вопрос**.

| Вопрос | Короткий ответ |
|---|---|
| **Для кого** | Администраторы 1С и СУБД, специалисты по производительности, инфраструктурные команды |
| **Что проверяет** | Весь путь работы 1С: от клика и кода BSL до запросов SQL, фиксации транзакций и диска |
| **Что нужно для старта** | Одна тестовая база 1С — без прав администратора гипервизора и без установки агентов на хост |
| **Последняя сборка** | актуальный `.cf` в [GitHub Releases](https://github.com/huxuxuya/1C_bottleneck_becnchmark/releases/latest) · Native API `0.9.1` ([CMakeLists.txt](native/cpu-frequency/CMakeLists.txt)) |

---

## Как это работает (от жалобы до причины)

Ниже — полный маршрут расследования простым языком. Начинаем с обычной жалобы пользователя, делаем быстрый срез из 7 проверок, а дальше спускаемся **только туда, где реально найдена проблема**.

<a href="docs/guest-diagnostics/test-tree.md"><picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/guest-diagnostics/test-tree-dark.svg">
  <img alt="Поиск узкого места идёт сверху вниз: от жалобы к причине, без угадывания" src="docs/guest-diagnostics/test-tree.svg">
</picture></a>

[Подробный разбор каждой ветви и примеры →](docs/guest-diagnostics/test-tree.md)

---

## Охват проверок

90 методик разделены на 10 понятных групп — от окна пользователя до хранилища и виртуализации. Это позволяет не смешивать медленный код 1С с ожиданием диска или потерей пакетов в сети.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/probe-coverage-dark.svg">
  <img alt="90 готовых сценариев покрывают весь путь работы 1С — от клика до диска" src="docs/images/probe-coverage.svg">
</picture>

[Открыть полный каталог 90 методик →](docs/probes/README.md)

---

## Живой интерфейс

### Клиент-серверная база · веб-клиент

Слева сервер 1С и PostgreSQL работают на одном узле. Общие ядра и память показаны один раз. Справа у эталона нет сведений о размещении СУБД. Прочерк означает, что показатель неизвестен.

![Сравнение стендов в веб-клиенте 1С с PostgreSQL](docs/images/ui-client-server.png)

### Файловая база · Windows

В файловом режиме сравниваются рабочие места. Скриншоты этого раздела обновляет Windows CI после изменений в `main`.

<!-- SCREENSHOTS:START -->
*Актуальные скриншоты интерфейса (ревизия `bd8299a`, обновлено 2027-01-01 08:49 UTC):*

| Экран | Снимок |
|---|---|
| **Вкладка «Стенд»** | ![Вкладка «Стенд»](docs/images/ui-diagnosis.png) |
| **Вкладка «Общие замеры»** | ![Вкладка «Общие замеры»](docs/images/ui-after-run.png) |
<!-- SCREENSHOTS:END -->

---

## С чего начать (3 простых примера)

| Если жалуются на… | Что измерить | С чем сравнить |
|---|---|---|
| **Тормозит под нагрузкой** | Сколько работы выдерживает [один rphost · 028](docs/probes/rphost/028.md) | Как кластер [распределяет работу · 029](docs/probes/rphost/029.md) |
| **Долго сохраняются документы** | Сколько длится [commit в СУБД · 059](docs/probes/transactions/059.md) | Сколько занимает [запись с flush на томе · 038](docs/probes/storage/038.md) |
| **Медленно отвечает форма** | Какой [отклик малого вызова · 027](docs/probes/rphost/027.md) | При каком трафике [растёт задержка · 072](docs/probes/network/072.md) |

---

## Текущий статус (без прикрас)

| Направление | Состояние |
|---|---|
| **Методики (90 проб)** | Описаны 90 экспериментов в 10 группах. Журналы карточек пока пусты — [каталог](docs/probes/README.md). |
| **Диагностика внутри ВМ (0.0.13)** | Обычный прогон сохраняет паспорт, наблюдения, выводы и план уточнений. Автошаг R1 и TX-ядро работают в раннере; матрица и предел-лестница вызываются серверной командой. Запуск серии и расчёт предела из формы ещё не подключены. |
| **Режим стенда** | Поддерживаются файловая ИБ с лицензией разработчика и серверная ИБ в Docker с Rust LicenseService (`docker_default` без IP masquerading и IPv6; не используйте `network_mode: host`). [Подготовить стенд](docs/development.md) · [Docker-схема](docs/docker-working-smoke.md). |
| **Проверки и ограничения** | [Приёмка 14 декабря](docs/guest-diagnostics/acceptance-2026-12-14.md) · [Статус отдельных проб](docs/probes/implementation-status.md) · [Ограничения стенда](docs/runbook.md). |

---

## Документация

[Индекс документации](docs/README.md) · [План диагностики внутри ВМ](docs/guest-diagnostics/README.md) · [Дерево проверок](docs/guest-diagnostics/test-tree.md) · [Каталог 90 проб](docs/probes/README.md) · [Протокол измерений](docs/probes/protocol.md) · [Нативные диагностики](docs/native-cpu-probe.md) · [Архитектура](docs/architecture.md) · [Сборка и запуск](docs/development.md) · [Runbook](docs/runbook.md) · [Замысел проекта](docs/idea.md) · [Лицензия](LICENSE)
