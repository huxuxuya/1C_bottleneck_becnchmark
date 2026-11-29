#pragma once

#include <cstdint>
#include <string>

namespace cpu_frequency {

struct TcpThroughputConfig {
    std::string hostname;
    std::uint32_t port = 0;
    std::uint64_t bytes_per_stream = 0;
    std::uint32_t streams = 0;
    std::uint32_t timeout_ms = 30'000;
};

struct TcpThroughputResult {
    std::string hostname;
    std::uint32_t port = 0;
    std::uint64_t bytes_per_stream = 0;
    std::uint64_t payload_bytes = 0;
    std::uint32_t streams = 0;
    std::uint32_t timeout_ms = 0;
    std::uint64_t elapsed_ns = 0;
    double bytes_per_second = 0.0;
    double mebibytes_per_second = 0.0;
};

// Sends a fixed payload over each of `streams` simultaneous TCP connections.
// The receiver protocol is a 12-byte TCP1 header (magic + big-endian uint64
// payload size), the payload, then a 12-byte ACK1 header with bytes consumed.
// DNS resolution and connection setup are excluded from the measured interval;
// the interval ends after all receiver acknowledgements arrive.
TcpThroughputResult MeasureTcpThroughput(const TcpThroughputConfig& config);

// Serializes a MeasureTcpThroughput result as schemaVersion 1 JSON.
std::string ToJson(const TcpThroughputResult& result);

} // namespace cpu_frequency
