#include "cpu_frequency/benchmark.hpp"
#include "cpu_frequency/diagnostics.hpp"
#include "cpu_frequency/process_info.hpp"
#include "cpu_frequency/system_info.hpp"
#include "cpu_frequency/workloads.hpp"

#include "AddInDefBase.h"
#include "ComponentBase.h"
#include "IMemoryManager.h"

#include <array>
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

static_assert(sizeof(WCHAR_T) == sizeof(char16_t), "1C Native API strings use 16-bit code units");

struct MethodDescriptor {
    std::u16string_view english;
    std::u16string_view local;
    long param_count;
};

constexpr WCHAR_T kClassName[] = {'C', 'p', 'u', 'P', 'r', 'o', 'b', 'e', 0};
constexpr std::u16string_view kExtensionName = u"CpuProbe";

constexpr std::array<MethodDescriptor, 4> kMethods{{
    {u"Measure", u"Измерить", 3},
    {u"GetSystemInfo", u"ПолучитьИнформациюОСистеме", 0},
    {u"GetProcessInfo", u"ПолучитьИнформациюОПроцессе", 1},
    {u"RunProfile", u"ВыполнитьПрофиль", 1},
}};

constexpr char16_t kErrorSource[] = u"CpuFrequencyProbe";
constexpr char16_t kInvalidArguments[] = u"Measure expects positive blocks or a supported diagnostic selector from -1 through -26.";
constexpr char16_t kInvalidProfileArguments[] = u"RunProfile expects a JSON or preset string argument.";
constexpr char16_t kInvalidSystemInfoArguments[] = u"GetSystemInfo expects no arguments.";
constexpr char16_t kUnknownDiagnostic[] = u"Unknown native CPU diagnostic selector.";
constexpr char16_t kInvalidDiagnosticArguments[] = u"Native CPU diagnostic arguments must be non-negative integers.";
constexpr char16_t kInvalidDiagnosticConfiguration[] = u"Native CPU diagnostic parameters are outside the supported range.";
constexpr char16_t kInvalidProcessInfoArguments[] = u"GetProcessInfo expects an optional Boolean includeMemory argument.";
constexpr char16_t kMemoryError[] = u"The 1C memory manager could not allocate the result string.";
constexpr char16_t kRuntimeError[] = u"The native CPU benchmark could not complete.";

bool SameName(const WCHAR_T* value, const WCHAR_T* expected) noexcept {
    if (value == nullptr) return false;
    while (*value != 0 && *expected != 0) {
        if (*value != *expected) return false;
        ++value;
        ++expected;
    }
    return *value == 0 && *expected == 0;
}

bool SameName(const WCHAR_T* value, const std::u16string_view expected) noexcept {
    if (value == nullptr) return false;
    for (const char16_t ch : expected) {
        if (*value != static_cast<WCHAR_T>(ch)) return false;
        ++value;
    }
    return *value == 0;
}

bool CopyWideText(IMemoryManager* manager,
                  const std::u16string_view source,
                  WCHAR_T** destination) noexcept {
    if (manager == nullptr || destination == nullptr ||
        source.size() > (std::numeric_limits<unsigned long>::max() / sizeof(WCHAR_T)) - 1UL) {
        return false;
    }
    void* memory = nullptr;
    const auto bytes = static_cast<unsigned long>((source.size() + 1U) * sizeof(WCHAR_T));
    if (!manager->AllocMemory(&memory, bytes) || memory == nullptr) return false;
    if (!source.empty()) {
        std::memcpy(memory, source.data(), source.size() * sizeof(WCHAR_T));
    }
    static_cast<WCHAR_T*>(memory)[source.size()] = 0;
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
                if (candidate >= 0x80U) { code_point = candidate; index += 2; } else { ++index; }
            } else { ++index; }
        } else if ((lead & 0xF0U) == 0xE0U && index + 2 < source.size()) {
            const auto b1 = static_cast<unsigned char>(source[index + 1]);
            const auto b2 = static_cast<unsigned char>(source[index + 2]);
            if ((b1 & 0xC0U) == 0x80U && (b2 & 0xC0U) == 0x80U) {
                const auto candidate = ((lead & 0x0FU) << 12U) | ((b1 & 0x3FU) << 6U) | (b2 & 0x3FU);
                if (candidate >= 0x800U && (candidate < 0xD800U || candidate > 0xDFFFU)) {
                    code_point = candidate; index += 3;
                } else { ++index; }
            } else { ++index; }
        } else if ((lead & 0xF8U) == 0xF0U && index + 3 < source.size()) {
            const auto b1 = static_cast<unsigned char>(source[index + 1]);
            const auto b2 = static_cast<unsigned char>(source[index + 2]);
            const auto b3 = static_cast<unsigned char>(source[index + 3]);
            if ((b1 & 0xC0U) == 0x80U && (b2 & 0xC0U) == 0x80U && (b3 & 0xC0U) == 0x80U) {
                const auto candidate = ((lead & 0x07U) << 18U) | ((b1 & 0x3FU) << 12U) |
                                       ((b2 & 0x3FU) << 6U) | (b3 & 0x3FU);
                if (candidate >= 0x10000U && candidate <= 0x10FFFFU) {
                    code_point = candidate; index += 4;
                } else { ++index; }
            } else { ++index; }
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
    if (manager == nullptr || destination == nullptr) return false;
    try {
        const auto wide = Utf8ToUtf16(source);
        if (wide.size() > (std::numeric_limits<unsigned long>::max() / sizeof(WCHAR_T)) - 1UL ||
            wide.size() > std::numeric_limits<std::uint32_t>::max()) {
            return false;
        }
        void* memory = nullptr;
        const auto bytes = static_cast<unsigned long>((wide.size() + 1U) * sizeof(WCHAR_T));
        if (!manager->AllocMemory(&memory, bytes) || memory == nullptr) return false;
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

template <typename Target, typename Float>
bool FloatToIntegral(const Float raw, Target& destination) noexcept {
    const auto number = static_cast<long double>(raw);
    if (!std::isfinite(raw) || std::floor(number) != number ||
        number < static_cast<long double>(std::numeric_limits<Target>::min()) ||
        number > static_cast<long double>(std::numeric_limits<Target>::max())) {
        return false;
    }
    destination = static_cast<Target>(number);
    return true;
}

bool ToUnsignedInteger(const tVariant& value, std::uint64_t& destination) noexcept {
    switch (static_cast<TYPEVAR>(value.vt & VTYPE_TYPEMASK)) {
    case VTYPE_I1: if (value.i8Val < 0) return false; destination = static_cast<std::uint64_t>(value.i8Val); return true;
    case VTYPE_I2: if (value.shortVal < 0) return false; destination = static_cast<std::uint64_t>(value.shortVal); return true;
    case VTYPE_I4: if (value.lVal < 0) return false; destination = static_cast<std::uint64_t>(value.lVal); return true;
    case VTYPE_I8: if (value.llVal < 0) return false; destination = static_cast<std::uint64_t>(value.llVal); return true;
    case VTYPE_UI1: destination = value.ui8Val; return true;
    case VTYPE_UI2: destination = value.ushortVal; return true;
    case VTYPE_UI4: destination = value.ulVal; return true;
    case VTYPE_UI8: destination = value.ullVal; return true;
    case VTYPE_INT: if (value.intVal < 0) return false; destination = static_cast<std::uint64_t>(value.intVal); return true;
    case VTYPE_UINT: destination = value.uintVal; return true;
    case VTYPE_R4: return FloatToIntegral(value.fltVal, destination);
    case VTYPE_R8: return FloatToIntegral(value.dblVal, destination);
    default: return false;
    }
}

bool ToSignedInteger(const tVariant& value, std::int64_t& destination) noexcept {
    switch (static_cast<TYPEVAR>(value.vt & VTYPE_TYPEMASK)) {
    case VTYPE_I1: destination = value.i8Val; return true;
    case VTYPE_I2: destination = value.shortVal; return true;
    case VTYPE_I4: destination = value.lVal; return true;
    case VTYPE_I8: destination = value.llVal; return true;
    case VTYPE_INT: destination = value.intVal; return true;
    case VTYPE_R4: return FloatToIntegral(value.fltVal, destination);
    case VTYPE_R8: return FloatToIntegral(value.dblVal, destination);
    default: return false;
    }
}

bool ToBoolean(const tVariant& value, bool& destination) noexcept {
    if (static_cast<TYPEVAR>(value.vt & VTYPE_TYPEMASK) != VTYPE_BOOL) return false;
    destination = value.bVal != 0;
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
    case -26: return "DISK_026_DIRECT_RANDOM_4K";
    case -27: return "NET_073_TCP_RETRANSMIT";
    case -28: return "NET_075_DNS_LOOKUP";
    case -29: return "NET_071_TCP_FLOW_AND_RTT";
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
        return CopyWideText(memory_manager_, kExtensionName, extension_name);
    }

    long ADDIN_API GetNProps() override { return 0; }
    long ADDIN_API FindProp(const WCHAR_T*) override { return -1; }
    const WCHAR_T* ADDIN_API GetPropName(long, long) override { return nullptr; }
    bool ADDIN_API GetPropVal(const long, tVariant*) override { return false; }
    bool ADDIN_API SetPropVal(const long, tVariant*) override { return false; }
    bool ADDIN_API IsPropReadable(const long) override { return false; }
    bool ADDIN_API IsPropWritable(const long) override { return false; }
    long ADDIN_API GetNMethods() override { return static_cast<long>(kMethods.size()); }

    long ADDIN_API FindMethod(const WCHAR_T* method_name) override {
        for (std::size_t i = 0; i < kMethods.size(); ++i) {
            if (SameName(method_name, kMethods[i].english) ||
                SameName(method_name, kMethods[i].local)) {
                return static_cast<long>(i);
            }
        }
        return -1;
    }

    const WCHAR_T* ADDIN_API GetMethodName(const long method_number, const long alias) override {
        if (method_number < 0 || method_number >= static_cast<long>(kMethods.size()) ||
            (alias != 0 && alias != 1)) {
            return nullptr;
        }
        const auto& desc = kMethods[static_cast<std::size_t>(method_number)];
        WCHAR_T* method_name = nullptr;
        return CopyWideText(memory_manager_, alias == 0 ? desc.english : desc.local, &method_name)
            ? method_name
            : nullptr;
    }

    long ADDIN_API GetNParams(const long method_number) override {
        if (method_number < 0 || method_number >= static_cast<long>(kMethods.size())) return 0;
        return kMethods[static_cast<std::size_t>(method_number)].param_count;
    }

    bool ADDIN_API GetParamDefValue(const long method_number,
                                    const long parameter_number,
                                    tVariant* default_value) override {
        if (default_value == nullptr) return false;
        std::memset(default_value, 0, sizeof(*default_value));
        if (method_number == 2 && parameter_number == 0) {
            default_value->bVal = false;
            default_value->vt = VTYPE_BOOL;
            return true;
        }
        if (method_number != 0 || parameter_number < 0 || parameter_number > 2) return false;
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
        return method_number >= 0 && method_number < static_cast<long>(kMethods.size());
    }
    bool ADDIN_API CallAsProc(const long, tVariant*, const long) override { return false; }

    bool ADDIN_API CallAsFunc(const long method_number,
                              tVariant* return_value,
                              tVariant* parameters,
                              const long parameter_count) override {
        if (method_number == 1) {
            if (return_value == nullptr || parameter_count != 0) return Fail(kInvalidSystemInfoArguments);
            try {
                return ReturnJson(cpu_frequency::GetSystemInfoJson(), return_value);
            } catch (...) {
                return Fail(kRuntimeError);
            }
        }

        if (method_number == 2) {
            if (return_value == nullptr || parameter_count < 0 || parameter_count > 1 ||
                (parameter_count == 1 && parameters == nullptr)) {
                return Fail(kInvalidProcessInfoArguments);
            }
            try {
                bool include_memory = false;
                if (parameter_count == 1 && parameters[0].vt != VTYPE_EMPTY &&
                    !ToBoolean(parameters[0], include_memory)) {
                    return Fail(kInvalidProcessInfoArguments);
                }
                return ReturnJson(
                    cpu_frequency::GetProcessInfoJson(ComponentVersion(), include_memory),
                    return_value);
            } catch (...) {
                return Fail(kRuntimeError);
            }
        }

        if (method_number == 3) {
            if (return_value == nullptr || parameter_count != 1 || parameters == nullptr) {
                return Fail(kInvalidProfileArguments);
            }
            if (parameters[0].vt != VTYPE_PWSTR || parameters[0].pwstrVal == nullptr) {
                return Fail(kInvalidProfileArguments);
            }
            try {
                const std::u16string_view wide(
                    reinterpret_cast<const char16_t*>(parameters[0].pwstrVal),
                    static_cast<std::size_t>(parameters[0].wstrLen));
                std::string utf8;
                utf8.reserve(wide.size());
                for (const char16_t ch : wide) {
                    if (ch < 0x80U) utf8.push_back(static_cast<char>(ch));
                    else utf8.push_back('?');
                }
                return ReturnJson(cpu_frequency::RunProfileJson(utf8), return_value);
            } catch (...) {
                return Fail(kRuntimeError);
            }
        }

        if (method_number != 0 || return_value == nullptr || parameters == nullptr ||
            parameter_count < 1 || parameter_count > 3) {
            return Fail(kInvalidArguments);
        }

        try {
            std::int64_t diagnostic_command = 0;
            if (ToSignedInteger(parameters[0], diagnostic_command) && diagnostic_command < 0) {
                if (diagnostic_command == -1) {
                    return ReturnJson(cpu_frequency::ToJson(cpu_frequency::RunAllDiagnostics()), return_value);
                }
                const auto* probe_code = DiagnosticCodeForCommand(diagnostic_command);
                if (probe_code == nullptr) return Fail(kUnknownDiagnostic);

                cpu_frequency::DiagnosticConfig diagnostic_config;
                std::uint64_t argument1 = 0;
                std::uint64_t argument2 = 0;
                if ((parameter_count > 1 && parameters[1].vt != VTYPE_EMPTY &&
                     !ToUnsignedInteger(parameters[1], argument1)) ||
                    (parameter_count > 2 && parameters[2].vt != VTYPE_EMPTY &&
                     !ToUnsignedInteger(parameters[2], argument2))) {
                    return Fail(kInvalidDiagnosticArguments);
                }
                if (argument1 != 2U || argument2 != 7U) {
                    diagnostic_config.arg1 = argument1;
                    diagnostic_config.arg2 = argument2;
                }
                return ReturnJson(
                    cpu_frequency::ToJson(cpu_frequency::RunDiagnostic(probe_code, diagnostic_config)),
                    return_value);
            }

            cpu_frequency::Config config;
            std::uint64_t parsed = 0;
            if (!ToUnsignedInteger(parameters[0], parsed)) return Fail(kInvalidArguments);
            config.blocks_per_sample = parsed;

            if (parameter_count > 1 && parameters[1].vt != VTYPE_EMPTY) {
                if (!ToUnsignedInteger(parameters[1], parsed) || parsed > 20) return Fail(kInvalidArguments);
                config.warmups = static_cast<std::uint32_t>(parsed);
            }
            if (parameter_count > 2 && parameters[2].vt != VTYPE_EMPTY) {
                if (!ToUnsignedInteger(parameters[2], parsed) || parsed < 3 || parsed > 31) return Fail(kInvalidArguments);
                config.samples = static_cast<std::uint32_t>(parsed);
            }
            return ReturnJson(cpu_frequency::ToJson(cpu_frequency::Measure(config)), return_value);
        } catch (const std::invalid_argument&) {
            return Fail(kInvalidDiagnosticConfiguration);
        } catch (...) {
            return Fail(kRuntimeError);
        }
    }

    void ADDIN_API SetLocale(const WCHAR_T*) override {}
    void ADDIN_API SetUserInterfaceLanguageCode(const WCHAR_T*) override {}

private:
    bool Fail(const char16_t* description) noexcept {
        ReportError(description);
        return false;
    }

    bool ReturnJson(const std::string& json, tVariant* return_value) noexcept {
        if (!CopyUtf8Text(memory_manager_, json, return_value)) {
            ReportError(kMemoryError);
            return false;
        }
        return true;
    }

    bool ReportError(const char16_t* description) noexcept {
        if (connection_ == nullptr || description == nullptr) return false;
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
    if (component == nullptr || *component == nullptr) return 0;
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
