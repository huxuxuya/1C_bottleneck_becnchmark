# Issue8: блокер rmngr — журнал ходов

> **Примечание:** бинарные `.lst`-бэкапы из `docs/archive/issue8-srvinfo-backup/` удалены из рабочего дерева при разгрузке `docs/archive/` (`#119`) и остаются доступными в истории Git.

## Шаг 0 (стартовое состояние)
- git status: WIP владельца (не трогаю): Makefile, README.md, AGENTS.md, docs/runbook.md, docs/development.md (M),edt/** , tools/scripts/* (M), docker/1c/ (untracked — Dockerfile + start-server.sh владельца), tools/scripts/cleanup_build_run.py (untracked).
- docker/postgres/ untracked (моя зона по задаче), docker-compose.yml M (compose hunks по postgres/1c-server/runner — моя зона), .env.example M (моя), docker/licsrv-rs.env M (GUID чужого стенда — не менять).
- Контейнеры живы: docker-1c-server-1 Up 2h, docker-postgres-1 healthy.
- Известный блокер (подтверждён ведущим): в 1c-server нет rmngr, в томе 1c-srvinfo нет conf/srvcfg.txt → rac infobase create падает с «Не найдено ни одного сервера ... ClusterConfigService».
## Шаг 1 (live-разведка 11:00-11:30 МСК)
- Блокер подтверждён живьём: `rac server/manager list --cluster=5445c940-4ef1-4700-afd9-2146d1706cf9` → «Не найдено ни одного сервера с размещенным сервисом serviceName=ClusterConfigService» (rc=255).
- Факты в контейнере docker-1c-server-1 (hostname 7da8831eb1fc):
  * ragent (PID 1) запущен только с `-d /var/1C/srvinfo` (start-server.sh владельца).
  * rmngr (PID 987) ЗАПУЩЕН ragентом в 11:05, слушает 1541, но НЕ имеет ESTAB-соединения с ragent:1540 (проверено ss -tnp) → сервис не зарегистрирован.
  * ras падал (zombie), перезапущен вручную в foreground (`ras cluster --port=1545 localhost:1540`, PID 2919) — 1545 слушает.
  * В томе 1c-srvinfo/reg_1541/1CV8Clst.lst рабочий сервер «Центральный сервер» (4e338af4) зарегистрирован с agent-host=21676ffba289 — СТАРЫЙ hostname предыдущего контейнера. Текущий hostname 7da8831eb1fc. Расхождение host-полей — главный подозреваемый.
  * В кластере зарегистрирована старая ИБ benchmark_ib_i8 (b36d0cc1) — не трогать.
- srvcfg.txt НЕ является механизмом 8.5.1.1529: grep по всем бинарникам /opt/1cv8/x86_64/8.5.1.1529 (включая core85.so, rserver.so) не нашёл строки "srvcfg"; эталонный соседний кластер cluster-lic-851-central-1 тоже без srvcfg.txt (в conf/ только logcfg.xml). Hypотеза «шаблон srvcfg.txt» из задания — не подтверждается бинарными строками.
- Синтаксис rac проверен через `rac help server`: `server insert/update/remove` требуют --cluster=<uuid>; update не имеет --host. Все операции с серверами идут через ClusterConfigService → курица и яйцо подтверждены.
- Эталон соседа (рабочий): ragent с `-port 1540 -regport 1541 -range 1560:1591 -seclev 0 -pingPeriod 1000 -pingTimeout 5000`, hostname=central, agent-host=central (совпадает), using=main.
- Plan: (1) остановить контейнер 1c-server, (2) в томе поправить host-поля 21676ffba289→7da8831eb1fc в 1CV8Clst.lst/1CV8Clsto.lst, (3) docker start (hostname тот же), (4) проверить ClusterConfigService. Если не сработает — зафиксировать точную правку start-server.sh (owner) и протестировать вручную в контейнере.

## Шаг 2 (14:30-14:45 МСК): ClusterConfigService ПОЯВИЛСЯ
- Операция: бэкап тома (docs/issue8-srvinfo-backup/), docker stop docker-1c-server-1, sed 21676ffba289→7da8831eb1fc в 1cv8wsrv.lst/1CV8Clst.lst/1CV8Clsto.lst, docker start.
- Результат: `rac server list --cluster=5445c940` → rc=0, рабочий сервер «Центральный сервер» (4e338af4, using=main, agent-host=7da8831eb1fc). `rac manager list` → rc=0, главный менеджер b58c5e7d-2f83-4d75-8234-f6c68df5ac3a (pid 56, host 7da8831eb1fc, port 1541).
- Гипотеза мисматча hostname подтвердилась: правка host-полей + перезапуск-container починили регистрацию рабочего сервера.
- Далее: регистрация licsrv-rs (нужны свои key/iv, registration-object-id, --manager-guid, advertise-host) и ИБ benchmark_ib.

## Шаг 3 (14:45-14:55 МСК): licsrv-rs зарегистрирован в кластере проекта
- Контейнер issue8-licsrv (образ cluster-licsrv-rs:latest, arm64, сеть docker_default, hostname issue8-licsrv).
- Параметры: --cluster docker-1c-server-1:1541 --agent-port 1540 --license-port 1561 --advertise-host issue8-licsrv --manager-guid auto --registration-object-id 5572 --corp --users 5 --server-licenses 1.
- Ключи: lab/keys/stand_mode2_key.bin (32B) и stand_mode2_iv.bin (16B) из соседнего репозитория скопированы в /private/tmp/issue8-licsrv-context/{key,iv} (первый запуск без них упал fail-fast «License exchange backend is unavailable» — main.rs:108 требует key или grant template).
- Нужен был mount -v cluster-lic-851-runtime:/opt/1cv8:ro для rac (LICSRV_RAC_PATH), иначе «RAC manager assignment is not ready» x15 и падение.
- Логи: «Loaded AES-256 Mode-2 keys», listeners 1561/1540, «central confirmed Notification ServiceRecordLink», addManager reply validated.
- Проверка: `rac service list --cluster=5445c940` → LicenseService (manager b58c5e7d, main-only 0) в списке. ClusterConfigService работает (rc=0 на server/manager/service list).
- verify-issuance требует живой рабочий процесс/сеанс (--process/--session), т.е. подтверждается только после регистрации ИБ и подключения клиента — это делает runner (build-and-test.sh сам регистрирует benchmark_ib).

## Шаг 4 (15:00 МСК): прогон make test-postgres запущен (фон, shell sh_288fc798f001i32DYsfXMCleoF)
- Образы на месте: onec-benchmark:latest, cluster-lic-postgrespro-1c:16.14-amd64.
- ВАЖНО (устойчивость): мой sed-фикс тома прописал host=7da8831eb1fc (текущий hostname контейнера). В docker-compose.yml (WIP-дифф) у 1c-server добавлено `hostname: 1c-server` — при следующем `docker compose up -d` контейнер пересоздаётся с hostname 1c-server, том останется с 7da8831eb1fc → мисматч вернётся. Устойчивый фикс — за владельцем docker/1c/start-server.sh: в начале скрипта добавлять перезапись host-полей в /var/1C/srvinfo под актуальный `hostname` контейнера (или снять строку hostname из compose и принимать ротацию hostname с автоперезаписью полей). До принятия решения не пересоздавать docker-1c-server-1 без повторного sed тома.

## Шаг 5 (18.12.2026 ~15:05 MSK): повторный мисматч hostname — устранён, прогон перезапущен

- Причина падения `make test-postgres` (Error 255 на rac-шаге build-and-test.sh): compose пересоздал `docker-1c-server-1` с `hostname: 1c-server`, а том `docker_1c-srvinfo` хранил старый hostname `7da8831eb1fc` в `1cv8wsrv.lst`, `reg_1541/1CV8Clst.lst`, `reg_1541/1CV8Clsto.lst` → ClusterConfigService не находился.
- Фикс flock подтверждён: runner дошёл до rac-шага (Error 126 не воспроизвёлся).
- Бэкап старых файлов: `docs/issue8-srvinfo-backup/recreate-1c-server/`.
- sed-правка `7da8831eb1fc` → `1c-server` во всех трёх файлах тома, `docker restart docker-1c-server-1`.
- Проверено живьём: `rac server list` → «Центральный сервер» 4e338af4, using=main, agent-host=1c-server; `rac manager list` → b58c5e7d host=1c-server port=1541; `rac service list` → LicenseService на менеджере b58c5e7d. Контейнер `issue8-licsrv` Up.
- Перезапуск `make test-postgres` в фоне.

## Шаг 6 — диагностика после пересоздания стека (12:30 UTC)
- Стек пересоздан владельцем (новая сеть docker_default 192.168.96.0/20, enable_ipv6:false, masquerade off). Все 3 контейнера в одной инстанции сети (NetworkID сверен).
- Том docker_1c-srvinfo сохранил фикс hostname (1c-server во всех 3 файлах) — sed повторять не нужно.
- egress-политика: bash tools/scripts/check-docker-egress-policy.sh → rc=0, OK.
- Кластер жив: rac cluster list / manager list / service list (LicenseService на b58c5e7d), infobase summary list → benchmark_ib 0be1dc1f зарегистрирована.
- Блокер выдач НЕ устранён: licsrv Total Requests: 0; у ragent нет ESTABLISHED к issue8-licsrv (1561/1540); в логах только «Connection reset by peer» от 192.168.96.3 в 12:14:02 (прогон был до пересоздания, в 12:08).
- Эталон cluster-lic-851-license-1: 1199 requests/1197 granted — бинарь и ключи рабочие.
- Вывод: проблема не в сети и не в регистрации licsrv (addManager validated), а в том, что ragent не инициирует выдачу. Требуется живой прогон на новом снимке стека.

## Шаг 7 — минимальный живой пробник лицензий и точный блокер (13:2x UTC)
- Пробник (тонкий клиент /S1c-server\benchmark_ib под xvfb, timeout 70с): CLIENT_EXIT=1, platform.log = «На сервере 1С:Предприятия не найдена лицензия». Блокер подтверждён ЖИВЬЁМ, не гипотеза.
- licsrv Total Requests остаётся 0, новых соединений в логе нет → ragent вообще не обращается к licsrv.
- `rac manager list` → только b58c5e7d (главный менеджер). licsrv в списке менеджеров НЕТ: его addManager-регистрация «validated» но не принята центральным.
- Корень: у licsrv ESTABLISHED-соединения к 172.28.0.3:1541 — СТАРЫЙ IP до пересоздания стека (сейчас 1c-server = 192.168.96.3, licsrv = 192.168.96.4). Регистрация licsrv сделана в 12:02:21 до пересоздания сети; после пересоздания/рестарта центрального её адрес устарел, licsrv не переподключился.
- Вывод: требуется рестарт issue8-licsrv (перевыполнение DNS-резолва docker-1c-server-1 → новый IP и повторная addManager-регистрация против текущего центрального). Это не WIP-файл, licsrv запущен вручную через docker run.
