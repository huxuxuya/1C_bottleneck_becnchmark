#pragma once

#include <cstdint>
#include <string>

namespace cpu_frequency {

struct StorageProbeConfig {
    std::uint32_t probe_number = 0;      // 36-46 supported subset
    std::string target_path;              // file or directory path
    std::string second_path;              // used by 043
    std::uint64_t arg1 = 0;
    std::uint64_t arg2 = 0;
    std::uint64_t arg3 = 0;
    std::uint64_t arg4 = 0;
};

struct StorageProbeResult {
    std::uint32_t probe_number = 0;
    std::string probe_code;
    std::string probe_name;
    bool available = false;
    std::string status;
    std::string primary_metric;
    double primary_value = 0.0;
    std::string primary_unit;
    // Признак состояния кэша для основной метрики пробы. Additive-поле:
    // пуст у проб, не разделяющих cold/warm (тогда JSON не меняется).
    // Для 038 принимает значение "cold+warm": проба измеряет оба прохода
    // и фиксирует признак в метаданных (см. measurements_json).
    std::string cache_state;
    std::uint64_t checksum = 0;
    std::string details;
    std::string measurements_json = "{}";
};

// Supported probes: 36,37,38,39,40,41,43,44,46.
// The target path may be a directory (probe creates its own temporary file)
// or an existing regular file where the probe allows it. Temporary files
// created by the probe are removed before returning.
StorageProbeResult RunStorageProbe(const StorageProbeConfig& config);
std::string ToJson(const StorageProbeResult& result);

} // namespace cpu_frequency
