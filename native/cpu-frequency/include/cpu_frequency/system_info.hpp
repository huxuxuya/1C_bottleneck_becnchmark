#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

namespace cpu_frequency {

// Returns a best-effort inventory of resources and hardware exposed to the
// current 1C process. Unavailable platform fields are represented as null.
std::string GetSystemInfoJson();

namespace detail {

struct SmbiosMemorySummary {
    std::uint64_t dimm_count = 0;
    std::uint64_t speed_mts = 0;
    std::string memory_type;
};

SmbiosMemorySummary ParseSmbiosMemory(const unsigned char* data, std::size_t size);

} // namespace detail

} // namespace cpu_frequency
