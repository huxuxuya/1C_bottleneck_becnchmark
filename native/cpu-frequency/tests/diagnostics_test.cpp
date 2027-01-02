#include "cpu_frequency/diagnostics.hpp"

#include <cmath>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

void Require(const bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

void CheckDiagnostic(const std::string& code,
                     const cpu_frequency::DiagnosticConfig& config,
                     const std::string& required_metric) {
    const auto result = cpu_frequency::RunDiagnostic(code, config);
    Require(result.probe_code == code, code + " returned a different probe code");
    Require(!result.probe_name.empty(), code + " did not return a probe name");
    Require(!result.primary_metric.empty(), code + " did not declare a primary metric");
    Require(!result.primary_unit.empty(), code + " did not declare a unit");
    Require(!result.details.empty(), code + " did not explain its evidence or limitation");
    Require(result.available || result.primary_value == 0.0, code + " unavailable result must not claim a measurement");
    Require(std::isfinite(result.primary_value), code + " returned a non-finite metric");
    const auto json = cpu_frequency::ToJson(result);
    Require(json.find("\"schemaVersion\":1") != std::string::npos, code + " has no result schema version");
    Require(json.find("\"probeCode\":\"" + code + "\"") != std::string::npos, code + " JSON lost its identity");
    if (result.available) {
        Require(json.find("\"" + required_metric + "\"") != std::string::npos,
                code + " omitted its diagnostic evidence");
    } else {
        Require(json.find("\"available\":false") != std::string::npos,
                code + " did not mark unsupported OS evidence unavailable");
    }
    std::cout << json << '\n';
}

} // namespace

int main() {
    try {
        using cpu_frequency::DiagnosticConfig;
        CheckDiagnostic("CPU_002_INDEPENDENT_INSTRUCTIONS", {20'000U, 3U, 0U}, "fourChainOpsPerSecond");
        CheckDiagnostic("CPU_003_WAKE_LATENCY", {3U, 1U, 0U}, "p95WakeLatenessNs");
        CheckDiagnostic("CPU_004_READY_QUEUE", {1U, 50U, 0U}, "p95ControlResponseNs");
        CheckDiagnostic("CPU_005_CPU_QUOTA", {10U, 0U, 0U}, "throttledUsecDelta");
        CheckDiagnostic("CPU_006_SMT_COMPETITION", {50U, 0U, 0U}, "smtThroughputPercentOfBaseline");
        CheckDiagnostic("CPU_007_CORE_MIGRATION", {50U, 1'000U, 0U}, "migrationCount");
        CheckDiagnostic("CPU_008_IDLE_RECOVERY", {1U, 10'000U, 3U}, "firstAfterIdleNsPerUpdate");
        CheckDiagnostic("CPU_009_SUSTAINED_SPEED", {50U, 10U, 0U}, "medianOpsPerSecond");
        CheckDiagnostic("CPU_010_INTERRUPT_JITTER", {1'000U, 10U, 0U}, "p999BlockDurationNs");
        const auto vcpu_wait = cpu_frequency::RunDiagnostic("CPU_011_VCPU_WAIT", {100U, 1'000U, 0U});
        Require(vcpu_wait.measurements_json.find("\"chunkCount\":100") != std::string::npos,
                "CPU_011 must report the configured number of CPU chunks");
        Require(vcpu_wait.measurements_json.find("\"threadCpuElapsedNs\":") != std::string::npos &&
                    vcpu_wait.measurements_json.find("\"p95SchedulingGapNs\":") != std::string::npos &&
                    vcpu_wait.measurements_json.find("\"systemStealTimeDeltaNs\":") != std::string::npos &&
                    vcpu_wait.measurements_json.find("\"systemTotalCpuTimeDeltaNs\":") != std::string::npos &&
                    vcpu_wait.measurements_json.find("\"systemStealPercent\":") != std::string::npos,
                "CPU_011 must report thread CPU time, scheduling gaps, and steal counters");
        if (vcpu_wait.available) {
            Require(vcpu_wait.primary_value > 0.0 && vcpu_wait.primary_value <= 100.0,
                    "CPU_011 effective CPU percentage must be in (0, 100]");
        }
        Require(vcpu_wait.checksum != 0U, "CPU_011 must produce a nonzero work checksum");
        CheckDiagnostic("CPU_011_VCPU_WAIT", {100U, 1'000U, 0U}, "effectiveCpuPercentOfWall");

        CheckDiagnostic("CPU_014_NUMA_REMOTE_LATENCY", {20'000U, 2U, 0U}, "remoteNsPerAccess");
        CheckDiagnostic("CPU_015_NUMA_BANDWIDTH", {4U, 20U, 0U}, "remoteReadGiBPerSecond");
        CheckDiagnostic("CPU_018_CACHE_LATENCY", {20'000U, 1U, 0U}, "largestWorkingSetNsPerAccess");
        CheckDiagnostic("CPU_019_MEMORY_READ_BANDWIDTH", {4U, 20U, 0U}, "maxReadBandwidthGiBPerSecond");
        CheckDiagnostic("CPU_020_MEMORY_WRITE_BANDWIDTH", {4U, 20U, 0U}, "maxWriteBandwidthGiBPerSecond");
        CheckDiagnostic("CPU_021_MEMORY_CONTENTION_LATENCY", {10'000U, 1U, 0U}, "underLoadNsPerAccess");
        CheckDiagnostic("CPU_022_TLB_PRESSURE", {10'000U, 64U, 0U}, "pageStrideNsPerAccess");
        CheckDiagnostic("CPU_023_FALSE_SHARING", {50'000U, 0U, 0U}, "separatedCounterOpsPerSecond");
        // Exercise the public no-argument defaults as well as the bounded
        // configuration used by RunAllDiagnostics.
        CheckDiagnostic("CPU_024_GUEST_RECLAIM", {0U, 0U, 0U}, "refaultNsPerPage");
        CheckDiagnostic("CPU_025_GUEST_SWAP_RETURN", {0U, 0U, 0U}, "swapInNsPerPage");
        const auto disk_4k = cpu_frequency::RunDiagnostic("DISK_026_DIRECT_RANDOM_4K", {8U, 100U, 50U});
        Require(disk_4k.measurements_json.find("\"directIoAvailable\":") != std::string::npos &&
                    disk_4k.measurements_json.find("\"ioMode\":") != std::string::npos,
                "DISK_026_DIRECT_RANDOM_4K must report directIoAvailable and ioMode");
        CheckDiagnostic("DISK_026_DIRECT_RANDOM_4K", {8U, 100U, 50U}, "randomReadP99LatencyUs");
        CheckDiagnostic("NET_073_TCP_RETRANSMIT", {100U, 0U, 0U}, "retransmitPercent");
        CheckDiagnostic("NET_075_DNS_LOOKUP", {3U, 0U, 0U}, "medianLookupUs");
        CheckDiagnostic("NET_071_TCP_FLOW_AND_RTT", {150U, 0U, 0U}, "singleFlowMbps");

        const auto all = cpu_frequency::RunAllDiagnostics();
        Require(all.size() == 20U, "RunAllDiagnostics must return all twenty scoped probes");
        const auto all_json = cpu_frequency::ToJson(all);
        for (const auto* code : {
                 "CPU_002_INDEPENDENT_INSTRUCTIONS", "CPU_003_WAKE_LATENCY", "CPU_004_READY_QUEUE",
                 "CPU_005_CPU_QUOTA", "CPU_006_SMT_COMPETITION", "CPU_007_CORE_MIGRATION",
                 "CPU_008_IDLE_RECOVERY", "CPU_009_SUSTAINED_SPEED", "CPU_010_INTERRUPT_JITTER",
                 "CPU_011_VCPU_WAIT", "CPU_014_NUMA_REMOTE_LATENCY", "CPU_015_NUMA_BANDWIDTH",
                 "CPU_018_CACHE_LATENCY", "CPU_019_MEMORY_READ_BANDWIDTH", "CPU_020_MEMORY_WRITE_BANDWIDTH",
                 "CPU_021_MEMORY_CONTENTION_LATENCY", "CPU_022_TLB_PRESSURE", "CPU_023_FALSE_SHARING",
                 "CPU_024_GUEST_RECLAIM", "CPU_025_GUEST_SWAP_RETURN"}) {
            Require(all_json.find(code) != std::string::npos, std::string("suite missed ") + code);
        }
        std::cout << "PASS: all twenty scoped native diagnostics executed and serialized\n";
        return EXIT_SUCCESS;
    } catch (const std::exception& error) {
        std::cerr << "FAIL: " << error.what() << '\n';
        return EXIT_FAILURE;
    }
}
