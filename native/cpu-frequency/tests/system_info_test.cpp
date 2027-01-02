#include "cpu_frequency/system_info.hpp"

#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

namespace {

void Expect(const bool condition, const char* message) {
    if (!condition) {
        std::cerr << "FAIL: " << message << '\n';
        std::exit(1);
    }
}

void AppendType17(std::vector<unsigned char>& table,
                  const std::uint16_t raw_size,
                  const unsigned char mem_type,
                  const std::uint16_t nominal_speed,
                  const std::uint32_t ext_size,
                  const std::uint16_t configured_speed) {
    constexpr std::size_t kLength = 0x22U;
    const std::size_t start = table.size();
    table.resize(start + kLength + 2U, 0U);
    table[start + 0U] = 17U;
    table[start + 1U] = static_cast<unsigned char>(kLength);
    table[start + 12U] = static_cast<unsigned char>(raw_size & 0xFFU);
    table[start + 13U] = static_cast<unsigned char>((raw_size >> 8U) & 0xFFU);
    table[start + 18U] = mem_type;
    table[start + 21U] = static_cast<unsigned char>(nominal_speed & 0xFFU);
    table[start + 22U] = static_cast<unsigned char>((nominal_speed >> 8U) & 0xFFU);
    table[start + 28U] = static_cast<unsigned char>(ext_size & 0xFFU);
    table[start + 29U] = static_cast<unsigned char>((ext_size >> 8U) & 0xFFU);
    table[start + 30U] = static_cast<unsigned char>((ext_size >> 16U) & 0xFFU);
    table[start + 31U] = static_cast<unsigned char>((ext_size >> 24U) & 0xFFU);
    table[start + 32U] = static_cast<unsigned char>(configured_speed & 0xFFU);
    table[start + 33U] = static_cast<unsigned char>((configured_speed >> 8U) & 0xFFU);
    // Double NUL terminator already zero-initialized at start + kLength .. + kLength + 1.
}

void TestSmbiosMemoryParser() {
    // Empty and truncated buffers must not crash.
    const auto empty = cpu_frequency::detail::ParseSmbiosMemory(nullptr, 0U);
    Expect(empty.dimm_count == 0U && empty.speed_mts == 0U && empty.memory_type.empty(),
           "empty SMBIOS must return zero summary");

    const unsigned char truncated[3] = {17U, 0x22U, 0U};
    const auto trunc = cpu_frequency::detail::ParseSmbiosMemory(truncated, sizeof(truncated));
    Expect(trunc.dimm_count == 0U, "truncated SMBIOS must return 0 DIMMs");

    // 2 populated DDR4 DIMMs (one extended >=32GB) + 1 empty slot + end-of-table (type 127).
    std::vector<unsigned char> table;
    AppendType17(table, 16384U, 0x1AU, 3200U, 0U, 2933U);     // 16 GB DDR4 @ 2933 configured
    AppendType17(table, 0U, 0x1AU, 0U, 0U, 0U);               // Empty slot
    AppendType17(table, 0x7FFFU, 0x1AU, 3200U, 65536U, 3200U); // 64 GB extended DDR4 @ 3200
    // End-of-table record (type 127, length 4, double NUL).
    table.insert(table.end(), {127U, 4U, 0U, 0U, 0U, 0U});

    const auto summary = cpu_frequency::detail::ParseSmbiosMemory(table.data(), table.size());
    Expect(summary.dimm_count == 2U, "expected 2 populated DIMMs");
    Expect(summary.memory_type == "DDR4", "expected DDR4 memory type");
    Expect(summary.speed_mts == 2933U, "expected lowest populated configured speed 2933 MT/s");
}

void TestSystemInfoJsonPresence() {
    const std::string json = cpu_frequency::GetSystemInfoJson();
    Expect(!json.empty(), "GetSystemInfoJson must not be empty");
    Expect(json.find("\"schemaVersion\":1") != std::string::npos, "missing schemaVersion");
    Expect(json.find("\"virtualization\":{") != std::string::npos, "missing virtualization section");
    Expect(json.find("\"power\":{") != std::string::npos, "missing power section");
    Expect(json.find("\"storage\":{") != std::string::npos, "missing storage section");
    Expect(json.find("\"security\":{") != std::string::npos, "missing security section");
    Expect(json.find("\"clocksource\":{") != std::string::npos, "missing clocksource section");
    Expect(json.find("\"numaNodes\":[") != std::string::npos, "missing numaNodes array");
    Expect(json.find("\"networkInterfaces\":[") != std::string::npos, "missing networkInterfaces array");
}

} // namespace

int main() {
    TestSmbiosMemoryParser();
    TestSystemInfoJsonPresence();
    std::cout << "PASS: system_info_test\n";
    return 0;
}
