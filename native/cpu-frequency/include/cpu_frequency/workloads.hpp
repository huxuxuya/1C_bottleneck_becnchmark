#pragma once

#include "cpu_frequency/diagnostics.hpp"

#include <cstdint>
#include <string>

namespace cpu_frequency {

// DISK_026_DIRECT_RANDOM_4K: cross-platform 4 KiB random read/write latency
// bypassing the OS page cache where supported. Never substitutes cached I/O.
DiagnosticResult RunDirectDisk4kDiagnostic(const DiagnosticConfig& config = {});

// Network stack diagnostics (no root, no external CLI tools required).
DiagnosticResult RunNetTcpRetransmitDiagnostic(const DiagnosticConfig& config = {});
DiagnosticResult RunNetDnsLookupDiagnostic(const DiagnosticConfig& config = {});
DiagnosticResult RunNetTcpLoopDiagnostic(const DiagnosticConfig& config = {});

// Individual extended profile runners returning JSON object strings.
std::string RunIoBenchmarkJson(const std::string& mode, std::uint32_t duration_ms = 0U);
std::string RunCpuWorkloadsJson(std::uint32_t max_threads = 0U);
std::string RunMemoryWorkloadsJson(std::uint32_t max_threads = 0U);
std::string RunSyncBenchJson();
std::string RunPowerStatesJson(std::uint32_t duration_ms = 2'000U);
std::string RunStressRunnerJson(std::uint32_t duration_ms = 10'000U,
                                std::uint32_t window_ms = 2'000U);

// Unified profile entrypoint exposed via CpuProbe.RunProfile(profileJson).
// Accepts a preset ("quick", "standard", "full", "soak") or specific profile
// name, either as a bare token or JSON object {"profile":"...", "durationMs":...,
// "windowMs":..., "maxThreads":...}.
std::string RunProfileJson(const std::string& profile_json);

} // namespace cpu_frequency
