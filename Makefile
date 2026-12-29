.PHONY: help bsl-check check-fast quick-route \
	edt-watch edt-warm edt-warm-stop edt-start edt-status edt-main edt-both ui-export export-xml validate-edt \
	download-yaxunit export export-xml-docker build-edt build-ui-client \
	test test-local test-fast check ui ui-run docs-screenshots guest \
	build-postgres up-postgres test-postgres ui-screenshot-cluster \
	native-core native-test native-package down clean clean-runs clean-run

# Единственный проектный кластер: одна Compose-сеть и один PostgreSQL.
COMPOSE := docker compose -f docker/docker-compose.yml
EDT := python3 -Bu tools/scripts/edt.py
NATIVE_ARCHES := linux-i386 linux-x86_64 linux-arm64 windows-i386 windows-x86_64 macos-x86_64 macos-arm64
.PHONY: $(addprefix native-,$(NATIVE_ARCHES))

help:
	@echo "Универсальные команды (ENV=local по умолчанию, либо ENV=docker):"
	@echo "  make check [ENV=...]             - Статика: синтаксис BSL + XML формы"
	@echo "  make export [ENV=...]            - Экспортировать edt/ -> build/exports/xml/"
	@echo "  make test [ENV=...]              - Полный прогон YAxUnit (local=файловая, docker=PostgreSQL)"
	@echo "  make test-fast [ENV=...] [UPDATE=none|tests|cf|all] [MODULE=...]"
	@echo "  make ui / ui-run / docs-screenshots [ENV=...]"
	@echo "  make guest [ENV=...] [PROFILE=safe|check|guest06|guest13]"
	@echo ""
	@echo "EDT / Статика: bsl-check, check-fast, quick-route, edt-main, edt-both, validate-edt,"
	@echo "               edt-start, edt-status, edt-watch, edt-warm, edt-warm-stop, ui-export, export-xml"
	@echo "Docker / ИБ:   download-yaxunit, build-edt, export-xml-docker, build-ui-client,"
	@echo "               build-postgres, up-postgres, test-local, test-postgres, ui-screenshot-cluster, down"
	@echo "Native API:    native-core, native-test, native-<arch>, native-package"
	@echo "Очистка:       clean, clean-runs, clean-run RUN_DIR=build/<run> [APPLY=1] [ALLOW_FAILED=1]"

bsl-check:
	@python3 -B tools/scripts/bsl_syntax.py

check-fast: bsl-check quick-route

quick-route:
	@python3 -B tools/scripts/quick-route.py

edt-watch:
	@$(EDT) watch
edt-warm:
	@$(EDT) warm
edt-warm-stop:
	@$(EDT) stop
edt-start:
	@$(EDT) start
edt-status:
	@$(EDT) status
edt-main:
	@$(EDT) main
edt-both:
	@$(EDT) both
ui-export:
	@$(EDT) export --ui-cf
export-xml:
	@$(EDT) export
validate-edt:
	@$(EDT) validate

download-yaxunit:
	@./tools/scripts/download-yaxunit.sh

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
	$(MAKE) $(if $(filter docker,$(ENV)),test-postgres,test-local)
ifeq ($(DOCS),1)
	$(MAKE) docs-screenshots ENV=$(or $(ENV),local)
endif

export:
	$(MAKE) $(if $(filter docker,$(ENV)),export-xml-docker,export-xml)

check:
ifeq ($(ENV),docker)
	$(COMPOSE) --profile postgres run --rm --no-deps runner-postgres -lc 'python3 -B tools/scripts/quick-route.py'
else
	$(MAKE) check-fast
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

UI_PASS_ENV := RESULT_TABLE PROGRESS_SHOT_AFTER_CLICK_SEC PROGRESS_SHOT_MAX_FRAMES \
	STOP_START_TIMEOUT_SEC STOP_BTN_X STOP_BTN_Y DIAG_BTN_X DIAG_BTN_Y \
	PRIMARY_BTN_X PRIMARY_BTN_Y PRIMARY_ACTION_WAIT_SEC DEBUG_TAB_Y \
	TAB_START_X TAB_START_Y TAB_FILES_X TAB_FILES_Y TAB_COMPARE_X TAB_COMPARE_Y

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
		--network docker_default --user "$${UI_CLIENT_USER:-onec}" \
		-v "$(CURDIR):/workspace:ro" -v "$$run_dir:/screenshots" \
		-v "$(CURDIR)/docker/techlog/logcfg.xml:/opt/1cv8/conf/logcfg.xml:ro" \
		-w /workspace -e WORKSPACE=/workspace -e SCREENSHOTS_DIR=/screenshots \
		-e SCREEN_RES=$${SCREEN_RES:-1440x900x24} \
		-e CLIENT_BIN=$${CLIENT_BIN:-/opt/1cv8/arm64/8.5.1.1529/1cv8c} \
		-e ONEC_SERVER_HOST=1c-server -e ONEC_IB_NAME=benchmark_ib \
		-e PG_HOST=postgres -e PG_PORT=5432 -e PG_DB_NAME=benchmark_ib \
		-e PG_USER=$${PG_USER:-postgres} -e PG_PASSWORD=$${PG_PASSWORD:-postgres} \
		$(foreach v,$(UI_PASS_ENV),-e $(v)=$${$(v):-}) \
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

$(addprefix native-,$(NATIVE_ARCHES)): native-%:
	@./native/cpu-frequency/scripts/build-native.sh $*

native-package:
	python3 native/cpu-frequency/package_component.py --root "$(CURDIR)" $(foreach target,$(NATIVE_TARGETS),--target $(target))

down:
	$(COMPOSE) --profile edt-export --profile postgres down

clean:
	rm -rf build/runs build/exports/xml build/edt/edt-workspace build/edt/edt-workspace-* build/ui/screenshots build/ui/docker-shots build/ui/route-ui build/native/test

clean-runs:
	rm -rf build/runs

clean-run:
	@test -n "$(RUN_DIR)" || { echo "Укажите RUN_DIR=build/<каталог-прогона>" >&2; exit 2; }
	python3 tools/scripts/cleanup_build_run.py "$(RUN_DIR)" $(if $(filter 1,$(APPLY)),--apply,) $(if $(filter 1,$(ALLOW_FAILED)),--allow-failed,)
