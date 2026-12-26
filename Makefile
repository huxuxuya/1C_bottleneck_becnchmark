.PHONY: bsl-check check-fast quick-route edt-main edt-both help download-yaxunit export export-xml validate-edt export-xml-docker build-edt build-ui-client test test-local test-fast check ui ui-run docs-screenshots guest build-postgres up-postgres test-postgres ui-screenshot-cluster native-core native-test native-linux-i386 native-linux-x86_64 native-linux-arm64 native-windows-i386 native-windows-x86_64 native-macos-x86_64 native-macos-arm64 native-package down clean clean-runs clean-run

# Единственный проектный кластер: одна Compose-сеть и один PostgreSQL.
# Не задавайте уникальный project name для тестовых запусков.
COMPOSE := docker compose -f docker/docker-compose.yml

help:
	@echo "Универсальные команды (ENV=local по умолчанию, либо ENV=docker):"
	@echo "  make export [ENV=...]   - Экспортировать edt/ -> build/exports/xml/"
	@echo "  make check [ENV=...]    - Статика: синтаксис BSL + XML формы + Python-тесты"
	@echo "  make test [ENV=...]     - Полный прогон YAxUnit с нуля (local=файловая, docker=PostgreSQL)"
	@echo "  make test-fast [ENV=...] [UPDATE=none|tests|cf|all] [MODULE=...] - Быстрый прогон YAxUnit"
	@echo "  make ui [ENV=...]       - Снять скриншот стартовой формы (local=macOS, docker=Xvfb)"
	@echo "  make ui-run [ENV=...]   - Снять скриншоты формы до и после запуска теста"
	@echo "  make docs-screenshots [ENV=docker|local] - Снять все вкладки и обновить README.md"
	@echo "  make guest [ENV=...] [PROFILE=safe|check|guest06|guest13] - Гостевые сценарии"
	@echo ""
	@echo "Детальные команды:"
	@echo "  make bsl-check          - Быстрый синтаксис всех модулей BSL (JDK 21+, BSL LS)"
	@echo "  make check-fast         - Синтаксис BSL и XML формы без EDT"
	@echo "  make quick-route        - XML формы и сверка со снимком EDT без запуска 1С"
	@echo "  make edt-watch          - держать EDT для серии правок BSL в отдельном терминале"
	@echo "  make edt-warm           - проверить текущие BSL через работающий EDT"
	@echo "  make edt-warm-stop      - завершить сессию edt-watch"
	@echo "  make edt-start          - фоновая проверка основной конфигурации, этап через make edt-status"
	@echo "  make edt-main           - EDT основной конфигурации с кэшем"
	@echo "  make edt-both           - EDT обоих проектов с кэшем без библиотеки YAxUnit"
	@echo "  make download-yaxunit   - Скачать YAxUnit.cfe в build/cache/deps/"
	@echo "  make ui-export          - изолированный экспорт только основной конфигурации для UI"
	@echo "  make export-xml         - Экспортировать edt/ -> build/exports/xml/ локальной 1cedtcli/ring"
	@echo "  make export-xml-docker  - Экспортировать edt/ -> build/exports/xml/ в Docker-контейнере EDT"
	@echo "  make validate-edt       - Прогнать EDT validate по edt/ в свежий workspace, TSV в build/"
	@echo "  make build-edt          - Собрать Docker-образ 1C:EDT CLI"
	@echo "  make build-ui-client    - Собрать ARM64-образ UI-клиента из готовой клиентской базы"
	@echo "  make test-local         - Создать файловую ИБ и прогнать тесты локальной платформой 1С с лицензией разработчика"
	@echo "  make test-fast          - Быстро прогнать выбранные YAxUnit-модули на существующей файловой ИБ"
	@echo "  make build-postgres     - Собрать Docker-образы для профиля postgres"
	@echo "  make up-postgres        - Поднять PostgreSQL и Сервер 1С в фоне"
	@echo "  make test-postgres      - Создать серверную ИБ и прогнать YAxUnit (нужен Rust LicenseService в кластере)"
	@echo "  make ui-screenshot-cluster - Снять форму через /S с проектного кластера и benchmark_ib"
	@echo "  make native-core        - Собрать переносимое C++ ядро и CLI в Docker"
	@echo "  make native-test        - Собрать и выполнить тесты всех нативных CPU-проб на текущей ОС"
	@echo "  make native-linux-*     - Собрать Native API под Linux (нужен SDK 1С)"
	@echo "  make native-windows-*   - Кросс-собрать Native API под Windows (нужен SDK 1С)"
	@echo "  make native-macos-x86_64 - Собрать Native API под macOS x86_64 (нужны Xcode и SDK 1С)"
	@echo "  make native-macos-arm64 - Собрать Native API под macOS ARM64 (нужны Xcode и SDK 1С)"
	@echo "  make native-package NATIVE_TARGETS=... - Упаковать готовые варианты в ZIP для 1С"
	@echo "  make down               - Остановить контейнеры"
	@echo "  make clean              - Удалить артефакты сборки в build/"
	@echo "  make clean-runs         - Удалить одноразовые артефакты прогонов (build/runs), сохранив data/ и cache/"
	@echo "  make clean-run RUN_DIR=build/<run> [APPLY=1] [ALLOW_FAILED=1] - убрать ИБ/снимок одного прогона, сохранить отчёты"

bsl-check:
	@python3 -B tools/scripts/bsl_syntax.py

check-fast: bsl-check quick-route

quick-route:
	@python3 -B tools/scripts/quick-route.py

.PHONY: edt-watch edt-warm edt-warm-stop
edt-watch:
	@bash tools/scripts/validate-edt.sh --watch

edt-warm:
	@python3 -Bu tools/scripts/edt_warm.py check "$${WORKSPACE:-$$PWD}"

edt-warm-stop:
	@python3 -Bu tools/scripts/edt_warm.py stop "$${WORKSPACE:-$$PWD}"

.PHONY: edt-start edt-status
edt-start:
	@python3 -B tools/scripts/edt_task.py start

edt-status:
	@python3 -B tools/scripts/edt_task.py status

edt-main:
	@./tools/scripts/validate-edt.sh --main

edt-both:
	@./tools/scripts/validate-edt.sh --both

download-yaxunit:
	@./tools/scripts/download-yaxunit.sh

.PHONY: ui-export
ui-export:
	@bash tools/scripts/export-edt-to-xml.sh --ui-cf

export-xml:
	@./tools/scripts/export-edt-to-xml.sh

validate-edt:
	@./tools/scripts/validate-edt.sh

build-edt:
	$(COMPOSE) --profile edt-export build

export-xml-docker:
	$(COMPOSE) --profile edt-export run --rm edt-export

build-ui-client:
	docker build --platform "$${UI_CLIENT_PLATFORM:-linux/arm64}" \
		--build-arg BASE_IMAGE="$${UI_CLIENT_BASE_IMAGE:-cluster-lic-client:8.5.1.1529-arm64}" \
		-f docker/1c-ui-client/Dockerfile \
		-t "$${UI_CLIENT_IMAGE:-onec-benchmark-ui-client:8.5.1.1529-arm64}" .

test:
ifeq ($(ENV),docker)
	$(MAKE) test-postgres
else
	$(MAKE) test-local
endif
ifeq ($(DOCS),1)
	$(MAKE) docs-screenshots ENV=$(or $(ENV),local)
endif

export:
ifeq ($(ENV),docker)
	$(MAKE) export-xml-docker
else
	$(MAKE) export-xml
endif

check:
ifeq ($(ENV),docker)
	$(COMPOSE) --profile postgres run --rm --no-deps runner-postgres \
		-lc 'python3 -B tools/scripts/quick-route.py && mods=$$(for f in tools/tests/test_*.py; do [ "$$f" = "tools/tests/test_edt_warm.py" ] && continue; basename "$$f" .py; done) && PYTHONPATH=tools/tests python3 -B -m unittest $$mods'
else
	$(MAKE) check-fast
	python3 -B -m unittest discover -s tools/tests
endif

ui:
ifeq ($(ENV),docker)
	$(MAKE) ui-screenshot-cluster
else
	WORKSPACE="$(CURDIR)" ./tools/scripts/capture-ui-local-macos.sh
endif

ui-run:
ifeq ($(ENV),docker)
	$(MAKE) ui-screenshot-cluster SCREENSHOT_ARGS="--run-benchmark --run-wait 12"
else
	WORKSPACE="$(CURDIR)" ./tools/scripts/capture-ui-local-macos.sh --run-benchmark --run-wait 12
endif

docs-screenshots:
ifeq ($(ENV),local)
	WORKSPACE="$(CURDIR)" ./tools/scripts/capture-ui-local-macos.sh --run-benchmark --run-wait 12
	python3 tools/scripts/update-readme-screenshots.py "$(CURDIR)/build/ui/local"
else
	@set -euo pipefail; \
	mkdir -p "$(CURDIR)/build/ui/route-ui"; \
	tabs_dir=$$(mktemp -d "$(CURDIR)/build/ui/route-ui/docs-tabs.XXXXXXXX"); \
	run_dir=$$(mktemp -d "$(CURDIR)/build/ui/route-ui/docs-run.XXXXXXXX"); \
	rmdir "$$tabs_dir" "$$run_dir"; \
	SCREENSHOTS_DIR="$$tabs_dir" SCREENSHOT_ARGS="--wait 90 --capture-tabs" $(MAKE) ui-screenshot-cluster; \
	SCREENSHOTS_DIR="$$run_dir" SCREENSHOT_ARGS="--wait 90 --run-benchmark --run-wait 12" $(MAKE) ui-screenshot-cluster; \
	python3 tools/scripts/update-readme-screenshots.py "$$tabs_dir" "$$run_dir"
endif

guest:
ifeq ($(ENV),docker)
	bash tools/scripts/run-cs-guest.sh $(or $(PROFILE),safe) benchmark_ib
else
	WORKSPACE="$(CURDIR)" UPDATE=none MODULES=Тест_Гость01_ПаспортСреды,Тест_Гость02_Статистика,Тест_Гость03_Правила ./tools/scripts/run-yaxunit-fast.sh
endif

test-local: download-yaxunit
	WORKSPACE="$(CURDIR)" IB_DIR="$(CURDIR)/build/runs/ib-local-test" ./tools/scripts/build-and-test.sh --mode ibcmd

test-fast:
ifeq ($(ENV),docker)
	$(COMPOSE) --profile postgres run --rm \
		-e MODE=postgres -e UPDATE=$(or $(UPDATE),tests) -e MODULE=$(MODULE) -e MODULES=$(MODULES) \
		runner-postgres /workspace/tools/scripts/run-yaxunit-fast.sh
else
	WORKSPACE="$(CURDIR)" ./tools/scripts/run-yaxunit-fast.sh
endif

build-postgres:
	$(COMPOSE) --profile postgres build

up-postgres:
	$(COMPOSE) --profile postgres up -d postgres 1c-server

test-postgres: download-yaxunit
	$(COMPOSE) --profile postgres run --rm runner-postgres

ui-screenshot-cluster:
	@set -euo pipefail; \
	image="$${UI_CLIENT_IMAGE:-onec-benchmark-ui-client:8.5.1.1529-arm64}"; \
	run_dir="$${SCREENSHOTS_DIR:-}"; \
	if [ -z "$$run_dir" ]; then \
		mkdir -p "$(CURDIR)/build/ui/route-ui"; \
		run_dir=$$(mktemp -d "$(CURDIR)/build/ui/route-ui/client-smoke.XXXXXXXX"); \
	else \
		test ! -e "$$run_dir" || { echo "SCREENSHOTS_DIR уже существует; укажите новый каталог" >&2; exit 2; }; \
		mkdir -p "$$run_dir"; \
	fi; \
	run_dir=$$(cd "$$run_dir" && pwd); chmod 0777 "$$run_dir"; \
	echo "UI_RUN=$$run_dir"; \
	docker run --rm --platform "$${UI_CLIENT_PLATFORM:-linux/arm64}" \
		--network docker_default \
		--user "$${UI_CLIENT_USER:-onec}" \
		-v "$(CURDIR):/workspace:ro" \
		-v "$$run_dir:/screenshots" \
		-w /workspace \
		-e WORKSPACE=/workspace \
		-e SCREENSHOTS_DIR=/screenshots \
		-e SCREEN_RES=$${SCREEN_RES:-1440x900x24} \
		-e CLIENT_BIN=$${CLIENT_BIN:-/opt/1cv8/arm64/8.5.1.1529/1cv8c} \
		-e ONEC_SERVER_HOST=1c-server \
		-e ONEC_IB_NAME=benchmark_ib \
		-e PG_HOST=postgres \
		-e PG_PORT=5432 \
		-e PG_USER=$${PG_USER:-postgres} \
		-e PG_PASSWORD=$${PG_PASSWORD:-postgres} \
		-e PG_DB_NAME=benchmark_ib \
		-e RESULT_TABLE=$${RESULT_TABLE:-} \
		-e PROGRESS_SHOT_AFTER_CLICK_SEC=$${PROGRESS_SHOT_AFTER_CLICK_SEC:-} \
		-e PROGRESS_SHOT_MAX_FRAMES=$${PROGRESS_SHOT_MAX_FRAMES:-} \
		-e STOP_START_TIMEOUT_SEC=$${STOP_START_TIMEOUT_SEC:-} \
		-e STOP_BTN_X=$${STOP_BTN_X:-} \
		-e STOP_BTN_Y=$${STOP_BTN_Y:-} \
		-e DIAG_BTN_X=$${DIAG_BTN_X:-} \
		-e DIAG_BTN_Y=$${DIAG_BTN_Y:-} \
		-e PRIMARY_BTN_X=$${PRIMARY_BTN_X:-} \
		-e PRIMARY_BTN_Y=$${PRIMARY_BTN_Y:-} \
		-e PRIMARY_ACTION_WAIT_SEC=$${PRIMARY_ACTION_WAIT_SEC:-} \
		-e DEBUG_TAB_Y=$${DEBUG_TAB_Y:-} \
		-e TAB_START_X=$${TAB_START_X:-} \
		-e TAB_START_Y=$${TAB_START_Y:-} \
		-e TAB_FILES_X=$${TAB_FILES_X:-} \
		-e TAB_FILES_Y=$${TAB_FILES_Y:-} \
		-e TAB_COMPARE_X=$${TAB_COMPARE_X:-} \
		-e TAB_COMPARE_Y=$${TAB_COMPARE_Y:-} \
		-v "$(CURDIR)/docker/techlog/logcfg.xml:/opt/1cv8/conf/logcfg.xml:ro" \
		"$$image" \
		/workspace/tools/scripts/capture-ui-screenshots.sh --mode postgres --wait "$${UI_WAIT:-25}" --no-initial-scroll $(SCREENSHOT_ARGS)

native-core:
	@./native/cpu-frequency/scripts/build-native.sh core

native-test:
	cmake -S native/cpu-frequency -B build/native/test -DBUILD_NATIVEAPI_COMPONENT=OFF -DBUILD_BENCHMARK_CLI=ON -DBUILD_TESTING=ON -DCMAKE_BUILD_TYPE=Release
	cmake --build build/native/test --config Release
	ctest --test-dir build/native/test --output-on-failure
	python3 native/cpu-frequency/tests/validate_diagnostics_json.py build/native/test/cpu-frequency
	python3 native/cpu-frequency/tests/validate_system_info_json.py build/native/test/cpu-frequency
	python3 native/cpu-frequency/tests/validate_process_info_json.py build/native/test/cpu_frequency_process_info_json

native-linux-i386:
	@./native/cpu-frequency/scripts/build-native.sh linux-i386

native-linux-x86_64:
	@./native/cpu-frequency/scripts/build-native.sh linux-x86_64

native-linux-arm64:
	@./native/cpu-frequency/scripts/build-native.sh linux-arm64

native-windows-i386:
	@./native/cpu-frequency/scripts/build-native.sh windows-i386

native-windows-x86_64:
	@./native/cpu-frequency/scripts/build-native.sh windows-x86_64

native-macos-x86_64:
	@./native/cpu-frequency/scripts/build-native.sh macos-x86_64

native-macos-arm64:
	@./native/cpu-frequency/scripts/build-native.sh macos-arm64

native-package:
	python3 native/cpu-frequency/package_component.py --root "$(CURDIR)" $(foreach target,$(NATIVE_TARGETS),--target $(target))

down:
	$(COMPOSE) --profile edt-export --profile postgres down

clean:
	rm -rf build/runs build/exports/xml build/edt/edt-workspace build/edt/edt-workspace-* build/ui/screenshots build/ui/docker-shots build/ui/route-ui build/native/test

# Удаляет только одноразовые артефакты прогонов (build/runs): отчёты, techlog,
# временные ИБ. Постоянные данные (build/data) и кэш (build/cache) не трогает.
clean-runs:
	rm -rf build/runs

# Preview only by default. Reports are retained; failed-run IBs need an explicit override.
clean-run:
	@test -n "$(RUN_DIR)" || { echo "Укажите RUN_DIR=build/<каталог-прогона>" >&2; exit 2; }
	python3 tools/scripts/cleanup_build_run.py "$(RUN_DIR)" $(if $(filter 1,$(APPLY)),--apply,) $(if $(filter 1,$(ALLOW_FAILED)),--allow-failed,)
