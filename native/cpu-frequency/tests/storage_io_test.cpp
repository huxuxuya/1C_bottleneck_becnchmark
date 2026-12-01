#include "cpu_frequency/storage_io.hpp"

#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>

namespace fs = std::filesystem;

namespace {

void Require(bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

fs::path TempDir() {
    auto dir = fs::temp_directory_path() / "cpu_frequency_storage_io_test";
    std::error_code ec;
    fs::create_directories(dir, ec);
    if (ec) throw std::runtime_error("cannot create temp dir: " + ec.message());
    return dir;
}

cpu_frequency::StorageProbeResult Run(std::uint32_t probe, const fs::path& dir,
                                       const fs::path& second = {}, std::uint64_t a1 = 0,
                                       std::uint64_t a2 = 0, std::uint64_t a3 = 0) {
    cpu_frequency::StorageProbeConfig cfg;
    cfg.probe_number = probe;
    cfg.target_path = dir.string();
    if (!second.empty()) cfg.second_path = second.string();
    cfg.arg1 = a1; cfg.arg2 = a2; cfg.arg3 = a3;
    return cpu_frequency::RunStorageProbe(cfg);
}

void CheckCommon(const cpu_frequency::StorageProbeResult& r, std::uint32_t probe) {
    Require(r.probe_number == probe, "probe number mismatch");
    Require(!r.probe_code.empty(), "probe code empty");
    Require(!r.probe_name.empty(), "probe name empty");
    Require(!r.primary_metric.empty(), "primary metric empty");
    const auto json = cpu_frequency::ToJson(r);
    Require(json.find("\"schemaVersion\":1") != std::string::npos, "schemaVersion missing");
    Require(json.find("\"probeCode\"") != std::string::npos, "probeCode missing");
}

void Test036_037_038(const fs::path& dir) {
    for (auto probe : {36u, 37u, 38u}) {
        auto r = Run(probe, dir, {}, 4096, 16, 1024 * 1024);
        CheckCommon(r, probe);
        if (!r.available) {
            std::cout << "probe " << probe << " unavailable: " << r.details << "\n";
            continue;
        }
        Require(r.primary_value >= 0.0, "primary value negative");
        Require(r.measurements_json.size() > 2, "measurements empty");
    }
}

void Test039_040_041(const fs::path& dir) {
    {
        auto r = Run(39, dir, {}, 4096, 4 * 1024 * 1024, 200);
        CheckCommon(r, 39);
        if (r.available) Require(r.primary_value >= 0.0, "039 iops negative");
        else std::cout << "probe 39 unavailable: " << r.details << "\n";
    }
    {
        auto r = Run(40, dir, {}, 1024 * 1024, 8 * 1024 * 1024, 0);
        CheckCommon(r, 40);
        if (r.available) Require(r.primary_value > 0.0, "040 throughput not positive");
        else std::cout << "probe 40 unavailable: " << r.details << "\n";
    }
    {
        auto r = Run(41, dir, {}, 1024 * 1024, 600, 0);
        CheckCommon(r, 41);
        if (r.available) Require(r.primary_value > 0.0, "041 throughput not positive");
        else std::cout << "probe 41 unavailable: " << r.details << "\n";
    }
}

void Test043_044_046(const fs::path& dir) {
    auto dir2 = dir / "second";
    std::error_code ec; fs::create_directories(dir2, ec);
    {
        auto r = Run(43, dir, dir2, 1024 * 1024, 300, 0);
        CheckCommon(r, 43);
        if (r.available) Require(r.primary_value >= 0.0, "043 ratio negative");
        else std::cout << "probe 43 unavailable: " << r.details << "\n";
    }
    {
        auto r = Run(44, dir, {}, 1024 * 1024, 8 * 1024 * 1024, 0);
        CheckCommon(r, 44);
        if (r.available) Require(r.primary_value >= 0.0, "044 ratio negative");
        else std::cout << "probe 44 unavailable: " << r.details << "\n";
    }
    {
        auto r = Run(46, dir, {}, 64 * 1024, 16, 0);
        CheckCommon(r, 46);
        if (r.available) Require(r.primary_value >= 0.0, "046 p99 negative");
        else std::cout << "probe 46 unavailable: " << r.details << "\n";
    }
}

} // namespace

int main() {
    try {
        auto dir = TempDir();
        Test036_037_038(dir);
        Test039_040_041(dir);
        Test043_044_046(dir);
        std::error_code ec;
        fs::remove_all(dir, ec);
        std::cout << "storage_io_test: ok\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "storage_io_test failed: " << e.what() << "\n";
        return 1;
    }
}
