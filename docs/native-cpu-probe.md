# Нативные CPU-диагностики через Native API

[Главная](../README.md) · [Каталог проверок](probes.md) · [Runbook](runbook.md) · [process-info](../native/cpu-frequency/process-info.md)

## Что делает компонента

`CpuFrequencyProbe` — библиотека Native API на C++ для диагностики в процессе 1С и сбора доступных сведений об ОС. Предоставляет три метода объекта `AddIn.CpuFrequencyProbe.CpuProbe`:

- `Measure(BlocksPerSample, Warmups, Samples)` (`Измерить`) — оценка эквивалентной частоты CPU (при положительном первом аргументе) либо 20 CPU/память/NUMA-диагностик (`-2` … `-11`, `-14`, `-15`, `-18` … `-25`, а `-1` запускает весь комплект).
- `GetSystemInfo()` (`ПолучитьИнформациюОСистеме`) — JSON schema v1 с ОС, ядром, платой/BIOS, CPU (ядра, сокеты, NUMA, частоты, лимиты cgroup / Job Object), памятью (объём, лимиты, SMBIOS DIMM), виртуализацией/гипервизором, схемой электропитания/`cpufreq`/`tuned`, диском рабочего каталога и статусом Windows Defender (`null`, если ОС не раскрывает поле без прав администратора).
- `GetProcessInfo(includeMemory=False)` (`ПолучитьИнформациюОПроцессе`) — JSON schema v1 с PID, именем узла, временем старта/возрастом и (опционально) RSS/private/physical-footprint текущего процесса 1С.

Результаты — диагностики исполнения конкретного процесса. Недоступные платформенные источники (cgroup, SMT, NUMA, Linux steal, `MADV_PAGEOUT`) возвращаются как `available=false` / `null`, а не подменяются догадкой.

## Пробы и основные метрики (`Measure(-1)`)

| ID | Код Native API | Измерение | Основная метрика | ОС / ограничение |
|---|---|---|---|---|
| 002 | `CPU_002_INDEPENDENT_INSTRUCTIONS` | Throughput 1/2/4/8 независимых цепочек | `fourChainOpsPerSecond`, ops/s | Все ОС; без аппаратных PMU IPC |
| 003 | `CPU_003_WAKE_LATENCY` | Опоздание потока после `sleep_until` | `p95WakeLatenessNs`, нс | Все ОС; таймер и планировщик вместе |
| 004 | `CPU_004_READY_QUEUE` | Контрольная работа под конкуренцией потоков | `p95ControlResponseNs`, нс | Все ОС; системная run queue не читается |
| 005 | `CPU_005_CPU_QUOTA` | Квота CPU и throttling при нагрузке | Linux `throttledUsecDelta` / Win `%` | Linux cgroup v1/v2, Windows Job Object |
| 006 | `CPU_006_SMT_COMPETITION` | Throughput при конкуренте на SMT-соседе | `smtThroughputPercentOfBaseline`, % | Linux/Windows при видимой SMT и affinity |
| 007 | `CPU_007_CORE_MIGRATION` | Наблюдённые переходы CPU ID | `migrationCount`, переходы | Linux/Windows; искусственно не мигрирует |
| 008 | `CPU_008_IDLE_RECOVERY` | Первый блок после паузы против прогретого | `firstAfterIdleNsPerUpdate`, нс/оп | Все ОС; частоту и C-states не читает |
| 009 | `CPU_009_SUSTAINED_SPEED` | Throughput одинаковой нагрузки по окнам | `medianOpsPerSecond`, ops/s | Все ОС; температуру не читает |
| 010 | `CPU_010_INTERRUPT_JITTER` | Распределение калиброванных CPU-порций ~10 мкс | `p999BlockDurationNs`, нс | Все ОС; IRQ и вытеснение не разделяет |
| 011 | `CPU_011_VCPU_WAIT` | Доля CPU-времени потока от wall time + Linux steal | `effectiveCpuPercentOfWall`, % | Все ОС; host-ready недоступен |
| 014 | `CPU_014_NUMA_REMOTE_LATENCY` | Доступ к локальной и удалённой NUMA-памяти | `remoteNsPerAccess`, нс/доступ | Linux при ≥2 видимых NUMA-нодах |
| 015 | `CPU_015_NUMA_BANDWIDTH` | Чтение локального и удалённого NUMA-буфера | `remoteReadGiBPerSecond`, ГиБ/с | Linux при ≥2 видимых NUMA-нодах |
| 018 | `CPU_018_CACHE_LATENCY` | Зависимый случайный обход рабочих наборов | `largestWorkingSetNsPerAccess`, нс | Все ОС; без PMU cache-miss |
| 019 | `CPU_019_MEMORY_READ_BANDWIDTH` | Потоковое чтение буфера в 1..N потоках | `maxReadBandwidthGiBPerSecond`, ГиБ/с | Все ОС; guest throughput |
| 020 | `CPU_020_MEMORY_WRITE_BANDWIDTH` | Потоковая запись буфера в 1..N потоках | `maxWriteBandwidthGiBPerSecond`, ГиБ/с | Все ОС; guest throughput |
| 021 | `CPU_021_MEMORY_CONTENTION_LATENCY` | Зависимый обход при фоновом чтении памяти | `underLoadNsPerAccess`, нс/доступ | Все ОС; хост-уровень не виден |
| 022 | `CPU_022_TLB_PRESSURE` | Зависимый обход с шагом по странице ОС | `pageStrideNsPerAccess`, нс/доступ | Все ОС; без PMU TLB |
| 023 | `CPU_023_FALSE_SHARING` | Атомарные счётчики рядом и на разных линиях кэша | `separatedCounterOpsPerSecond`, ops/с | Все ОС; без coherence PMU |
| 024 | `CPU_024_GUEST_RECLAIM` | Повторное касание буфера после `MADV_DONTNEED` | `refaultNsPerPage`, нс/страницу | Linux; локальный буфер процесса |
| 025 | `CPU_025_GUEST_SWAP_RETURN` | Повторное чтение после `MADV_PAGEOUT` | `swapInNsPerPage`, нс/страницу | Linux; только при подтверждённом major fault |

## Пример вызова из BSL

```bsl
ПодключитьВнешнююКомпоненту("ОбщийМакет.CpuFrequencyProbe", "CpuFrequencyProbe", ТипВнешнейКомпоненты.Native);
Измеритель = Новый("AddIn.CpuFrequencyProbe.CpuProbe");
JSONЧастоты = Измеритель.Measure(1000000, 1, 7);
JSONПробы002 = Измеритель.Measure(-2, 200000, 5);
JSONВсехДиагностик = Измеритель.Measure(-1, 0, 0);
JSONПаспорта = Измеритель.GetSystemInfo();
JSONПроцесса = Измеритель.GetProcessInfo(Истина);
```

## Отображение в форме `ЗапускБенчмарка`

- Команды **«Частота CPU: клиент + сервер 1С»** (`CPU_NATIVE_7ZIP` / `CPU_NATIVE_SERVER`) и **«20 замеров CPU: клиент + сервер 1С»** (`NCPU<Номер>C` / `NCPU<Номер>S`) запускают замер асинхронно на клиенте и затем в серверном контексте (`rphost`), сохраняя оба паспорта в `РегистрСведений.ПаспортаСистем`.
- Нативные строки не входят в общий балл и привязываются к базовому прогону через `base_run_id=` в деталях. В дереве маршрута раскладываются в ветки `Клиент → Процессор (Native API)` и `Сервер 1С → Процессор → Native API`.

## Сборка и проверки

```bash
make native-test                  # CTest (diagnostics + process_info) + валидаторы JSON CLI
make native-package               # Сборка и упаковка библиотек в CommonTemplates/CpuFrequencyProbe/Template.addin
tools/scripts/run-native-integration.sh   # Focused YAxUnit-прогон Native API в одноразовой файловой ИБ
```
