# Архитектура CI-отчёта в стиле Gartner / Big4 (Control Objectives)

> Ветка: `feat/ci-big4-audit-boards`  
> Статус: утверждено группой экспертов (Audit Architect · GitHub Visual Delivery Lead · 1C CI Evidence Lead)

## 1. Цель

Превратить вывод каждого прогона `ci-1c.yml` прямо на GitHub (`GITHUB_STEP_SUMMARY`, sticky PR comment и офлайн `report.html`) из набора разрозненных таблиц в **аудиторский борд в стиле Gartner / Big4**, выстроенный **от целей проверок (Control Objectives)**.

Главный приоритет владельца: **картинки результатов открытия формы** (`1280×720` и `1440×900`, Start + вкладки) должны быть видны сразу без лишних кликов и раскрытий.

## 2. Визуальная система

Единая редакционная палитра (согласована с `docs/images/readme-hero.svg` и `docs/images/probe-coverage.svg`):

| Токен | HEX | Назначение |
|---|---|---|
| Navy (бренд / акцент) | `#071E3D` | Верхняя полоса 5px, заголовки бордов, шапки матриц |
| Blue (аналитика) | `#0055A4` | Кикеры, графики времени и тренда |
| Paper / Tint | `#FFFFFF` / `#F5F7FA` | Бумага и спокойные карточки без теней |
| Hairline | `#D6DCE5` | Тонкие разделители таблиц и KPI-колонок |
| `PASS` (teal) | `#0F766E` / `#ECFDF5` | Подтверждённое выполнение цели |
| `WARN` (amber) | `#B45309` / `#FFFBEB` | Некритические замечания, регресс времени, неполные вкладки |
| `FAIL` (crimson) | `#B91C1C` / `#FEF2F2` | Блокирующий сбой |
| `SKIP` / `NOT VERIFIED` | `#64748B` / `#F1F5F9` | Пропущено по scope или нет доказательного файла |

Типографика:
- Заголовки и KPI-цифры: `Georgia, Cambria, serif`
- Интерфейс, таблицы, SVG: `-apple-system, 'Segoe UI', 'Liberation Sans', Arial, sans-serif` (`tabular-nums`)
- Код, SHA, имена правил: `SFMono-Regular, Consolas, monospace`

## 3. Каркас: 6 контрольных целей (Control Objectives)

| ID | Цель контроля | Источник доказательств | Честный статус (без ложных PASS) |
|---|---|---|---|
| `CO-01` | Статическая целостность кода и метаданных | `edt-validate-benchmark.tsv`, `edt-validate-BenchmarkTests.tsv`, опц. `edt-baseline/*.tsv` | `NOT VERIFIED` если `<2` TSV; `FAIL` при `errors > 0`; `WARN` при `warnings > 0`; иначе `PASS` |
| `CO-02` | Компиляция в 1С Designer | `designer-check-exit.txt`, `designer-check.log` | `NOT VERIFIED` если нет exit-файла; `FAIL` если код `≠ 0`; иначе `PASS` |
| `CO-03` | Функциональная корректность (YAxUnit) | `junit-windows.xml`, `yaxunit-exit.txt`, `effective_scope` | `SKIP` при `scope=skip`; `NOT VERIFIED` если нет JUnit; `FAIL` при `failures+errors > 0` или exit `≠ 0`; `WARN` при `total=0` или `skipped>0`; иначе `PASS` |
| `CO-04` | Визуальная верификация открытия формы | `form-1280x720-start.png`, `form-1440x900-start.png`, вкладки `-details`/`-files`, `baseline-shots` | `FAIL` если нет/0 байт обязательного `start.png`; `NOT VERIFIED` если нет живых `form-*.png`; `WARN` если нет дополнительных вкладок; иначе `PASS` |
| `CO-05` | Стабильность и эффективность конвейера | `timings.json`, кэш XML/IB, `metrics-main.json`, `metrics-history.json` | `NOT VERIFIED` если нет `timings.json`; `FAIL` при сбойных шагах вне тестов; `WARN` при просадке >20% vs baseline; иначе `PASS` |
| `CO-06` | Трассируемость артефактов | `v8_ver`, `YAxUnit`, `sha`, `run_url`, `report.html`, `metrics.json` | `PASS` при наличии базовой метаинформации запуска; `WARN` если часть полей отсутствует |

Вердикт выпуска:
- **`BLOCKED`** — любой критический `FAIL` (`CO-01..CO-05`).
- **`CONDITIONAL`** — нет `FAIL`, есть `WARN` или `NOT VERIFIED`.
- **`READY TO MERGE`** — все обязательные цели `PASS` (или оправданный `SKIP`).

## 4. Артефакты визуализации на GitHub

1. **Python stdlib SVG-борды** (0 зависимостей, без `<script>` и `<foreignObject>`), публикуются в ветку `ci-previews` вместе с PNG формы:
   - `board-scorecard.svg` (`1200×280`) — Executive Board первого экрана: вердикт, 4 KPI-колонки, executive strip.
   - `board-matrix.svg` (`1200×360`) — Матрица контролей `CO-01..CO-06` с бейджами статусов и кратким выводом аудитора.
   - `board-timeline.svg` (`1200×280`) — Waterfall шагов CI и тренд длительности (при наличии `history`).
2. **Неизменяемые ссылки через SHA коммита `ci-previews`:**
   `https://raw.githubusercontent.com/<repo>/<preview_sha>/<pr-N|main>/<file>?v=<run_id>-<attempt>`
   — исключает устаревший кэш `camo`/CDN при повторных запусках.
3. **Гарантированный показ скриншотов открытия формы:**
   - В `GITHUB_STEP_SUMMARY` **и** в sticky PR comment.
   - Сетка 2×2 **без `<details>`**:
     - Строка 1: `form-1280x720-start.png` | `form-1440x900-start.png`
     - Строка 2: `form-1440x900-details.png` | `form-1440x900-files.png`
4. **Единый источник правды:** объект `checks` в `metrics.json` питает `summary.md`, `pr-comment.md`, `report.html` и SVG-борды.

## 5. План внедрения

1. `tools/scripts/ci_report.py` — новые CLI-аргументы (`--designer-exit-file`, `--designer-log`, `--yaxunit-exit-file`, `--effective-scope`, `--run-id`), функция `evaluate_control_objectives`, генерация `board-*.svg`, переработанный `summary.md` / `pr-comment.md` и матрица контролей в `report.html`.
2. `.github/workflows/ci-1c.yml` — передача `EFFECTIVE_SCOPE`, `designer-check-*`, `yaxunit-exit.txt`, публикация `board-*.svg` + `form-*.png` в `ci-previews` с вычислением `PREVIEW_SHA`, финальный рендер `summary.md` и `pr-comment.md` без дублей.
3. `tools/tests/test_ci_report.py` — проверка контракта `CO-01..CO-06`, генерации SVG-бордов, видимой сетки скриншотов формы без `<details>` и обратной совместимости.
4. Локальная генерация демо-отчёта (`summary.md`, `report.html`, `board-*.svg`) и визуальная проверка.
