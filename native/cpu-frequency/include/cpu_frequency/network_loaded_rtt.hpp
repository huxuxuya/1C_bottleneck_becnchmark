#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace cpu_frequency {

struct LoadedRttConfig {
    std::string hostname;
    std::uint32_t port = 0;
    std::uint32_t baseline_samples = 20;
    std::uint32_t loaded_duration_ms = 1'000;
    std::uint64_t max_load_bytes = 64ULL * 1024ULL * 1024ULL;
    std::uint32_t max_loaded_samples = 10'000;
    std::uint32_t timeout_ms = 2'000;
};

struct LoadedRttResult {
    std::string hostname;
    std::uint32_t port = 0;
    std::uint32_t baseline_samples_requested = 0;
    std::uint32_t loaded_duration_ms = 0;
    std::uint32_t max_loaded_samples = 0;
    std::uint64_t max_load_bytes = 0;
    std::uint32_t timeout_ms = 0;
    std::uint64_t baseline_median_rtt_ns = 0;
    std::uint64_t baseline_p95_rtt_ns = 0;
    std::uint32_t baseline_sample_count = 0;
    std::uint64_t loaded_median_rtt_ns = 0;
    std::uint64_t loaded_p95_rtt_ns = 0;
    std::uint32_t loaded_sample_count = 0;
    std::uint64_t loaded_measurement_duration_ns = 0;
    std::uint64_t load_bytes_sent = 0;
    std::uint64_t load_bytes_acknowledged = 0;
    bool baseline_complete = false;
    bool loaded_complete = false;
    std::vector<std::string> errors;
};

// Measures sequential persistent-TCP echo RTT samples before and during a
// simultaneous bounded upload stream to the same controlled endpoint.
// ECHO connections exchange 8-byte big-endian sequence numbers. LOAD
// connections receive a continuous stream, end with a client half-close, and
// return a 12-byte LACK header with the byte count drained by the receiver.
LoadedRttResult MeasureLoadedRtt(const LoadedRttConfig& config);

// Serializes a MeasureLoadedRtt result as schemaVersion 1 JSON.
std::string ToJson(const LoadedRttResult& result);

} // namespace cpu_frequency
