#include "cpu_frequency/diagnostics.hpp"
#include "cpu_frequency/workloads.hpp"

#include <cstdlib>
#include <iostream>
#include <string>

namespace {

void Expect(const bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAIL: " << message << '\n';
        std::exit(1);
    }
}

} // namespace

int main() {
    // 1. CPU_011 includes steal percentage fields.
    const auto vcpu = cpu_frequency::RunDiagnostic("CPU_011_VCPU_WAIT", {100U, 1'000U, 0U});
    Expect(vcpu.measurements_json.find("\"systemStealPercent\":") != std::string::npos,
           "CPU_011 missing systemStealPercent");
    Expect(vcpu.measurements_json.find("\"systemTotalCpuTimeDeltaNs\":") != std::string::npos,
           "CPU_011 missing systemTotalCpuTimeDeltaNs");

    // 2. DISK_026_DIRECT_RANDOM_4K returns honest ioMode and directIoAvailable.
    const auto disk = cpu_frequency::RunDiagnostic("DISK_026_DIRECT_RANDOM_4K", {8U, 100U, 50U});
    Expect(disk.probe_code == "DISK_026_DIRECT_RANDOM_4K", "unexpected disk probe code");
    Expect(disk.measurements_json.find("\"directIoAvailable\":") != std::string::npos,
           "DISK_026 missing directIoAvailable");
    Expect(disk.measurements_json.find("\"ioMode\":") != std::string::npos,
           "DISK_026 missing ioMode");

    // 3. Individual profile runners via RunProfileJson.
    const std::string cpu = cpu_frequency::RunProfileJson("{\"profile\":\"cpu_workloads\",\"maxThreads\":2}");
    Expect(cpu.find("\"intBranchMs\":") != std::string::npos, "cpu_workloads missing intBranchMs");
    Expect(cpu.find("\"sha256Ms\":") != std::string::npos, "cpu_workloads missing sha256Ms");
    Expect(cpu.find("\"scaling\":[") != std::string::npos, "cpu_workloads missing scaling");

    const std::string mem = cpu_frequency::RunProfileJson("{\"profile\":\"mem_workloads\",\"maxThreads\":2}");
    Expect(mem.find("\"triad1tGiBps\":") != std::string::npos, "mem_workloads missing triad1tGiBps");
    Expect(mem.find("\"allocChurnOpsPerSec\":") != std::string::npos, "mem_workloads missing allocChurnOpsPerSec");

    const std::string sync = cpu_frequency::RunProfileJson("sync_bench");
    Expect(sync.find("\"pipePingPongRttUs\":") != std::string::npos, "sync_bench missing pipePingPongRttUs");
    Expect(sync.find("\"singleMutexOpsPerSec\":") != std::string::npos, "sync_bench missing singleMutexOpsPerSec");

    const std::string soak = cpu_frequency::RunProfileJson(
        "{\"profile\":\"stress_soak\",\"durationMs\":1000,\"windowMs\":500}");
    Expect(soak.find("\"sustainedRatio\":") != std::string::npos, "stress_soak missing sustainedRatio");
    Expect(soak.find("\"windowOpsPerSec\":[") != std::string::npos, "stress_soak missing windowOpsPerSec");

    const std::string meta = cpu_frequency::RunProfileJson(
        "{\"profile\":\"disk_meta\",\"durationMs\":60}");
    Expect(meta.find("\"createOpsPerSec\":") != std::string::npos, "disk_meta missing createOpsPerSec");

    const std::string pwr = cpu_frequency::RunProfileJson(
        "{\"profile\":\"power_states\",\"durationMs\":500}");
    Expect(pwr.find("\"cstateLadder\":[") != std::string::npos, "power_states missing cstateLadder");
    Expect(pwr.find("\"quantaUs\":[") != std::string::npos, "power_states missing quantaUs");
    Expect(pwr.find("\"rampUpRatio\":") != std::string::npos, "power_states missing rampUpRatio");
    Expect(pwr.find("\"sustainedRatio\":") != std::string::npos, "power_states missing sustainedRatio");

    const std::string unknown = cpu_frequency::RunProfileJson("nonexistent_profile");
    Expect(unknown.find("\"available\":false") != std::string::npos, "unknown profile must report available:false");

    std::cout << "PASS: profile_runner_test\n";
    return 0;
}
