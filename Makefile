.PHONY: bsl-check check-fast quick-route edt-main edt-both help download-yaxunit export-xml validate-edt export-xml-docker build-edt build-ibcmd test-ibcmd test-local build-postgres up-postgres test-postgres ui-screenshot ui-screenshot-run ui-screenshot-cluster form-preview form-preview-core-fetch native-core native-test native-linux-i386 native-linux-x86_64 native-linux-arm64 native-windows-i386 native-windows-x86_64 native-macos-x86_64 native-macos-arm64 native-package down clean

COMPOSE := docker compose -f docker/docker-compose.yml

help:
	@echo "Доступные команды:"
	@echo "  make bsl-check          - Быстрый синтаксис всех модулей BSL (JDK 21+, BSL LS)"
	@echo "  make check-fast         - Синтаксис BSL и контракты маршрута без EDT"
	@echo "  make quick-route        - XML формы и Python-тесты маршрута без запуска 1С"
	@echo "  make edt-watch          - держать EDT для серии правок BSL в отдельном терминале"
	@echo "  make edt-warm           - проверить текущие BSL через работающий EDT"
	@echo "  make edt-warm-stop      - завершить сессию edt-watch"
	@echo "  make edt-start          - фоновая проверка основной конфигурации, этап через make edt-status"
	@echo "  make edt-main           - EDT основной конфигурации с кэшем"
	@echo "  make edt-both           - EDT обоих проектов с кэшем без библиотеки YAxUnit"
	@echo "  make download-yaxunit   - Скачать YAxUnit.cfe в build/deps/"
	@echo "  make ui-export          - изолированный экспорт только основной конфигурации для UI"
	@echo "  make export-xml         - Экспортировать edt/ -> build/xml/ локальной 1cedtcli/ring"
	@echo "  make export-xml-docker  - Экспортировать edt/ -> build/xml/ в Docker-контейнере EDT"
	@echo "  make validate-edt       - Прогнать EDT validate по edt/ в свежий workspace, TSV в build/"
	@echo "  make build-edt          - Собрать Docker-образ 1C:EDT CLI"
	@echo "  make build-ibcmd        - Собрать Docker-образ для профиля ibcmd"
	@echo "  make test-ibcmd         - Создать файловую ИБ через ibcmd и прогнать тесты YAxUnit"
	@echo "  make test-local         - Собрать отдельную локальную ИБ и прогнать тесты через установленную платформу 1С"
	@echo "  make build-postgres     - Собрать Docker-образы для профиля postgres"
	@echo "  make up-postgres        - Поднять PostgreSQL и Сервер 1С в фоне"
	@echo "  make test-postgres      - Создать ИБ в PostgreSQL и прогнать тесты YAxUnit"
	@echo "  make ui-screenshot         - Запустить 1С в Docker (Xvfb) и снять скриншот формы"
	@echo "  make ui-screenshot-run     - Снять скриншоты формы до и после запуска теста"
	@echo "  make ui-screenshot-cluster - Снять скриншот с кластера PostgreSQL (cluster-lic-851-net)"
	@echo "  make form-preview          - Автономное превью Form.form в Chromium с PNG и отчётами геометрии"
	@echo "  make form-preview-core-fetch - Восстановить pinned-ядро BslEdit из GitHub по commit"
	@echo "  make native-core        - Собрать переносимое C++ ядро и CLI в Docker"
	@echo "  make native-test        - Собрать и выполнить тесты всех нативных CPU-проб на текущей ОС"
	@echo "  make native-linux-*     - Собрать Native API под Linux (нужен SDK 1С)"
	@echo "  make native-windows-*   - Кросс-собрать Native API под Windows (нужен SDK 1С)"
	@echo "  make native-macos-x86_64 - Собрать Native API под macOS x86_64 (нужны Xcode и SDK 1С)"
	@echo "  make native-macos-arm64 - Собрать Native API под macOS ARM64 (нужны Xcode и SDK 1С)"
	@echo "  make native-package NATIVE_TARGETS=... - Упаковать готовые варианты в ZIP для 1С"
	@echo "  make down               - Остановить контейнеры"
	@echo "  make clean              - Удалить артефакты сборки в build/"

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

build-ibcmd:
	$(COMPOSE) --profile ibcmd build

test-ibcmd: download-yaxunit
	$(COMPOSE) --profile ibcmd run --rm runner-ibcmd

test-local: download-yaxunit
	WORKSPACE="$(CURDIR)" IB_DIR="$(CURDIR)/build/ib-local-test" ./tools/scripts/build-and-test.sh --mode ibcmd

build-postgres:
	$(COMPOSE) --profile postgres build

up-postgres:
	$(COMPOSE) --profile postgres up -d postgres 1c-server

test-postgres: download-yaxunit
	$(COMPOSE) --profile postgres run --rm runner-postgres

ui-screenshot:
	$(COMPOSE) --profile ibcmd run --rm runner-ibcmd /workspace/tools/scripts/capture-ui-screenshots.sh --mode ibcmd $(SCREENSHOT_ARGS)

ui-screenshot-run:
	$(COMPOSE) --profile ibcmd run --rm runner-ibcmd /workspace/tools/scripts/capture-ui-screenshots.sh --mode ibcmd --run-benchmark $(SCREENSHOT_ARGS)

ui-screenshot-cluster:
	DOCKER_PLATFORM=$${DOCKER_PLATFORM:-linux/arm64} docker run --rm \
		--network $${CLUSTER_NETWORK:-cluster-lic-851-net} \
		--user onec \
		-v "$(CURDIR):/workspace" \
		-w /workspace \
		-e WORKSPACE=/workspace \
		-e SCREEN_RES=$${SCREEN_RES:-1440x900x24} \
		-e ONEC_SERVER_HOST=$${ONEC_SERVER_HOST:-cluster-lic-851-central-1} \
		-e ONEC_IB_NAME=$${ONEC_IB_NAME:-Bench086} \
		-e PROGRESS_SHOT_AFTER_CLICK_SEC=$${PROGRESS_SHOT_AFTER_CLICK_SEC:-} \
		-e PROGRESS_SHOT_MAX_FRAMES=$${PROGRESS_SHOT_MAX_FRAMES:-} \
		-e STOP_START_TIMEOUT_SEC=$${STOP_START_TIMEOUT_SEC:-} \
		-e STOP_BTN_X=$${STOP_BTN_X:-} \
		-e STOP_BTN_Y=$${STOP_BTN_Y:-} \
		-e PRIMARY_BTN_X=$${PRIMARY_BTN_X:-} \
		-e PRIMARY_BTN_Y=$${PRIMARY_BTN_Y:-} \
		-e PRIMARY_ACTION_WAIT_SEC=$${PRIMARY_ACTION_WAIT_SEC:-} \
		-v "$(CURDIR)/docker/techlog/logcfg.xml:/opt/1cv8/conf/logcfg.xml:ro" \
		$${ONEC_IBCMD_IMAGE:-onec-benchmark-ibcmd:latest} \
		/workspace/tools/scripts/capture-ui-screenshots.sh --mode postgres --wait 25 $(SCREENSHOT_ARGS)

form-preview:
	@python3 -B tools/scripts/form_preview.py

form-preview-core-fetch:
	@python3 -B tools/scripts/fetch_form_preview_core.py

native-core:
	@./native/scripts/build-native.sh core

native-test:
	cmake -S native/cpu-frequency -B build/native/test -DBUILD_NATIVEAPI_COMPONENT=OFF -DBUILD_BENCHMARK_CLI=ON -DBUILD_TESTING=ON -DCMAKE_BUILD_TYPE=Release
	cmake --build build/native/test --config Release
	ctest --test-dir build/native/test --output-on-failure
	python3 native/cpu-frequency/tests/validate_diagnostics_json.py build/native/test/cpu-frequency
	python3 native/cpu-frequency/tests/validate_system_info_json.py build/native/test/cpu-frequency
	python3 native/cpu-frequency/tests/validate_process_info_json.py build/native/test/cpu_frequency_process_info_json

native-linux-i386:
	@./native/scripts/build-native.sh linux-i386

native-linux-x86_64:
	@./native/scripts/build-native.sh linux-x86_64

native-linux-arm64:
	@./native/scripts/build-native.sh linux-arm64

native-windows-i386:
	@./native/scripts/build-native.sh windows-i386

native-windows-x86_64:
	@./native/scripts/build-native.sh windows-x86_64

native-macos-x86_64:
	@./native/scripts/build-native.sh macos-x86_64

native-macos-arm64:
	@./native/scripts/build-native.sh macos-arm64

native-package:
	python3 native/cpu-frequency/package_component.py --root "$(CURDIR)" $(foreach target,$(NATIVE_TARGETS),--target $(target))

down:
	$(COMPOSE) --profile edt-export --profile ibcmd --profile postgres down

clean:
	rm -rf build/ib build/xml build/edt-workspace build/edt-workspace-* build/reports build/reports-* build/techlog build/native-*-run.* build/rls083-run.* build/ib-local-test build/screenshots build/docker-shots build/native/test
