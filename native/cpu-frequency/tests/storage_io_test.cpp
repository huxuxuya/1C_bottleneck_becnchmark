#include "cpu_frequency/storage_io.hpp"

#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace fs = std::filesystem;
using namespace std::chrono_literals;

namespace {

void Require(bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

void RequireContains(const std::string& haystack, const std::string& needle, const std::string& message) {
    if (haystack.find(needle) == std::string::npos) throw std::runtime_error(message + ": " + haystack);
}

void RequireNotContains(const std::string& haystack, const std::string& needle, const std::string& message) {
    if (haystack.find(needle) != std::string::npos) throw std::runtime_error(message + ": " + haystack);
}

fs::path TempDir(const std::string& name) {
    auto dir = fs::temp_directory_path() / ("cpu_frequency_storage_io_test_" + name);
    std::error_code ec;
    fs::remove_all(dir, ec);
    fs::create_directories(dir, ec);
    if (ec) throw std::runtime_error("cannot create temp dir: " + ec.message());
    return dir;
}

cpu_frequency::StorageProbeResult Run(std::uint32_t probe, const fs::path& dir,
                                       const fs::path& second = {}, std::uint64_t a1 = 0,
                                       std::uint64_t a2 = 0, std::uint64_t a3 = 0, std::uint64_t a4 = 0) {
    cpu_frequency::StorageProbeConfig cfg;
    cfg.probe_number = probe;
    cfg.target_path = dir.string();
    if (!second.empty()) cfg.second_path = second.string();
    cfg.arg1 = a1; cfg.arg2 = a2; cfg.arg3 = a3; cfg.arg4 = a4;
    return cpu_frequency::RunStorageProbe(cfg);
}

void CheckCommon(const cpu_frequency::StorageProbeResult& r, std::uint32_t probe) {
    Require(r.probe_number == probe, "probe number mismatch");
    Require(!r.probe_code.empty(), "probe code empty");
    Require(!r.probe_name.empty(), "probe name empty");
    Require(!r.primary_metric.empty(), "primary metric empty");
    Require(!r.status.empty(), "status empty");
    const auto json = cpu_frequency::ToJson(r);
    RequireContains(json, "\"schemaVersion\":1", "schemaVersion missing");
    RequireContains(json, "\"probeCode\"", "probeCode missing");
    RequireContains(json, "\"measurements\":", "measurements missing");
}

void RequireAvailable(const cpu_frequency::StorageProbeResult& r, std::uint32_t probe) {
    CheckCommon(r, probe);
    if (!r.available) {
        throw std::runtime_error("probe " + std::to_string(probe) + " unavailable: " + r.details);
    }
    Require(r.status == "Измерено", "status not measured for probe " + std::to_string(probe));
}

void ExpectInvalid(const cpu_frequency::StorageProbeConfig& cfg, const std::string& msg) {
    bool threw = false;
    try { (void)cpu_frequency::RunStorageProbe(cfg); }
    catch (const std::invalid_argument&) { threw = true; }
    Require(threw, msg);
}

void TestInvalidConfig() {
    {
        cpu_frequency::StorageProbeConfig cfg;
        cfg.probe_number = 999; cfg.target_path = "/tmp";
        ExpectInvalid(cfg, "invalid probe number must throw");
    }
    {
        cpu_frequency::StorageProbeConfig cfg;
        cfg.probe_number = 36;
        ExpectInvalid(cfg, "empty target path must throw");
    }
    {
        cpu_frequency::StorageProbeConfig cfg;
        cfg.probe_number = 36; cfg.target_path = "/tmp"; cfg.arg1 = 3; // bad block size
        ExpectInvalid(cfg, "036 bad block size must throw");
    }
    {
        cpu_frequency::StorageProbeConfig cfg;
        cfg.probe_number = 38; cfg.target_path = "/tmp"; cfg.arg1 = 128; // too small for 038? 512 min
        ExpectInvalid(cfg, "038 bad block size must throw");
    }
    {
        cpu_frequency::StorageProbeConfig cfg;
        cfg.probe_number = 39; cfg.target_path = "/tmp"; cfg.arg1 = 4096; cfg.arg2 = 4096; cfg.arg3 = 10;
        ExpectInvalid(cfg, "039 bad duration must throw");
    }
    {
        cpu_frequency::StorageProbeConfig cfg;
        cfg.probe_number = 41; cfg.target_path = "/tmp"; cfg.arg1 = 1024; cfg.arg2 = 100; // duration too small
        ExpectInvalid(cfg, "041 bad duration must throw");
    }
}

void Test036(const fs::path& dir) {
    auto r = Run(36, dir, {}, 4096, 32, 1024 * 1024);
    RequireAvailable(r, 36);
    Require(r.primary_metric == "p50ReadUs", "036 primary metric");
    Require(r.primary_value >= 0.0, "036 primary negative");
    RequireContains(r.measurements_json, "\"p95ReadUs\":", "036 p95 missing");
    RequireContains(r.measurements_json, "\"p99ReadUs\":", "036 p99 missing");
    RequireContains(r.measurements_json, "\"direct\":true", "036 direct missing");
}

void Test037(const fs::path& dir) {
    auto r = Run(37, dir, {}, 4096, 32, 1024 * 1024);
    RequireAvailable(r, 37);
    Require(r.primary_metric == "p50WriteUs", "037 primary metric");
    Require(r.primary_value >= 0.0, "037 primary negative");
    RequireContains(r.measurements_json, "\"p95WriteUs\":", "037 p95 missing");
    RequireContains(r.measurements_json, "\"direct\":true", "037 direct missing");
}

void Test038(const fs::path& dir) {
    auto r = Run(38, dir, {}, 4096, 16, 1024 * 1024);
    RequireAvailable(r, 38);
    Require(r.primary_metric == "p50FlushUs", "038 primary metric");
    Require(r.primary_value >= 0.0, "038 primary negative");
    // Признак cold/warm присутствует в результате структуры и в JSON.
    Require(r.cache_state == "cold+warm", "038 cache_state marker missing in result struct");
    RequireContains(cpu_frequency::ToJson(r), "\"cacheState\":\"cold+warm\"", "038 cacheState missing in JSON");
    // Схема вызова фиксируется метаданными: cold — свежий файл,
    // warm — повторный проход по тому же файлу после холодного.
    RequireContains(r.measurements_json, "\"freshFile\":true", "038 freshFile marker missing");
    RequireContains(r.measurements_json, "\"warmRepeat\":true", "038 warmRepeat marker missing");
    RequireContains(r.measurements_json, "\"coldMarker\":\"cold: свежий файл\"", "038 cold marker missing");
    RequireContains(r.measurements_json, "\"warmMarker\":\"warm: повторный проход по тому же файлу\"",
                    "038 warm marker missing");
    // Плоские процентили (холодный проход) сохранены для совместимости.
    RequireContains(r.measurements_json, "\"p50WriteUs\":", "038 write missing");
    RequireContains(r.measurements_json, "\"p95FlushUs\":", "038 flush p95 missing");
    RequireContains(r.measurements_json, "\"p50CycleUs\":", "038 cycle missing");
    // Тёплый проход доступен отдельным объектом со своими процентилелями.
    RequireContains(r.measurements_json, "\"warmPass\":{", "038 warm pass missing");
    RequireContains(r.measurements_json, "\"p99FlushUs\":", "038 flush p99 missing");
}

void Test038FreshFile(const fs::path& dir) {
    // Холодный проход всегда использует свежий файл: если целевой путь —
    // существующий файл, проба не усечениевает его, а создаёт свежий файл
    // в том же каталоге (по образцу 046).
    const auto user_file = dir / "user_data.bin";
    {
        std::ofstream out(user_file, std::ios::binary | std::ios::trunc);
        out << "original-content";
    }
    auto r = Run(38, user_file, {}, 4096, 8, 1024 * 1024);
    RequireAvailable(r, 38);
    Require(r.cache_state == "cold+warm", "038 cache_state marker missing for existing target");
    RequireContains(r.measurements_json, "\"freshFile\":true", "038 freshFile marker missing for existing target");
    std::ifstream in(user_file, std::ios::binary);
    const std::string content((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    Require(content == "original-content", "038 must not overwrite an existing user file");
}

void Test039(const fs::path& dir) {
    auto r = Run(39, dir, {}, 4096, 4 * 1024 * 1024, 150);
    RequireAvailable(r, 39);
    Require(r.primary_metric == "maxIops", "039 primary metric");
    Require(r.primary_value > 0.0, "039 iops must be positive");
    RequireContains(r.measurements_json, "\"qdSteps\":[", "039 qdSteps missing");
    RequireContains(r.measurements_json, "\"qd\":1", "039 qd1 missing");
    RequireContains(r.measurements_json, "\"qd\":32", "039 qd32 missing");
}

void Test040(const fs::path& dir) {
    auto r = Run(40, dir, {}, 1024 * 1024, 8 * 1024 * 1024, 0);
    RequireAvailable(r, 40);
    Require(r.primary_metric == "readMiBps", "040 primary metric");
    Require(r.primary_value > 0.0, "040 throughput must be positive");
    RequireContains(r.measurements_json, "\"elapsedNs\":", "040 elapsed missing");
}

void Test040Direct(const fs::path& dir) {
    auto r = Run(40, dir, {}, 1024 * 1024, 8 * 1024 * 1024, 1);
    CheckCommon(r, 40);
    if (!r.available) {
        std::cout << "040 direct unavailable: " << r.details << "\n";
        return;
    }
    Require(r.primary_value > 0.0, "040 direct throughput must be positive");
    RequireContains(r.measurements_json, "\"direct\":true", "040 direct flag missing");
}

void Test041(const fs::path& dir) {
    auto r = Run(41, dir, {}, 1024 * 1024, 600, 0);
    RequireAvailable(r, 41);
    Require(r.primary_metric == "writeMiBps", "041 primary metric");
    Require(r.primary_value > 0.0, "041 throughput must be positive");
    RequireContains(r.measurements_json, "\"seriesMiBps\":[", "041 series missing");
    RequireContains(r.measurements_json, "\"minSeriesMiBps\":", "041 min series missing");
}

void Test043(const fs::path& dir) {
    auto dir2 = dir / "second";
    std::error_code ec; fs::create_directories(dir2, ec);
    auto r = Run(43, dir, dir2, 1024 * 1024, 300, 0);
    RequireAvailable(r, 43);
    Require(r.primary_metric == "interferenceRatio", "043 primary metric");
    Require(r.primary_value >= 0.0, "043 ratio negative");
    RequireContains(r.measurements_json, "\"baselineAMiBps\":", "043 baseline missing");
    RequireContains(r.measurements_json, "\"contendedAMiBps\":", "043 contended missing");
    RequireContains(r.measurements_json, "\"sameDevice\":", "043 sameDevice missing");
}

void Test043MissingSecondPath(const fs::path& dir) {
    auto r = Run(43, dir, {}, 1024 * 1024, 200, 0);
    CheckCommon(r, 43);
    Require(!r.available, "043 without second path should be unavailable");
    RequireContains(r.details, "два", "043 reason should mention two paths");
}

void Test044(const fs::path& dir) {
    auto r = Run(44, dir, {}, 1024 * 1024, 8 * 1024 * 1024, 0);
    CheckCommon(r, 44);
    if (!r.available) {
        std::cout << "044 unavailable: " << r.details << "\n";
        return;
    }
    Require(r.primary_metric == "cacheSpeedupRatio", "044 primary metric");
    Require(r.primary_value >= 0.0, "044 ratio negative");
    RequireContains(r.measurements_json, "\"directMiBps\":", "044 direct missing");
    RequireContains(r.measurements_json, "\"bufferedMiBps\":", "044 buffered missing");
}

void Test046(const fs::path& dir) {
    auto r = Run(46, dir, {}, 64 * 1024, 32, 0);
    RequireAvailable(r, 46);
    Require(r.primary_metric == "p99AppendUs", "046 primary metric");
    Require(r.primary_value >= 0.0, "046 p99 negative");
    RequireContains(r.measurements_json, "\"p95AppendUs\":", "046 p95 missing");
    RequireContains(r.measurements_json, "\"maxAppendUs\":", "046 max missing");
    RequireContains(r.measurements_json, "\"preallocated\":false", "046 preallocated flag missing");
}

void TestJsonContract(const fs::path& dir) {
    auto r = Run(40, dir, {}, 1024 * 1024, 4 * 1024 * 1024, 0);
    RequireAvailable(r, 40);
    auto json = cpu_frequency::ToJson(r);
    RequireContains(json, "\"schemaVersion\":1", "schemaVersion");
    RequireContains(json, "\"probeNumber\":40", "probeNumber");
    RequireContains(json, "\"probeCode\":\"STORAGE_040\"", "probeCode");
    RequireContains(json, "\"available\":true", "available");
    RequireContains(json, "\"status\":\"Измерено\"", "status");
    RequireContains(json, "\"primaryMetric\":\"readMiBps\"", "primaryMetric");
    RequireContains(json, "\"primaryUnit\":\"МиБ/с\"", "primaryUnit");
    RequireContains(json, "\"measurements\":{", "measurements object");
    // Additive-семантика: у проб без разделения cold/warm поле не появляется.
    RequireNotContains(json, "\"cacheState\"", "cacheState must be absent for probes without cold/warm split");
}

void TestFileCleanup(const fs::path& dir) {
    auto before = std::distance(fs::directory_iterator(dir), fs::directory_iterator{});
    CheckCommon(Run(36, dir, {}, 4096, 8, 1024 * 1024), 36);
    CheckCommon(Run(37, dir, {}, 4096, 8, 1024 * 1024), 37);
    CheckCommon(Run(38, dir, {}, 4096, 8, 1024 * 1024), 38);
    CheckCommon(Run(40, dir, {}, 1024 * 1024, 4 * 1024 * 1024, 0), 40);
    CheckCommon(Run(41, dir, {}, 1024 * 1024, 600, 0), 41);
    CheckCommon(Run(44, dir, {}, 1024 * 1024, 4 * 1024 * 1024, 0), 44);
    CheckCommon(Run(46, dir, {}, 64 * 1024, 8, 0), 46);
    for (const auto& e : fs::directory_iterator(dir)) {
        auto name = e.path().filename().string();
        Require(name.find("cpufreq-") == std::string::npos, "temporary probe file leaked: " + name);
    }
    auto after = std::distance(fs::directory_iterator(dir), fs::directory_iterator{});
    Require(after <= before + 1, "unexpected file count growth");
}

} // namespace

int main() {
    try {
        TestInvalidConfig();
        { auto dir = TempDir("036"); Test036(dir); fs::remove_all(dir); }
        { auto dir = TempDir("037"); Test037(dir); fs::remove_all(dir); }
        { auto dir = TempDir("038"); Test038(dir); Test038FreshFile(dir); fs::remove_all(dir); }
        { auto dir = TempDir("039"); Test039(dir); fs::remove_all(dir); }
        { auto dir = TempDir("040"); Test040(dir); Test040Direct(dir); fs::remove_all(dir); }
        { auto dir = TempDir("041"); Test041(dir); fs::remove_all(dir); }
        { auto dir = TempDir("043"); Test043(dir); Test043MissingSecondPath(dir); fs::remove_all(dir); }
        { auto dir = TempDir("044"); Test044(dir); fs::remove_all(dir); }
        { auto dir = TempDir("046"); Test046(dir); fs::remove_all(dir); }
        { auto dir = TempDir("json"); TestJsonContract(dir); fs::remove_all(dir); }
        { auto dir = TempDir("cleanup"); TestFileCleanup(dir); fs::remove_all(dir); }

        std::cout << "storage_io_test: ok\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "storage_io_test failed: " << e.what() << "\n";
        return 1;
    }
}
