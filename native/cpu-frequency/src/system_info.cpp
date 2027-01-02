#include "cpu_frequency/system_info.hpp"
#include "cpu_frequency/json_util.hpp"

#include "cpu_frequency/benchmark.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <iphlpapi.h>
#include <netioapi.h>
#include <processthreadsapi.h>
#include <sysinfoapi.h>
#include <winioctl.h>
#include <winreg.h>
#include <winsvc.h>
#if defined(_MSC_VER) && (defined(_M_IX86) || defined(_M_X64))
#include <intrin.h>
#elif (defined(__i386__) || defined(__x86_64__)) && (defined(__GNUC__) || defined(__clang__))
#include <cpuid.h>
#endif
#elif defined(__APPLE__)
#include <ifaddrs.h>
#include <mach/mach.h>
#include <mach/mach_host.h>
#include <mach/mach_time.h>
#include <mach/vm_statistics.h>
#include <net/if.h>
#include <net/if_dl.h>
#include <sys/mount.h>
#include <sys/param.h>
#include <sys/statvfs.h>
#include <sys/sysctl.h>
#include <sys/utsname.h>
#include <unistd.h>
#if (defined(__i386__) || defined(__x86_64__)) && (defined(__GNUC__) || defined(__clang__))
#include <cpuid.h>
#endif
#elif defined(__linux__)
#include <sched.h>
#include <sys/statvfs.h>
#include <sys/utsname.h>
#include <unistd.h>
#if (defined(__i386__) || defined(__x86_64__)) && (defined(__GNUC__) || defined(__clang__))
#include <cpuid.h>
#endif
#endif

namespace cpu_frequency {
namespace {

#ifndef CPU_FREQUENCY_VERSION
#define CPU_FREQUENCY_VERSION "0.5.0"
#endif

std::string JsonString(const std::string& value) {
    return value.empty() ? "null" : detail::QuoteJsonString(value);
}

std::string JsonBool(const std::optional<bool> value) {
    if (!value) return "null";
    return *value ? "true" : "false";
}

template <typename Number>
std::string JsonNumber(const Number value, const bool available = true) {
    if (!available) return "null";
    return std::to_string(value);
}

std::string Trim(std::string value) {
    const auto first = value.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return {};
    const auto last = value.find_last_not_of(" \t\r\n");
    return value.substr(first, last - first + 1U);
}

std::string ToLowerAscii(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(),
                   [](const unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
    return value;
}

std::string JoinNonEmpty(const std::string& left, const std::string& right) {
    if (left.empty()) return right;
    if (right.empty()) return left;
    return left + " " + right;
}

} // namespace

namespace detail {

namespace {

std::string SmbiosMemoryTypeName(const unsigned char code) {
    switch (code) {
        case 0x12: return "DDR";
        case 0x13: return "DDR2";
        case 0x14: return "DDR2 FB-DIMM";
        case 0x18: return "DDR3";
        case 0x1A: return "DDR4";
        case 0x1B: return "LPDDR";
        case 0x1C: return "LPDDR2";
        case 0x1D: return "LPDDR3";
        case 0x1E: return "LPDDR4";
        case 0x22: return "DDR5";
        case 0x23: return "LPDDR5";
        default: return {};
    }
}

std::uint16_t ReadLe16(const unsigned char* data, const std::size_t offset) {
    return static_cast<std::uint16_t>(
        static_cast<std::uint16_t>(data[offset]) |
        (static_cast<std::uint16_t>(data[offset + 1U]) << 8U));
}

std::uint32_t ReadLe32(const unsigned char* data, const std::size_t offset) {
    return static_cast<std::uint32_t>(data[offset]) |
           (static_cast<std::uint32_t>(data[offset + 1U]) << 8U) |
           (static_cast<std::uint32_t>(data[offset + 2U]) << 16U) |
           (static_cast<std::uint32_t>(data[offset + 3U]) << 24U);
}

} // namespace

SmbiosMemorySummary ParseSmbiosMemory(const unsigned char* data, const std::size_t size) {
    SmbiosMemorySummary summary;
    if (data == nullptr || size == 0U) return summary;
    std::size_t offset = 0;
    while (offset + 4U <= size) {
        const unsigned char type = data[offset];
        const std::size_t length = data[offset + 1U];
        if (length < 4U || offset + length > size) break;

        if (type == 17U && length >= 0x15U) {
            const std::uint16_t raw_size = ReadLe16(data, offset + 12U);
            bool populated = false;
            if (raw_size != 0U && raw_size != 0xFFFFU) {
                if (raw_size == 0x7FFFU) {
                    if (length >= 0x20U) {
                        const std::uint32_t ext_size = ReadLe32(data, offset + 28U);
                        populated = (ext_size & 0x7FFFFFFFU) > 0U;
                    }
                } else {
                    populated = true;
                }
            }
            if (populated) {
                ++summary.dimm_count;
                if (summary.memory_type.empty() && length >= 0x13U) {
                    summary.memory_type = SmbiosMemoryTypeName(data[offset + 18U]);
                }
                std::uint64_t speed = 0;
                if (length >= 0x22U) {
                    const std::uint16_t configured = ReadLe16(data, offset + 32U);
                    if (configured > 0U && configured != 0xFFFFU) speed = configured;
                }
                if (speed == 0U && length >= 0x17U) {
                    const std::uint16_t nominal = ReadLe16(data, offset + 21U);
                    if (nominal > 0U && nominal != 0xFFFFU) speed = nominal;
                }
                if (speed > 0U && (summary.speed_mts == 0U || speed < summary.speed_mts)) {
                    summary.speed_mts = speed;
                }
            }
        }

        // Advance past the formatted area and double-NUL string section.
        std::size_t next = offset + length;
        while (next + 1U < size && !(data[next] == 0U && data[next + 1U] == 0U)) {
            ++next;
        }
        if (next + 2U > size) break;
        offset = next + 2U;
        if (type == 127U) break;
    }
    return summary;
}

} // namespace detail

namespace {

#if (defined(_MSC_VER) && (defined(_M_IX86) || defined(_M_X64))) || \
    ((defined(__i386__) || defined(__x86_64__)) && (defined(__GNUC__) || defined(__clang__)))
void QueryCpuid(const unsigned int leaf, unsigned int regs[4]) {
#if defined(_MSC_VER)
    int signed_regs[4]{};
    __cpuid(signed_regs, static_cast<int>(leaf));
    for (int i = 0; i < 4; ++i) regs[i] = static_cast<unsigned int>(signed_regs[i]);
#else
    unsigned int eax = 0;
    unsigned int ebx = 0;
    unsigned int ecx = 0;
    unsigned int edx = 0;
    if (__get_cpuid(leaf, &eax, &ebx, &ecx, &edx) != 0) {
        regs[0] = eax;
        regs[1] = ebx;
        regs[2] = ecx;
        regs[3] = edx;
    } else {
        regs[0] = regs[1] = regs[2] = regs[3] = 0U;
    }
#endif
}

std::string NormalizeHypervisorSignature(const std::string& raw) {
    if (raw.find("VMwareVMware") != std::string::npos) return "VMware";
    if (raw.find("Microsoft Hv") != std::string::npos) return "Hyper-V";
    if (raw.find("KVMKVMKVM") != std::string::npos) return "KVM";
    if (raw.find("XenVMMXenVMM") != std::string::npos) return "Xen";
    if (raw.find("VBoxVBoxVBox") != std::string::npos) return "VirtualBox";
    if (raw.find("prl hyperv") != std::string::npos || raw.find("lrpepyh") != std::string::npos) return "Parallels";
    if (raw.find("bhyve bhyve") != std::string::npos) return "bhyve";
    if (raw.find("TCGTCGTCGTCG") != std::string::npos) return "QEMU TCG";
    if (raw.find("ACRNACRNACRN") != std::string::npos) return "ACRN";
    std::string printable;
    for (const char ch : raw) {
        if (ch >= 0x20 && ch <= 0x7E) printable.push_back(ch);
    }
    return Trim(printable);
}

void DetectX86Hypervisor(std::optional<bool>& detected, std::string& hypervisor) {
    unsigned int regs[4]{};
    QueryCpuid(1U, regs);
    const bool hv_bit = (regs[2] & (1U << 31U)) != 0U;
    detected = hv_bit;
    if (!hv_bit) return;

    unsigned int hv_regs[4]{};
    QueryCpuid(0x40000000U, hv_regs);
    char sig[13] = {};
    std::memcpy(sig, &hv_regs[1], 4U);
    std::memcpy(sig + 4, &hv_regs[2], 4U);
    std::memcpy(sig + 8, &hv_regs[3], 4U);
    hypervisor = NormalizeHypervisorSignature(std::string(sig, 12U));
}
#endif

void DetectHypervisorFromStrings(const std::string& combined,
                                 std::optional<bool>& detected,
                                 std::string& hypervisor) {
    if (combined.empty()) return;
    const auto lower = ToLowerAscii(combined);
    const std::array<std::pair<const char*, const char*>, 10> signatures{{
        {"vmware", "VMware"},
        {"virtualbox", "VirtualBox"},
        {"innotek", "VirtualBox"},
        {"qemu", "QEMU/KVM"},
        {"kvm", "KVM"},
        {"virtual machine", "Hyper-V"},
        {"hyper-v", "Hyper-V"},
        {"xen", "Xen"},
        {"parallels", "Parallels"},
        {"bochs", "Bochs"},
    }};
    for (const auto& entry : signatures) {
        if (lower.find(entry.first) != std::string::npos) {
            detected = true;
            if (hypervisor.empty()) hypervisor = entry.second;
            return;
        }
    }
}

struct StorageInfo {
    std::string path;
    std::string filesystem;
    std::uint64_t total_bytes = 0;
    std::uint64_t available_bytes = 0;
    std::string device_model;
    std::string media_type;
};

#if defined(_WIN32)
std::string Utf8(const std::wstring& value) {
    if (value.empty()) return {};
    const int bytes = WideCharToMultiByte(CP_UTF8, 0, value.data(),
        static_cast<int>(value.size()), nullptr, 0, nullptr, nullptr);
    if (bytes <= 0) return {};
    std::string result(static_cast<std::size_t>(bytes), '\0');
    if (WideCharToMultiByte(CP_UTF8, 0, value.data(), static_cast<int>(value.size()),
            result.data(), bytes, nullptr, nullptr) != bytes) return {};
    return result;
}

std::string ReadRegistryString(const wchar_t* key_path, const wchar_t* value_name) {
    DWORD bytes = 0;
    const auto flags = RRF_RT_REG_SZ;
    auto result = RegGetValueW(HKEY_LOCAL_MACHINE, key_path, value_name, flags, nullptr, nullptr, &bytes);
    if (result != ERROR_SUCCESS ||
        bytes < sizeof(wchar_t) || bytes > 64U * 1024U) return {};
    std::vector<wchar_t> buffer(bytes / sizeof(wchar_t) + 1U, L'\0');
    result = RegGetValueW(HKEY_LOCAL_MACHINE, key_path, value_name, flags, nullptr, buffer.data(), &bytes);
    if (result != ERROR_SUCCESS) return {};
    return Trim(Utf8(std::wstring(buffer.data())));
}

std::optional<std::uint32_t> ReadRegistryDword(const wchar_t* key_path, const wchar_t* value_name) {
    DWORD value = 0;
    DWORD bytes = sizeof(value);
    const auto result = RegGetValueW(HKEY_LOCAL_MACHINE, key_path, value_name,
                                     RRF_RT_REG_DWORD, nullptr, &value, &bytes);
    if (result != ERROR_SUCCESS) return std::nullopt;
    return static_cast<std::uint32_t>(value);
}

std::string ReadCpuVendor() {
    char vendor[13] = {};
#if (defined(_MSC_VER) && (defined(_M_IX86) || defined(_M_X64))) || \
    ((defined(__i386__) || defined(__x86_64__)) && (defined(__GNUC__) || defined(__clang__)))
    unsigned int regs[4]{};
    QueryCpuid(0U, regs);
    if (regs[0] > 0U || regs[1] != 0U) {
        std::memcpy(vendor, &regs[1], 4U);
        std::memcpy(vendor + 4, &regs[3], 4U);
        std::memcpy(vendor + 8, &regs[2], 4U);
    }
#endif
    return vendor[0] == '\0' ? std::string{} : std::string(vendor, 12U);
}

std::uint64_t CountProcessorRelationship(const LOGICAL_PROCESSOR_RELATIONSHIP relationship) {
    DWORD bytes = 0;
    GetLogicalProcessorInformationEx(relationship, nullptr, &bytes);
    if (GetLastError() != ERROR_INSUFFICIENT_BUFFER || bytes == 0U) return 0;
    std::vector<unsigned char> buffer(bytes);
    if (!GetLogicalProcessorInformationEx(relationship,
            reinterpret_cast<PSYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX>(buffer.data()), &bytes)) return 0;
    std::uint64_t count = 0;
    std::size_t offset = 0;
    constexpr std::size_t kHeaderSize = sizeof(LOGICAL_PROCESSOR_RELATIONSHIP) + sizeof(DWORD);
    while (offset + kHeaderSize <= bytes) {
        const auto* item = reinterpret_cast<const SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(buffer.data() + offset);
        if (item->Size < kHeaderSize || offset + item->Size > bytes) break;
        if (item->Relationship == relationship) ++count;
        offset += item->Size;
    }
    return count;
}

struct WindowsLimits {
    double cpu_rate_percent = 0.0;
    std::uint64_t memory_limit_bytes = 0;
};

WindowsLimits ReadWindowsLimits() {
    WindowsLimits limits;
    JOBOBJECT_CPU_RATE_CONTROL_INFORMATION cpu_rate{};
    if (QueryInformationJobObject(nullptr, JobObjectCpuRateControlInformation,
            &cpu_rate, sizeof(cpu_rate), nullptr) &&
        (cpu_rate.ControlFlags & JOB_OBJECT_CPU_RATE_CONTROL_ENABLE) != 0U &&
        (cpu_rate.ControlFlags & JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP) != 0U) {
        limits.cpu_rate_percent = static_cast<double>(cpu_rate.CpuRate) / 100.0;
    }
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION memory{};
    if (QueryInformationJobObject(nullptr, JobObjectExtendedLimitInformation,
            &memory, sizeof(memory), nullptr)) {
        if ((memory.BasicLimitInformation.LimitFlags & JOB_OBJECT_LIMIT_PROCESS_MEMORY) != 0U) {
            limits.memory_limit_bytes = memory.ProcessMemoryLimit;
        } else if ((memory.BasicLimitInformation.LimitFlags & JOB_OBJECT_LIMIT_JOB_MEMORY) != 0U) {
            limits.memory_limit_bytes = memory.JobMemoryLimit;
        }
    }
    return limits;
}

struct WindowsPowerDetails {
    std::string scheme;
    std::uint64_t max_mhz = 0;
    std::uint64_t current_mhz = 0;
};

std::string GuidToPowerSchemeName(const GUID& guid) {
    static const GUID kHighPerf = {0x8c5e7fdaU, 0xe8bfU, 0x4a96U, {0x9a, 0x85, 0xa6, 0xe2, 0x3a, 0x8c, 0x63, 0x5c}};
    static const GUID kBalanced = {0x381b4222U, 0xf694U, 0x41f0U, {0x96, 0x85, 0xff, 0x5b, 0xb2, 0x60, 0xdf, 0x2e}};
    static const GUID kPowerSaver = {0xa1841308U, 0x3541U, 0x4fabU, {0xbc, 0x81, 0xf7, 0x15, 0x56, 0xf2, 0x0b, 0x4a}};
    static const GUID kUltimate = {0xe9a42b02U, 0xd5dfU, 0x448dU, {0xaa, 0x00, 0x03, 0xf1, 0x47, 0x49, 0xeb, 0x61}};
    if (IsEqualGUID(guid, kHighPerf)) return "High performance";
    if (IsEqualGUID(guid, kBalanced)) return "Balanced";
    if (IsEqualGUID(guid, kPowerSaver)) return "Power saver";
    if (IsEqualGUID(guid, kUltimate)) return "Ultimate Performance";
    std::ostringstream out;
    out << std::hex << std::setfill('0')
        << std::setw(8) << guid.Data1 << '-'
        << std::setw(4) << guid.Data2 << '-'
        << std::setw(4) << guid.Data3 << '-';
    for (int i = 0; i < 2; ++i) out << std::setw(2) << static_cast<unsigned int>(guid.Data4[i]);
    out << '-';
    for (int i = 2; i < 8; ++i) out << std::setw(2) << static_cast<unsigned int>(guid.Data4[i]);
    return out.str();
}

struct ProcessorPowerInfoCompat {
    ULONG Number;
    ULONG MaxMhz;
    ULONG CurrentMhz;
    ULONG MhzLimit;
    ULONG MaxIdleState;
    ULONG CurrentIdleState;
};

WindowsPowerDetails ReadWindowsPowerDetails(const std::uint64_t logical_processors) {
    WindowsPowerDetails details;
    HMODULE powrprof = LoadLibraryW(L"powrprof.dll");
    if (!powrprof) return details;

    using PowerGetActiveSchemeFn = DWORD(WINAPI*)(HKEY, GUID**);
    using CallNtPowerInformationFn = LONG(WINAPI*)(int, PVOID, ULONG, PVOID, ULONG);
    PowerGetActiveSchemeFn get_scheme = nullptr;
    if (const FARPROC proc = GetProcAddress(powrprof, "PowerGetActiveScheme")) {
        std::memcpy(&get_scheme, &proc, sizeof(get_scheme));
    }
    if (get_scheme) {
        GUID* active_guid = nullptr;
        if (get_scheme(nullptr, &active_guid) == ERROR_SUCCESS && active_guid != nullptr) {
            details.scheme = GuidToPowerSchemeName(*active_guid);
            LocalFree(active_guid);
        }
    }

    CallNtPowerInformationFn call_power_info = nullptr;
    if (const FARPROC proc = GetProcAddress(powrprof, "CallNtPowerInformation")) {
        std::memcpy(&call_power_info, &proc, sizeof(call_power_info));
    }
    if (call_power_info && logical_processors > 0U && logical_processors <= 1024U) {
        constexpr int kProcessorInformation = 11;
        std::vector<ProcessorPowerInfoCompat> info(static_cast<std::size_t>(logical_processors));
        const ULONG out_bytes = static_cast<ULONG>(info.size() * sizeof(ProcessorPowerInfoCompat));
        if (call_power_info(kProcessorInformation, nullptr, 0U, info.data(), out_bytes) == 0) {
            for (const auto& entry : info) {
                if (entry.MaxMhz > details.max_mhz) details.max_mhz = entry.MaxMhz;
                if (entry.CurrentMhz > details.current_mhz) details.current_mhz = entry.CurrentMhz;
            }
        }
    }

    FreeLibrary(powrprof);
    return details;
}

detail::SmbiosMemorySummary ReadWindowsSmbiosMemory() {
    constexpr DWORD kRsmbSignature = 0x52534D42U; // 'RSMB'
    const UINT required = GetSystemFirmwareTable(kRsmbSignature, 0U, nullptr, 0U);
    if (required < 8U || required > 4U * 1024U * 1024U) return {};
    std::vector<unsigned char> buffer(required);
    if (GetSystemFirmwareTable(kRsmbSignature, 0U, buffer.data(), required) != required) return {};
    // RawSMBIOSData header is 8 bytes: Used20CallingMethod, Major, Minor, DmiRevision, Length(4).
    const std::uint32_t table_length =
        static_cast<std::uint32_t>(buffer[4]) |
        (static_cast<std::uint32_t>(buffer[5]) << 8U) |
        (static_cast<std::uint32_t>(buffer[6]) << 16U) |
        (static_cast<std::uint32_t>(buffer[7]) << 24U);
    if (table_length == 0U || 8U + static_cast<std::size_t>(table_length) > buffer.size()) return {};
    return detail::ParseSmbiosMemory(buffer.data() + 8U, static_cast<std::size_t>(table_length));
}

StorageInfo ReadWindowsStorageInfo() {
    StorageInfo info;
    std::error_code ec;
    const auto temp_dir = std::filesystem::temp_directory_path(ec);
    if (ec || temp_dir.empty()) return info;
    const std::wstring wide_path = temp_dir.wstring();
    info.path = Utf8(wide_path);

    ULARGE_INTEGER avail{};
    ULARGE_INTEGER total{};
    if (GetDiskFreeSpaceExW(wide_path.c_str(), &avail, &total, nullptr)) {
        info.available_bytes = avail.QuadPart;
        info.total_bytes = total.QuadPart;
    }

    wchar_t root_path[4] = {};
    if (wide_path.size() >= 2U && wide_path[1] == L':') {
        root_path[0] = wide_path[0];
        root_path[1] = L':';
        root_path[2] = L'\\';
        wchar_t fs_name[64] = {};
        if (GetVolumeInformationW(root_path, nullptr, 0U, nullptr, nullptr, nullptr,
                                  fs_name, static_cast<DWORD>(std::size(fs_name)))) {
            info.filesystem = Utf8(std::wstring(fs_name));
        }

        const std::wstring volume_device = std::wstring(L"\\\\.\\") + wide_path[0] + L":";
        HANDLE handle = CreateFileW(volume_device.c_str(), 0U,
                                    FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr,
                                    OPEN_EXISTING, 0U, nullptr);
        if (handle != INVALID_HANDLE_VALUE) {
            STORAGE_PROPERTY_QUERY query{};
            query.PropertyId = StorageDeviceProperty;
            query.QueryType = PropertyStandardQuery;
            std::vector<unsigned char> desc_buf(1024U, 0U);
            DWORD returned = 0;
            if (DeviceIoControl(handle, IOCTL_STORAGE_QUERY_PROPERTY,
                                &query, sizeof(query),
                                desc_buf.data(), static_cast<DWORD>(desc_buf.size()),
                                &returned, nullptr) &&
                returned >= sizeof(STORAGE_DEVICE_DESCRIPTOR)) {
                const auto* desc = reinterpret_cast<const STORAGE_DEVICE_DESCRIPTOR*>(desc_buf.data());
                std::string vendor;
                std::string product;
                if (desc->VendorIdOffset > 0U && desc->VendorIdOffset < returned) {
                    vendor = Trim(reinterpret_cast<const char*>(desc_buf.data() + desc->VendorIdOffset));
                }
                if (desc->ProductIdOffset > 0U && desc->ProductIdOffset < returned) {
                    product = Trim(reinterpret_cast<const char*>(desc_buf.data() + desc->ProductIdOffset));
                }
                info.device_model = JoinNonEmpty(vendor, product);
                // BusTypeNvme == 17 in Windows SDK.
                if (static_cast<int>(desc->BusType) == 17) {
                    info.media_type = "NVMe";
                }
            }

            if (info.media_type.empty()) {
                STORAGE_PROPERTY_QUERY seek_query{};
                seek_query.PropertyId = StorageDeviceSeekPenaltyProperty;
                seek_query.QueryType = PropertyStandardQuery;
                DEVICE_SEEK_PENALTY_DESCRIPTOR seek_desc{};
                DWORD seek_returned = 0;
                if (DeviceIoControl(handle, IOCTL_STORAGE_QUERY_PROPERTY,
                                    &seek_query, sizeof(seek_query),
                                    &seek_desc, sizeof(seek_desc),
                                    &seek_returned, nullptr) &&
                    seek_returned >= sizeof(DEVICE_SEEK_PENALTY_DESCRIPTOR)) {
                    info.media_type = seek_desc.IncursSeekPenalty ? "HDD" : "SSD";
                }
            }
            CloseHandle(handle);
        }
    }
    return info;
}

std::optional<bool> ReadWindowsDefenderRealtimeEnabled() {
    bool service_running = false;
    bool service_checked = false;
    SC_HANDLE scm = OpenSCManagerW(nullptr, nullptr, SC_MANAGER_CONNECT);
    if (scm) {
        SC_HANDLE svc = OpenServiceW(scm, L"WinDefend", SERVICE_QUERY_STATUS);
        if (svc) {
            SERVICE_STATUS_PROCESS status{};
            DWORD needed = 0;
            if (QueryServiceStatusEx(svc, SC_STATUS_PROCESS_INFO,
                                     reinterpret_cast<LPBYTE>(&status),
                                     sizeof(status), &needed)) {
                service_checked = true;
                service_running = (status.dwCurrentState == SERVICE_RUNNING);
            }
            CloseServiceHandle(svc);
        }
        CloseServiceHandle(scm);
    }

    const auto disabled_rtp = ReadRegistryDword(
        L"SOFTWARE\\Microsoft\\Windows Defender\\Real-Time Protection",
        L"DisableRealtimeMonitoring");
    const auto policy_disabled_rtp = ReadRegistryDword(
        L"SOFTWARE\\Policies\\Microsoft\\Windows Defender\\Real-Time Protection",
        L"DisableRealtimeMonitoring");
    if ((disabled_rtp && *disabled_rtp != 0U) || (policy_disabled_rtp && *policy_disabled_rtp != 0U)) {
        return false;
    }
    if (service_checked) return service_running;
    return std::nullopt;
}
#endif

#if defined(__APPLE__)
std::string SysctlString(const char* name) {
    std::size_t size = 0;
    if (sysctlbyname(name, nullptr, &size, nullptr, 0) != 0 || size == 0U || size > 64U * 1024U) return {};
    std::string value(size, '\0');
    if (sysctlbyname(name, value.data(), &size, nullptr, 0) != 0) return {};
    if (!value.empty() && value.back() == '\0') value.pop_back();
    return Trim(value);
}

std::uint64_t SysctlUInt64(const char* name) {
    std::size_t size = 0;
    if (sysctlbyname(name, nullptr, &size, nullptr, 0) != 0 ||
        (size != sizeof(std::uint32_t) && size != sizeof(std::uint64_t))) return 0;
    if (size == sizeof(std::uint32_t)) {
        std::uint32_t value = 0;
        if (sysctlbyname(name, &value, &size, nullptr, 0) != 0) return 0;
        return value;
    }
    std::uint64_t value = 0;
    if (sysctlbyname(name, &value, &size, nullptr, 0) != 0) return 0;
    return value;
}

std::optional<std::uint64_t> SysctlOptionalUInt64(const char* name) {
    std::size_t size = 0;
    if (sysctlbyname(name, nullptr, &size, nullptr, 0) != 0 ||
        (size != sizeof(std::uint32_t) && size != sizeof(std::uint64_t))) return std::nullopt;
    if (size == sizeof(std::uint32_t)) {
        std::uint32_t value = 0;
        if (sysctlbyname(name, &value, &size, nullptr, 0) != 0) return std::nullopt;
        return static_cast<std::uint64_t>(value);
    }
    std::uint64_t value = 0;
    if (sysctlbyname(name, &value, &size, nullptr, 0) != 0) return std::nullopt;
    return value;
}

std::uint64_t ReadMacAvailableMemory() {
    vm_statistics64_data_t stats{};
    mach_msg_type_number_t count = HOST_VM_INFO64_COUNT;
    const auto host = mach_host_self();
    const auto result = host_statistics64(host, HOST_VM_INFO64,
        reinterpret_cast<host_info64_t>(&stats), &count);
    mach_port_deallocate(mach_task_self(), host);
    if (result != KERN_SUCCESS) return 0;
    const long page_size_raw = sysconf(_SC_PAGESIZE);
    if (page_size_raw <= 0) return 0;
    const auto page_size = static_cast<std::uint64_t>(page_size_raw);
    const auto pages = static_cast<std::uint64_t>(stats.free_count) +
                       static_cast<std::uint64_t>(stats.inactive_count) +
                       static_cast<std::uint64_t>(stats.speculative_count);
    return pages <= std::numeric_limits<std::uint64_t>::max() / page_size
        ? pages * page_size : 0U;
}

StorageInfo ReadMacStorageInfo() {
    StorageInfo info;
    std::error_code ec;
    const auto temp_dir = std::filesystem::temp_directory_path(ec);
    if (ec || temp_dir.empty()) return info;
    info.path = temp_dir.string();

    struct statvfs vfs{};
    if (statvfs(info.path.c_str(), &vfs) == 0 && vfs.f_frsize > 0U) {
        info.total_bytes = static_cast<std::uint64_t>(vfs.f_blocks) * static_cast<std::uint64_t>(vfs.f_frsize);
        info.available_bytes = static_cast<std::uint64_t>(vfs.f_bavail) * static_cast<std::uint64_t>(vfs.f_frsize);
    }

    struct statfs fs{};
    if (statfs(info.path.c_str(), &fs) == 0) {
        info.filesystem = Trim(fs.f_fstypename);
    }
    return info;
}
#endif

#if defined(__linux__)
std::map<std::string, std::string> ReadCpuInfo() {
    std::ifstream input("/proc/cpuinfo");
    std::map<std::string, std::string> fields;
    std::string line;
    while (std::getline(input, line)) {
        const auto colon = line.find(':');
        if (colon == std::string::npos) continue;
        const auto key = Trim(line.substr(0, colon));
        if (key == "model name" || key == "Hardware" || key == "vendor_id" ||
            key == "CPU implementer" || key == "cpu MHz") {
            const auto value = Trim(line.substr(colon + 1U));
            if (!value.empty()) fields.emplace(key, value);
        }
    }
    return fields;
}

std::string ReadTrimmedFile(const std::filesystem::path& path) {
    std::ifstream input(path);
    std::string value;
    if (!input || !std::getline(input, value)) return {};
    return Trim(value);
}

std::uint64_t ReadUInt64File(const std::filesystem::path& path) {
    const auto text = ReadTrimmedFile(path);
    if (text.empty()) return 0;
    try {
        return std::stoull(text);
    } catch (...) {
        return 0;
    }
}

std::vector<std::string> SplitWhitespace(const std::string& value) {
    std::istringstream input(value);
    std::vector<std::string> fields;
    std::string field;
    while (input >> field) fields.push_back(field);
    return fields;
}

std::string DecodeMountPath(std::string value) {
    const std::array<std::pair<const char*, const char*>, 3> escapes{{
        {"\\040", " "}, {"\\011", "\t"}, {"\\134", "\\"}}};
    for (const auto& escape : escapes) {
        std::size_t position = 0;
        while ((position = value.find(escape.first, position)) != std::string::npos) {
            const auto length = std::char_traits<char>::length(escape.first);
            value.replace(position, length, escape.second);
            position += std::char_traits<char>::length(escape.second);
        }
    }
    return value;
}

const std::vector<std::string>& ReadMountInfoLines() {
    static const std::vector<std::string> mount_lines = [] {
        std::vector<std::string> lines;
        std::ifstream mounts("/proc/self/mountinfo");
        std::string entry;
        while (std::getline(mounts, entry)) lines.push_back(entry);
        return lines;
    }();
    return mount_lines;
}

std::optional<std::filesystem::path> FindCgroupDirectory(const bool version_two,
                                                         const std::string& controller) {
    // Файлы cgroup/mountinfo читаются один раз на процесс и переиспользуются
    // для memory/cpu: паспорт собирается за один вызов, снапшот последователен.
    static const std::vector<std::string> group_lines = [] {
        std::vector<std::string> lines;
        std::ifstream groups("/proc/self/cgroup");
        std::string entry;
        while (std::getline(groups, entry)) lines.push_back(entry);
        return lines;
    }();
    const auto& mount_lines = ReadMountInfoLines();
    std::string current_path;
    std::string controllers;
    std::string line;
    for (const auto& group_line : group_lines) {
        line = group_line;
        const auto first = line.find(':');
        const auto second = line.find(':', first == std::string::npos ? first : first + 1U);
        if (first == std::string::npos || second == std::string::npos) continue;
        const auto id = line.substr(0, first);
        const auto found_controllers = line.substr(first + 1U, second - first - 1U);
        const bool matches = version_two
            ? id == "0" && found_controllers.empty()
            : found_controllers.find(controller) != std::string::npos;
        if (matches) {
            current_path = line.substr(second + 1U);
            controllers = found_controllers;
            break;
        }
    }
    if (current_path.empty()) return std::nullopt;

    for (const auto& mount_line : mount_lines) {
        line = mount_line;
        const auto separator = line.find(" - ");
        if (separator == std::string::npos) continue;
        const auto left = SplitWhitespace(line.substr(0, separator));
        const auto right = SplitWhitespace(line.substr(separator + 3U));
        if (left.size() < 5U || right.size() < 3U) continue;
        const bool correct_fs = version_two ? right[0] == "cgroup2" : right[0] == "cgroup";
        if (!correct_fs) continue;
        if (!version_two && right[2].find(controller) == std::string::npos &&
            controllers.find(controller) == std::string::npos) continue;
        const auto root = DecodeMountPath(left[3]);
        const auto mount_point = DecodeMountPath(left[4]);
        auto relative = current_path;
        if (root != "/") {
            if (relative.compare(0, root.size(), root) != 0 ||
                (relative.size() > root.size() && relative[root.size()] != '/')) continue;
            relative.erase(0, root.size());
        }
        while (!relative.empty() && relative.front() == '/') relative.erase(relative.begin());
        return (std::filesystem::path(mount_point) / relative).lexically_normal();
    }
    return std::nullopt;
}

std::string ReadLinuxPrettyName() {
    std::ifstream input("/etc/os-release");
    std::string line;
    while (std::getline(input, line)) {
        if (line.rfind("PRETTY_NAME=", 0) != 0) continue;
        auto value = Trim(line.substr(12U));
        if (value.size() >= 2U && ((value.front() == '"' && value.back() == '"') ||
                                   (value.front() == '\'' && value.back() == '\''))) {
            value = value.substr(1U, value.size() - 2U);
        }
        return value;
    }
    return {};
}

struct LinuxCpuTopology {
    std::uint64_t allowed_logical = 0;
    std::uint64_t physical_cores = 0;
    std::uint64_t sockets = 0;
    std::uint64_t numa_nodes = 0;
};

std::uint64_t CountLinuxNumaNodes() {
    std::error_code ec;
    const std::filesystem::path node_root("/sys/devices/system/node");
    if (!std::filesystem::exists(node_root, ec)) return 0;
    std::uint64_t count = 0;
    for (const auto& entry : std::filesystem::directory_iterator(node_root, ec)) {
        const auto name = entry.path().filename().string();
        if (name.rfind("node", 0) == 0 && name.size() > 4U &&
            std::all_of(name.begin() + 4, name.end(),
                        [](const unsigned char ch) { return std::isdigit(ch) != 0; })) {
            ++count;
        }
    }
    return count;
}

LinuxCpuTopology ReadLinuxCpuTopology() {
    LinuxCpuTopology result;
    cpu_set_t allowed;
    CPU_ZERO(&allowed);
    const bool has_affinity = sched_getaffinity(0, sizeof(allowed), &allowed) == 0;
    if (has_affinity) {
        result.allowed_logical = static_cast<std::uint64_t>(CPU_COUNT(&allowed));
    }
    if (result.allowed_logical == 0U) {
        const long online = sysconf(_SC_NPROCESSORS_ONLN);
        if (online > 0) result.allowed_logical = static_cast<std::uint64_t>(online);
    }

    std::set<std::pair<int, int>> cores;
    std::set<int> packages;
    for (int cpu = 0; cpu < CPU_SETSIZE; ++cpu) {
        if (has_affinity && !CPU_ISSET(static_cast<std::size_t>(cpu), &allowed)) continue;
        std::ifstream package_file("/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/physical_package_id");
        std::ifstream core_file("/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/core_id");
        int package = -1;
        int core = -1;
        if (package_file >> package) {
            if (package >= 0) packages.insert(package);
            if (core_file >> core) cores.emplace(package, core);
        }
    }
    if (!cores.empty()) result.physical_cores = static_cast<std::uint64_t>(cores.size());
    if (!packages.empty()) result.sockets = static_cast<std::uint64_t>(packages.size());
    result.numa_nodes = CountLinuxNumaNodes();
    return result;
}

struct LinuxMemory {
    std::uint64_t total_bytes = 0;
    std::uint64_t available_bytes = 0;
};

LinuxMemory ReadLinuxMemory() {
    std::ifstream input("/proc/meminfo");
    std::string key;
    std::uint64_t value_kib = 0;
    std::string unit;
    LinuxMemory result;
    while (input >> key >> value_kib >> unit) {
        if (unit != "kB") continue;
        if (key == "MemTotal:") result.total_bytes = value_kib * 1024U;
        else if (key == "MemAvailable:") result.available_bytes = value_kib * 1024U;
    }
    return result;
}

detail::SmbiosMemorySummary ReadLinuxSmbiosMemory() {
    std::ifstream input("/sys/firmware/dmi/tables/DMI", std::ios::binary);
    if (!input) return {};
    std::vector<unsigned char> buffer((std::istreambuf_iterator<char>(input)),
                                      std::istreambuf_iterator<char>());
    if (buffer.empty() || buffer.size() > 4U * 1024U * 1024U) return {};
    return detail::ParseSmbiosMemory(buffer.data(), buffer.size());
}

std::uint64_t ReadLinuxCgroupMemoryLimit() {
    const auto v2_directory = FindCgroupDirectory(true, "memory");
    const auto v1_directory = v2_directory ? std::optional<std::filesystem::path>{}
                                            : FindCgroupDirectory(false, "memory");
    const auto directory = v2_directory ? v2_directory : v1_directory;
    if (!directory) return 0;
    const bool is_v2 = v2_directory.has_value();
    const auto path = *directory / (is_v2 ? "memory.max" : "memory.limit_in_bytes");
    {
        std::ifstream input(path);
        std::string value;
        if (!(input >> value) || value == "max") return 0;
        try {
            const auto limit = std::stoull(value);
            if (limit > 0U && limit < (std::uint64_t{1} << 60U)) return limit;
        } catch (...) {}
    }
    return 0;
}

double ReadLinuxCpuQuotaCores() {
    const auto v2_directory = FindCgroupDirectory(true, "cpu");
    const auto v1_directory = v2_directory ? std::optional<std::filesystem::path>{}
                                            : FindCgroupDirectory(false, "cpu");
    const auto directory = v2_directory ? v2_directory : v1_directory;
    if (!directory) return 0.0;
    const bool is_v2 = v2_directory.has_value();
    std::ifstream quota_file(*directory / (is_v2 ? "cpu.max" : "cpu.cfs_quota_us"));
    std::string quota;
    std::uint64_t period = 0;
    if (is_v2) {
        if (!(quota_file >> quota)) return 0.0;
        if (quota == "max") return 0.0;
        if (!(quota_file >> period) || period == 0U) return 0.0;
        try { return static_cast<double>(std::stoull(quota)) / static_cast<double>(period); }
        catch (...) { return 0.0; }
    }
    std::ifstream v1_period(*directory / "cpu.cfs_period_us");
    long long quota_us = 0;
    std::uint64_t period_us = 0;
    if (quota_file >> quota_us && v1_period >> period_us && quota_us > 0 && period_us > 0U) {
        return static_cast<double>(quota_us) / static_cast<double>(period_us);
    }
    return 0.0;
}

std::string StripPartitionSuffix(std::string dev_name) {
    if (dev_name.rfind("nvme", 0) == 0 || dev_name.rfind("mmcblk", 0) == 0) {
        const auto pos = dev_name.rfind('p');
        if (pos != std::string::npos && pos + 1U < dev_name.size() &&
            std::all_of(dev_name.begin() + static_cast<std::ptrdiff_t>(pos + 1U), dev_name.end(),
                        [](const unsigned char ch) { return std::isdigit(ch) != 0; })) {
            return dev_name.substr(0, pos);
        }
        return dev_name;
    }
    while (!dev_name.empty() && std::isdigit(static_cast<unsigned char>(dev_name.back())) != 0) {
        dev_name.pop_back();
    }
    return dev_name;
}

StorageInfo ReadLinuxStorageInfo() {
    StorageInfo info;
    std::error_code ec;
    const auto temp_dir = std::filesystem::temp_directory_path(ec);
    if (ec || temp_dir.empty()) return info;
    const auto canonical = std::filesystem::weakly_canonical(temp_dir, ec);
    info.path = (ec ? temp_dir : canonical).string();

    struct statvfs vfs{};
    if (statvfs(info.path.c_str(), &vfs) == 0 && vfs.f_frsize > 0U) {
        info.total_bytes = static_cast<std::uint64_t>(vfs.f_blocks) * static_cast<std::uint64_t>(vfs.f_frsize);
        info.available_bytes = static_cast<std::uint64_t>(vfs.f_bavail) * static_cast<std::uint64_t>(vfs.f_frsize);
    }

    std::size_t best_match_len = 0;
    std::string best_source;
    for (const auto& mount_line : ReadMountInfoLines()) {
        const auto separator = mount_line.find(" - ");
        if (separator == std::string::npos) continue;
        const auto left = SplitWhitespace(mount_line.substr(0, separator));
        const auto right = SplitWhitespace(mount_line.substr(separator + 3U));
        if (left.size() < 5U || right.size() < 2U) continue;
        const auto mount_point = DecodeMountPath(left[4]);
        const bool matches = (mount_point == "/") ||
                             (info.path.compare(0, mount_point.size(), mount_point) == 0 &&
                              (info.path.size() == mount_point.size() || info.path[mount_point.size()] == '/'));
        if (matches && mount_point.size() >= best_match_len) {
            best_match_len = mount_point.size();
            info.filesystem = right[0];
            best_source = right[1];
        }
    }

    if (best_source.rfind("/dev/", 0) == 0) {
        const auto resolved = std::filesystem::weakly_canonical(best_source, ec);
        const std::string dev_name = (ec ? std::filesystem::path(best_source) : resolved).filename().string();
        std::string block_dev = dev_name;
        if (!std::filesystem::exists(std::filesystem::path("/sys/block") / block_dev, ec)) {
            block_dev = StripPartitionSuffix(dev_name);
        }
        const std::filesystem::path sys_block = std::filesystem::path("/sys/block") / block_dev;
        if (std::filesystem::exists(sys_block, ec)) {
            info.device_model = ReadTrimmedFile(sys_block / "device/model");
            if (block_dev.rfind("nvme", 0) == 0) {
                info.media_type = "NVMe";
            } else {
                const auto rotational = ReadTrimmedFile(sys_block / "queue/rotational");
                if (rotational == "0") info.media_type = "SSD";
                else if (rotational == "1") info.media_type = "HDD";
            }
        }
    }
    return info;
}
#endif

} // namespace

struct ClocksourceInfo {
    bool available = false;
    std::string source;
    std::string current;
    std::string available_list;
    std::uint64_t frequency_hz = 0;
    std::uint64_t timebase_numer = 0;
    std::uint64_t timebase_denom = 0;
};

struct NumaNodeInfo {
    std::uint32_t node_id = 0;
    std::uint32_t cpu_count = 0;
    std::uint64_t memory_total_bytes = 0;
    std::uint64_t memory_free_bytes = 0;
    bool memory_total_known = false;
    bool memory_free_known = false;
};

struct NetworkInterfaceStats {
    std::string name;
    std::uint64_t rx_dropped = 0;
    std::uint64_t tx_dropped = 0;
    std::uint64_t rx_errors = 0;
    std::uint64_t tx_errors = 0;
    bool tx_dropped_known = true;
};

ClocksourceInfo ReadClocksourceInfo() {
    ClocksourceInfo info;
#if defined(__linux__)
    info.source = "linux_clocksource";
    info.current = ReadTrimmedFile("/sys/devices/system/clocksource/clocksource0/current_clocksource");
    info.available_list = ReadTrimmedFile("/sys/devices/system/clocksource/clocksource0/available_clocksource");
    info.available = !info.current.empty();
#elif defined(_WIN32)
    LARGE_INTEGER freq{};
    info.source = "QPC";
    if (QueryPerformanceFrequency(&freq) && freq.QuadPart > 0) {
        info.available = true;
        info.frequency_hz = static_cast<std::uint64_t>(freq.QuadPart);
    }
#elif defined(__APPLE__)
    mach_timebase_info_data_t tb{};
    info.source = "mach_absolute_time";
    if (mach_timebase_info(&tb) == KERN_SUCCESS && tb.denom > 0U) {
        info.available = true;
        info.timebase_numer = tb.numer;
        info.timebase_denom = tb.denom;
    }
#endif
    return info;
}

#if defined(__linux__)
std::uint32_t CountCpuList(const std::string& cpulist) {
    if (cpulist.empty()) return 0U;
    std::uint32_t count = 0U;
    std::istringstream parts(cpulist);
    std::string token;
    while (std::getline(parts, token, ',')) {
        const auto dash = token.find('-');
        try {
            if (dash == std::string::npos) {
                (void)std::stoul(token);
                ++count;
            } else {
                const auto lo = std::stoul(token.substr(0, dash));
                const auto hi = std::stoul(token.substr(dash + 1));
                if (hi >= lo) count += static_cast<std::uint32_t>(hi - lo + 1UL);
            }
        } catch (...) {}
    }
    return count;
}

std::uint64_t ParseLinuxNodeMemKb(const std::string& text, const std::string& key) {
    std::istringstream lines(text);
    std::string line;
    while (std::getline(lines, line)) {
        if (line.find(key) == std::string::npos) continue;
        std::istringstream fields(line);
        std::string token;
        while (fields >> token) {
            if (token == key) {
                std::uint64_t kb = 0U;
                if (fields >> kb) return kb * 1024U;
            }
        }
    }
    return 0U;
}

std::uint64_t ReadUnsignedSysfs(const std::filesystem::path& path) {
    const auto text = ReadTrimmedFile(path.string());
    if (text.empty()) return 0U;
    try {
        return std::stoull(text);
    } catch (...) {
        return 0U;
    }
}
#endif

std::pair<bool, std::vector<NumaNodeInfo>> ReadNumaNodes() {
    std::vector<NumaNodeInfo> nodes;
#if defined(__linux__)
    namespace fs = std::filesystem;
    std::error_code ec;
    const fs::path base("/sys/devices/system/node");
    if (!fs::is_directory(base, ec)) return {false, nodes};
    for (const auto& entry : fs::directory_iterator(base, ec)) {
        if (ec) break;
        const auto name = entry.path().filename().string();
        if (name.rfind("node", 0) != 0 || name.size() <= 4U) continue;
        bool digits = true;
        for (std::size_t i = 4U; i < name.size(); ++i) {
            if (!std::isdigit(static_cast<unsigned char>(name[i]))) {
                digits = false;
                break;
            }
        }
        if (!digits) continue;
        NumaNodeInfo node;
        try {
            node.node_id = static_cast<std::uint32_t>(std::stoul(name.substr(4U)));
        } catch (...) {
            continue;
        }
        node.cpu_count = CountCpuList(ReadTrimmedFile((entry.path() / "cpulist").string()));
        const auto meminfo = ReadTrimmedFile((entry.path() / "meminfo").string());
        if (!meminfo.empty()) {
            const auto total = ParseLinuxNodeMemKb(meminfo, "MemTotal:");
            const auto free_b = ParseLinuxNodeMemKb(meminfo, "MemFree:");
            if (total > 0U) {
                node.memory_total_bytes = total;
                node.memory_total_known = true;
            }
            if (free_b > 0U || !meminfo.empty()) {
                node.memory_free_bytes = free_b;
                node.memory_free_known = true;
            }
        }
        nodes.push_back(std::move(node));
    }
    std::sort(nodes.begin(), nodes.end(),
              [](const NumaNodeInfo& a, const NumaNodeInfo& b) { return a.node_id < b.node_id; });
    return {!nodes.empty(), nodes};
#elif defined(_WIN32)
    DWORD size = 0;
    GetLogicalProcessorInformationEx(RelationNumaNode, nullptr, &size);
    if (size == 0) return {false, nodes};
    std::vector<unsigned char> buffer(size);
    if (!GetLogicalProcessorInformationEx(
            RelationNumaNode,
            reinterpret_cast<PSYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX>(buffer.data()),
            &size)) {
        return {false, nodes};
    }
    std::size_t offset = 0;
    while (offset < size) {
        const auto* info =
            reinterpret_cast<const SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(buffer.data() + offset);
        if (info->Size == 0) break;
        if (info->Relationship == RelationNumaNode) {
            NumaNodeInfo node;
            node.node_id = static_cast<std::uint32_t>(info->NumaNode.NodeNumber);
            KAFFINITY mask = info->NumaNode.GroupMask.Mask;
            while (mask != 0) {
                node.cpu_count += static_cast<std::uint32_t>(mask & 1U);
                mask >>= 1U;
            }
            ULONGLONG available_bytes = 0;
            if (GetNumaAvailableMemoryNodeEx(static_cast<USHORT>(node.node_id), &available_bytes)) {
                node.memory_free_bytes = static_cast<std::uint64_t>(available_bytes);
                node.memory_free_known = true;
            }
            nodes.push_back(node);
        }
        offset += info->Size;
    }
    std::sort(nodes.begin(), nodes.end(),
              [](const NumaNodeInfo& a, const NumaNodeInfo& b) { return a.node_id < b.node_id; });
    return {!nodes.empty(), nodes};
#else
    return {false, nodes};
#endif
}

std::pair<bool, std::vector<NetworkInterfaceStats>> ReadNetworkInterfaceStats() {
    std::vector<NetworkInterfaceStats> stats;
#if defined(__linux__)
    namespace fs = std::filesystem;
    std::error_code ec;
    const fs::path net_dir("/sys/class/net");
    if (!fs::is_directory(net_dir, ec)) return {false, stats};
    for (const auto& entry : fs::directory_iterator(net_dir, ec)) {
        if (ec) break;
        const auto name = entry.path().filename().string();
        if (name == "lo") continue;
        const auto operstate = ReadTrimmedFile((entry.path() / "operstate").string());
        if (operstate == "down") continue;
        const auto stat_dir = entry.path() / "statistics";
        if (!fs::is_directory(stat_dir, ec)) continue;
        NetworkInterfaceStats item;
        item.name = name;
        item.rx_dropped = ReadUnsignedSysfs(stat_dir / "rx_dropped");
        item.tx_dropped = ReadUnsignedSysfs(stat_dir / "tx_dropped");
        item.rx_errors = ReadUnsignedSysfs(stat_dir / "rx_errors");
        item.tx_errors = ReadUnsignedSysfs(stat_dir / "tx_errors");
        item.tx_dropped_known = true;
        stats.push_back(std::move(item));
    }
    std::sort(stats.begin(), stats.end(),
              [](const NetworkInterfaceStats& a, const NetworkInterfaceStats& b) { return a.name < b.name; });
    return {true, stats};
#elif defined(_WIN32)
    PMIB_IF_TABLE2 table = nullptr;
    if (GetIfTable2(&table) != NO_ERROR || table == nullptr) return {false, stats};
    for (ULONG i = 0; i < table->NumEntries; ++i) {
        const auto& row = table->Table[i];
        if (row.Type == IF_TYPE_SOFTWARE_LOOPBACK) continue;
        if (row.OperStatus != IfOperStatusUp) continue;
        NetworkInterfaceStats item;
        item.name = Utf8(row.Alias);
        if (item.name.empty()) item.name = "if" + std::to_string(row.InterfaceIndex);
        item.rx_dropped = static_cast<std::uint64_t>(row.InDiscards);
        item.tx_dropped = static_cast<std::uint64_t>(row.OutDiscards);
        item.rx_errors = static_cast<std::uint64_t>(row.InErrors);
        item.tx_errors = static_cast<std::uint64_t>(row.OutErrors);
        item.tx_dropped_known = true;
        stats.push_back(std::move(item));
    }
    FreeMibTable(table);
    std::sort(stats.begin(), stats.end(),
              [](const NetworkInterfaceStats& a, const NetworkInterfaceStats& b) { return a.name < b.name; });
    return {true, stats};
#elif defined(__APPLE__)
    struct ifaddrs* ifaddr = nullptr;
    if (getifaddrs(&ifaddr) != 0 || ifaddr == nullptr) return {false, stats};
    for (auto* ifa = ifaddr; ifa != nullptr; ifa = ifa->ifa_next) {
        if (ifa->ifa_name == nullptr || ifa->ifa_addr == nullptr) continue;
        if ((ifa->ifa_flags & IFF_LOOPBACK) != 0 || (ifa->ifa_flags & IFF_UP) == 0) continue;
        if (ifa->ifa_addr->sa_family != AF_LINK || ifa->ifa_data == nullptr) continue;
        const auto* data = reinterpret_cast<const struct if_data*>(ifa->ifa_data);
        NetworkInterfaceStats item;
        item.name = ifa->ifa_name;
        item.rx_dropped = static_cast<std::uint64_t>(data->ifi_iqdrops);
        item.tx_dropped = 0U;
        item.tx_dropped_known = false;
        item.rx_errors = static_cast<std::uint64_t>(data->ifi_ierrors);
        item.tx_errors = static_cast<std::uint64_t>(data->ifi_oerrors);
        stats.push_back(std::move(item));
    }
    freeifaddrs(ifaddr);
    std::sort(stats.begin(), stats.end(),
              [](const NetworkInterfaceStats& a, const NetworkInterfaceStats& b) { return a.name < b.name; });
    return {true, stats};
#else
    return {false, stats};
#endif
}

std::string GetSystemInfoJson() {
    std::string os_name;
    std::string os_version;
    std::string kernel_version;
    std::string machine_model;
    std::string board_model;
    std::string bios_version;
    std::string cpu_vendor;
    std::string cpu_model;
    std::string process_limit_source;
    std::uint64_t logical_processors = 0;
    std::uint64_t physical_cores = 0;
    std::uint64_t sockets = 0;
    std::uint64_t numa_nodes = 0;
    std::uint64_t base_freq_mhz = 0;
    std::uint64_t max_freq_mhz = 0;
    std::uint64_t current_freq_mhz = 0;
    std::uint64_t physical_memory_bytes = 0;
    std::uint64_t available_memory_bytes = 0;
    std::uint64_t process_memory_limit_bytes = 0;
    double cpu_quota_cores = 0.0;
    double job_cpu_rate_percent = 0.0;
    detail::SmbiosMemorySummary dimm_info;
    std::optional<bool> virt_detected;
    std::string hypervisor;
    std::string power_scheme;
    std::string cpu_governor;
    std::string tuned_profile;
    StorageInfo storage;
    std::optional<bool> defender_realtime_enabled;

#if (defined(_MSC_VER) && (defined(_M_IX86) || defined(_M_X64))) || \
    ((defined(__i386__) || defined(__x86_64__)) && (defined(__GNUC__) || defined(__clang__)))
    DetectX86Hypervisor(virt_detected, hypervisor);
#endif

#if defined(_WIN32)
    os_name = "Windows";
    os_version = ReadRegistryString(L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion", L"ProductName");
    const auto display_version = ReadRegistryString(L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion", L"DisplayVersion");
    const auto build = ReadRegistryString(L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion", L"CurrentBuildNumber");
    if (!display_version.empty()) os_version += " " + display_version;
    if (!build.empty()) os_version += " (build " + build + ")";
    machine_model = JoinNonEmpty(
        ReadRegistryString(L"HARDWARE\\DESCRIPTION\\System\\BIOS", L"SystemManufacturer"),
        ReadRegistryString(L"HARDWARE\\DESCRIPTION\\System\\BIOS", L"SystemProductName"));
    board_model = JoinNonEmpty(
        ReadRegistryString(L"HARDWARE\\DESCRIPTION\\System\\BIOS", L"BaseBoardManufacturer"),
        ReadRegistryString(L"HARDWARE\\DESCRIPTION\\System\\BIOS", L"BaseBoardProduct"));
    bios_version = ReadRegistryString(L"HARDWARE\\DESCRIPTION\\System\\BIOS", L"BIOSVersion");
    cpu_model = ReadRegistryString(L"HARDWARE\\DESCRIPTION\\System\\CentralProcessor\\0", L"ProcessorNameString");
    if (cpu_model.empty()) cpu_model = machine_model;
    cpu_vendor = ReadCpuVendor();
    logical_processors = static_cast<std::uint64_t>(GetActiveProcessorCount(ALL_PROCESSOR_GROUPS));
    physical_cores = CountProcessorRelationship(RelationProcessorCore);
    sockets = CountProcessorRelationship(RelationProcessorPackage);
    numa_nodes = CountProcessorRelationship(RelationNumaNode);
    if (const auto reg_mhz = ReadRegistryDword(L"HARDWARE\\DESCRIPTION\\System\\CentralProcessor\\0", L"~MHz")) {
        base_freq_mhz = *reg_mhz;
    }
    const auto power_details = ReadWindowsPowerDetails(logical_processors);
    power_scheme = power_details.scheme;
    max_freq_mhz = power_details.max_mhz;
    current_freq_mhz = power_details.current_mhz;
    if (base_freq_mhz == 0U && max_freq_mhz > 0U) base_freq_mhz = max_freq_mhz;

    MEMORYSTATUSEX memory{};
    memory.dwLength = sizeof(memory);
    if (GlobalMemoryStatusEx(&memory)) {
        physical_memory_bytes = memory.ullTotalPhys;
        available_memory_bytes = memory.ullAvailPhys;
    }
    const auto limits = ReadWindowsLimits();
    job_cpu_rate_percent = limits.cpu_rate_percent;
    process_memory_limit_bytes = limits.memory_limit_bytes;
    if (job_cpu_rate_percent > 0.0 || process_memory_limit_bytes > 0U) process_limit_source = "Windows Job Object";
    dimm_info = ReadWindowsSmbiosMemory();
    storage = ReadWindowsStorageInfo();
    defender_realtime_enabled = ReadWindowsDefenderRealtimeEnabled();
#elif defined(__APPLE__)
    os_name = "macOS";
    os_version = SysctlString("kern.osproductversion");
    kernel_version = SysctlString("kern.osrelease");
    machine_model = SysctlString("hw.model");
    cpu_vendor = SysctlString("machdep.cpu.vendor");
    cpu_model = SysctlString("machdep.cpu.brand_string");
    logical_processors = SysctlUInt64("hw.logicalcpu");
    physical_cores = SysctlUInt64("hw.physicalcpu");
    sockets = SysctlUInt64("hw.packages");
    if (sockets > 0U) numa_nodes = 1U;
    const auto freq_hz = SysctlUInt64("hw.cpufrequency");
    const auto max_freq_hz = SysctlUInt64("hw.cpufrequency_max");
    if (freq_hz >= 1000000U) base_freq_mhz = freq_hz / 1000000U;
    if (max_freq_hz >= 1000000U) max_freq_mhz = max_freq_hz / 1000000U;
    physical_memory_bytes = SysctlUInt64("hw.memsize");
    available_memory_bytes = ReadMacAvailableMemory();
    if (!virt_detected) {
        if (const auto hv_present = SysctlOptionalUInt64("kern.hv_vmm_present")) {
            virt_detected = (*hv_present != 0U);
        }
    }
    storage = ReadMacStorageInfo();
#elif defined(__linux__)
    struct utsname uname_info{};
    os_name = "Linux";
    if (uname(&uname_info) == 0) kernel_version = uname_info.release;
    os_version = ReadLinuxPrettyName();
    const auto cpu = ReadCpuInfo();
    if (const auto found = cpu.find("vendor_id"); found != cpu.end()) cpu_vendor = found->second;
    else if (const auto found = cpu.find("CPU implementer"); found != cpu.end()) cpu_vendor = found->second;
    if (const auto found = cpu.find("model name"); found != cpu.end()) cpu_model = found->second;
    else if (const auto found = cpu.find("Hardware"); found != cpu.end()) cpu_model = found->second;
    machine_model = JoinNonEmpty(
        ReadTrimmedFile("/sys/class/dmi/id/sys_vendor"),
        ReadTrimmedFile("/sys/class/dmi/id/product_name"));
    board_model = JoinNonEmpty(
        ReadTrimmedFile("/sys/class/dmi/id/board_vendor"),
        ReadTrimmedFile("/sys/class/dmi/id/board_name"));
    bios_version = ReadTrimmedFile("/sys/class/dmi/id/bios_version");
    const auto topology = ReadLinuxCpuTopology();
    logical_processors = topology.allowed_logical;
    physical_cores = topology.physical_cores;
    sockets = topology.sockets;
    numa_nodes = topology.numa_nodes;

    const auto base_khz = ReadUInt64File("/sys/devices/system/cpu/cpu0/cpufreq/base_frequency");
    const auto max_khz = ReadUInt64File("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq");
    const auto cur_khz = ReadUInt64File("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq");
    if (base_khz >= 1000U) base_freq_mhz = base_khz / 1000U;
    if (max_khz >= 1000U) max_freq_mhz = max_khz / 1000U;
    if (cur_khz >= 1000U) current_freq_mhz = cur_khz / 1000U;
    if (current_freq_mhz == 0U) {
        if (const auto found = cpu.find("cpu MHz"); found != cpu.end()) {
            try {
                const double parsed = std::stod(found->second);
                if (parsed > 0.0) current_freq_mhz = static_cast<std::uint64_t>(parsed + 0.5);
            } catch (...) {}
        }
    }
    cpu_governor = ReadTrimmedFile("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor");
    tuned_profile = ReadTrimmedFile("/etc/tuned/active_profile");

    const auto memory = ReadLinuxMemory();
    physical_memory_bytes = memory.total_bytes;
    available_memory_bytes = memory.available_bytes;
    process_memory_limit_bytes = ReadLinuxCgroupMemoryLimit();
    cpu_quota_cores = ReadLinuxCpuQuotaCores();
    if (process_memory_limit_bytes > 0U || cpu_quota_cores > 0.0) process_limit_source = "cgroup v1/v2";
    dimm_info = ReadLinuxSmbiosMemory();
    storage = ReadLinuxStorageInfo();
#else
    os_name = "Unknown";
#endif

    DetectHypervisorFromStrings(JoinNonEmpty(JoinNonEmpty(machine_model, board_model), bios_version),
                                virt_detected, hypervisor);

    const auto clocksource = ReadClocksourceInfo();
    const auto numa_result = ReadNumaNodes();
    const auto net_result = ReadNetworkInterfaceStats();

    std::ostringstream json;
    json.imbue(std::locale::classic());
    json << "{\"schemaVersion\":1"
         << ",\"componentVersion\":\"" << CPU_FREQUENCY_VERSION << "\""
         << ",\"system\":{\"name\":" << JsonString(os_name)
         << ",\"version\":" << JsonString(os_version)
         << ",\"kernelVersion\":" << JsonString(kernel_version)
         << ",\"architecture\":\"" << ArchitectureName() << "\""
         << ",\"machineModel\":" << JsonString(machine_model)
         << ",\"boardModel\":" << JsonString(board_model)
         << ",\"biosVersion\":" << JsonString(bios_version) << "}"
         << ",\"cpu\":{\"vendor\":" << JsonString(cpu_vendor)
         << ",\"model\":" << JsonString(cpu_model)
         << ",\"logicalProcessorsReportedByOS\":" << JsonNumber(logical_processors, logical_processors > 0U)
         << ",\"physicalCoresReportedByOS\":" << JsonNumber(physical_cores, physical_cores > 0U)
         << ",\"socketsReportedByOS\":" << JsonNumber(sockets, sockets > 0U)
         << ",\"numaNodesReportedByOS\":" << JsonNumber(numa_nodes, numa_nodes > 0U)
         << ",\"baseFrequencyMHz\":" << JsonNumber(base_freq_mhz, base_freq_mhz > 0U)
         << ",\"maxFrequencyMHz\":" << JsonNumber(max_freq_mhz, max_freq_mhz > 0U)
         << ",\"currentFrequencyMHz\":" << JsonNumber(current_freq_mhz, current_freq_mhz > 0U)
         << ",\"cgroupQuotaCores\":" << JsonNumber(cpu_quota_cores, cpu_quota_cores > 0.0)
         << ",\"jobCpuRatePercent\":" << JsonNumber(job_cpu_rate_percent, job_cpu_rate_percent > 0.0) << '}'
         << ",\"clocksource\":{\"available\":" << (clocksource.available ? "true" : "false")
         << ",\"source\":" << JsonString(clocksource.source)
         << ",\"current\":" << JsonString(clocksource.current)
         << ",\"availableList\":" << JsonString(clocksource.available_list)
         << ",\"frequencyHz\":" << JsonNumber(clocksource.frequency_hz, clocksource.frequency_hz > 0U)
         << ",\"timebaseNumer\":" << JsonNumber(clocksource.timebase_numer, clocksource.timebase_numer > 0U)
         << ",\"timebaseDenom\":" << JsonNumber(clocksource.timebase_denom, clocksource.timebase_denom > 0U) << '}'
         << ",\"numaNodesAvailable\":" << (numa_result.first ? "true" : "false")
         << ",\"numaNodes\":[";
    for (std::size_t i = 0; i < numa_result.second.size(); ++i) {
        if (i > 0U) json << ',';
        const auto& n = numa_result.second[i];
        json << "{\"nodeId\":" << n.node_id
             << ",\"cpuCount\":" << n.cpu_count
             << ",\"memoryTotalBytes\":" << JsonNumber(n.memory_total_bytes, n.memory_total_known)
             << ",\"memoryFreeBytes\":" << JsonNumber(n.memory_free_bytes, n.memory_free_known) << '}';
    }
    json << ']'
         << ",\"networkInterfacesAvailable\":" << (net_result.first ? "true" : "false")
         << ",\"networkInterfaces\":[";
    for (std::size_t i = 0; i < net_result.second.size(); ++i) {
        if (i > 0U) json << ',';
        const auto& iface = net_result.second[i];
        json << "{\"name\":" << JsonString(iface.name)
             << ",\"rxDropped\":" << iface.rx_dropped
             << ",\"txDropped\":" << JsonNumber(iface.tx_dropped, iface.tx_dropped_known)
             << ",\"rxErrors\":" << iface.rx_errors
             << ",\"txErrors\":" << iface.tx_errors << '}';
    }
    json << ']'
         << ",\"memory\":{\"physicalTotalBytes\":" << JsonNumber(physical_memory_bytes, physical_memory_bytes > 0U)
         << ",\"physicalAvailableBytes\":" << JsonNumber(available_memory_bytes, available_memory_bytes > 0U)
         << ",\"processLimitBytes\":" << JsonNumber(process_memory_limit_bytes, process_memory_limit_bytes > 0U)
         << ",\"limitSource\":" << JsonString(process_limit_source)
         << ",\"dimmCount\":" << JsonNumber(dimm_info.dimm_count, dimm_info.dimm_count > 0U)
         << ",\"dimmSpeedMTs\":" << JsonNumber(dimm_info.speed_mts, dimm_info.speed_mts > 0U)
         << ",\"dimmType\":" << JsonString(dimm_info.memory_type) << '}'
         << ",\"virtualization\":{\"detected\":" << JsonBool(virt_detected)
         << ",\"hypervisor\":" << JsonString(hypervisor) << '}'
         << ",\"power\":{\"scheme\":" << JsonString(power_scheme)
         << ",\"cpuGovernor\":" << JsonString(cpu_governor)
         << ",\"tunedProfile\":" << JsonString(tuned_profile) << '}'
         << ",\"storage\":{\"path\":" << JsonString(storage.path)
         << ",\"filesystem\":" << JsonString(storage.filesystem)
         << ",\"totalBytes\":" << JsonNumber(storage.total_bytes, storage.total_bytes > 0U)
         << ",\"availableBytes\":" << JsonNumber(storage.available_bytes, storage.available_bytes > 0U)
         << ",\"deviceModel\":" << JsonString(storage.device_model)
         << ",\"mediaType\":" << JsonString(storage.media_type) << '}'
         << ",\"security\":{\"defenderRealtimeEnabled\":" << JsonBool(defender_realtime_enabled) << '}'
         << ",\"scope\":\"OS-reported values without elevated privileges; cgroup/Job Object limits, CPU topology, power scheme, virtualization, storage and SMBIOS/Defender details are included when visible\""
         << '}';
    return json.str();
}

} // namespace cpu_frequency
