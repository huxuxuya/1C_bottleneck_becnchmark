#include "cpu_frequency/workloads.hpp"
#include "cpu_frequency/benchmark.hpp"
#include "cpu_frequency/json_util.hpp"

#include <cctype>
#include <cstdint>
#include <sstream>
#include <string>
#include <vector>

namespace cpu_frequency {
namespace {

std::string Trim(const std::string& s) {
    std::size_t b = 0U;
    while (b < s.size() && std::isspace(static_cast<unsigned char>(s[b]))) ++b;
    std::size_t e = s.size();
    while (e > b && std::isspace(static_cast<unsigned char>(s[e - 1U]))) --e;
    return s.substr(b, e - b);
}

std::string ExtractJsonString(const std::string& json, const std::string& key) {
    const std::string needle = "\"" + key + "\"";
    auto pos = json.find(needle);
    if (pos == std::string::npos) return {};
    pos = json.find(':', pos + needle.size());
    if (pos == std::string::npos) return {};
    pos = json.find('"', pos + 1U);
    if (pos == std::string::npos) return {};
    const auto end = json.find('"', pos + 1U);
    if (end == std::string::npos) return {};
    return json.substr(pos + 1U, end - pos - 1U);
}

std::uint32_t ExtractJsonUint(const std::string& json, const std::string& key, const std::uint32_t def) {
    const std::string needle = "\"" + key + "\"";
    auto pos = json.find(needle);
    if (pos == std::string::npos) return def;
    pos = json.find(':', pos + needle.size());
    if (pos == std::string::npos) return def;
    ++pos;
    while (pos < json.size() && std::isspace(static_cast<unsigned char>(json[pos]))) ++pos;
    std::uint64_t val = 0U;
    bool any = false;
    while (pos < json.size() && std::isdigit(static_cast<unsigned char>(json[pos]))) {
        val = val * 10U + static_cast<std::uint64_t>(json[pos] - '0');
        ++pos;
        any = true;
    }
    return any ? static_cast<std::uint32_t>(val) : def;
}

} // namespace

std::string RunProfileJson(const std::string& profile_json) {
    const std::string trimmed = Trim(profile_json);
    std::string profile = trimmed;
    std::uint32_t duration_ms = 0U;
    std::uint32_t window_ms = 0U;
    std::uint32_t max_threads = 0U;

    if (!trimmed.empty() && trimmed.front() == '{') {
        profile = ExtractJsonString(trimmed, "profile");
        duration_ms = ExtractJsonUint(trimmed, "durationMs", 0U);
        window_ms = ExtractJsonUint(trimmed, "windowMs", 0U);
        max_threads = ExtractJsonUint(trimmed, "maxThreads", 0U);
    }
    if (profile.empty()) profile = "quick";

    std::vector<std::string> items;
    if (profile == "quick") {
        items.push_back(RunIoBenchmarkJson("disk_4k"));
        items.push_back(RunMemoryWorkloadsJson(max_threads));
    } else if (profile == "standard") {
        items.push_back(RunIoBenchmarkJson("disk_4k"));
        items.push_back(RunIoBenchmarkJson("disk_mixed"));
        items.push_back(RunIoBenchmarkJson("disk_meta", 300U));
        items.push_back(RunCpuWorkloadsJson(max_threads));
        items.push_back(RunMemoryWorkloadsJson(max_threads));
        items.push_back(RunSyncBenchJson());
    } else if (profile == "full") {
        items.push_back(RunIoBenchmarkJson("disk_4k"));
        items.push_back(RunIoBenchmarkJson("disk_seq"));
        items.push_back(RunIoBenchmarkJson("disk_mixed"));
        items.push_back(RunIoBenchmarkJson("disk_fsync"));
        items.push_back(RunIoBenchmarkJson("disk_meta", 600U));
        items.push_back(RunCpuWorkloadsJson(max_threads));
        items.push_back(RunMemoryWorkloadsJson(max_threads));
        items.push_back(RunSyncBenchJson());
        items.push_back(RunStressRunnerJson(duration_ms == 0U ? 4'000U : duration_ms,
                                            window_ms == 0U ? 1'000U : window_ms));
    } else if (profile == "soak") {
        items.push_back(RunStressRunnerJson(duration_ms == 0U ? 10'000U : duration_ms,
                                            window_ms == 0U ? 2'000U : window_ms));
    } else if (profile == "disk_4k" || profile == "disk_seq" || profile == "disk_mixed" ||
               profile == "disk_fsync" || profile == "disk_meta") {
        items.push_back(RunIoBenchmarkJson(profile, duration_ms));
    } else if (profile == "cpu_workloads") {
        items.push_back(RunCpuWorkloadsJson(max_threads));
    } else if (profile == "mem_workloads") {
        items.push_back(RunMemoryWorkloadsJson(max_threads));
    } else if (profile == "sync_bench") {
        items.push_back(RunSyncBenchJson());
    } else if (profile == "power_states" || profile == "cstate_pstate" || profile == "pstate_ramp") {
        items.push_back(RunPowerStatesJson(duration_ms));
    } else if (profile == "stress_soak") {
        items.push_back(RunStressRunnerJson(duration_ms == 0U ? 4'000U : duration_ms,
                                            window_ms == 0U ? 1'000U : window_ms));
    } else {
        std::ostringstream err;
        err << "{\"schemaVersion\":1,\"profile\":" << detail::QuoteJsonString(profile)
            << ",\"available\":false,\"error\":\"unknown profile\",\"results\":[]}";
        return err.str();
    }

    std::ostringstream out;
    out << "{\"schemaVersion\":1"
        << ",\"profile\":" << detail::QuoteJsonString(profile)
        << ",\"architecture\":" << detail::QuoteJsonString(ArchitectureName())
        << ",\"available\":true"
        << ",\"results\":[";
    for (std::size_t i = 0; i < items.size(); ++i) {
        if (i > 0U) out << ',';
        out << items[i];
    }
    out << "]}";
    return out.str();
}

} // namespace cpu_frequency
