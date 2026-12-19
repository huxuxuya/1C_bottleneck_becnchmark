# SonarQube для 1C (BSL + EDT)

Изолированный стек **SonarQube Community Build 25.12** в Docker (не трогает основной кластер 1С из `docker/docker-compose.yml`):
- `mc1arke/sonarqube-with-community-branch-plugin:25.12.0.117093-community` — анализ веток и PR-декорация.
- `sonar-bsl-plugin-community` `v1.20.0` — поддержка 1С/BSL и импорт отчётов BSL Language Server.
- `postgres:16-alpine` — база данных SonarQube.

## 1. Запуск

```bash
cp docker/sonarqube/.env.example docker/sonarqube/.env
# При необходимости поменяйте SONAR_PG_PASSWORD в docker/sonarqube/.env

docker compose -f docker/sonarqube/docker-compose.yml up -d --build
```

Первый старт занимает 1–2 минуты. UI: `http://127.0.0.1:9000` (логин/пароль по умолчанию: `admin` / `admin`, сразу попросит сменить).

После входа:
1. Создайте проект с ключом `1c_bottleneck_benchmark` (локально / Manually).
2. Сгенерируйте токен (`My Account → Security → Tokens`).
3. Добавьте в GitHub Secrets репозитория:
   - `SONAR_HOST_URL` (например, `http://127.0.0.1:9000` для self-hosted раннера на этой же машине)
   - `SONAR_TOKEN`

## 2. Конвертация EDT TSV (опционально)

Чтобы увидеть в SonarQube замечания из `edt-validate-*.tsv` (которые уже генерирует `.github/workflows/ci-1c.yml`):

```bash
python3 tools/scripts/edt_tsv_to_sonar.py \
  build/ci-artifacts/edt-validate-benchmark.tsv \
  build/ci-artifacts/edt-validate-BenchmarkTests.tsv \
  -o build/sonar/edt-issues.json
```

Если файл `build/sonar/edt-issues.json` ещё не создан, временно закомментируйте `sonar.externalIssuesReportPaths` в `sonar-project.properties`.

## 3. Прогон анализа

1. Сгенерируйте отчёт BSL Language Server (использует `.bsl-language-server.json` из корня):
   ```bash
   bsl-language-server -a -s edt/benchmark/src -o build/sonar -r json
   ```
2. Запустите `sonar-scanner` (локально или через Docker):
   ```bash
   sonar-scanner \
     -Dsonar.host.url=http://127.0.0.1:9000 \
     -Dsonar.token="$SONAR_TOKEN"
   ```

Для анализа PR/ветки добавьте:
```bash
-Dsonar.branch.name=<branch>
# либо для Pull Request:
-Dsonar.pullrequest.key=<pr_number> \
-Dsonar.pullrequest.branch=<head_branch> \
-Dsonar.pullrequest.base=main
```

## 4. Остановка

```bash
docker compose -f docker/sonarqube/docker-compose.yml down
```

Данные сохраняются в Docker volumes (`sonarqube_db`, `sonarqube_data`, `sonarqube_extensions`, `sonarqube_logs`).
