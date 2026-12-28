#include "cpu_frequency/benchmark.hpp"
#include "cpu_frequency/diagnostics.hpp"
#include "cpu_frequency/network_dns.hpp"
#include "cpu_frequency/network_loaded_rtt.hpp"
#include "cpu_frequency/network_tcp.hpp"
#include "cpu_frequency/process_info.hpp"
#include "cpu_frequency/storage_io.hpp"
#include "cpu_frequency/system_info.hpp"

#include "AddInDefBase.h"
#include "ComponentBase.h"
#include "IMemoryManager.h"

#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <new>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

#if defined(_MSC_VER)
#define CPU_API_EXPORT
#elif defined(_WIN32)
#define CPU_API_EXPORT __declspec(dllexport)
#elif defined(__GNUC__) || defined(__clang__)
#define CPU_API_EXPORT __attribute__((visibility("default")))
#else
#define CPU_API_EXPORT
#endif

namespace {

constexpr WCHAR_T kClassName[] = {'C', 'p', 'u', 'P', 'r', 'o', 'b', 'e', 0};
constexpr char16_t kExtensionName[] = u"CpuProbe";
constexpr char16_t kMethodNameEnglish[] = u"Measure";
constexpr char16_t kMethodNameLocal[] = u"Измерить";
constexpr char16_t kSystemInfoMethodNameEnglish[] = u"GetSystemInfo";
constexpr char16_t kSystemInfoMethodNameLocal[] = u"ПолучитьИнформациюОСистеме";
constexpr char16_t kProcessInfoMethodNameEnglish[] = u"GetProcessInfo";
constexpr char16_t kProcessInfoMethodNameLocal[] = u"ПолучитьИнформациюОПроцессе";
constexpr char16_t kResolveHostMethodNameEnglish[] = u"ResolveHost";
constexpr char16_t kResolveHostMethodNameLocal[] = u"РазрешитьИмя";
constexpr char16_t kTcpThroughputMethodNameEnglish[] = u"MeasureTcpThroughput";
constexpr char16_t kTcpThroughputMethodNameLocal[] = u"ИзмеритьПропускнуюСпособностьTCP";
constexpr char16_t kLoadedRttMethodNameEnglish[] = u"MeasureLoadedRtt";
constexpr char16_t kLoadedRttMethodNameLocal[] = u"ИзмеритьRTTПодНагрузкой";
constexpr char16_t kStorageProbeMethodNameEnglish[] = u"MeasureStorageProbe";
constexpr char16_t kStorageProbeMethodNameLocal[] = u"ИзмеритьПробуХранилища";
constexpr char16_t kErrorSource[] = u"CpuFrequencyProbe";
constexpr char16_t kInvalidArguments[] = u"Measure expects positive blocks or a supported diagnostic selector from -1 through -25.";
constexpr char16_t kInvalidSystemInfoArguments[] = u"GetSystemInfo expects no arguments.";
constexpr char16_t kUnknownDiagnostic[] = u"Unknown native CPU diagnostic selector.";
constexpr char16_t kInvalidDiagnosticArguments[] = u"Native CPU diagnostic arguments must be non-negative integers.";
constexpr char16_t kInvalidDiagnosticConfiguration[] = u"Native CPU diagnostic parameters are outside the supported range.";
constexpr char16_t kInvalidProcessInfoArguments[] = u"GetProcessInfo expects an optional Boolean includeMemory argument.";
constexpr char16_t kInvalidResolveHostArguments[] = u"ResolveHost expects an ASCII hostname (use punycode for internationalized names) and 1..100 repeat lookups.";
constexpr char16_t kInvalidTcpThroughputArguments[] = u"MeasureTcpThroughput expects hostname, port 1..65535, bytes per stream, and 1..16 streams.";
constexpr char16_t kTcpThroughputFailed[] = u"The TCP throughput probe could not complete against the configured receiver.";
constexpr char16_t kInvalidLoadedRttArguments[] = u"MeasureLoadedRtt expects hostname, port, and optional bounded RTT/load settings.";
constexpr char16_t kLoadedRttFailed[] = u"The loaded RTT probe could not complete against the configured endpoint.";
constexpr char16_t kInvalidStorageProbeArguments[] = u"MeasureStorageProbe expects probe number 36-46, target path, optional second path, and up to four non-negative numeric arguments.";
constexpr char16_t kStorageProbeFailed[] = u"The storage probe could not complete on the requested path.";
constexpr char16_t kDnsResolutionFailed[] = u"DNS resolution failed for the requested hostname.";
constexpr char16_t kMemoryError[] = u"The 1C memory manager could not allocate the result string.";
constexpr char16_t kRuntimeError[] = u"The native CPU benchmark could not complete.";

static_assert(sizeof(WCHAR_T) == sizeof(char16_t), "1C Native API strings use 16-bit code units");

bool SameName(const WCHAR_T* value, const WCHAR_T* expected) noexcept {
    if (value == nullptr) {
        return false;
    }
    while (*value != 0 && *expected != 0) {
        if (*value != *expected) {
            return false;
        }
        ++value;
        ++expected;
    }
    return *value == 0 && *expected == 0;
}

bool CopyWideText(IMemoryManager* manager,
                  const char16_t* source,
                  const std::size_t code_units,
                  WCHAR_T** destination) noexcept {
    if (manager == nullptr || source == nullptr || destination == nullptr ||
        code_units > (std::numeric_limits<unsigned long>::max() / sizeof(WCHAR_T)) - 1UL) {
        return false;
    }
    void* memory = nullptr;
    const auto bytes = static_cast<unsigned long>((code_units + 1U) * sizeof(WCHAR_T));
    if (!manager->AllocMemory(&memory, bytes) || memory == nullptr) {
        return false;
    }
    std::memcpy(memory, source, code_units * sizeof(WCHAR_T));
    static_cast<WCHAR_T*>(memory)[code_units] = 0;
    *destination = static_cast<WCHAR_T*>(memory);
    return true;
}

std::vector<char16_t> Utf8ToUtf16(const std::string& source) {
    std::vector<char16_t> result;
    result.reserve(source.size());
    std::size_t index = 0;
    while (index < source.size()) {
        const auto lead = static_cast<unsigned char>(source[index]);
        std::uint32_t code_point = 0xFFFD;
        if (lead < 0x80U) {
            code_point = lead;
            ++index;
        } else if ((lead & 0xE0U) == 0xC0U && index + 1 < source.size()) {
            const auto b1 = static_cast<unsigned char>(source[index + 1]);
            if ((b1 & 0xC0U) == 0x80U) {
                const auto candidate = ((lead & 0x1FU) << 6U) | (b1 & 0x3FU);
                if (candidate >= 0x80U) {
                    code_point = candidate;
                    index += 2;
                } else {
                    ++index;
                }
            } else {
                ++index;
            }
        } else if ((lead & 0xF0U) == 0xE0U && index + 2 < source.size()) {
            const auto b1 = static_cast<unsigned char>(source[index + 1]);
            const auto b2 = static_cast<unsigned char>(source[index + 2]);
            if ((b1 & 0xC0U) == 0x80U && (b2 & 0xC0U) == 0x80U) {
                const auto candidate = ((lead & 0x0FU) << 12U) | ((b1 & 0x3FU) << 6U) | (b2 & 0x3FU);
                if (candidate >= 0x800U && (candidate < 0xD800U || candidate > 0xDFFFU)) {
                    code_point = candidate;
                    index += 3;
                } else {
                    ++index;
                }
            } else {
                ++index;
            }
        } else if ((lead & 0xF8U) == 0xF0U && index + 3 < source.size()) {
            const auto b1 = static_cast<unsigned char>(source[index + 1]);
            const auto b2 = static_cast<unsigned char>(source[index + 2]);
            const auto b3 = static_cast<unsigned char>(source[index + 3]);
            if ((b1 & 0xC0U) == 0x80U && (b2 & 0xC0U) == 0x80U && (b3 & 0xC0U) == 0x80U) {
                const auto candidate = ((lead & 0x07U) << 18U) | ((b1 & 0x3FU) << 12U) |
                                       ((b2 & 0x3FU) << 6U) | (b3 & 0x3FU);
                if (candidate >= 0x10000U && candidate <= 0x10FFFFU) {
                    code_point = candidate;
                    index += 4;
                } else {
                    ++index;
                }
            } else {
                ++index;
            }
        } else {
            ++index;
        }

        if (code_point <= 0xFFFFU) {
            result.push_back(static_cast<char16_t>(code_point));
        } else {
            const auto adjusted = code_point - 0x10000U;
            result.push_back(static_cast<char16_t>(0xD800U + (adjusted >> 10U)));
            result.push_back(static_cast<char16_t>(0xDC00U + (adjusted & 0x3FFU)));
        }
    }
    return result;
}

bool CopyUtf8Text(IMemoryManager* manager,
                  const std::string& source,
                  tVariant* destination) noexcept {
    if (manager == nullptr || destination == nullptr) {
        return false;
    }
    try {
        const auto wide = Utf8ToUtf16(source);
        if (wide.size() > (std::numeric_limits<unsigned long>::max() / sizeof(WCHAR_T)) - 1UL ||
            wide.size() > std::numeric_limits<std::uint32_t>::max()) {
            return false;
        }
        void* memory = nullptr;
        const auto bytes = static_cast<unsigned long>((wide.size() + 1U) * sizeof(WCHAR_T));
        if (!manager->AllocMemory(&memory, bytes) || memory == nullptr) {
            return false;
        }
        if (!wide.empty()) {
            std::memcpy(memory, wide.data(), wide.size() * sizeof(WCHAR_T));
        }
        static_cast<WCHAR_T*>(memory)[wide.size()] = 0;
        std::memset(destination, 0, sizeof(*destination));
        destination->pwstrVal = static_cast<WCHAR_T*>(memory);
        destination->wstrLen = static_cast<std::uint32_t>(wide.size());
        destination->vt = VTYPE_PWSTR;
        return true;
    } catch (...) {
        return false;
    }
}

bool ToUnsignedInteger(const tVariant& value, std::uint64_t& destination) noexcept {
    const auto type = static_cast<TYPEVAR>(value.vt & VTYPE_TYPEMASK);
    switch (type) {
    case VTYPE_I1:
        if (value.i8Val < 0) return false;
        destination = static_cast<std::uint64_t>(value.i8Val);
        return true;
    case VTYPE_I2:
        if (value.shortVal < 0) return false;
        destination = static_cast<std::uint64_t>(value.shortVal);
        return true;
    case VTYPE_I4:
        if (value.lVal < 0) return false;
        destination = static_cast<std::uint64_t>(value.lVal);
        return true;
    case VTYPE_I8:
        if (value.llVal < 0) return false;
        destination = static_cast<std::uint64_t>(value.llVal);
        return true;
    case VTYPE_UI1:
        destination = value.ui8Val;
        return true;
    case VTYPE_UI2:
        destination = value.ushortVal;
        return true;
    case VTYPE_UI4:
        destination = value.ulVal;
        return true;
    case VTYPE_UI8:
        destination = value.ullVal;
        return true;
    case VTYPE_INT:
        if (value.intVal < 0) return false;
        destination = static_cast<std::uint64_t>(value.intVal);
        return true;
    case VTYPE_UINT:
        destination = value.uintVal;
        return true;
    case VTYPE_R4: {
        const auto number = static_cast<long double>(value.fltVal);
        if (!std::isfinite(value.fltVal) || number < 0.0L ||
            number > static_cast<long double>(std::numeric_limits<std::uint64_t>::max()) ||
            std::floor(number) != number) return false;
        destination = static_cast<std::uint64_t>(number);
        return true;
    }
    case VTYPE_R8: {
        const auto number = static_cast<long double>(value.dblVal);
        if (!std::isfinite(value.dblVal) || number < 0.0L ||
            number > static_cast<long double>(std::numeric_limits<std::uint64_t>::max()) ||
            std::floor(number) != number) return false;
        destination = static_cast<std::uint64_t>(number);
        return true;
    }
    default:
        return false;
    }
}

bool ToSignedInteger(const tVariant& value, std::int64_t& destination) noexcept {
    const auto type = static_cast<TYPEVAR>(value.vt & VTYPE_TYPEMASK);
    switch (type) {
    case VTYPE_I1: destination = value.i8Val; return true;
    case VTYPE_I2: destination = value.shortVal; return true;
    case VTYPE_I4: destination = value.lVal; return true;
    case VTYPE_I8: destination = value.llVal; return true;
    case VTYPE_INT: destination = value.intVal; return true;
    case VTYPE_R4: {
        const auto number = static_cast<long double>(value.fltVal);
        if (!std::isfinite(value.fltVal) || std::floor(number) != number ||
            number < static_cast<long double>(std::numeric_limits<std::int64_t>::min()) ||
            number > static_cast<long double>(std::numeric_limits<std::int64_t>::max())) return false;
        destination = static_cast<std::int64_t>(number);
        return true;
    }
    case VTYPE_R8: {
        const auto number = static_cast<long double>(value.dblVal);
        if (!std::isfinite(value.dblVal) || std::floor(number) != number ||
            number < static_cast<long double>(std::numeric_limits<std::int64_t>::min()) ||
            number > static_cast<long double>(std::numeric_limits<std::int64_t>::max())) return false;
        destination = static_cast<std::int64_t>(number);
        return true;
    }
    default:
        return false;
    }
}

bool ToBoolean(const tVariant& value, bool& destination) noexcept {
    if (static_cast<TYPEVAR>(value.vt & VTYPE_TYPEMASK) != VTYPE_BOOL) return false;
    destination = value.bVal != 0;
    return true;
}

bool ToAsciiHostname(const tVariant& value, std::string& destination) noexcept {
    const auto type = static_cast<TYPEVAR>(value.vt & VTYPE_TYPEMASK);
    destination.clear();
    if (type == VTYPE_PSTR) {
        if (value.pstrVal == nullptr || value.strLen == 0U || value.strLen > 253U) return false;
        destination.assign(value.pstrVal, value.strLen);
    } else if (type == VTYPE_PWSTR) {
        if (value.pwstrVal == nullptr || value.wstrLen == 0U || value.wstrLen > 253U) return false;
        destination.reserve(value.wstrLen);
        for (std::uint32_t index = 0; index < value.wstrLen; ++index) {
            const auto code_unit = static_cast<std::uint32_t>(value.pwstrVal[index]);
            if (code_unit == 0U || code_unit > 0x7fU) return false;
            destination.push_back(static_cast<char>(code_unit));
        }
    } else {
        return false;
    }

    if (destination.empty() || destination.size() > 253U) return false;
    for (const char raw_character : destination) {
        const auto character = static_cast<unsigned char>(raw_character);
        const bool alpha = (character >= 'A' && character <= 'Z') ||
                           (character >= 'a' && character <= 'z');
        const bool digit = character >= '0' && character <= '9';
        const bool punctuation = character == '.' || character == '-' ||
                                character == ':' || character == '%';
        if (!alpha && !digit && !punctuation) return false;
    }
    return true;
}

std::string ComponentVersion() {
    static const std::string version = [] {
        const auto system_info = cpu_frequency::GetSystemInfoJson();
        constexpr std::string_view marker = "\"componentVersion\":\"";
        const auto start = system_info.find(marker);
        if (start == std::string::npos) return std::string("unknown");
        const auto value_start = start + marker.size();
        const auto end = system_info.find('"', value_start);
        if (end == std::string::npos || end == value_start) return std::string("unknown");
        return system_info.substr(value_start, end - value_start);
    }();
    return version;
}

const char* DiagnosticCodeForCommand(const std::int64_t command) noexcept {
    switch (command) {
    case -2: return "CPU_002_INDEPENDENT_INSTRUCTIONS";
    case -3: return "CPU_003_WAKE_LATENCY";
    case -4: return "CPU_004_READY_QUEUE";
    case -5: return "CPU_005_CPU_QUOTA";
    case -6: return "CPU_006_SMT_COMPETITION";
    case -7: return "CPU_007_CORE_MIGRATION";
    case -8: return "CPU_008_IDLE_RECOVERY";
    case -9: return "CPU_009_SUSTAINED_SPEED";
    case -10: return "CPU_010_INTERRUPT_JITTER";
    case -11: return "CPU_011_VCPU_WAIT";
    case -14: return "CPU_014_NUMA_REMOTE_LATENCY";
    case -15: return "CPU_015_NUMA_BANDWIDTH";
    case -18: return "CPU_018_CACHE_LATENCY";
    case -19: return "CPU_019_MEMORY_READ_BANDWIDTH";
    case -20: return "CPU_020_MEMORY_WRITE_BANDWIDTH";
    case -21: return "CPU_021_MEMORY_CONTENTION_LATENCY";
    case -22: return "CPU_022_TLB_PRESSURE";
    case -23: return "CPU_023_FALSE_SHARING";
    case -24: return "CPU_024_GUEST_RECLAIM";
    case -25: return "CPU_025_GUEST_SWAP_RETURN";
    default: return nullptr;
    }
}

class CpuProbe final : public IComponentBase {
public:
    bool ADDIN_API Init(void* interface_pointer) override {
        connection_ = static_cast<IAddInDefBase*>(interface_pointer);
        return connection_ != nullptr;
    }

    bool ADDIN_API setMemManager(void* memory_manager) override {
        memory_manager_ = static_cast<IMemoryManager*>(memory_manager);
        return memory_manager_ != nullptr;
    }

    long ADDIN_API GetInfo() override { return 2000; }

    void ADDIN_API Done() override {
        connection_ = nullptr;
        memory_manager_ = nullptr;
    }

    bool ADDIN_API RegisterExtensionAs(WCHAR_T** extension_name) override {
        return CopyWideText(memory_manager_, kExtensionName,
                            sizeof(kExtensionName) / sizeof(kExtensionName[0]) - 1U,
                            extension_name);
    }

    long ADDIN_API GetNProps() override { return 0; }
    long ADDIN_API FindProp(const WCHAR_T*) override { return -1; }
    const WCHAR_T* ADDIN_API GetPropName(long, long) override { return nullptr; }
    bool ADDIN_API GetPropVal(const long, tVariant*) override { return false; }
    bool ADDIN_API SetPropVal(const long, tVariant*) override { return false; }
    bool ADDIN_API IsPropReadable(const long) override { return false; }
    bool ADDIN_API IsPropWritable(const long) override { return false; }
    long ADDIN_API GetNMethods() override { return 7; }

    long ADDIN_API FindMethod(const WCHAR_T* method_name) override {
        if (method_name == nullptr) {
            return -1;
        }
        constexpr WCHAR_T method_english[] = {'M', 'e', 'a', 's', 'u', 'r', 'e', 0};
        constexpr WCHAR_T method_local[] = {
            static_cast<WCHAR_T>(0x0418), static_cast<WCHAR_T>(0x0437),
            static_cast<WCHAR_T>(0x043C), static_cast<WCHAR_T>(0x0435),
            static_cast<WCHAR_T>(0x0440), static_cast<WCHAR_T>(0x0438),
            static_cast<WCHAR_T>(0x0442), static_cast<WCHAR_T>(0x044C), 0};
        constexpr WCHAR_T system_info_english[] = {
            'G', 'e', 't', 'S', 'y', 's', 't', 'e', 'm', 'I', 'n', 'f', 'o', 0};
        constexpr WCHAR_T system_info_local[] = {
            static_cast<WCHAR_T>(0x041F), static_cast<WCHAR_T>(0x043E),
            static_cast<WCHAR_T>(0x043B), static_cast<WCHAR_T>(0x0443),
            static_cast<WCHAR_T>(0x0447), static_cast<WCHAR_T>(0x0438),
            static_cast<WCHAR_T>(0x0442), static_cast<WCHAR_T>(0x044C),
            static_cast<WCHAR_T>(0x0418), static_cast<WCHAR_T>(0x043D),
            static_cast<WCHAR_T>(0x0444), static_cast<WCHAR_T>(0x043E),
            static_cast<WCHAR_T>(0x0440), static_cast<WCHAR_T>(0x043C),
            static_cast<WCHAR_T>(0x0430), static_cast<WCHAR_T>(0x0446),
            static_cast<WCHAR_T>(0x0438), static_cast<WCHAR_T>(0x044E),
            static_cast<WCHAR_T>(0x041E), static_cast<WCHAR_T>(0x0421),
            static_cast<WCHAR_T>(0x0438), static_cast<WCHAR_T>(0x0441),
            static_cast<WCHAR_T>(0x0442), static_cast<WCHAR_T>(0x0435),
            static_cast<WCHAR_T>(0x043C), static_cast<WCHAR_T>(0x0435), 0};
        constexpr WCHAR_T process_info_english[] = {
            'G', 'e', 't', 'P', 'r', 'o', 'c', 'e', 's', 's', 'I', 'n', 'f', 'o', 0};
        constexpr WCHAR_T process_info_local[] = {
            static_cast<WCHAR_T>(0x041F), static_cast<WCHAR_T>(0x043E),
            static_cast<WCHAR_T>(0x043B), static_cast<WCHAR_T>(0x0443),
            static_cast<WCHAR_T>(0x0447), static_cast<WCHAR_T>(0x0438),
            static_cast<WCHAR_T>(0x0442), static_cast<WCHAR_T>(0x044C),
            static_cast<WCHAR_T>(0x0418), static_cast<WCHAR_T>(0x043D),
            static_cast<WCHAR_T>(0x0444), static_cast<WCHAR_T>(0x043E),
            static_cast<WCHAR_T>(0x0440), static_cast<WCHAR_T>(0x043C),
            static_cast<WCHAR_T>(0x0430), static_cast<WCHAR_T>(0x0446),
            static_cast<WCHAR_T>(0x0438), static_cast<WCHAR_T>(0x044E),
            static_cast<WCHAR_T>(0x041E), static_cast<WCHAR_T>(0x043F),
            static_cast<WCHAR_T>(0x0440), static_cast<WCHAR_T>(0x043E),
            static_cast<WCHAR_T>(0x0446), static_cast<WCHAR_T>(0x0435),
            static_cast<WCHAR_T>(0x0441), static_cast<WCHAR_T>(0x0441),
            static_cast<WCHAR_T>(0x0435), 0};
        constexpr WCHAR_T resolve_host_english[] = {
            'R', 'e', 's', 'o', 'l', 'v', 'e', 'H', 'o', 's', 't', 0};
        constexpr WCHAR_T resolve_host_local[] = {
            static_cast<WCHAR_T>(0x0420), static_cast<WCHAR_T>(0x0430),
            static_cast<WCHAR_T>(0x0437), static_cast<WCHAR_T>(0x0440),
            static_cast<WCHAR_T>(0x0435), static_cast<WCHAR_T>(0x0448),
            static_cast<WCHAR_T>(0x0438), static_cast<WCHAR_T>(0x0442),
            static_cast<WCHAR_T>(0x044c), static_cast<WCHAR_T>(0x0418),
            static_cast<WCHAR_T>(0x043c), static_cast<WCHAR_T>(0x044f), 0};
        if (SameName(method_name, method_english) || SameName(method_name, method_local)) return 0;
        if (SameName(method_name, system_info_english) || SameName(method_name, system_info_local)) return 1;
        if (SameName(method_name, process_info_english) || SameName(method_name, process_info_local)) return 2;
        if (SameName(method_name, resolve_host_english) || SameName(method_name, resolve_host_local)) return 3;
        if (SameName(method_name, reinterpret_cast<const WCHAR_T*>(kTcpThroughputMethodNameEnglish)) ||
            SameName(method_name, reinterpret_cast<const WCHAR_T*>(kTcpThroughputMethodNameLocal))) return 4;
        if (SameName(method_name, reinterpret_cast<const WCHAR_T*>(kLoadedRttMethodNameEnglish)) ||
            SameName(method_name, reinterpret_cast<const WCHAR_T*>(kLoadedRttMethodNameLocal))) return 5;
        return -1;
    }

    const WCHAR_T* ADDIN_API GetMethodName(const long method_number, const long alias) override {
        if (method_number < 0 || method_number > 6 || (alias != 0 && alias != 1)) {
            return nullptr;
        }
        WCHAR_T* method_name = nullptr;
        const auto* source = method_number == 0
            ? (alias == 0 ? kMethodNameEnglish : kMethodNameLocal)
            : method_number == 1
                ? (alias == 0 ? kSystemInfoMethodNameEnglish : kSystemInfoMethodNameLocal)
                : method_number == 2
                    ? (alias == 0 ? kProcessInfoMethodNameEnglish : kProcessInfoMethodNameLocal)
                    : method_number == 3
                        ? (alias == 0 ? kResolveHostMethodNameEnglish : kResolveHostMethodNameLocal)
                        : method_number == 4
                            ? (alias == 0 ? kTcpThroughputMethodNameEnglish : kTcpThroughputMethodNameLocal)
                            : method_number == 5
                                ? (alias == 0 ? kLoadedRttMethodNameEnglish : kLoadedRttMethodNameLocal)
                                : (alias == 0 ? kStorageProbeMethodNameEnglish : kStorageProbeMethodNameLocal);
        const auto size = method_number == 0
            ? (alias == 0
                ? sizeof(kMethodNameEnglish) / sizeof(kMethodNameEnglish[0]) - 1U
                : sizeof(kMethodNameLocal) / sizeof(kMethodNameLocal[0]) - 1U)
            : method_number == 1
                ? (alias == 0
                    ? sizeof(kSystemInfoMethodNameEnglish) / sizeof(kSystemInfoMethodNameEnglish[0]) - 1U
                    : sizeof(kSystemInfoMethodNameLocal) / sizeof(kSystemInfoMethodNameLocal[0]) - 1U)
                : method_number == 2
                    ? (alias == 0
                        ? sizeof(kProcessInfoMethodNameEnglish) / sizeof(kProcessInfoMethodNameEnglish[0]) - 1U
                        : sizeof(kProcessInfoMethodNameLocal) / sizeof(kProcessInfoMethodNameLocal[0]) - 1U)
                    : method_number == 3
                        ? (alias == 0
                            ? sizeof(kResolveHostMethodNameEnglish) / sizeof(kResolveHostMethodNameEnglish[0]) - 1U
                            : sizeof(kResolveHostMethodNameLocal) / sizeof(kResolveHostMethodNameLocal[0]) - 1U)
                        : method_number == 4
                            ? (alias == 0
                                ? sizeof(kTcpThroughputMethodNameEnglish) / sizeof(kTcpThroughputMethodNameEnglish[0]) - 1U
                                : sizeof(kTcpThroughputMethodNameLocal) / sizeof(kTcpThroughputMethodNameLocal[0]) - 1U)
                            : method_number == 5
                                ? (alias == 0
                                    ? sizeof(kLoadedRttMethodNameEnglish) / sizeof(kLoadedRttMethodNameEnglish[0]) - 1U
                                    : sizeof(kLoadedRttMethodNameLocal) / sizeof(kLoadedRttMethodNameLocal[0]) - 1U)
                                : (alias == 0
                                    ? sizeof(kStorageProbeMethodNameEnglish) / sizeof(kStorageProbeMethodNameEnglish[0]) - 1U
                                    : sizeof(kStorageProbeMethodNameLocal) / sizeof(kStorageProbeMethodNameLocal[0]) - 1U);
        if (!CopyWideText(memory_manager_, source, size, &method_name)) {
            return nullptr;
        }
        return method_name;
    }

    long ADDIN_API GetNParams(const long method_number) override {
        if (method_number == 0) return 3;
        if (method_number == 2) return 1;
        if (method_number == 3) return 2;
        if (method_number == 4) return 4;
        if (method_number == 5) return 7;
        if (method_number == 6) return 7;
        return 0;
    }

    bool ADDIN_API GetParamDefValue(const long method_number,
                                    const long parameter_number,
                                    tVariant* default_value) override {
        if (default_value == nullptr) {
            return false;
        }
        std::memset(default_value, 0, sizeof(*default_value));
        if (method_number == 2 && parameter_number == 0) {
            default_value->bVal = false;
            default_value->vt = VTYPE_BOOL;
            return true;
        }
        if (method_number == 3 && parameter_number == 1) {
            default_value->lVal = 5;
            default_value->vt = VTYPE_I4;
            return true;
        }
        if (method_number == 5 && parameter_number >= 2 && parameter_number <= 6) {
            if (parameter_number == 2) default_value->lVal = 20;
            else if (parameter_number == 3) default_value->lVal = 1'000;
            else if (parameter_number == 4) default_value->llVal = 64LL * 1024LL * 1024LL;
            else if (parameter_number == 5) default_value->lVal = 10'000;
            else default_value->lVal = 2'000;
            default_value->vt = parameter_number == 4 ? VTYPE_I8 : VTYPE_I4;
            return true;
        }
        if (method_number == 6) {
            // 0: probe number (required), 1: path (required), 2: second path (optional empty),
            // 3..6: arg1..arg4 (optional, default 0 means probe default).
            if (parameter_number == 2) {
                // Empty string default - cannot be represented as VTYPE_PSTR without alloc;
                // report no default so caller must pass it explicitly (can pass "").
                return false;
            }
            if (parameter_number >= 3 && parameter_number <= 6) {
                default_value->llVal = 0;
                default_value->vt = VTYPE_I8;
                return true;
            }
            return false;
        }
        if (method_number == 3) return false;
        if (method_number != 0 || parameter_number < 0 || parameter_number > 2) {
            return false;
        }
        if (parameter_number == 0) {
            default_value->llVal = 1'000'000;
            default_value->vt = VTYPE_I8;
        } else {
            default_value->lVal = parameter_number == 1 ? 2 : 7;
            default_value->vt = VTYPE_I4;
        }
        return true;
    }

    bool ADDIN_API HasRetVal(const long method_number) override {
        return method_number >= 0 && method_number <= 6;
    }
    bool ADDIN_API CallAsProc(const long, tVariant*, const long) override { return false; }

    bool ADDIN_API CallAsFunc(const long method_number,
                              tVariant* return_value,
                              tVariant* parameters,
                              const long parameter_count) override {
        if (method_number == 1) {
            if (return_value == nullptr || parameter_count != 0) {
                ReportError(kInvalidSystemInfoArguments);
                return false;
            }
            try {
                if (!CopyUtf8Text(memory_manager_, cpu_frequency::GetSystemInfoJson(), return_value)) {
                    ReportError(kMemoryError);
                    return false;
                }
                return true;
            } catch (...) {
                ReportError(kRuntimeError);
                return false;
            }
        }

        if (method_number == 2) {
            if (return_value == nullptr || parameter_count < 0 || parameter_count > 1 ||
                (parameter_count == 1 && parameters == nullptr)) {
                ReportError(kInvalidProcessInfoArguments);
                return false;
            }
            try {
                bool include_memory = false;
                if (parameter_count == 1 && parameters[0].vt != VTYPE_EMPTY &&
                    !ToBoolean(parameters[0], include_memory)) {
                    ReportError(kInvalidProcessInfoArguments);
                    return false;
                }
                const auto json = cpu_frequency::GetProcessInfoJson(ComponentVersion(), include_memory);
                if (!CopyUtf8Text(memory_manager_, json, return_value)) {
                    ReportError(kMemoryError);
                    return false;
                }
                return true;
            } catch (...) {
                ReportError(kRuntimeError);
                return false;
            }
        }

        if (method_number == 4) {
            if (return_value == nullptr || parameters == nullptr || parameter_count != 4) {
                ReportError(kInvalidTcpThroughputArguments);
                return false;
            }
            try {
                std::string hostname;
                if (!ToAsciiHostname(parameters[0], hostname)) {
                    ReportError(kInvalidTcpThroughputArguments);
                    return false;
                }
                std::uint64_t port = 0;
                std::uint64_t bytes_per_stream = 0;
                std::uint64_t streams = 0;
                if (!ToUnsignedInteger(parameters[1], port) || port == 0U || port > 65'535U ||
                    !ToUnsignedInteger(parameters[2], bytes_per_stream) ||
                    !ToUnsignedInteger(parameters[3], streams) || streams == 0U || streams > 16U) {
                    ReportError(kInvalidTcpThroughputArguments);
                    return false;
                }
                cpu_frequency::TcpThroughputConfig config;
                config.hostname = hostname;
                config.port = static_cast<std::uint32_t>(port);
                config.bytes_per_stream = bytes_per_stream;
                config.streams = static_cast<std::uint32_t>(streams);
                const auto json = cpu_frequency::ToJson(cpu_frequency::MeasureTcpThroughput(config));
                if (!CopyUtf8Text(memory_manager_, json, return_value)) {
                    ReportError(kMemoryError);
                    return false;
                }
                return true;
            } catch (const std::invalid_argument&) {
                ReportError(kInvalidTcpThroughputArguments);
                return false;
            } catch (...) {
                ReportError(kTcpThroughputFailed);
                return false;
            }
        }

        if (method_number == 5) {
            if (return_value == nullptr || parameters == nullptr ||
                parameter_count < 2 || parameter_count > 7) {
                ReportError(kInvalidLoadedRttArguments);
                return false;
            }
            try {
                std::string hostname;
                std::uint64_t port = 0;
                if (!ToAsciiHostname(parameters[0], hostname) ||
                    !ToUnsignedInteger(parameters[1], port) || port == 0U || port > 65'535U) {
                    ReportError(kInvalidLoadedRttArguments);
                    return false;
                }

                std::uint64_t baseline_samples = 20U;
                std::uint64_t loaded_duration_ms = 1'000U;
                std::uint64_t max_load_bytes = 64ULL * 1024ULL * 1024ULL;
                std::uint64_t max_loaded_samples = 10'000U;
                std::uint64_t timeout_ms = 2'000U;
                std::uint64_t* optional_values[] = {
                    &baseline_samples, &loaded_duration_ms, &max_load_bytes,
                    &max_loaded_samples, &timeout_ms};
                for (long index = 2; index < parameter_count; ++index) {
                    auto& destination = *optional_values[index - 2];
                    if (parameters[index].vt != VTYPE_EMPTY &&
                        !ToUnsignedInteger(parameters[index], destination)) {
                        ReportError(kInvalidLoadedRttArguments);
                        return false;
                    }
                }
                if (loaded_duration_ms > std::numeric_limits<std::uint32_t>::max() ||
                    max_loaded_samples > std::numeric_limits<std::uint32_t>::max() ||
                    timeout_ms > std::numeric_limits<std::uint32_t>::max()) {
                    ReportError(kInvalidLoadedRttArguments);
                    return false;
                }

                cpu_frequency::LoadedRttConfig config;
                config.hostname = hostname;
                config.port = static_cast<std::uint32_t>(port);
                config.baseline_samples = static_cast<std::uint32_t>(baseline_samples);
                config.loaded_duration_ms = static_cast<std::uint32_t>(loaded_duration_ms);
                config.max_load_bytes = max_load_bytes;
                config.max_loaded_samples = static_cast<std::uint32_t>(max_loaded_samples);
                config.timeout_ms = static_cast<std::uint32_t>(timeout_ms);
                const auto json = cpu_frequency::ToJson(cpu_frequency::MeasureLoadedRtt(config));
                if (!CopyUtf8Text(memory_manager_, json, return_value)) {
                    ReportError(kMemoryError);
                    return false;
                }
                return true;
            } catch (const std::invalid_argument&) {
                ReportError(kInvalidLoadedRttArguments);
                return false;
            } catch (...) {
                ReportError(kLoadedRttFailed);
                return false;
            }
        }

        if (method_number == 6) {
            if (return_value == nullptr || parameters == nullptr ||
                parameter_count < 2 || parameter_count > 7) {
                ReportError(kInvalidStorageProbeArguments);
                return false;
            }
            try {
                std::uint64_t probe_number = 0;
                if (!ToUnsignedInteger(parameters[0], probe_number) || probe_number > 65535U) {
                    ReportError(kInvalidStorageProbeArguments);
                    return false;
                }

                std::string target_path;
                // Accept string in parameter 1
                const auto p1type = static_cast<TYPEVAR>(parameters[1].vt & VTYPE_TYPEMASK);
                if (p1type == VTYPE_PSTR && parameters[1].pstrVal != nullptr) {
                    target_path.assign(parameters[1].pstrVal, parameters[1].strLen);
                } else if (p1type == VTYPE_PWSTR && parameters[1].pwstrVal != nullptr) {
                    target_path.reserve(parameters[1].wstrLen);
                    for (std::uint32_t i = 0; i < parameters[1].wstrLen; ++i) {
                        const auto cu = static_cast<std::uint32_t>(parameters[1].pwstrVal[i]);
                        if (cu > 0x7fU) { ReportError(kInvalidStorageProbeArguments); return false; }
                        target_path.push_back(static_cast<char>(cu));
                    }
                } else {
                    ReportError(kInvalidStorageProbeArguments);
                    return false;
                }
                if (target_path.empty()) { ReportError(kInvalidStorageProbeArguments); return false; }

                std::string second_path;
                if (parameter_count > 2 && parameters[2].vt != VTYPE_EMPTY) {
                    const auto p2type = static_cast<TYPEVAR>(parameters[2].vt & VTYPE_TYPEMASK);
                    if (p2type == VTYPE_PSTR && parameters[2].pstrVal != nullptr) {
                        second_path.assign(parameters[2].pstrVal, parameters[2].strLen);
                    } else if (p2type == VTYPE_PWSTR && parameters[2].pwstrVal != nullptr) {
                        for (std::uint32_t i = 0; i < parameters[2].wstrLen; ++i) {
                            const auto cu = static_cast<std::uint32_t>(parameters[2].pwstrVal[i]);
                            if (cu > 0x7fU) { ReportError(kInvalidStorageProbeArguments); return false; }
                            second_path.push_back(static_cast<char>(cu));
                        }
                    } else if (p2type != VTYPE_EMPTY) {
                        ReportError(kInvalidStorageProbeArguments);
                        return false;
                    }
                }

                std::uint64_t a1 = 0, a2 = 0, a3 = 0, a4 = 0;
                std::uint64_t* args[4] = {&a1, &a2, &a3, &a4};
                for (long i = 3; i < parameter_count && i < 7; ++i) {
                    if (parameters[i].vt != VTYPE_EMPTY && !ToUnsignedInteger(parameters[i], *args[i - 3])) {
                        ReportError(kInvalidStorageProbeArguments);
                        return false;
                    }
                }

                cpu_frequency::StorageProbeConfig config;
                config.probe_number = static_cast<std::uint32_t>(probe_number);
                config.target_path = target_path;
                config.second_path = second_path;
                config.arg1 = a1; config.arg2 = a2; config.arg3 = a3; config.arg4 = a4;
                const auto json = cpu_frequency::ToJson(cpu_frequency::RunStorageProbe(config));
                if (!CopyUtf8Text(memory_manager_, json, return_value)) {
                    ReportError(kMemoryError);
                    return false;
                }
                return true;
            } catch (const std::invalid_argument&) {
                ReportError(kInvalidStorageProbeArguments);
                return false;
            } catch (...) {
                ReportError(kStorageProbeFailed);
                return false;
            }
        }

        if (method_number == 3) {
            if (return_value == nullptr || parameters == nullptr ||
                parameter_count < 1 || parameter_count > 2) {
                ReportError(kInvalidResolveHostArguments);
                return false;
            }
            try {
                std::string hostname;
                if (!ToAsciiHostname(parameters[0], hostname)) {
                    ReportError(kInvalidResolveHostArguments);
                    return false;
                }
                std::uint64_t repeats = 5;
                if (parameter_count == 2 && parameters[1].vt != VTYPE_EMPTY &&
                    !ToUnsignedInteger(parameters[1], repeats)) {
                    ReportError(kInvalidResolveHostArguments);
                    return false;
                }
                if (repeats < 1U || repeats > 100U) {
                    ReportError(kInvalidResolveHostArguments);
                    return false;
                }
                const auto json = cpu_frequency::ToJson(cpu_frequency::ResolveHost(
                    hostname, static_cast<std::uint32_t>(repeats)));
                if (!CopyUtf8Text(memory_manager_, json, return_value)) {
                    ReportError(kMemoryError);
                    return false;
                }
                return true;
            } catch (...) {
                ReportError(kDnsResolutionFailed);
                return false;
            }
        }

        if (method_number != 0 || return_value == nullptr || parameters == nullptr ||
            parameter_count < 1 || parameter_count > 3) {
            ReportError(kInvalidArguments);
            return false;
        }

        try {
            std::int64_t diagnostic_command = 0;
            if (ToSignedInteger(parameters[0], diagnostic_command) && diagnostic_command < 0) {
                std::string json;
                if (diagnostic_command == -1) {
                    json = cpu_frequency::ToJson(cpu_frequency::RunAllDiagnostics());
                } else {
                    const auto* probe_code = DiagnosticCodeForCommand(diagnostic_command);
                    if (probe_code == nullptr) {
                        ReportError(kUnknownDiagnostic);
                        return false;
                    }

                    cpu_frequency::DiagnosticConfig diagnostic_config;
                    std::uint64_t argument1 = 0;
                    std::uint64_t argument2 = 0;
                    if (parameter_count > 1 && parameters[1].vt != VTYPE_EMPTY &&
                        !ToUnsignedInteger(parameters[1], argument1)) {
                        ReportError(kInvalidDiagnosticArguments);
                        return false;
                    }
                    if (parameter_count > 2 && parameters[2].vt != VTYPE_EMPTY &&
                        !ToUnsignedInteger(parameters[2], argument2)) {
                        ReportError(kInvalidDiagnosticArguments);
                        return false;
                    }
                    // The Native API may pass Measure's defaults when a diagnostic is called
                    // without explicit settings. Treat that exact pair as omitted.
                    if (argument1 != 2U || argument2 != 7U) {
                        diagnostic_config.arg1 = argument1;
                        diagnostic_config.arg2 = argument2;
                    }
                    json = cpu_frequency::ToJson(
                        cpu_frequency::RunDiagnostic(probe_code, diagnostic_config));
                }
                if (!CopyUtf8Text(memory_manager_, json, return_value)) {
                    ReportError(kMemoryError);
                    return false;
                }
                return true;
            }

            cpu_frequency::Config config;
            std::uint64_t parsed = 0;
            if (!ToUnsignedInteger(parameters[0], parsed)) {
                ReportError(kInvalidArguments);
                return false;
            }
            config.blocks_per_sample = parsed;

            if (parameter_count > 1 && parameters[1].vt != VTYPE_EMPTY) {
                if (!ToUnsignedInteger(parameters[1], parsed) || parsed > 20) {
                    ReportError(kInvalidArguments);
                    return false;
                }
                config.warmups = static_cast<std::uint32_t>(parsed);
            }
            if (parameter_count > 2 && parameters[2].vt != VTYPE_EMPTY) {
                if (!ToUnsignedInteger(parameters[2], parsed) || parsed < 3 || parsed > 31) {
                    ReportError(kInvalidArguments);
                    return false;
                }
                config.samples = static_cast<std::uint32_t>(parsed);
            }

            if (!CopyUtf8Text(memory_manager_, cpu_frequency::ToJson(cpu_frequency::Measure(config)), return_value)) {
                ReportError(kMemoryError);
                return false;
            }
            return true;
        } catch (const std::invalid_argument&) {
            ReportError(kInvalidDiagnosticConfiguration);
            return false;
        } catch (...) {
            ReportError(kRuntimeError);
            return false;
        }
    }

    void ADDIN_API SetLocale(const WCHAR_T*) override {}
    void ADDIN_API SetUserInterfaceLanguageCode(const WCHAR_T*) override {}

private:
    bool ReportError(const char16_t* description) noexcept {
        if (connection_ == nullptr || description == nullptr) {
            return false;
        }
        return connection_->AddError(ADDIN_E_ORDINARY,
                                     reinterpret_cast<const WCHAR_T*>(kErrorSource),
                                     reinterpret_cast<const WCHAR_T*>(description),
                                     0);
    }

    IAddInDefBase* connection_ = nullptr;
    IMemoryManager* memory_manager_ = nullptr;
};

} // namespace

extern "C" CPU_API_EXPORT const WCHAR_T* GetClassNames() {
    return kClassName;
}

extern "C" CPU_API_EXPORT long GetClassObject(const WCHAR_T* class_name, IComponentBase** component) {
    if (component == nullptr || *component != nullptr || !SameName(class_name, kClassName)) {
        return 0;
    }
    try {
        *component = new CpuProbe();
        return 1;
    } catch (...) {
        return 0;
    }
}

extern "C" CPU_API_EXPORT long DestroyObject(IComponentBase** component) {
    if (component == nullptr || *component == nullptr) {
        return 0;
    }
    try {
        delete *component;
        *component = nullptr;
        return 0;
    } catch (...) {
        return -1;
    }
}

extern "C" CPU_API_EXPORT AppCapabilities SetPlatformCapabilities(const AppCapabilities capabilities) {
    return capabilities >= eAppCapabilities1 ? eAppCapabilities1 : eAppCapabilitiesInvalid;
}

extern "C" CPU_API_EXPORT AttachType GetAttachType() {
    return eCanAttachAny;
}
