---
name: 1c-form-edt
description: Безопасное точечное редактирование дерева Form.form в 1C:EDT с сохранением id и ссылок, проверкой pagesRepresentation/showTitle, diff и валидацией через make check-fast.
---

# Навык: 1c-form-edt — безопасная работа с деревом Form.form в EDT

## Условие применения

Применять при чтении и изменении EDT-файлов `edt/benchmark/src/**/Forms/Форма/Form.form`: добавление, перестановка или скрытие элементов, проверка `<id>`, команд и ссылок. Помни: `Form.form` (EDT) и `Form.xml` (Конфигуратор) — разные форматы (см. `docs/forms/tools.md`).

## Входы

- Целевой `Form.form`, например `edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form`.
- Проверки: `make check-fast` (синтаксис BSL + XML формы + `quick-route.py`), семантика BSL — `make edt-main` / `make edt-both` (по `AGENTS.md`).
- Снимок исходников идентифицируется хешем или `git diff` (проверки числа строк исходников запрещены).

## Шаги

1. **Проверь рабочее дерево.** Убедись, что не перезаписываешь чужие незакоммиченные правки в `edt/`.
2. **Читай дерево точечно.** Извлекай имена, типы, `id`, `visible`, `title` и `pagesRepresentation` скриптом/поиском, а не читай многотысячный XML целиком.
3. **Вноси минимальную правку.**
   - Сохраняй существующие `<id>` затронутых элементов и их ссылки (`DataPath`, обработчики, `commandName`, условное оформление).
   - Для контейнера `Pages` явно проверяй `<pagesRepresentation>` (`TabsOnTop` с `<showTitle>true</showTitle>` на каждой странице **или** `None` при кастомных кнопках).
   - Если элемент ещё упоминается в BSL/тестах, предпочитай `<visible>false</visible>` полному удалению — либо синхронно чисти все ссылки в модуле и тестах.
4. **Не переформатируй несвязанные строки** — оставляй чистый `git diff`.
5. **Проверь:** `make check-fast` (exit 0); при правках BSL формы — семантическая проверка EDT по `AGENTS.md`.
6. По [маршруту проверки UI](../../../docs/runbook.md#ui-first) открой кадры Windows CI для SHA правки. Сверь содержимое каждой нужной страницы. Недостающие кадры сними через Docker на проверенной сборке. Для приёмки проверь все вкладки и переходы.

## Типичная ошибка

- Пересобрать форму целиком «чтобы стало чище» — могут потеряться `<id>`, оборваться обработчики и условное оформление.
- Править `Form.xml` Конфигуратора вместо `Form.form` в `edt/`.
- Забыть `<showTitle>true</showTitle>` или `<pagesRepresentation>TabsOnTop</pagesRepresentation>` у `Pages` и получить пустые серые корешки вкладок.
- Считать валидный XML доказательством корректной видимости элементов в клиенте 1С.
- Переносить имена тегов и структуру из `Form.xml` Конфигуратора в `Form.form` EDT без сверки с моделью `com._1c.g5.v8.dt.form.model` — `make check-fast` проверяет только синтаксис XML и **не ловит** ошибки схемы EDT.

## Разбор сбоя открытия формы в EDT (коммит `8dc3e51`)

Симптомы в EDT `2026.2.2`:
- диалог «Неконсистентные данные: Не найдена extInfo для элемента формы "МаршрутКартинкаСтатуса"» (и предупреждение CI `Illegal extension type for field type 'PictureField'`);
- конструктор формы пустой, дерево элементов обрывается на последнем элементе перед `ВкладкиПульта` (`СтатусШапки`);
- в `<workspace>/.metadata/.log` ошибка `FormItemsMapping.addTableElementItems(FormItemsMapping.java:1189)` → `BasicIndexOutOfBoundsException: index=4, size=3`.

Найденные несоответствия в `Form.form` и правильный формат EDT:

| Было (невалидно в EDT) | Надо (EDT `com._1c.g5.v8.dt.form.model`) |
|---|---|
| `<extInfo xsi:type="form:PictureFieldExtInfo">` у `PictureField` (`width`/`autoMaxWidth` снаружи) | `<extInfo xsi:type="form:ImageFieldExtInfo">` (`width`, `autoMaxWidth` внутри `extInfo`, без пустого `<valuesPicture xsi:type="core:PictureRef"/>`) |
| `<childItemsWidth>Equal</childItemsWidth>` в `UsualGroupExtInfo` | `<slaveItemsWidth>Equal</slaveItemsWidth>` (иначе EDT/компоновка игнорируют настройку) |
| `<united>` и `<throughAlign>` внутри `PageGroupExtInfo` | Удалить — у страниц в EDT этих свойств нет |
| `<horizontalAlign>` внутри `InputFieldExtInfo` | Перенести напрямую на `FormField` |
| `Table` без служебных подэлементов (было 0–4 из 6) | Всегда все 6 подэлементов с уникальными `<id>`: `autoCommandBar`, `searchStringAddition`, `viewStatusAddition`, `searchControlAddition`, `extendedTooltip`, `contextMenu` |
| Дубль `<id>` у реквизита `СтартИстория` (`9647`) | Уникальный `<id>` в пределах формы (`9857`) |

Как не повторять:
1. При добавлении нового типа элемента или `Table` копируй эталонный блок из соседнего рабочего элемента того же `Form.form` (не пиши XML по памяти из Конфигуратора).
2. После ручных правок `Form.form` с новыми `extInfo`/тегами сверяй имена классов и свойств с jar модели установленного EDT (`plugins/com._1c.g5.v8.dt.form.model_*.jar` через `javap`).
3. Если конструктор формы обрывается или пуст — сразу смотри `<workspace>/.metadata/.log` (ищи `FormMapping`, `addTableElementItems`, `LayoutProblem`), а не гадай по XML.
4. Перед коммитом структурных правок `Form.form` обновляй проект (F5) и открывай форму в конструкторе EDT.

## Проверка

- `git diff` содержит только намеренные правки; `<id>` и ссылки не сломаны.
- `make check-fast` — exit 0.
- `grep` по удалённым/переименованным элементам не находит висячих ссылок в `edt/` и `tools/`.

## Ожидаемый результат

Аккуратная точечная правка `Form.form` с чистым diff, сохранёнными ссылками и успешным `make check-fast`.
