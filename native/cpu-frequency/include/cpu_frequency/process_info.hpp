#pragma once

#include <cstdint>
#include <map>
#include <optional>
#include <string>

namespace cpu_frequency {

// Best-effort identity and memory counters for the process executing the
// Native API call. Process memory is not a measure of an individual 1C session.
struct ProcessInfoSnapshot {
    std::optional<std::uint64_t> process_id;
    std::optional<std::string> node_name;
    std::optional<std::int64_t> start_time_unix_ms;
    std::optional<std::uint64_t> uptime_ms;
    std::optional<std::uint64_t> resident_set_bytes;
    std::optional<std::uint64_t> private_bytes;
    std::optional<std::uint64_t> private_footprint_bytes;
    std::map<std::string, std::string> unavailable;
};

// Reads the current process and returns JSON schema v1. The caller supplies
// the component version so the process reader does not duplicate build metadata.
ProcessInfoSnapshot ReadCurrentProcessInfo(bool include_memory = false);
std::string GetProcessInfoJson(const std::string& component_version,
                              bool include_memory = false);

} // namespace cpu_frequency
