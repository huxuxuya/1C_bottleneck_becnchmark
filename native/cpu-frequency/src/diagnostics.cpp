#include "cpu_frequency/diagnostics.hpp"
#include "cpu_frequency/workloads.hpp"
#include "cpu_frequency/json_util.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>
#include <numeric>
#include <optional>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <utility>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <processthreadsapi.h>
#include <sysinfoapi.h>
#elif defined(__linux__) || defined(__APPLE__)
#include <sys/resource.h>
#include <sys/mman.h>
#if defined(__linux__)
#include <climits>
#include <cerrno>
#include <linux/mempolicy.h>
#include <pthread.h>
#include <sched.h>
#include <sys/syscall.h>
#include <sys/sysinfo.h>
#include <unistd.h>
#elif defined(__APPLE__)
#include <unistd.h>
#endif
#endif

#ifndef CPU_FREQUENCY_VERSION
#define CPU_FREQUENCY_VERSION "0.5.0"
#endif

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;
constexpr std::uint64_t kMaxWorkUnits = 100'000'000;
constexpr std::uint32_t kMaxSamples = 1'000;
constexpr std::uint32_t kMaxWorkers = 32;

thread_local volatile std::uint64_t g_work_sink = 0;

std::uint64_t Median(std::vector<std::uint64_t> values) {
    if (values.empty()) return 0;
    std::sort(values.begin(), values.end());
    const auto middle = values.size() / 2U;
    if (values.size() % 2U != 0U) return values[middle];
    return values[middle - 1U] + (values[middle] - values[middle - 1U]) / 2U;
}

// Точное значение из уже отсортированного вектора (nearest-rank);
// Percentile сортирует копию один раз, группы вызовов сортируют один раз
// на вектор и зовут FromSorted для каждого перцентиля.
std::uint64_t PercentileFromSorted(const std::vector<std::uint64_t>& sorted_values,
                                   const double percentile) {
    if (sorted_values.empty()) return 0;
    const auto rank = static_cast<std::size_t>(std::ceil(percentile * static_cast<double>(sorted_values.size())));
    return sorted_values[std::max<std::size_t>(1U, rank) - 1U];
}

std::uint64_t Percentile(std::vector<std::uint64_t> values, const double percentile) {
    std::sort(values.begin(), values.end());
    return PercentileFromSorted(values, percentile);
}

std::vector<std::uint64_t> SortedCopy(std::vector<std::uint64_t> values) {
    std::sort(values.begin(), values.end());
    return values;
}

std::string ArrayJson(const std::vector<std::uint64_t>& values) {
    std::ostringstream out;
    out << '[';
    for (std::size_t i = 0; i < values.size(); ++i) {
        if (i != 0) out << ',';
        out << values[i];
    }
    out << ']';
    return out.str();
}

DiagnosticResult MakeResult(std::string code,
                            std::string name,
                            std::string metric,
                            std::string unit,
                            const double value,
                            const std::uint64_t checksum,
                            std::string details,
                            std::string measurements,
                            const bool available = true) {
    return {std::move(code), std::move(name), std::move(metric), std::move(unit),
            std::move(details), std::move(measurements), available, value, checksum};
}

DiagnosticResult Unavailable(std::string code,
                              std::string name,
                              std::string metric,
                              std::string reason) {
    return MakeResult(std::move(code), std::move(name), std::move(metric), "н/д", 0.0, 0,
                      std::move(reason), "{}", false);
}

template <std::size_t Lanes>
std::uint64_t IndependentWork(const std::uint64_t updates_per_lane) noexcept {
    std::array<std::uint32_t, Lanes> state{};
    for (std::size_t i = 0; i < Lanes; ++i) {
        state[i] = static_cast<std::uint32_t>(0x9E3779B9U + static_cast<std::uint32_t>(i * 0x45D9F3BU));
    }
    for (std::uint64_t i = 0; i < updates_per_lane; ++i) {
        for (std::size_t lane = 0; lane < Lanes; ++lane) {
            state[lane] = state[lane] * 1664525U + 1013904223U;
        }
    }
    std::uint64_t checksum = 0;
    for (const auto value : state) checksum = (checksum * 0x100000001B3ULL) ^ value;
    g_work_sink = checksum;
    return checksum;
}

std::uint64_t DependentWork(const std::uint64_t updates) noexcept {
    std::uint64_t state = 0xD1B54A32D192ED03ULL;
    for (std::uint64_t i = 0; i < updates; ++i) {
        state = state * 6364136223846793005ULL + 1442695040888963407ULL;
    }
    g_work_sink = state;
    return state;
}

template <std::size_t Lanes>
std::pair<double, std::uint64_t> MeasureIndependent(const std::uint64_t total_updates,
                                                    const std::uint32_t samples) {
    const auto updates_per_lane = std::max<std::uint64_t>(1U, total_updates / Lanes);
    const auto counted_updates = updates_per_lane * Lanes;
    std::vector<std::uint64_t> elapsed;
    elapsed.reserve(samples);
    std::uint64_t checksum = 0;
    for (std::uint32_t sample = 0; sample < samples; ++sample) {
        const auto start = Clock::now();
        checksum ^= IndependentWork<Lanes>(updates_per_lane);
        const auto end = Clock::now();
        elapsed.push_back(static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count()));
    }
    const auto median_ns = Median(elapsed);
    const auto operations_per_second = static_cast<double>(counted_updates) * 2.0 * 1'000'000'000.0 /
                                      static_cast<double>(median_ns);
    return {operations_per_second, checksum};
}

DiagnosticResult IndependentInstructions(const DiagnosticConfig& config) {
    const auto requested_updates = config.arg1 == 0 ? 200'000U : config.arg1;
    const auto samples = static_cast<std::uint32_t>(config.arg2 == 0 ? 5U : config.arg2);
    if (requested_updates < 1'000U || requested_updates > kMaxWorkUnits || samples < 3U || samples > 31U) {
        throw std::invalid_argument("CPU_002 expects 1000..100000000 updates and 3..31 samples");
    }
    const auto updates = requested_updates - requested_updates % 8U;
    const auto baseline = MeasureIndependent<1>(updates, samples);
    const auto two = MeasureIndependent<2>(updates, samples);
    const auto four = MeasureIndependent<4>(updates, samples);
    const auto eight = MeasureIndependent<8>(updates, samples);
    const auto best = std::max({two.first, four.first, eight.first});
    const auto speedup = best / baseline.first;
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12)
            << "{\"updatesPerSample\":" << updates
            << ",\"samples\":" << samples
            << ",\"singleChainOpsPerSecond\":" << baseline.first
            << ",\"twoChainOpsPerSecond\":" << two.first
            << ",\"fourChainOpsPerSecond\":" << four.first
            << ",\"eightChainOpsPerSecond\":" << eight.first
            << ",\"bestIndependentSpeedup\":" << speedup
            << ",\"countedOpsPerUpdate\":2} ";
    auto json = metrics.str();
    if (!json.empty() && json.back() == ' ') json.pop_back();
    return MakeResult("CPU_002_INDEPENDENT_INSTRUCTIONS", "002. Независимые инструкции",
                      "fourChainOpsPerSecond", "ops/s", four.first,
                      baseline.second ^ two.second ^ four.second ^ eight.second,
                      "Одинаковое число целочисленных обновлений; сравнение 1/2/4/8 независимых цепочек; PMU cycles не читаются",
                      std::move(json));
}

DiagnosticResult WakeLatency(const DiagnosticConfig& config) {
    const auto samples = static_cast<std::uint32_t>(config.arg1 == 0 ? 25U : config.arg1);
    const auto interval_ms = static_cast<std::uint32_t>(config.arg2 == 0 ? 10U : config.arg2);
    if (samples < 3U || samples > kMaxSamples || interval_ms == 0U || interval_ms > 1'000U ||
        static_cast<std::uint64_t>(samples) * interval_ms > 60'000U) {
        throw std::invalid_argument("CPU_003 expects 3..1000 samples and a total schedule <= 60 seconds");
    }
    std::vector<std::uint64_t> lateness;
    lateness.reserve(samples);
    std::uint64_t checksum = 0;
    std::thread worker([&] {
        auto deadline = Clock::now() + std::chrono::milliseconds(interval_ms * 2U);
        for (std::uint32_t i = 0; i < samples; ++i) {
            std::this_thread::sleep_until(deadline);
            const auto observed = Clock::now();
            const auto late = observed > deadline
                ? std::chrono::duration_cast<std::chrono::nanoseconds>(observed - deadline).count() : 0;
            lateness.push_back(static_cast<std::uint64_t>(late));
            checksum += static_cast<std::uint64_t>(i) ^ lateness.back();
            deadline += std::chrono::milliseconds(interval_ms);
        }
    });
    worker.join();
    const auto lateness_sorted = SortedCopy(lateness);
    const auto p50 = PercentileFromSorted(lateness_sorted, 0.50);
    const auto p95 = PercentileFromSorted(lateness_sorted, 0.95);
    const auto p99 = PercentileFromSorted(lateness_sorted, 0.99);
    std::ostringstream metrics;
    metrics << "{\"samples\":" << samples << ",\"intervalMs\":" << interval_ms
            << ",\"p50WakeLatenessNs\":" << p50
            << ",\"p95WakeLatenessNs\":" << p95
            << ",\"p99WakeLatenessNs\":" << p99
            << ",\"maxWakeLatenessNs\":" << *std::max_element(lateness.begin(), lateness.end())
            << ",\"sampleLatenessNs\":" << ArrayJson(lateness) << '}';
    return MakeResult("CPU_003_WAKE_LATENCY", "003. Задержка пробуждения",
                      "p95WakeLatenessNs", "нс", static_cast<double>(p95), checksum,
                      "Опоздание после sleep_until; таймер и планировщик не разделяются без системной трассы",
                      metrics.str());
}

DiagnosticResult ReadyQueue(const DiagnosticConfig& config) {
    const auto workers = static_cast<std::uint32_t>(config.arg1 == 0 ? 2U : config.arg1);
    const auto duration_ms = static_cast<std::uint32_t>(config.arg2 == 0 ? 250U : config.arg2);
    if (workers == 0U || workers > kMaxWorkers || duration_ms < 50U || duration_ms > 5'000U) {
        throw std::invalid_argument("CPU_004 expects 1..32 workers and 50..5000 ms");
    }
    std::atomic<bool> start{false};
    std::atomic<bool> stop{false};
    std::atomic<std::uint64_t> checksum{0};
    std::atomic<std::uint32_t> ready{0};
    std::vector<std::thread> load_threads;
    load_threads.reserve(workers);
    for (std::uint32_t i = 0; i < workers; ++i) {
        load_threads.emplace_back([&, i] {
            ready.fetch_add(1U, std::memory_order_release);
            while (!start.load(std::memory_order_acquire)) std::this_thread::yield();
            std::uint64_t local = i + 1U;
            while (!stop.load(std::memory_order_relaxed)) local ^= DependentWork(1'000U);
            checksum.fetch_xor(local, std::memory_order_relaxed);
        });
    }
    while (ready.load(std::memory_order_acquire) != workers) std::this_thread::yield();
    std::vector<std::uint64_t> wake_lateness;
    std::vector<std::uint64_t> control_work_ns;
    std::uint64_t control_checksum = 0;
    const auto start_time = Clock::now() + std::chrono::milliseconds(5);
    const auto end_time = start_time + std::chrono::milliseconds(duration_ms);
    start.store(true, std::memory_order_release);
    auto deadline = start_time;
    while (deadline < end_time) {
        std::this_thread::sleep_until(deadline);
        const auto began = Clock::now();
        const auto late = began > deadline
            ? std::chrono::duration_cast<std::chrono::nanoseconds>(began - deadline).count() : 0;
        wake_lateness.push_back(static_cast<std::uint64_t>(late));
        control_checksum ^= DependentWork(4'096U);
        const auto finished = Clock::now();
        control_work_ns.push_back(static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(finished - began).count()));
        deadline += std::chrono::milliseconds(1);
    }
    stop.store(true, std::memory_order_relaxed);
    for (auto& thread : load_threads) thread.join();
    const auto wake_sorted = SortedCopy(wake_lateness);
    const auto work_sorted = SortedCopy(control_work_ns);
    const auto p95_late = PercentileFromSorted(wake_sorted, 0.95);
    const auto p95_work = PercentileFromSorted(work_sorted, 0.95);
    const auto p99_late = PercentileFromSorted(wake_sorted, 0.99);
    const auto p99_work = PercentileFromSorted(work_sorted, 0.99);
    const auto p95 = p95_late + p95_work;
    std::ostringstream metrics;
    metrics << "{\"competingWorkers\":" << workers
            << ",\"durationMs\":" << duration_ms
            << ",\"controlSamples\":" << wake_lateness.size()
            << ",\"p95ScheduledStartLatenessNs\":" << p95_late
            << ",\"p95ControlWorkNs\":" << p95_work
            << ",\"p95ControlResponseNs\":" << p95
            << ",\"p99ControlResponseNs\":" << p99_late + p99_work
            << '}';
    return MakeResult("CPU_004_READY_QUEUE", "004. Очередь готовых потоков",
                      "p95ControlResponseNs", "нс", static_cast<double>(p95),
                      checksum.load(std::memory_order_relaxed) ^ control_checksum,
                      "Измерена задержка контрольного потока при заданном числе вычислителей; длина системной run queue не читается",
                      metrics.str());
}

struct QuotaCounters {
    std::string source;
    std::string quota_text;
    double quota_cores = 0.0;
    std::uint64_t period_us = 0;
    std::uint64_t periods = 0;
    std::uint64_t throttled_periods = 0;
    std::uint64_t throttled_us = 0;
    bool unlimited = false;
};

#if defined(__linux__)
std::vector<std::string> Split(const std::string& text, const char separator) {
    std::vector<std::string> parts;
    std::istringstream input(text);
    std::string part;
    while (std::getline(input, part, separator)) parts.push_back(part);
    return parts;
}

std::string DecodeMountPath(std::string value) {
    const std::array<std::pair<const char*, const char*>, 3> escapes{{
        {"\\040", " "}, {"\\011", "\t"}, {"\\134", "\\"}}};
    for (const auto& escape : escapes) {
        std::size_t position = 0;
        while ((position = value.find(escape.first, position)) != std::string::npos) {
            value.replace(position, std::char_traits<char>::length(escape.first), escape.second);
            position += std::char_traits<char>::length(escape.second);
        }
    }
    return value;
}

std::optional<std::filesystem::path> FindCgroupDirectory(const bool version_two) {
    std::ifstream groups("/proc/self/cgroup");
    std::string current_path;
    std::string controllers;
    std::string line;
    while (std::getline(groups, line)) {
        const auto first = line.find(':');
        const auto second = line.find(':', first == std::string::npos ? first : first + 1U);
        if (first == std::string::npos || second == std::string::npos) continue;
        const auto id = line.substr(0, first);
        const auto found_controllers = line.substr(first + 1U, second - first - 1U);
        if ((version_two && id == "0" && found_controllers.empty()) ||
            (!version_two && found_controllers.find("cpu") != std::string::npos)) {
            current_path = line.substr(second + 1U);
            controllers = found_controllers;
            break;
        }
    }
    if (current_path.empty()) return std::nullopt;

    std::ifstream mounts("/proc/self/mountinfo");
    while (std::getline(mounts, line)) {
        const auto separator = line.find(" - ");
        if (separator == std::string::npos) continue;
        const auto left = Split(line.substr(0, separator), ' ');
        const auto right = Split(line.substr(separator + 3U), ' ');
        if (left.size() < 5U || right.size() < 3U) continue;
        const bool correct_fs = version_two ? right[0] == "cgroup2" : right[0] == "cgroup";
        if (!correct_fs) continue;
        if (!version_two && right[2].find("cpu") == std::string::npos &&
            controllers.find("cpu") == std::string::npos) continue;
        const auto root = DecodeMountPath(left[3]);
        const auto mount_point = DecodeMountPath(left[4]);
        auto relative = current_path;
        if (root != "/" && relative.compare(0, root.size(), root) == 0) {
            relative.erase(0, root.size());
        }
        while (!relative.empty() && relative.front() == '/') relative.erase(relative.begin());
        return (std::filesystem::path(mount_point) / relative).lexically_normal();
    }
    return std::nullopt;
}

std::optional<QuotaCounters> ReadLinuxQuota() {
    auto directory = FindCgroupDirectory(true);
    bool v2 = directory.has_value();
    if (!directory) directory = FindCgroupDirectory(false);
    if (!directory) return std::nullopt;
    QuotaCounters result;
    result.source = v2 ? "cgroup_v2" : "cgroup_v1";
    std::ifstream quota_file(*directory / (v2 ? "cpu.max" : "cpu.cfs_quota_us"));
    std::ifstream stats_file(*directory / "cpu.stat");
    if (!quota_file || !stats_file) return std::nullopt;
    if (v2) {
        std::string quota;
        if (!(quota_file >> quota >> result.period_us)) return std::nullopt;
        result.quota_text = quota;
        if (quota == "max") {
            result.unlimited = true;
        } else {
            std::uint64_t quota_us = 0;
            try { quota_us = std::stoull(quota); } catch (...) { return std::nullopt; }
            result.quota_cores = result.period_us == 0U ? 0.0
                : static_cast<double>(quota_us) / static_cast<double>(result.period_us);
        }
    } else {
        long long quota = 0;
        if (!(quota_file >> quota)) return std::nullopt;
        std::ifstream period_file(*directory / "cpu.cfs_period_us");
        if (!(period_file >> result.period_us)) return std::nullopt;
        result.quota_text = quota < 0 ? "max" : std::to_string(quota);
        result.unlimited = quota < 0;
        if (!result.unlimited) {
            result.quota_cores = result.period_us == 0U ? 0.0
                : static_cast<double>(quota) / static_cast<double>(result.period_us);
        }
    }
    std::string key;
    std::uint64_t value = 0;
    while (stats_file >> key >> value) {
        if (key == "nr_periods") result.periods = value;
        else if (key == "nr_throttled") result.throttled_periods = value;
        else if (key == "throttled_usec") result.throttled_us = value;
        else if (key == "throttled_time") result.throttled_us = value / 1'000U;
    }
    return result;
}
#endif

#if defined(__linux__) || defined(_WIN32)
void BurnCpuFor(const std::uint32_t duration_ms, std::uint64_t& checksum) {
    const auto deadline = Clock::now() + std::chrono::milliseconds(duration_ms);
    while (Clock::now() < deadline) checksum ^= DependentWork(10'000U);
}
#endif

DiagnosticResult CpuQuota(const DiagnosticConfig& config) {
    const auto duration_ms = static_cast<std::uint32_t>(config.arg1 == 0 ? 250U : config.arg1);
    if (duration_ms < 10U || duration_ms > 10'000U) {
        throw std::invalid_argument("CPU_005 expects 10..10000 ms");
    }
#if defined(__linux__)
    const auto before = ReadLinuxQuota();
    if (!before) return Unavailable("CPU_005_CPU_QUOTA", "005. Квота CPU", "throttledUsecDelta",
                                    "Не удалось прочитать cpu.max/cpu.stat для cgroup текущего процесса");
    std::uint64_t checksum = 0;
    BurnCpuFor(duration_ms, checksum);
    const auto after = ReadLinuxQuota();
    if (!after) return Unavailable("CPU_005_CPU_QUOTA", "005. Квота CPU", "throttledUsecDelta",
                                   "Счётчики cgroup стали недоступны во время пробы");
    const auto throttled_us = after->throttled_us >= before->throttled_us
        ? after->throttled_us - before->throttled_us : 0U;
    const auto throttled_periods = after->throttled_periods >= before->throttled_periods
        ? after->throttled_periods - before->throttled_periods : 0U;
    const auto periods = after->periods >= before->periods ? after->periods - before->periods : 0U;
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12)
            << "{\"source\":\"" << after->source << "\",\"quota\":\"" << after->quota_text
            << "\",\"unlimited\":" << (after->unlimited ? "true" : "false")
            << ",\"quotaCores\":" << after->quota_cores
            << ",\"periodUs\":" << after->period_us
            << ",\"nrPeriodsDelta\":" << periods
            << ",\"nrThrottledDelta\":" << throttled_periods
            << ",\"throttledUsecDelta\":" << throttled_us
            << ",\"loadWindowMs\":" << duration_ms << '}';
    return MakeResult("CPU_005_CPU_QUOTA", "005. Квота CPU", "throttledUsecDelta", "мкс",
                      static_cast<double>(throttled_us), checksum,
                      after->unlimited ? "Квота cgroup не ограничена; счётчики throttling сняты до/после нагрузки"
                                       : "Снята фактическая квота cgroup и разность throttling-счётчиков до/после нагрузки",
                      metrics.str());
#elif defined(_WIN32)
    JOBOBJECT_CPU_RATE_CONTROL_INFORMATION rate{};
    if (!QueryInformationJobObject(nullptr, JobObjectCpuRateControlInformation,
                                   &rate, sizeof(rate), nullptr)) {
        return Unavailable("CPU_005_CPU_QUOTA", "005. Квота CPU", "configuredCpuRatePercent",
                           "Windows не предоставила CPU-rate текущего Job Object");
    }
    std::uint64_t checksum = 0;
    BurnCpuFor(duration_ms, checksum);
    const bool enabled = (rate.ControlFlags & JOB_OBJECT_CPU_RATE_CONTROL_ENABLE) != 0U;
    const double rate_percent = enabled ? static_cast<double>(rate.CpuRate) / 100.0 : 0.0;
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(8) << "{\"source\":\"windows_job_object\",\"rateEnabled\":"
            << (enabled ? "true" : "false") << ",\"configuredCpuRatePercent\":" << rate_percent
            << ",\"controlFlags\":" << rate.ControlFlags
            << ",\"throttlingCountersAvailable\":false,\"loadWindowMs\":" << duration_ms << '}';
    return MakeResult("CPU_005_CPU_QUOTA", "005. Квота CPU", "configuredCpuRatePercent", "%",
                      rate_percent, checksum,
                      enabled ? "Прочитана настройка CPU-rate Job Object; системный счётчик времени throttling не раскрыт этим API"
                              : "Процесс не ограничен CPU-rate текущего Job Object; счётчик throttling не доступен",
                      metrics.str());
#else
    (void)duration_ms;
    return Unavailable("CPU_005_CPU_QUOTA", "005. Квота CPU", "cpuQuota",
                       "Для macOS нет переносимого счётчика cgroup/Job Object; квота не выводится из скорости нагрузки");
#endif
}

struct CpuTarget {
    std::uint32_t id = 0;
#if defined(_WIN32)
    WORD group = 0;
    KAFFINITY mask = 0;
#endif
};

#if defined(__linux__)
bool ParseCpuList(const std::string& text, std::vector<int>& cpus) {
    std::istringstream parts(text);
    std::string part;
    while (std::getline(parts, part, ',')) {
        const auto dash = part.find('-');
        try {
            const int first = std::stoi(part.substr(0, dash));
            const int last = dash == std::string::npos ? first : std::stoi(part.substr(dash + 1U));
            if (first < 0 || last < first || last >= CPU_SETSIZE) return false;
            for (int cpu = first; cpu <= last; ++cpu) cpus.push_back(cpu);
        } catch (...) { return false; }
    }
    return !cpus.empty();
}

std::optional<std::array<CpuTarget, 3>> FindCpuTargets() {
    cpu_set_t allowed;
    CPU_ZERO(&allowed);
    if (sched_getaffinity(0, sizeof(allowed), &allowed) != 0) return std::nullopt;
    std::vector<int> cpus;
    for (int cpu = 0; cpu < CPU_SETSIZE; ++cpu) {
        if (CPU_ISSET(static_cast<std::size_t>(cpu), &allowed)) cpus.push_back(cpu);
    }
    // Топология каждого CPU читается один раз до поиска пары: раньше
    // package/core переоткрывались для каждого кандидата во внутреннем цикле.
    struct CpuTopologyInfo {
        int cpu = -1;
        std::vector<int> siblings;
        bool siblings_read = false;
        int package = -1;
        int core = -1;
    };
    std::vector<CpuTopologyInfo> topology;
    topology.reserve(cpus.size());
    for (const auto cpu : cpus) {
        CpuTopologyInfo info;
        info.cpu = cpu;
        std::ifstream siblings_file("/sys/devices/system/cpu/cpu" + std::to_string(cpu) +
                                    "/topology/thread_siblings_list");
        std::string siblings_text;
        info.siblings_read = static_cast<bool>(siblings_file) &&
            static_cast<bool>(std::getline(siblings_file, siblings_text)) &&
            ParseCpuList(siblings_text, info.siblings);
        std::ifstream package_file("/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/physical_package_id");
        std::ifstream core_file("/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/core_id");
        package_file >> info.package;
        core_file >> info.core;
        topology.push_back(std::move(info));
    }

    std::optional<std::array<CpuTarget, 3>> targets;
    for (const auto& info : topology) {
        const auto cpu = info.cpu;
        if (!info.siblings_read) continue;
        int sibling = -1;
        for (const auto item : info.siblings) {
            if (item != cpu && CPU_ISSET(static_cast<std::size_t>(item), &allowed)) { sibling = item; break; }
        }
        if (sibling < 0) continue;
        int separate = -1;
        for (const auto& candidate : topology) {
            if (candidate.package != info.package || candidate.core != info.core) { separate = candidate.cpu; break; }
        }
        if (separate >= 0) {
            targets = std::array<CpuTarget, 3>{{{static_cast<std::uint32_t>(cpu)},
                                                 {static_cast<std::uint32_t>(sibling)},
                                                 {static_cast<std::uint32_t>(separate)}}};
            break;
        }
    }
    return targets;
}
#elif defined(_WIN32)
std::optional<std::array<CpuTarget, 3>> FindCpuTargets() {
    DWORD bytes = 0;
    (void)GetLogicalProcessorInformationEx(RelationProcessorCore, nullptr, &bytes);
    if (bytes == 0U) return std::nullopt;
    std::vector<unsigned char> buffer(bytes);
    if (!GetLogicalProcessorInformationEx(RelationProcessorCore,
            reinterpret_cast<PSYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX>(buffer.data()), &bytes)) return std::nullopt;
    std::vector<std::vector<CpuTarget>> cores;
    std::size_t offset = 0;
    constexpr std::size_t kHeaderSize = sizeof(LOGICAL_PROCESSOR_RELATIONSHIP) + sizeof(DWORD);
    while (offset + kHeaderSize <= bytes) {
        const auto* info = reinterpret_cast<const SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(buffer.data() + offset);
        if (info->Size < kHeaderSize || offset + info->Size > bytes) break;
        if (info->Relationship == RelationProcessorCore) {
            std::vector<CpuTarget> core;
            const auto& relationship = info->Processor;
            const std::size_t min_size =
                offsetof(SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX, Processor.GroupMask)
                + static_cast<std::size_t>(relationship.GroupCount) * sizeof(GROUP_AFFINITY);
            if (info->Size < min_size) break;
            for (WORD group_index = 0; group_index < relationship.GroupCount; ++group_index) {
                const auto& group_mask = relationship.GroupMask[group_index];
                for (DWORD bit = 0; bit < sizeof(KAFFINITY) * 8U; ++bit) {
                    const auto mask = static_cast<KAFFINITY>(1) << bit;
                    if ((group_mask.Mask & mask) != 0U) {
                        core.push_back({static_cast<std::uint32_t>(group_mask.Group) * 64U + bit,
                                        group_mask.Group, mask});
                    }
                }
            }
            if (!core.empty()) cores.push_back(std::move(core));
        }
        offset += info->Size;
    }
    for (const auto& core : cores) {
        if (core.size() < 2U) continue;
        for (const auto& other : cores) {
            if (&core != &other && !other.empty()) {
                return std::array<CpuTarget, 3>{{core[0], core[1], other[0]}};
            }
        }
    }
    return std::nullopt;
}
#endif

#if defined(__linux__) || defined(_WIN32)
bool PinCurrentThread(const CpuTarget& target) {
#if defined(__linux__)
    if (target.id >= CPU_SETSIZE) return false;
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(static_cast<std::size_t>(target.id), &set);
    return pthread_setaffinity_np(pthread_self(), sizeof(set), &set) == 0;
#elif defined(_WIN32)
    GROUP_AFFINITY affinity{};
    affinity.Group = target.group;
    affinity.Mask = target.mask;
    return SetThreadGroupAffinity(GetCurrentThread(), &affinity, nullptr) != 0;
#else
    (void)target;
    return false;
#endif
}
#endif

#if defined(__linux__) || defined(_WIN32)
bool CurrentThreadOnTarget(const CpuTarget& target) {
#if defined(__linux__)
    return sched_getcpu() == static_cast<int>(target.id);
#else
    PROCESSOR_NUMBER processor{};
    GetCurrentProcessorNumberEx(&processor);
    const auto actual = static_cast<std::uint32_t>(processor.Group) * 64U + processor.Number;
    return actual == target.id;
#endif
}
#endif

#if defined(__linux__) || defined(_WIN32)
std::pair<double, std::uint64_t> MeasurePinned(const CpuTarget& control_cpu,
                                               const std::optional<CpuTarget>& competing_cpu,
                                               const std::uint32_t duration_ms) {
    std::atomic<bool> go{false};
    std::atomic<bool> pin_ok{true};
    std::atomic<std::uint64_t> competitor_checksum{0};
    std::atomic<bool> competitor_ready{!competing_cpu.has_value()};
    std::thread competitor;
    if (competing_cpu) {
        competitor = std::thread([&] {
            if (!PinCurrentThread(*competing_cpu) || !CurrentThreadOnTarget(*competing_cpu)) {
                pin_ok.store(false, std::memory_order_release);
            }
            competitor_ready.store(true, std::memory_order_release);
            while (!go.load(std::memory_order_acquire)) std::this_thread::yield();
            std::uint64_t local = 0;
            while (go.load(std::memory_order_relaxed)) local ^= DependentWork(10'000U);
            if (!CurrentThreadOnTarget(*competing_cpu)) pin_ok.store(false, std::memory_order_release);
            competitor_checksum.store(local, std::memory_order_relaxed);
        });
    }
    std::uint64_t control_operations = 0;
    std::uint64_t control_elapsed_ns = 0;
    std::uint64_t control_checksum = 0;
    std::thread control([&] {
        if (!PinCurrentThread(control_cpu) || !CurrentThreadOnTarget(control_cpu)) {
            pin_ok.store(false, std::memory_order_release);
        }
        while (!competitor_ready.load(std::memory_order_acquire)) std::this_thread::yield();
        go.store(true, std::memory_order_release);
        const auto start = Clock::now();
        const auto end = start + std::chrono::milliseconds(duration_ms);
        while (Clock::now() < end) {
            control_checksum ^= DependentWork(10'000U);
            control_operations += 20'000U;
        }
        const auto finish = Clock::now();
        control_elapsed_ns = static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(finish - start).count());
        if (!CurrentThreadOnTarget(control_cpu)) pin_ok.store(false, std::memory_order_release);
        go.store(false, std::memory_order_release);
    });
    control.join();
    if (competitor.joinable()) competitor.join();
    if (!pin_ok.load(std::memory_order_acquire)) throw std::runtime_error("OS refused CPU affinity for a test thread");
    const auto measured_ns = static_cast<double>(control_elapsed_ns);
    return {measured_ns > 0.0 ? static_cast<double>(control_operations) * 1'000'000'000.0 / measured_ns : 0.0,
            control_checksum ^ competitor_checksum.load(std::memory_order_relaxed)};
}
#endif

DiagnosticResult SmtCompetition(const DiagnosticConfig& config) {
    const auto duration_ms = static_cast<std::uint32_t>(config.arg1 == 0 ? 250U : config.arg1);
    if (duration_ms < 50U || duration_ms > 5'000U) {
        throw std::invalid_argument("CPU_006 expects 50..5000 ms");
    }
#if defined(__linux__) || defined(_WIN32)
    const auto targets = FindCpuTargets();
    if (!targets) return Unavailable("CPU_006_SMT_COMPETITION", "006. Конкуренция SMT", "smtThroughputPercent",
                                    "Не найдена доступная пара SMT-соседей и отдельное физическое ядро");
    try {
        const auto baseline = MeasurePinned((*targets)[0], std::nullopt, duration_ms);
        const auto smt = MeasurePinned((*targets)[0], (*targets)[1], duration_ms);
        const auto separate = MeasurePinned((*targets)[0], (*targets)[2], duration_ms);
        const auto relative = smt.first * 100.0 / baseline.first;
        std::ostringstream metrics;
        metrics.imbue(std::locale::classic());
        metrics << std::setprecision(12) << "{\"controlCpu\":" << (*targets)[0].id
                << ",\"smtSiblingCpu\":" << (*targets)[1].id
                << ",\"separateCoreCpu\":" << (*targets)[2].id
                << ",\"baselineOpsPerSecond\":" << baseline.first
                << ",\"smtNeighborOpsPerSecond\":" << smt.first
                << ",\"separateCoreOpsPerSecond\":" << separate.first
                << ",\"smtThroughputPercentOfBaseline\":" << relative
                << ",\"affinityVerified\":true," << "\"durationMsPerPhase\":" << duration_ms << '}';
        return MakeResult("CPU_006_SMT_COMPETITION", "006. Конкуренция SMT",
                          "smtThroughputPercentOfBaseline", "%", relative,
                          baseline.second ^ smt.second ^ separate.second,
                          "Поток закрепляется на SMT-соседе и отдельном ядре; топология взята из ОС",
                          metrics.str());
    } catch (const std::exception& error) {
        return Unavailable("CPU_006_SMT_COMPETITION", "006. Конкуренция SMT", "smtThroughputPercent",
                           std::string("Нельзя надёжно закрепить потоки: ") + error.what());
    }
#else
    return Unavailable("CPU_006_SMT_COMPETITION", "006. Конкуренция SMT", "smtThroughputPercent",
                       "macOS не предоставляет публичное API точной привязки потока к логическому CPU");
#endif
}

#if defined(__linux__) || defined(_WIN32)
std::optional<std::uint32_t> CurrentCpuId() {
#if defined(__linux__)
    const int cpu = sched_getcpu();
    if (cpu < 0) return std::nullopt;
    return static_cast<std::uint32_t>(cpu);
#elif defined(_WIN32)
    PROCESSOR_NUMBER processor{};
    GetCurrentProcessorNumberEx(&processor);
    return static_cast<std::uint32_t>(processor.Group) * 64U + processor.Number;
#else
    return std::nullopt;
#endif
}
#endif

DiagnosticResult CoreMigration(const DiagnosticConfig& config) {
    const auto duration_ms = static_cast<std::uint32_t>(config.arg1 == 0 ? 250U : config.arg1);
    const auto chunk_ops = config.arg2 == 0 ? 50'000U : config.arg2;
    if (duration_ms < 50U || duration_ms > 10'000U || chunk_ops < 1'000U || chunk_ops > 10'000'000U) {
        throw std::invalid_argument("CPU_007 expects 50..10000 ms and 1000..10000000 updates per chunk");
    }
#if defined(__linux__) || defined(_WIN32)
    std::vector<std::uint64_t> chunk_times;
    std::vector<std::uint64_t> post_migration_times;
    std::uint64_t checksum = 0;
    std::uint64_t migrations = 0;
    auto previous_cpu = CurrentCpuId();
    bool migration_pending = false;
    const auto deadline = Clock::now() + std::chrono::milliseconds(duration_ms);
    while (Clock::now() < deadline) {
        const auto cpu_before = CurrentCpuId();
        bool post_migration_chunk = migration_pending;
        migration_pending = false;
        if (previous_cpu && cpu_before && previous_cpu != cpu_before) {
            ++migrations;
            post_migration_chunk = true;
        }
        const auto start = Clock::now();
        checksum ^= DependentWork(chunk_ops);
        const auto end = Clock::now();
        const auto cpu_after = CurrentCpuId();
        chunk_times.push_back(static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count()));
        if (cpu_before && cpu_after && cpu_before != cpu_after) {
            ++migrations;
            migration_pending = true;
        }
        if (post_migration_chunk) post_migration_times.push_back(chunk_times.back());
        if (cpu_after) previous_cpu = cpu_after;
        else if (cpu_before) previous_cpu = cpu_before;
    }
    if (chunk_times.empty()) return Unavailable("CPU_007_CORE_MIGRATION", "007. Миграция между ядрами", "migrationCount",
                                                  "Не было завершённых порций измерения");
    std::ostringstream metrics;
    metrics << "{\"durationMs\":" << duration_ms << ",\"chunkUpdates\":" << chunk_ops
            << ",\"chunks\":" << chunk_times.size() << ",\"migrationCount\":" << migrations
            << ",\"medianChunkNs\":" << Median(chunk_times)
            << ",\"medianPostMigrationChunkNs\":" << Median(post_migration_times)
            << ",\"cpuIdAvailable\":true," << "\"postMigrationSamples\":" << post_migration_times.size() << '}';
    return MakeResult("CPU_007_CORE_MIGRATION", "007. Миграция между ядрами", "migrationCount", "переходы",
                      static_cast<double>(migrations), checksum,
                      "CPU ID читается для каждой вычислительной порции; влияние миграции оценивается только при наблюдённых переходах",
                      metrics.str());
#else
    return Unavailable("CPU_007_CORE_MIGRATION", "007. Миграция между ядрами", "migrationCount",
                       "macOS не предоставляет публичный API получения текущего CPU ID потока");
#endif
}

std::uint64_t MeasureUpdatesNs(const std::uint64_t updates, std::uint64_t& checksum) {
    const auto start = Clock::now();
    checksum ^= DependentWork(updates);
    const auto end = Clock::now();
    return static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count());
}

DiagnosticResult IdleRecovery(const DiagnosticConfig& config) {
    const auto idle_ms = static_cast<std::uint32_t>(config.arg1 == 0 ? 100U : config.arg1);
    const auto updates = config.arg2 == 0 ? 200'000U : config.arg2;
    const auto samples = static_cast<std::uint32_t>(config.arg3 == 0 ? 5U : config.arg3);
    if (idle_ms == 0U || idle_ms > 60'000U || updates < 1'000U || updates > kMaxWorkUnits ||
        samples < 3U || samples > 31U) {
        throw std::invalid_argument("CPU_008 expects idle 1..60000 ms, 1000..100000000 updates, and 3..31 samples");
    }
    std::uint64_t checksum = 0;
    (void)MeasureUpdatesNs(updates, checksum);
    (void)MeasureUpdatesNs(updates, checksum);
    std::this_thread::sleep_for(std::chrono::milliseconds(idle_ms));
    const auto first_ns = MeasureUpdatesNs(updates, checksum);
    std::vector<std::uint64_t> warm_ns;
    warm_ns.reserve(samples);
    for (std::uint32_t i = 0; i < samples; ++i) warm_ns.push_back(MeasureUpdatesNs(updates, checksum));
    const auto warm_median = Median(warm_ns);
    const double ratio = warm_median == 0U ? 0.0 : static_cast<double>(first_ns) / static_cast<double>(warm_median);
    std::ostringstream metrics;
    metrics << std::setprecision(12) << "{\"idleMs\":" << idle_ms << ",\"updatesPerSample\":" << updates
            << ",\"firstAfterIdleNsPerUpdate\":" << static_cast<double>(first_ns) / static_cast<double>(updates)
            << ",\"warmMedianNsPerUpdate\":" << static_cast<double>(warm_median) / static_cast<double>(updates)
            << ",\"firstToWarmRatio\":" << ratio
            << ",\"warmSampleElapsedNs\":" << ArrayJson(warm_ns) << '}';
    const auto value = static_cast<double>(first_ns) / static_cast<double>(updates);
    return MakeResult("CPU_008_IDLE_RECOVERY", "008. Восстановление скорости после простоя",
                      "firstAfterIdleNsPerUpdate", "нс/оп", value, checksum,
                      "Сравнение первого одинакового нативного блока после паузы с медианой прогретых блоков; температура и power limit не читаются",
                      metrics.str());
}

DiagnosticResult SustainedSpeed(const DiagnosticConfig& config) {
    const auto duration_ms = static_cast<std::uint32_t>(config.arg1 == 0 ? 3'000U : config.arg1);
    const auto interval_ms = static_cast<std::uint32_t>(config.arg2 == 0 ? 250U : config.arg2);
    if (duration_ms < 50U || duration_ms > 600'000U || interval_ms < 10U || interval_ms > 10'000U ||
        (duration_ms + interval_ms - 1U) / interval_ms > 2'000U) {
        throw std::invalid_argument("CPU_009 expects 50..600000 ms, 10..10000 ms intervals, and <=2000 samples");
    }
    std::vector<std::uint64_t> elapsed_ns;
    std::vector<std::uint64_t> operations;
    std::uint64_t checksum = 0;
    const auto final_deadline = Clock::now() + std::chrono::milliseconds(duration_ms);
    auto sample_start = Clock::now();
    std::uint64_t sample_ops = 0;
    while (sample_start < final_deadline) {
        const auto window_end = std::min(final_deadline, sample_start + std::chrono::milliseconds(interval_ms));
        sample_ops = 0;
        do {
            checksum ^= DependentWork(10'000U);
            sample_ops += 20'000U;
        } while (Clock::now() < window_end);
        const auto sample_end = Clock::now();
        elapsed_ns.push_back(static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(sample_end - sample_start).count()));
        operations.push_back(sample_ops);
        sample_start = sample_end;
    }
    std::vector<double> rates;
    rates.reserve(elapsed_ns.size());
    for (std::size_t i = 0; i < elapsed_ns.size(); ++i) {
        rates.push_back(static_cast<double>(operations[i]) * 1'000'000'000.0 /
                        static_cast<double>(elapsed_ns[i]));
    }
    auto ordered_rates = rates;
    std::sort(ordered_rates.begin(), ordered_rates.end());
    const auto median_rate = ordered_rates[ordered_rates.size() / 2U];
    const auto minmax = std::minmax_element(rates.begin(), rates.end());
    std::ostringstream rate_array;
    rate_array.imbue(std::locale::classic());
    rate_array << std::setprecision(12) << '[';
    for (std::size_t i = 0; i < rates.size(); ++i) {
        if (i != 0) rate_array << ',';
        rate_array << rates[i];
    }
    rate_array << ']';
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12) << "{\"durationMs\":" << duration_ms
            << ",\"intervalMs\":" << interval_ms
            << ",\"windowCount\":" << rates.size()
            << ",\"medianOpsPerSecond\":" << median_rate
            << ",\"minOpsPerSecond\":" << *minmax.first
            << ",\"maxOpsPerSecond\":" << *minmax.second
            << ",\"windowOpsPerSecond\":" << rate_array.str()
            << ",\"temperatureAvailable\":false," << "\"powerLimitAvailable\":false}";
    return MakeResult("CPU_009_SUSTAINED_SPEED", "009. Устойчивая скорость CPU", "medianOpsPerSecond",
                      "ops/s", median_rate, checksum,
                      "Непрерывные одинаковые нативные вычислительные окна; температура и power/thermal limit требуют отдельного источника ОС",
                      metrics.str());
}

struct ThreadContextSwitchCounters {
    std::uint64_t voluntary = 0;
    std::uint64_t involuntary = 0;
};

std::optional<ThreadContextSwitchCounters> ReadThreadContextSwitchCounters() {
#if (defined(__linux__) || defined(__APPLE__)) && defined(RUSAGE_THREAD)
    struct rusage usage{};
    if (getrusage(RUSAGE_THREAD, &usage) != 0) return std::nullopt;
    return ThreadContextSwitchCounters{
        static_cast<std::uint64_t>(std::max<long>(0, usage.ru_nvcsw)),
        static_cast<std::uint64_t>(std::max<long>(0, usage.ru_nivcsw))};
#else
    return std::nullopt;
#endif
}

std::optional<std::uint64_t> ReadCurrentThreadCpuTimeNs() {
#if defined(_WIN32)
    FILETIME creation_time{};
    FILETIME exit_time{};
    FILETIME kernel_time{};
    FILETIME user_time{};
    if (GetThreadTimes(GetCurrentThread(), &creation_time, &exit_time, &kernel_time, &user_time) == 0) {
        return std::nullopt;
    }
    ULARGE_INTEGER kernel_ticks{};
    ULARGE_INTEGER user_ticks{};
    kernel_ticks.LowPart = kernel_time.dwLowDateTime;
    kernel_ticks.HighPart = kernel_time.dwHighDateTime;
    user_ticks.LowPart = user_time.dwLowDateTime;
    user_ticks.HighPart = user_time.dwHighDateTime;
    return (kernel_ticks.QuadPart + user_ticks.QuadPart) * 100U;
#elif (defined(__linux__) || defined(__APPLE__)) && defined(CLOCK_THREAD_CPUTIME_ID)
    timespec cpu_time{};
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &cpu_time) != 0 || cpu_time.tv_sec < 0 || cpu_time.tv_nsec < 0) {
        return std::nullopt;
    }
    return static_cast<std::uint64_t>(cpu_time.tv_sec) * 1'000'000'000U +
           static_cast<std::uint64_t>(cpu_time.tv_nsec);
#else
    return std::nullopt;
#endif
}

struct SystemCpuCountersNs {
    std::uint64_t total_ns = 0;
    std::uint64_t steal_ns = 0;
};

std::optional<SystemCpuCountersNs> ReadSystemCpuCountersNs() {
#if defined(__linux__)
    std::ifstream stat_file("/proc/stat");
    std::string line;
    if (!stat_file || !std::getline(stat_file, line)) return std::nullopt;
    std::istringstream fields(line);
    std::string label;
    fields >> label;
    if (label != "cpu") return std::nullopt;
    std::vector<std::uint64_t> counters;
    std::uint64_t counter = 0;
    while (fields >> counter) counters.push_back(counter);
    // Aggregate CPU line: user, nice, system, idle, iowait, irq, softirq, steal.
    if (counters.size() < 8U) return std::nullopt;
    const long ticks_per_second = sysconf(_SC_CLK_TCK);
    if (ticks_per_second <= 0) return std::nullopt;
    const auto frequency = static_cast<std::uint64_t>(ticks_per_second);
    std::uint64_t total_ticks = 0U;
    for (std::size_t i = 0; i < counters.size(); ++i) total_ticks += counters[i];
    const auto steal_ticks = counters[7U];
    SystemCpuCountersNs result;
    result.total_ns = (total_ticks / frequency) * 1'000'000'000U +
                      ((total_ticks % frequency) * 1'000'000'000U) / frequency;
    result.steal_ns = (steal_ticks / frequency) * 1'000'000'000U +
                      ((steal_ticks % frequency) * 1'000'000'000U) / frequency;
    return result;
#else
    return std::nullopt;
#endif
}

std::uint64_t CalibrateShortWork(const std::uint64_t target_ns) {
    constexpr std::uint64_t kMinimumUpdates = 1U;
    constexpr std::uint64_t kMaximumUpdates = 1'000'000U;
    constexpr std::uint32_t kCalibrationSamples = 5U;
    constexpr std::uint32_t kCalibrationRounds = 8U;
    std::uint64_t updates = 128U;

    for (std::uint32_t round = 0; round < kCalibrationRounds; ++round) {
        std::vector<std::uint64_t> elapsed_ns;
        elapsed_ns.reserve(kCalibrationSamples);
        for (std::uint32_t sample = 0; sample < kCalibrationSamples; ++sample) {
            const auto start = Clock::now();
            static_cast<void>(DependentWork(updates));
            const auto end = Clock::now();
            elapsed_ns.push_back(static_cast<std::uint64_t>(
                std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count()));
        }

        const auto median_ns = Percentile(elapsed_ns, 0.50);
        if (median_ns == 0U) return updates;
        const auto lower_bound = target_ns * 9U / 10U;
        const auto upper_bound = target_ns + target_ns / 10U;
        if (median_ns >= lower_bound && median_ns <= upper_bound) return updates;

        const auto scale = std::clamp(static_cast<double>(target_ns) / static_cast<double>(median_ns),
                                       0.25, 4.0);
        const auto scaled_updates = static_cast<std::uint64_t>(
            std::ceil(static_cast<double>(updates) * scale));
        const auto next_updates = std::clamp(scaled_updates, kMinimumUpdates, kMaximumUpdates);
        if (next_updates == updates) return updates;
        updates = next_updates;
    }
    return updates;
}

DiagnosticResult InterruptJitter(const DiagnosticConfig& config) {
    const auto sample_count = config.arg1 == 0U ? 10'000U : config.arg1;
    const auto target_block_us = config.arg2 == 0U ? 10U : config.arg2;
    if (sample_count < 1'000U || sample_count > 100'000U ||
        target_block_us < 5U || target_block_us > 100U ||
        sample_count * target_block_us > 10'000'000U) {
        throw std::invalid_argument(
            "CPU_010 expects 1000..100000 samples, 5..100 us blocks, and <=10 seconds nominal work");
    }

    const auto target_block_ns = target_block_us * 1'000U;
    const auto updates_per_block = CalibrateShortWork(target_block_ns);
    std::vector<std::uint64_t> block_duration_ns;
    block_duration_ns.reserve(static_cast<std::size_t>(sample_count));
    const auto counters_before = ReadThreadContextSwitchCounters();
    std::uint64_t checksum = 0;
    for (std::uint64_t sample = 0; sample < sample_count; ++sample) {
        const auto start = Clock::now();
        checksum ^= DependentWork(updates_per_block);
        const auto end = Clock::now();
        block_duration_ns.push_back(static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count()));
    }
    const auto counters_after = ReadThreadContextSwitchCounters();

    const bool counters_available = counters_before.has_value() && counters_after.has_value() &&
        counters_after->voluntary >= counters_before->voluntary &&
        counters_after->involuntary >= counters_before->involuntary;
    const auto voluntary_delta = counters_available
        ? counters_after->voluntary - counters_before->voluntary : 0U;
    const auto involuntary_delta = counters_available
        ? counters_after->involuntary - counters_before->involuntary : 0U;
    const auto minimum_ns = *std::min_element(block_duration_ns.begin(), block_duration_ns.end());
    const auto maximum_ns = *std::max_element(block_duration_ns.begin(), block_duration_ns.end());
    const auto block_sorted = SortedCopy(block_duration_ns);
    const auto p50_ns = PercentileFromSorted(block_sorted, 0.50);
    const auto p95_ns = PercentileFromSorted(block_sorted, 0.95);
    const auto p99_ns = PercentileFromSorted(block_sorted, 0.99);
    const auto p999_ns = PercentileFromSorted(block_sorted, 0.999);

    std::ostringstream metrics;
    metrics << "{\"sampleCount\":" << sample_count
            << ",\"targetBlockUs\":" << target_block_us
            << ",\"updatesPerBlock\":" << updates_per_block
            << ",\"minBlockDurationNs\":" << minimum_ns
            << ",\"p50BlockDurationNs\":" << p50_ns
            << ",\"p95BlockDurationNs\":" << p95_ns
            << ",\"p99BlockDurationNs\":" << p99_ns
            << ",\"p999BlockDurationNs\":" << p999_ns
            << ",\"maxBlockDurationNs\":" << maximum_ns
            << ",\"contextSwitchCountersAvailable\":" << (counters_available ? "true" : "false")
            << ",\"contextSwitchCounterSource\":\""
            << (counters_available ? "getrusage(RUSAGE_THREAD)" : "unavailable") << '\"'
            << ",\"voluntaryContextSwitchesDelta\":";
    if (counters_available) metrics << voluntary_delta;
    else metrics << "null";
    metrics << ",\"involuntaryContextSwitchesDelta\":";
    if (counters_available) metrics << involuntary_delta;
    else metrics << "null";
    metrics << '}';

    return MakeResult("CPU_010_INTERRUPT_JITTER", "010. Выбросы времени CPU-порций",
                      "p999BlockDurationNs", "нс", static_cast<double>(p999_ns), checksum,
                      "Распределение длительности коротких CPU-порций и доступные переключения контекста; не различает IRQ/softirq и вытеснение планировщиком",
                      metrics.str());
}

DiagnosticResult VcpuWait(const DiagnosticConfig& config) {
    const auto observation_window_ms = config.arg1 == 0U ? 500U : config.arg1;
    const auto target_cpu_chunk_us = config.arg2 == 0U ? 1'000U : config.arg2;
    if (observation_window_ms < 100U || observation_window_ms > 10'000U ||
        target_cpu_chunk_us < 100U || target_cpu_chunk_us > 10'000U) {
        throw std::invalid_argument(
            "CPU_011 expects a 100..10000 ms CPU-work window and 100..10000 us chunks");
    }
    const auto nominal_cpu_window_us = observation_window_ms * 1'000U;
    const auto chunk_count = nominal_cpu_window_us / target_cpu_chunk_us;
    if (chunk_count < 100U || chunk_count > 20'000U) {
        throw std::invalid_argument("CPU_011 expects 100..20000 measured CPU chunks");
    }
    const auto target_cpu_chunk_ns = target_cpu_chunk_us * 1'000U;
    const auto updates_per_chunk = CalibrateShortWork(target_cpu_chunk_ns);
    const auto sys_cpu_before = ReadSystemCpuCountersNs();
    const auto wall_start = Clock::now();
    const auto thread_cpu_before = ReadCurrentThreadCpuTimeNs();
    if (!thread_cpu_before) {
        return Unavailable("CPU_011_VCPU_WAIT", "011. Ожидание vCPU", "effectiveCpuPercentOfWall",
                           "ОС не предоставляет счётчик CPU-времени текущего потока");
    }

    std::vector<std::uint64_t> scheduling_gaps_ns;
    scheduling_gaps_ns.reserve(static_cast<std::size_t>(chunk_count));
    std::uint64_t checksum = 0;
    for (std::uint64_t chunk = 0; chunk < chunk_count; ++chunk) {
        const auto chunk_wall_start = Clock::now();
        const auto chunk_cpu_start = ReadCurrentThreadCpuTimeNs();
        const auto work_checksum = DependentWork(updates_per_chunk);
        checksum = (checksum * 0x100000001B3ULL) ^ (work_checksum + chunk + 1U);
        const auto chunk_cpu_end = ReadCurrentThreadCpuTimeNs();
        const auto chunk_wall_end = Clock::now();
        if (!chunk_cpu_start || !chunk_cpu_end || *chunk_cpu_end < *chunk_cpu_start) {
            return Unavailable("CPU_011_VCPU_WAIT", "011. Ожидание vCPU", "effectiveCpuPercentOfWall",
                               "Не удалось измерить CPU-время текущего потока во время пробы");
        }
        const auto wall_ns = static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(chunk_wall_end - chunk_wall_start).count());
        const auto cpu_ns = *chunk_cpu_end - *chunk_cpu_start;
        scheduling_gaps_ns.push_back(wall_ns > cpu_ns ? wall_ns - cpu_ns : 0U);
    }
    const auto thread_cpu_after = ReadCurrentThreadCpuTimeNs();
    const auto wall_end = Clock::now();
    const auto sys_cpu_after = ReadSystemCpuCountersNs();
    if (!thread_cpu_after || *thread_cpu_after < *thread_cpu_before) {
        return Unavailable("CPU_011_VCPU_WAIT", "011. Ожидание vCPU", "effectiveCpuPercentOfWall",
                           "Не удалось получить итоговое CPU-время текущего потока");
    }

    const auto wall_elapsed_ns = static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(wall_end - wall_start).count());
    const auto thread_cpu_elapsed_ns = *thread_cpu_after - *thread_cpu_before;
    if (wall_elapsed_ns == 0U || thread_cpu_elapsed_ns == 0U) {
        return Unavailable("CPU_011_VCPU_WAIT", "011. Ожидание vCPU", "effectiveCpuPercentOfWall",
                           "Окно измерения слишком короткое для часов текущего потока");
    }

    const auto gaps_sorted = SortedCopy(scheduling_gaps_ns);
    const auto p50_gap_ns = PercentileFromSorted(gaps_sorted, 0.50);
    const auto p95_gap_ns = PercentileFromSorted(gaps_sorted, 0.95);
    const auto p99_gap_ns = PercentileFromSorted(gaps_sorted, 0.99);
    const auto max_gap_ns = *std::max_element(scheduling_gaps_ns.begin(), scheduling_gaps_ns.end());
    const auto pause_threshold_ns = std::max<std::uint64_t>(target_cpu_chunk_ns * 4U, 1'000'000U);
    const auto pause_count = static_cast<std::uint64_t>(std::count_if(
        scheduling_gaps_ns.begin(), scheduling_gaps_ns.end(),
        [pause_threshold_ns](const std::uint64_t gap_ns) { return gap_ns >= pause_threshold_ns; }));
    const auto effective_cpu_percent = std::min(
        100.0, static_cast<double>(thread_cpu_elapsed_ns) * 100.0 / static_cast<double>(wall_elapsed_ns));
    const auto work_updates = chunk_count * updates_per_chunk;
    const auto work_per_second = static_cast<double>(work_updates) * 1'000'000'000.0 /
                                 static_cast<double>(wall_elapsed_ns);
    const bool steal_available = sys_cpu_before && sys_cpu_after &&
                                 sys_cpu_after->steal_ns >= sys_cpu_before->steal_ns &&
                                 sys_cpu_after->total_ns >= sys_cpu_before->total_ns;
    const auto steal_delta_ns = steal_available ? sys_cpu_after->steal_ns - sys_cpu_before->steal_ns : 0U;
    const auto total_delta_ns = steal_available ? sys_cpu_after->total_ns - sys_cpu_before->total_ns : 0U;
    const bool steal_pct_available = steal_available && total_delta_ns > 0U;
    const double steal_pct = steal_pct_available
        ? (static_cast<double>(steal_delta_ns) * 100.0 / static_cast<double>(total_delta_ns))
        : 0.0;

    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12)
            << "{\"observationWindowMs\":" << observation_window_ms
            << ",\"targetCpuChunkUs\":" << target_cpu_chunk_us
            << ",\"chunkCount\":" << chunk_count
            << ",\"updatesPerChunk\":" << updates_per_chunk
            << ",\"workUpdatesPerSecond\":" << work_per_second
            << ",\"wallElapsedNs\":" << wall_elapsed_ns
            << ",\"threadCpuElapsedNs\":" << thread_cpu_elapsed_ns
            << ",\"effectiveCpuPercentOfWall\":" << effective_cpu_percent
            << ",\"p50SchedulingGapNs\":" << p50_gap_ns
            << ",\"p95SchedulingGapNs\":" << p95_gap_ns
            << ",\"p99SchedulingGapNs\":" << p99_gap_ns
            << ",\"maxSchedulingGapNs\":" << max_gap_ns
            << ",\"pauseThresholdNs\":" << pause_threshold_ns
            << ",\"suspectedPauseCount\":" << pause_count
            << ",\"systemStealTimeCountersAvailable\":" << (steal_available ? "true" : "false")
            << ",\"systemStealTimeSource\":\""
            << (steal_available ? "proc_stat_cpu_steal" : "unavailable") << '\"'
            << ",\"systemStealTimeDeltaNs\":";
    if (steal_available) metrics << steal_delta_ns;
    else metrics << "null";
    metrics << ",\"systemTotalCpuTimeDeltaNs\":";
    if (steal_available) metrics << total_delta_ns;
    else metrics << "null";
    metrics << ",\"systemStealPercent\":";
    if (steal_pct_available) metrics << steal_pct;
    else metrics << "null";
    metrics << '}';

    return MakeResult("CPU_011_VCPU_WAIT", "011. Ожидание vCPU", "effectiveCpuPercentOfWall", "%",
                      effective_cpu_percent, checksum,
                      "Доля CPU-времени вычислительного потока в wall time и интервалы без исполнения; Linux steal читается как агрегат ОС, host ready напрямую недоступен",
                      metrics.str());
}

// Guest-visible memory probes deliberately report workload behavior, not hardware
// cache events, DRAM-controller traffic, or physical-host placement.
std::uint64_t SystemPageSize() {
#if defined(_WIN32)
    SYSTEM_INFO info{};
    GetSystemInfo(&info);
    return info.dwPageSize;
#elif defined(__linux__) || defined(__APPLE__)
    const auto value = sysconf(_SC_PAGESIZE);
    return value > 0 ? static_cast<std::uint64_t>(value) : 0U;
#else
    return 0U;
#endif
}

std::uint64_t MedianChainLatency(const volatile std::uint32_t* links,
                                 const std::uint32_t start,
                                 const std::uint64_t steps,
                                 const std::uint32_t samples,
                                 std::uint64_t& checksum) {
    std::vector<std::uint64_t> times;
    times.reserve(samples);
    for (std::uint32_t sample = 0; sample < samples; ++sample) {
        auto current = start;
        const auto begin = Clock::now();
        for (std::uint64_t step = 0; step < steps; ++step) {
            current = links[current];
        }
        const auto end = Clock::now();
        checksum = (checksum * 0x100000001B3ULL) ^ current ^ sample;
        const auto elapsed_ns = static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(end - begin).count());
        times.push_back(elapsed_ns / steps);
    }
    return Median(std::move(times));
}

std::uint32_t BuildRandomChain(std::uint32_t* links, const std::size_t count,
                               const std::uint32_t seed) {
    std::vector<std::uint32_t> order(count);
    std::iota(order.begin(), order.end(), 0U);
    std::mt19937 random(seed);
    std::shuffle(order.begin(), order.end(), random);
    for (std::size_t i = 0; i < count; ++i) {
        links[order[i]] = order[(i + 1U) % count];
    }
    return order.front();
}

DiagnosticResult CacheLatency(const DiagnosticConfig& config) {
    const auto requested_steps = config.arg1 == 0U ? 200'000U : config.arg1;
    const auto samples = static_cast<std::uint32_t>(config.arg2 == 0U ? 3U : config.arg2);
    if (requested_steps < 1'000U || requested_steps > 2'000'000U || samples < 1U || samples > 9U) {
        throw std::invalid_argument("CPU_018 expects 1000..2000000 dependent loads and 1..9 samples");
    }
    constexpr std::array<std::uint64_t, 5> working_sets{{4U << 10U, 32U << 10U, 256U << 10U,
                                                        2U << 20U, 16U << 20U}};
    std::vector<std::uint64_t> latency;
    std::uint64_t checksum = 0;
    std::ostringstream series;
    series.imbue(std::locale::classic());
    series << '[';
    for (std::size_t i = 0; i < working_sets.size(); ++i) {
        const auto count = static_cast<std::size_t>(working_sets[i] / sizeof(std::uint32_t));
        std::vector<std::uint32_t> links(count);
        const auto start = BuildRandomChain(links.data(), count, static_cast<std::uint32_t>(0x018U + i));
        const auto steps = std::max<std::uint64_t>(requested_steps, static_cast<std::uint64_t>(count));
        const auto median_ns = MedianChainLatency(links.data(), start, steps, samples, checksum);
        latency.push_back(median_ns);
        if (i != 0U) series << ',';
        series << "{\"workingSetBytes\":" << working_sets[i]
               << ",\"stepsPerSample\":" << steps
               << ",\"medianNsPerDependentLoad\":" << median_ns << '}';
    }
    series << ']';
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << "{\"workingSets\":" << series.str()
            << ",\"largestWorkingSetNsPerAccess\":" << latency.back()
            << ",\"hardwareCacheMissCountersAvailable\":false}";
    return MakeResult("CPU_018_CACHE_LATENCY", "018. Задержка кэша и памяти",
                      "largestWorkingSetNsPerAccess", "нс/доступ", static_cast<double>(latency.back()),
                      checksum, "Зависимый случайный обход наборов от 4 КиБ до 16 МиБ; результат отражает гостевую нагрузку, аппаратные промахи и точная граница LLC не читаются",
                      metrics.str());
}

struct StreamStats {
    std::uint64_t bytes = 0;
    std::uint64_t checksum = 0;
};

StreamStats RunMemoryStream(std::vector<std::uint64_t>& memory,
                            const std::uint32_t workers,
                            const std::uint32_t duration_ms,
                            const bool write) {
    std::atomic<bool> start{false};
    std::atomic<bool> stop{false};
    std::atomic<std::uint32_t> ready{0U};
    std::vector<StreamStats> per_worker(workers);
    std::vector<std::thread> threads;
    const auto words_per_worker = memory.size() / workers;
    for (std::uint32_t worker = 0; worker < workers; ++worker) {
        threads.emplace_back([&, worker] {
            ready.fetch_add(1U, std::memory_order_release);
            while (!start.load(std::memory_order_acquire)) std::this_thread::yield();
            auto* base = memory.data() + static_cast<std::size_t>(worker) * words_per_worker;
            const auto words = worker + 1U == workers ? memory.size() - static_cast<std::size_t>(worker) * words_per_worker
                                                      : words_per_worker;
            auto* volatile_words = reinterpret_cast<volatile std::uint64_t*>(base);
            std::uint64_t bytes = 0U;
            std::uint64_t checksum = 0U;
            std::uint64_t pass = 0U;
            do {
                for (std::size_t index = 0; index < words; ++index) {
                    if (write) {
                        const auto value = 0x9E3779B97F4A7C15ULL ^ (pass + index + worker);
                        volatile_words[index] = value;
                        checksum ^= value + index;
                    } else {
                        checksum += volatile_words[index] ^ (index + pass);
                    }
                }
                bytes += static_cast<std::uint64_t>(words) * sizeof(std::uint64_t);
                ++pass;
            } while (!stop.load(std::memory_order_relaxed));
            per_worker[worker] = {bytes, checksum};
        });
    }
    while (ready.load(std::memory_order_acquire) != workers) std::this_thread::yield();
    const auto began = Clock::now();
    start.store(true, std::memory_order_release);
    std::this_thread::sleep_for(std::chrono::milliseconds(duration_ms));
    stop.store(true, std::memory_order_relaxed);
    for (auto& thread : threads) thread.join();
    // Workers finish their current full pass after stop is signaled. Include
    // that bounded tail in the elapsed time so its bytes do not inflate the
    // reported throughput.
    const auto finished = Clock::now();
    StreamStats result;
    for (std::uint32_t worker = 0; worker < workers; ++worker) {
        result.bytes += per_worker[worker].bytes;
        result.checksum ^= per_worker[worker].checksum + worker;
    }
    const auto elapsed = std::max<std::int64_t>(1, std::chrono::duration_cast<std::chrono::nanoseconds>(finished - began).count());
    result.bytes = static_cast<std::uint64_t>(static_cast<long double>(result.bytes) *
                                              1'000'000'000.0L /
                                              static_cast<long double>(elapsed));
    return result;
}

DiagnosticResult MemoryBandwidth(const DiagnosticConfig& config, const bool write) {
    const auto memory_mib = config.arg1 == 0U ? 32U : config.arg1;
    const auto duration_ms = static_cast<std::uint32_t>(config.arg2 == 0U ? 100U : config.arg2);
    if (memory_mib < 4U || memory_mib > 128U || duration_ms < 20U || duration_ms > 1'000U) {
        throw std::invalid_argument("CPU_019/020 expects 4..128 MiB and a 20..1000 ms window");
    }
    const auto word_count = static_cast<std::size_t>(memory_mib) * 1024U * 1024U / sizeof(std::uint64_t);
    std::vector<std::uint64_t> memory(word_count, 0xA5A5A5A5A5A5A5A5ULL);
    const auto available_workers = std::max<std::uint32_t>(1U, std::thread::hardware_concurrency());
    const auto max_workers = std::min<std::uint32_t>(4U, available_workers);
    std::vector<std::uint32_t> counts{1U};
    if (max_workers >= 2U) counts.push_back(2U);
    if (max_workers >= 4U) counts.push_back(4U);
    std::uint64_t checksum = 0U;
    std::ostringstream series;
    series.imbue(std::locale::classic());
    series << '[';
    double best_gib_per_second = 0.0;
    std::uint32_t best_workers = 1U;
    for (std::size_t i = 0; i < counts.size(); ++i) {
        const auto stats = RunMemoryStream(memory, counts[i], duration_ms, write);
        const auto gib_per_second = static_cast<double>(stats.bytes) / static_cast<double>(1ULL << 30U);
        checksum ^= stats.checksum;
        if (gib_per_second > best_gib_per_second) {
            best_gib_per_second = gib_per_second;
            best_workers = counts[i];
        }
        if (i != 0U) series << ',';
        series << "{\"workers\":" << counts[i] << ",\"guestGiBPerSecond\":"
               << gib_per_second << ",\"checksum\":" << stats.checksum << '}';
    }
    series << ']';
    const auto code = write ? "CPU_020_MEMORY_WRITE_BANDWIDTH" : "CPU_019_MEMORY_READ_BANDWIDTH";
    const auto name = write ? "020. Скорость записи в память" : "019. Скорость чтения памяти";
    const auto metric = write ? "maxWriteBandwidthGiBPerSecond" : "maxReadBandwidthGiBPerSecond";
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12) << "{\"workingSetBytes\":" << memory_mib * 1024U * 1024U
            << ",\"windowMs\":" << duration_ms << ",\"bestWorkerCount\":" << best_workers
            << ",\"" << metric << "\":" << best_gib_per_second
            << ",\"workerResults\":" << series.str() << '}';
    return MakeResult(code, name, metric, "ГиБ/с", best_gib_per_second, checksum,
                      write ? "Полезные записи в гостевой буфер с повторным проходом; контроллер DRAM, write-combining и физический трафик не измеряются"
                            : "Последовательное чтение гостевого буфера с повторным проходом; точный LLC и трафик DRAM не определяются",
                      metrics.str());
}

DiagnosticResult MemoryContentionLatency(const DiagnosticConfig& config) {
    const auto requested_steps = config.arg1 == 0U ? 300'000U : config.arg1;
    const auto chain_mib = config.arg2 == 0U ? 8U : config.arg2;
    if (requested_steps < 10'000U || requested_steps > 2'000'000U || chain_mib < 1U || chain_mib > 32U) {
        throw std::invalid_argument("CPU_021 expects 10000..2000000 dependent loads and a 1..32 MiB chain");
    }
    const auto count = static_cast<std::size_t>(chain_mib) * 1024U * 1024U / sizeof(std::uint32_t);
    std::vector<std::uint32_t> links(count);
    const auto start = BuildRandomChain(links.data(), count, 0x021U);
    constexpr std::size_t stream_words = (32U * 1024U * 1024U) / sizeof(std::uint64_t);
    std::vector<std::uint64_t> stream(stream_words, 0x0123456789ABCDEFULL);
    std::uint64_t checksum = 0U;
    const auto baseline = MedianChainLatency(links.data(), start, requested_steps, 3U, checksum);
    std::atomic<bool> ready{false};
    std::atomic<bool> stop{false};
    std::uint64_t stream_bytes = 0U;
    std::uint64_t stream_checksum = 0U;
    Clock::time_point stream_started;
    Clock::time_point stream_finished;
    std::thread background([&] {
        volatile std::uint64_t* data = stream.data();
        stream_started = Clock::now();
        ready.store(true, std::memory_order_release);
        while (!stop.load(std::memory_order_acquire)) {
            for (std::size_t i = 0; i < stream.size(); ++i) stream_checksum += data[i] ^ i;
            stream_bytes += static_cast<std::uint64_t>(stream.size()) * sizeof(std::uint64_t);
        }
        stream_finished = Clock::now();
    });
    while (!ready.load(std::memory_order_acquire)) std::this_thread::yield();
    const auto contended = MedianChainLatency(links.data(), start, requested_steps, 3U, checksum);
    stop.store(true, std::memory_order_release);
    background.join();
    const auto stream_elapsed_ns = std::max<std::int64_t>(1,
        std::chrono::duration_cast<std::chrono::nanoseconds>(stream_finished - stream_started).count());
    const double bandwidth_gib_per_second = static_cast<double>(stream_bytes) /
        (1024.0 * 1024.0 * 1024.0) /
        (static_cast<double>(stream_elapsed_ns) / 1'000'000'000.0);
    const double slowdown_percent = baseline == 0U ? 0.0
        : (static_cast<double>(contended) / static_cast<double>(baseline) - 1.0) * 100.0;
    checksum ^= stream_checksum;
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12) << "{\"chainWorkingSetBytes\":" << chain_mib * 1024U * 1024U
            << ",\"dependentLoads\":" << requested_steps
            << ",\"baselineNsPerAccess\":" << baseline
            << ",\"underLoadNsPerAccess\":" << contended
            << ",\"latencyIncreasePercent\":" << slowdown_percent
            << ",\"backgroundGuestReadGiBPerSecond\":" << bandwidth_gib_per_second << '}';
    return MakeResult("CPU_021_MEMORY_CONTENTION_LATENCY", "021. Задержка памяти под нагрузкой",
                      "underLoadNsPerAccess", "нс/доступ", static_cast<double>(contended), checksum,
                      "Сравнивается зависимый обход до и во время гостевого последовательного читателя; рабочие наборы и scheduler влияют, а аппаратный DRAM-трафик не читается",
                      metrics.str());
}

DiagnosticResult TlbPressure(const DiagnosticConfig& config) {
    const auto requested_steps = config.arg1 == 0U ? 200'000U : config.arg1;
    const auto pages_requested = config.arg2 == 0U ? 2'048U : config.arg2;
    const auto page_size = SystemPageSize();
    if (requested_steps < 10'000U || requested_steps > 10'000'000U || pages_requested < 16U || pages_requested > 8'192U) {
        throw std::invalid_argument("CPU_022 expects 10000..10000000 dependent loads and 16..8192 pages");
    }
    if (page_size < sizeof(std::uint32_t) || page_size > 1U << 20U) {
        return Unavailable("CPU_022_TLB_PRESSURE", "022. Давление на трансляцию страниц", "pageStrideNsPerAccess",
                           "ОС не предоставила допустимый размер страницы");
    }
    const auto footprint = static_cast<std::uint64_t>(pages_requested) * page_size;
    if (footprint > (128U << 20U)) {
        throw std::invalid_argument("CPU_022 maximum page-stride footprint is 128 MiB");
    }
    const auto pages = static_cast<std::size_t>(pages_requested);
    const auto count = static_cast<std::size_t>(footprint / sizeof(std::uint32_t));
    std::vector<std::uint32_t> links(count, 0U);
    std::vector<std::uint32_t> order(pages);
    std::iota(order.begin(), order.end(), 0U);
    std::mt19937 random(0x022U);
    std::shuffle(order.begin(), order.end(), random);
    const auto words_per_page = static_cast<std::size_t>(page_size / sizeof(std::uint32_t));
    for (std::size_t i = 0; i < pages; ++i) {
        const auto current = static_cast<std::size_t>(order[i]) * words_per_page;
        const auto next = static_cast<std::size_t>(order[(i + 1U) % pages]) * words_per_page;
        links[current] = static_cast<std::uint32_t>(next);
    }
    const auto steps = std::max<std::uint64_t>(requested_steps, static_cast<std::uint64_t>(pages) * 32U);
    std::uint64_t checksum = 0U;
    const auto median_ns = MedianChainLatency(links.data(), order.front() * static_cast<std::uint32_t>(words_per_page),
                                              steps, 3U, checksum);
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << "{\"pageSizeBytes\":" << page_size << ",\"pagesInRandomChain\":" << pages
            << ",\"workingSetBytes\":" << footprint << ",\"stepsPerSample\":" << steps
            << ",\"pageStrideNsPerAccess\":" << median_ns
            << ",\"hardwareTlbCountersAvailable\":false}";
    return MakeResult("CPU_022_TLB_PRESSURE", "022. Давление на трансляцию страниц",
                      "pageStrideNsPerAccess", "нс/доступ", static_cast<double>(median_ns), checksum,
                      "Случайный зависимый обход одной позиции на ОС-страницу; это гостевой proxy и он не подтверждает аппаратные TLB misses или page-walk события",
                      metrics.str());
}

struct AdjacentAtomicCounters {
    std::atomic<std::uint64_t> values[2]{};
};

struct alignas(128) PaddedAtomicCounter {
    std::atomic<std::uint64_t> value{0U};
};

std::pair<double, std::uint64_t> MeasureTwoCounters(std::atomic<std::uint64_t>& first,
                                                    std::atomic<std::uint64_t>& second,
                                                    const std::uint64_t iterations) {
    std::atomic<bool> start{false};
    std::array<std::uint64_t, 2> checksums{};
    auto run = [&](const std::uint32_t index) {
        while (!start.load(std::memory_order_acquire)) std::this_thread::yield();
        for (std::uint64_t i = 0; i < iterations; ++i) {
            auto& counter = index == 0U ? first : second;
            counter.fetch_add(1U, std::memory_order_relaxed);
        }
        checksums[index] = (index == 0U ? first : second).load(std::memory_order_relaxed);
    };
    std::thread one(run, 0U);
    std::thread two(run, 1U);
    const auto began = Clock::now();
    start.store(true, std::memory_order_release);
    one.join();
    two.join();
    const auto elapsed = std::max<std::int64_t>(1, std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - began).count());
    return {static_cast<double>(iterations * 2U) * 1'000'000'000.0 / static_cast<double>(elapsed),
            checksums[0] ^ (checksums[1] << 1U)};
}

DiagnosticResult FalseSharing(const DiagnosticConfig& config) {
    const auto iterations = config.arg1 == 0U ? 500'000U : config.arg1;
    if (iterations < 10'000U || iterations > 5'000'000U) {
        throw std::invalid_argument("CPU_023 expects 10000..5000000 atomic increments per worker");
    }
    if (std::thread::hardware_concurrency() < 2U) {
        return Unavailable("CPU_023_FALSE_SHARING", "023. Совместное использование линии кэша",
                           "separatedCounterOpsPerSecond", "ОС сообщает менее двух аппаратных потоков для парного прогона");
    }
    AdjacentAtomicCounters adjacent;
    PaddedAtomicCounter padded_one;
    PaddedAtomicCounter padded_two;
    const auto shared = MeasureTwoCounters(adjacent.values[0], adjacent.values[1], iterations);
    const auto separate = MeasureTwoCounters(padded_one.value, padded_two.value, iterations);
    const auto percent = shared.first == 0.0 ? 0.0 : separate.first * 100.0 / shared.first;
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12) << "{\"iterationsPerWorker\":" << iterations
            << ",\"adjacentCounterOpsPerSecond\":" << shared.first
            << ",\"separatedCounterOpsPerSecond\":" << separate.first
            << ",\"separatedPercentOfAdjacent\":" << percent
            << ",\"counterSeparationBytes\":128"
            << ",\"hardwareCoherenceCountersAvailable\":false}";
    return MakeResult("CPU_023_FALSE_SHARING", "023. Совместное использование линии кэша",
                      "separatedCounterOpsPerSecond", "ops/с", separate.first,
                      shared.second ^ separate.second,
                      "Два потока выполняют атомарные приращения соседних и разнесённых счётчиков; ОС-раскладка и атомики влияют, события когерентности не читаются",
                      metrics.str());
}

#if defined(__linux__)
struct MappedMemory {
    void* data = MAP_FAILED;
    std::size_t size = 0U;
    ~MappedMemory() { if (data != MAP_FAILED) munmap(data, size); }
    bool Allocate(const std::size_t bytes) {
        data = mmap(nullptr, bytes, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (data == MAP_FAILED) return false;
        size = bytes;
        return true;
    }
};

bool ParseUnsignedList(const std::string& text, std::vector<unsigned int>& values) {
    std::istringstream parts(text);
    std::string part;
    while (std::getline(parts, part, ',')) {
        const auto dash = part.find('-');
        try {
            const auto first = std::stoul(part.substr(0, dash));
            const auto last = dash == std::string::npos ? first : std::stoul(part.substr(dash + 1U));
            if (last < first || last - first > 4'096U) return false;
            for (auto value = first; value <= last; ++value) values.push_back(static_cast<unsigned int>(value));
        } catch (...) { return false; }
    }
    return !values.empty();
}

std::vector<unsigned int> OnlineNumaNodes() {
    std::ifstream online("/sys/devices/system/node/online");
    std::string list;
    std::vector<unsigned int> nodes;
    if (online && online >> list) ParseUnsignedList(list, nodes);
    return nodes;
}

std::optional<int> FirstCpuInNumaNode(const unsigned int node) {
    std::ifstream cpu_list("/sys/devices/system/node/node" + std::to_string(node) + "/cpulist");
    std::string list;
    std::vector<int> cpus;
    if (!cpu_list || !(cpu_list >> list) || !ParseCpuList(list, cpus)) return std::nullopt;
    cpu_set_t allowed{};
    if (sched_getaffinity(0, sizeof(allowed), &allowed) != 0) return std::nullopt;
    for (const auto cpu : cpus) if (CPU_ISSET(cpu, &allowed)) return cpu;
    return std::nullopt;
}

bool BindMappedPagesToNode(void* data, const std::size_t bytes, const unsigned int node) {
    const auto bits = static_cast<unsigned int>(sizeof(unsigned long) * CHAR_BIT);
    std::vector<unsigned long> mask(static_cast<std::size_t>(node / bits) + 1U, 0UL);
    mask[node / bits] |= 1UL << (node % bits);
    const auto maxnode = node + 1U;
    return syscall(SYS_mbind, data, bytes, MPOL_BIND, mask.data(), maxnode, 0U) == 0;
}

class ScopedCpuAffinity {
public:
    explicit ScopedCpuAffinity(const int cpu) {
        cpu_set_t target{};
        CPU_ZERO(&saved_);
        CPU_ZERO(&target);
        if (cpu < 0 || cpu >= CPU_SETSIZE || sched_getaffinity(0, sizeof(saved_), &saved_) != 0) return;
        CPU_SET(cpu, &target);
        active_ = sched_setaffinity(0, sizeof(target), &target) == 0;
    }
    ~ScopedCpuAffinity() { if (active_) sched_setaffinity(0, sizeof(saved_), &saved_); }
    bool active() const { return active_; }
private:
    cpu_set_t saved_{};
    bool active_ = false;
};

std::uint64_t MeasureMappedReadBandwidth(const volatile std::uint64_t* data,
                                         const std::size_t words,
                                         const std::uint32_t duration_ms,
                                         std::uint64_t& checksum) {
    std::uint64_t bytes = 0U;
    const auto deadline = Clock::now() + std::chrono::milliseconds(duration_ms);
    do {
        for (std::size_t i = 0; i < words; ++i) checksum += data[i] ^ i;
        bytes += static_cast<std::uint64_t>(words) * sizeof(std::uint64_t);
    } while (Clock::now() < deadline);
    const auto elapsed = std::max<std::int64_t>(1, std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - (deadline - std::chrono::milliseconds(duration_ms))).count());
    return static_cast<std::uint64_t>(static_cast<long double>(bytes) * 1'000'000'000.0L /
                                      static_cast<long double>(elapsed));
}
#endif

DiagnosticResult NumaLatency(const DiagnosticConfig& config) {
    const auto steps = config.arg1 == 0U ? 100'000U : config.arg1;
    const auto memory_mib = config.arg2 == 0U ? 8U : config.arg2;
    constexpr auto code = "CPU_014_NUMA_REMOTE_LATENCY";
    constexpr auto name = "014. Задержка удалённой NUMA-памяти";
    if (steps < 10'000U || steps > 5'000'000U || memory_mib < 1U || memory_mib > 16U) {
        throw std::invalid_argument("CPU_014 expects 10000..5000000 dependent loads and a 1..16 MiB chain");
    }
#if defined(__linux__)
    const auto nodes = OnlineNumaNodes();
    if (nodes.size() < 2U) return Unavailable(code, name, "remoteNsPerAccess",
        "Linux guest exposes fewer than two online NUMA nodes; remote NUMA access was not tested");
    const auto cpu = FirstCpuInNumaNode(nodes[0]);
    if (!cpu) return Unavailable(code, name, "remoteNsPerAccess",
        "The current process has no allowed CPU in the first guest NUMA node");
    const auto bytes = static_cast<std::size_t>(memory_mib) * 1024U * 1024U;
    MappedMemory local;
    MappedMemory remote;
    if (!local.Allocate(bytes) || !remote.Allocate(bytes)) return Unavailable(code, name, "remoteNsPerAccess",
        "Linux could not reserve the bounded anonymous NUMA test buffers");
    if (!BindMappedPagesToNode(local.data, bytes, nodes[0]) || !BindMappedPagesToNode(remote.data, bytes, nodes[1])) {
        return Unavailable(code, name, "remoteNsPerAccess",
            "Linux mbind could not request strict guest page placement on both online nodes");
    }
    auto* local_links = static_cast<std::uint32_t*>(local.data);
    auto* remote_links = static_cast<std::uint32_t*>(remote.data);
    const auto count = bytes / sizeof(std::uint32_t);
    const auto local_start = BuildRandomChain(local_links, count, 0x014U);
    const auto remote_start = BuildRandomChain(remote_links, count, 0x114U);
    ScopedCpuAffinity pin(*cpu);
    if (!pin.active()) return Unavailable(code, name, "remoteNsPerAccess",
        "Linux refused to pin the measuring thread to a CPU in the first guest NUMA node");
    std::uint64_t checksum = 0U;
    const auto effective_steps = std::max<std::uint64_t>(steps, static_cast<std::uint64_t>(count));
    const auto local_ns = MedianChainLatency(local_links, local_start, effective_steps, 3U, checksum);
    const auto remote_ns = MedianChainLatency(remote_links, remote_start, effective_steps, 3U, checksum);
    const auto ratio = local_ns == 0U ? 0.0 : static_cast<double>(remote_ns) / static_cast<double>(local_ns);
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12) << "{\"guestLocalNode\":" << nodes[0] << ",\"guestRemoteNode\":" << nodes[1]
            << ",\"measurementCpu\":" << *cpu << ",\"workingSetBytesPerNode\":" << bytes
            << ",\"stepsPerSample\":" << effective_steps << ",\"localNsPerAccess\":" << local_ns
            << ",\"remoteNsPerAccess\":" << remote_ns << ",\"remoteToLocalRatio\":" << ratio
            << ",\"placementRequestedWithMbind\":true}";
    return MakeResult(code, name, "remoteNsPerAccess", "нс/доступ", static_cast<double>(remote_ns), checksum,
        "Измеряется зависимый обход с CPU в гостевом node 0 и памятью, запрошенной через mbind в nodes 0/1; миграция и физическое размещение гипервизора не проверяются",
        metrics.str());
#else
    (void)steps; (void)memory_mib;
    return Unavailable(code, name, "remoteNsPerAccess",
        "Доступная платформенная реализация NUMA placement отсутствует; probe не выводит удалённую задержку из скорости памяти");
#endif
}

DiagnosticResult NumaBandwidth(const DiagnosticConfig& config) {
    const auto memory_mib = config.arg1 == 0U ? 4U : config.arg1;
    const auto duration_ms = static_cast<std::uint32_t>(config.arg2 == 0U ? 100U : config.arg2);
    constexpr auto code = "CPU_015_NUMA_BANDWIDTH";
    constexpr auto name = "015. Межузловая полоса NUMA";
    if (memory_mib < 4U || memory_mib > 128U || duration_ms < 20U || duration_ms > 1'000U) {
        throw std::invalid_argument("CPU_015 expects 4..128 MiB and a 20..1000 ms read window");
    }
#if defined(__linux__)
    const auto nodes = OnlineNumaNodes();
    if (nodes.size() < 2U) return Unavailable(code, name, "remoteReadGiBPerSecond",
        "Linux guest exposes fewer than two online NUMA nodes; inter-node bandwidth was not tested");
    const auto cpu = FirstCpuInNumaNode(nodes[0]);
    if (!cpu) return Unavailable(code, name, "remoteReadGiBPerSecond",
        "The current process has no allowed CPU in the first guest NUMA node");
    const auto page_size = SystemPageSize();
    const auto bytes = static_cast<std::size_t>(memory_mib) * 1024U * 1024U;
    MappedMemory local;
    MappedMemory remote;
    if (!local.Allocate(bytes) || !remote.Allocate(bytes)) return Unavailable(code, name, "remoteReadGiBPerSecond",
        "Linux could not reserve the bounded guest NUMA buffers");
    if (!BindMappedPagesToNode(local.data, bytes, nodes[0]) || !BindMappedPagesToNode(remote.data, bytes, nodes[1])) {
        return Unavailable(code, name, "remoteReadGiBPerSecond",
            "Linux mbind could not request guest page placement on both online nodes");
    }
    for (std::size_t i = 0; i < bytes; i += sizeof(std::uint64_t)) {
        static_cast<std::uint64_t*>(local.data)[i / sizeof(std::uint64_t)] = i ^ 0x0150A5A5U;
        static_cast<std::uint64_t*>(remote.data)[i / sizeof(std::uint64_t)] = i ^ 0x0151A5A5U;
    }
    ScopedCpuAffinity pin(*cpu);
    if (!pin.active()) return Unavailable(code, name, "remoteReadGiBPerSecond",
        "Linux refused to pin the measuring thread to a CPU in the first guest NUMA node");
    std::uint64_t checksum = 0U;
    const auto words = bytes / sizeof(std::uint64_t);
    const auto local_bps = MeasureMappedReadBandwidth(static_cast<volatile std::uint64_t*>(local.data), words,
                                                       duration_ms, checksum);
    const auto remote_bps = MeasureMappedReadBandwidth(static_cast<volatile std::uint64_t*>(remote.data), words,
                                                        duration_ms, checksum);
    const auto local_gib = static_cast<double>(local_bps) / static_cast<double>(1ULL << 30U);
    const auto remote_gib = static_cast<double>(remote_bps) / static_cast<double>(1ULL << 30U);
    std::ostringstream metrics;
    metrics.imbue(std::locale::classic());
    metrics << std::setprecision(12) << "{\"guestLocalNode\":" << nodes[0] << ",\"guestRemoteNode\":" << nodes[1]
            << ",\"measurementCpu\":" << *cpu << ",\"workingSetBytesPerNode\":" << bytes
            << ",\"pageSizeBytes\":" << page_size << ",\"localReadGiBPerSecond\":" << local_gib
            << ",\"remoteReadGiBPerSecond\":" << remote_gib << ",\"placementRequestedWithMbind\":true}";
    return MakeResult(code, name, "remoteReadGiBPerSecond", "ГиБ/с", remote_gib, checksum,
        "Однопоточное чтение гостевых страниц, привязанных через mbind, с CPU в node 0; это guest NUMA path, а физическая межсокетная полоса хоста не выводится",
        metrics.str());
#else
    (void)memory_mib; (void)duration_ms;
    return Unavailable(code, name, "remoteReadGiBPerSecond",
        "Доступная платформенная реализация NUMA placement отсутствует; guest inter-node bandwidth не измеряется");
#endif
}

#if defined(__linux__)
struct ProcessFaults {
    std::uint64_t minor = 0U;
    std::uint64_t major = 0U;
};

std::optional<ProcessFaults> ReadProcessFaults() {
    std::ifstream stat("/proc/self/stat");
    std::string line;
    if (!stat || !std::getline(stat, line)) return std::nullopt;
    const auto close = line.rfind(')');
    if (close == std::string::npos || close + 2U >= line.size()) return std::nullopt;
    std::istringstream fields(line.substr(close + 2U));
    std::string value;
    ProcessFaults result;
    // Remaining fields begin at field 3 (state); minflt and majflt are fields 10 and 12.
    for (unsigned int field = 3U; field <= 12U; ++field) {
        if (!(fields >> value)) return std::nullopt;
        if (field == 10U || field == 12U) {
            std::uint64_t parsed = 0U;
            try { parsed = std::stoull(value); } catch (...) { return std::nullopt; }
            if (field == 10U) result.minor = parsed;
            else result.major = parsed;
        }
    }
    return result;
}

std::optional<std::uint64_t> AvailableGuestMemoryBytes() {
    struct sysinfo info{};
    if (sysinfo(&info) != 0) return std::nullopt;
    return static_cast<std::uint64_t>(info.freeram + info.bufferram) * info.mem_unit;
}
#endif

DiagnosticResult GuestReclaim(const DiagnosticConfig& config) {
    const auto memory_mib = config.arg1 == 0U ? 2U : config.arg1;
    if (memory_mib < 1U || memory_mib > 4U) {
        throw std::invalid_argument("CPU_024 expects a bounded 1..4 MiB anonymous working set");
    }
    constexpr auto code = "CPU_024_GUEST_RECLAIM";
    constexpr auto name = "024. Повторное касание гостевой памяти";
#if defined(__linux__) && defined(MADV_DONTNEED)
    const auto page_size = SystemPageSize();
    const auto bytes = static_cast<std::size_t>(memory_mib) * 1024U * 1024U;
    const auto available = AvailableGuestMemoryBytes();
    if (!available || bytes > *available / 10U) return Unavailable(code, name, "refaultNsPerPage",
        "Недостаточно свободной памяти по гостевому sysinfo для безопасного буфера до 10% доступной памяти");
    MappedMemory buffer;
    if (!buffer.Allocate(bytes)) return Unavailable(code, name, "refaultNsPerPage",
        "Linux could not reserve the bounded anonymous working set");
    const auto pages = bytes / static_cast<std::size_t>(page_size);
    auto* data = static_cast<volatile std::uint64_t*>(buffer.data);
    for (std::size_t page = 0; page < pages; ++page) data[page * static_cast<std::size_t>(page_size) / sizeof(std::uint64_t)] = page ^ 0x024A5A5AU;
    const auto before = ReadProcessFaults();
    if (madvise(buffer.data, bytes, MADV_DONTNEED) != 0) return Unavailable(code, name, "refaultNsPerPage",
        "Linux MADV_DONTNEED не удалось для гостевого anonymous buffer");
    const auto began = Clock::now();
    std::uint64_t checksum = 0U;
    for (std::size_t page = 0; page < pages; ++page) {
        const auto word = page * static_cast<std::size_t>(page_size) / sizeof(std::uint64_t);
        data[word] = page ^ 0x024A5A5AU;
        checksum += data[word];
    }
    const auto elapsed = static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - began).count());
    const auto after = ReadProcessFaults();
    if (!before || !after) return Unavailable(code, name, "refaultNsPerPage",
        "Linux process fault counters in /proc/self/stat are unavailable");
    const auto minor = after->minor >= before->minor ? after->minor - before->minor : 0U;
    const auto major = after->major >= before->major ? after->major - before->major : 0U;
    const auto ns_per_page = pages == 0U ? 0U : elapsed / pages;
    std::ostringstream metrics;
    metrics << "{\"workingSetBytes\":" << bytes << ",\"pageSizeBytes\":" << page_size
            << ",\"pagesRefaulted\":" << pages << ",\"refaultNsPerPage\":" << ns_per_page
            << ",\"minorFaultDelta\":" << minor << ",\"majorFaultDelta\":" << major
            << ",\"guestMemoryPressureInduced\":false}";
    return MakeResult(code, name, "refaultNsPerPage", "нс/страницу", static_cast<double>(ns_per_page), checksum,
        "Измеряется повторное выделение нулевых страниц в пределах собственного буфера после MADV_DONTNEED; внешнее давление не создаётся, а direct reclaim этим результатом не утверждается",
        metrics.str());
#else
    (void)memory_mib;
    return Unavailable(code, name, "refaultNsPerPage",
        "Поддерживается только на Linux с MADV_DONTNEED и счётчиками /proc/self/stat; guest reclaim не выводится на этой ОС");
#endif
}

DiagnosticResult GuestSwapReturn(const DiagnosticConfig& config) {
    const auto memory_mib = config.arg1 == 0U ? 2U : config.arg1;
    if (memory_mib < 1U || memory_mib > 4U) {
        throw std::invalid_argument("CPU_025 expects a bounded 1..4 MiB anonymous working set");
    }
    constexpr auto code = "CPU_025_GUEST_SWAP_RETURN";
    constexpr auto name = "025. Возврат гостевых страниц после pageout";
#if defined(__linux__) && defined(MADV_PAGEOUT)
    const auto page_size = SystemPageSize();
    const auto bytes = static_cast<std::size_t>(memory_mib) * 1024U * 1024U;
    const auto available = AvailableGuestMemoryBytes();
    if (!available || bytes > *available / 10U) return Unavailable(code, name, "swapInNsPerPage",
        "Недостаточно свободной памяти по гостевому sysinfo для безопасного буфера до 10% доступной памяти");
    MappedMemory buffer;
    if (!buffer.Allocate(bytes)) return Unavailable(code, name, "swapInNsPerPage",
        "Linux could not reserve the bounded anonymous working set");
    const auto pages = bytes / static_cast<std::size_t>(page_size);
    auto* data = static_cast<volatile std::uint64_t*>(buffer.data);
    for (std::size_t page = 0; page < pages; ++page) {
        data[page * static_cast<std::size_t>(page_size) / sizeof(std::uint64_t)] =
            0x025D1CEULL ^ (page * 0x9E3779B9ULL);
    }
    if (madvise(buffer.data, bytes, MADV_PAGEOUT) != 0) return Unavailable(code, name, "swapInNsPerPage",
        "Linux MADV_PAGEOUT не удалось; проба не инициировала возврат страниц");
    const auto before = ReadProcessFaults();
    if (!before) return Unavailable(code, name, "swapInNsPerPage",
        "Linux process fault counters in /proc/self/stat are unavailable");
    std::vector<std::size_t> order(pages);
    std::iota(order.begin(), order.end(), 0U);
    std::mt19937 random(0x025U);
    std::shuffle(order.begin(), order.end(), random);
    const auto began = Clock::now();
    std::uint64_t checksum = 0U;
    for (const auto page : order) {
        const auto word = page * static_cast<std::size_t>(page_size) / sizeof(std::uint64_t);
        checksum += data[word];
    }
    const auto elapsed = static_cast<std::uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - began).count());
    const auto after = ReadProcessFaults();
    if (!after) return Unavailable(code, name, "swapInNsPerPage",
        "Linux process fault counters became unavailable during guest pageout test");
    const auto major = after->major >= before->major ? after->major - before->major : 0U;
    if (major == 0U) return Unavailable(code, name, "swapInNsPerPage",
        "Guest MADV_PAGEOUT completed but no process major faults were observed on reaccess; actual swap-in was not demonstrated");
    const auto ns_per_page = pages == 0U ? 0U : elapsed / pages;
    std::ostringstream metrics;
    metrics << "{\"workingSetBytes\":" << bytes << ",\"pageSizeBytes\":" << page_size
            << ",\"pagesReaccessed\":" << pages << ",\"swapInNsPerPage\":" << ns_per_page
            << ",\"majorFaultDelta\":" << major << ",\"pageoutRequested\":true"
            << ",\"checksum\":" << checksum << '}';
    return MakeResult(code, name, "swapInNsPerPage", "нс/страницу", static_cast<double>(ns_per_page), checksum,
        "Linux pageout запросился только для ограниченного буфера текущего процесса; major faults наблюдены при повторном обходе, но сам fault counter не различает тип backing store",
        metrics.str());
#else
    (void)memory_mib;
    return Unavailable(code, name, "swapInNsPerPage",
        "Поддерживается только на Linux с MADV_PAGEOUT и process major-fault counters; guest swap-in не измеряется на этой ОС");
#endif
}

} // namespace

DiagnosticResult RunDiagnostic(const std::string& probe_code, const DiagnosticConfig& config) {
    if (probe_code == "CPU_002_INDEPENDENT_INSTRUCTIONS") return IndependentInstructions(config);
    if (probe_code == "CPU_003_WAKE_LATENCY") return WakeLatency(config);
    if (probe_code == "CPU_004_READY_QUEUE") return ReadyQueue(config);
    if (probe_code == "CPU_005_CPU_QUOTA") return CpuQuota(config);
    if (probe_code == "CPU_006_SMT_COMPETITION") return SmtCompetition(config);
    if (probe_code == "CPU_007_CORE_MIGRATION") return CoreMigration(config);
    if (probe_code == "CPU_008_IDLE_RECOVERY") return IdleRecovery(config);
    if (probe_code == "CPU_009_SUSTAINED_SPEED") return SustainedSpeed(config);
    if (probe_code == "CPU_010_INTERRUPT_JITTER") return InterruptJitter(config);
    if (probe_code == "CPU_011_VCPU_WAIT") return VcpuWait(config);
    if (probe_code == "CPU_014_NUMA_REMOTE_LATENCY") return NumaLatency(config);
    if (probe_code == "CPU_015_NUMA_BANDWIDTH") return NumaBandwidth(config);
    if (probe_code == "CPU_018_CACHE_LATENCY") return CacheLatency(config);
    if (probe_code == "CPU_019_MEMORY_READ_BANDWIDTH") return MemoryBandwidth(config, false);
    if (probe_code == "CPU_020_MEMORY_WRITE_BANDWIDTH") return MemoryBandwidth(config, true);
    if (probe_code == "CPU_021_MEMORY_CONTENTION_LATENCY") return MemoryContentionLatency(config);
    if (probe_code == "CPU_022_TLB_PRESSURE") return TlbPressure(config);
    if (probe_code == "CPU_023_FALSE_SHARING") return FalseSharing(config);
    if (probe_code == "CPU_024_GUEST_RECLAIM") return GuestReclaim(config);
    if (probe_code == "CPU_025_GUEST_SWAP_RETURN") return GuestSwapReturn(config);
    if (probe_code == "DISK_026_DIRECT_RANDOM_4K") return RunDirectDisk4kDiagnostic(config);
    if (probe_code == "NET_073_TCP_RETRANSMIT") return RunNetTcpRetransmitDiagnostic(config);
    if (probe_code == "NET_075_DNS_LOOKUP") return RunNetDnsLookupDiagnostic(config);
    if (probe_code == "NET_071_TCP_FLOW_AND_RTT") return RunNetTcpLoopDiagnostic(config);
    throw std::invalid_argument("unknown CPU native diagnostic code: " + probe_code);
}

std::vector<DiagnosticResult> RunAllDiagnostics() {
    return {
        RunDiagnostic("CPU_002_INDEPENDENT_INSTRUCTIONS", {200'000U, 5U, 0U}),
        RunDiagnostic("CPU_003_WAKE_LATENCY", {25U, 10U, 0U}),
        RunDiagnostic("CPU_004_READY_QUEUE", {2U, 250U, 0U}),
        RunDiagnostic("CPU_005_CPU_QUOTA", {250U, 0U, 0U}),
        RunDiagnostic("CPU_006_SMT_COMPETITION", {250U, 0U, 0U}),
        RunDiagnostic("CPU_007_CORE_MIGRATION", {250U, 50'000U, 0U}),
        RunDiagnostic("CPU_008_IDLE_RECOVERY", {100U, 200'000U, 5U}),
        RunDiagnostic("CPU_009_SUSTAINED_SPEED", {3'000U, 250U, 0U}),
        RunDiagnostic("CPU_010_INTERRUPT_JITTER", {10'000U, 10U, 0U}),
        RunDiagnostic("CPU_011_VCPU_WAIT", {500U, 1'000U, 0U}),
        RunDiagnostic("CPU_014_NUMA_REMOTE_LATENCY", {20'000U, 2U, 0U}),
        RunDiagnostic("CPU_015_NUMA_BANDWIDTH", {4U, 20U, 0U}),
        RunDiagnostic("CPU_018_CACHE_LATENCY", {20'000U, 1U, 0U}),
        RunDiagnostic("CPU_019_MEMORY_READ_BANDWIDTH", {8U, 20U, 0U}),
        RunDiagnostic("CPU_020_MEMORY_WRITE_BANDWIDTH", {8U, 20U, 0U}),
        RunDiagnostic("CPU_021_MEMORY_CONTENTION_LATENCY", {30'000U, 2U, 0U}),
        RunDiagnostic("CPU_022_TLB_PRESSURE", {30'000U, 256U, 0U}),
        RunDiagnostic("CPU_023_FALSE_SHARING", {100'000U, 0U, 0U}),
        RunDiagnostic("CPU_024_GUEST_RECLAIM", {4U, 0U, 0U}),
        RunDiagnostic("CPU_025_GUEST_SWAP_RETURN", {4U, 0U, 0U})};
}

std::string ToJson(const DiagnosticResult& result) {
    std::ostringstream json;
    json.imbue(std::locale::classic());
    json << std::setprecision(12)
         << "{\"schemaVersion\":1"
         << ",\"componentVersion\":\"" << CPU_FREQUENCY_VERSION << "\""
         << ",\"probeCode\":\"" << detail::EscapeJson(result.probe_code) << "\""
         << ",\"probeName\":\"" << detail::EscapeJson(result.probe_name) << "\""
         << ",\"available\":" << (result.available ? "true" : "false")
         << ",\"status\":\"" << (result.available ? "Косвенный сигнал" : "Недоступно") << "\""
         << ",\"primaryMetric\":\"" << detail::EscapeJson(result.primary_metric) << "\""
         << ",\"primaryValue\":" << result.primary_value
         << ",\"primaryUnit\":\"" << detail::EscapeJson(result.primary_unit) << "\""
         << ",\"checksum\":" << result.checksum
         << ",\"details\":\"" << detail::EscapeJson(result.details) << "\""
         << ",\"measurements\":" << result.measurements_json << '}';
    return json.str();
}

std::string ToJson(const std::vector<DiagnosticResult>& results) {
    std::ostringstream json;
    json << '[';
    for (std::size_t i = 0; i < results.size(); ++i) {
        if (i != 0) json << ',';
        json << ToJson(results[i]);
    }
    json << ']';
    return json.str();
}

} // namespace cpu_frequency
