#include "cpu_frequency/process_info.hpp"

#include <chrono>
#include <ctime>
#include <iomanip>
#include <limits>
#include <sstream>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <psapi.h>
#include <processthreadsapi.h>
#include <sysinfoapi.h>
#elif defined(__APPLE__)
#include <libproc.h>
#include <mach/mach.h>
#include <sys/types.h>
#include <unistd.h>
#elif defined(__linux__)
#include <sys/types.h>
#include <unistd.h>
#endif

#include <fstream>
#include <string>

namespace cpu_frequency {
namespace process_info_detail {

inline void Unavailable(ProcessInfoSnapshot& snapshot,
                        const char* field,
                        const char* reason) {
    snapshot.unavailable[field] = reason;
}

inline void Available(ProcessInfoSnapshot& snapshot, const char* field) {
    snapshot.unavailable.erase(field);
}

inline std::string JsonString(const std::string& value) {
    std::ostringstream out;
    out << '"';
    for (const char raw : value) {
        const auto ch = static_cast<unsigned char>(raw);
        switch (ch) {
        case '"': out << "\\\""; break;
        case '\\': out << "\\\\"; break;
        case '\b': out << "\\b"; break;
        case '\f': out << "\\f"; break;
        case '\n': out << "\\n"; break;
        case '\r': out << "\\r"; break;
        case '\t': out << "\\t"; break;
        default:
            if (ch < 0x20U) {
                out << "\\u00" << std::hex << std::setw(2) << std::setfill('0')
                    << static_cast<unsigned int>(ch) << std::dec;
            } else {
                out << static_cast<char>(ch);
            }
        }
    }
    out << '"';
    return out.str();
}

inline std::string JsonUnsigned(const std::optional<std::uint64_t>& value) {
    return value ? std::to_string(*value) : "null";
}

inline bool ToUtcIso8601(const std::int64_t unix_ms, std::string& output) {
    if (unix_ms < 0) return false;
    const auto seconds = static_cast<std::time_t>(unix_ms / 1000);
    std::tm utc{};
#if defined(_WIN32)
    if (gmtime_s(&utc, &seconds) != 0) return false;
#else
    if (gmtime_r(&seconds, &utc) == nullptr) return false;
#endif
    std::ostringstream out;
    out << std::put_time(&utc, "%Y-%m-%dT%H:%M:%S") << '.'
        << std::setw(3) << std::setfill('0') << (unix_ms % 1000) << 'Z';
    output = out.str();
    return true;
}

inline std::optional<std::int64_t> CurrentUnixMilliseconds() {
    const auto now = std::chrono::system_clock::now().time_since_epoch();
    const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now).count();
    if (ms < 0) return std::nullopt;
    return static_cast<std::int64_t>(ms);
}

#if defined(_WIN32)

inline std::optional<std::string> ReadNodeName(std::string& reason) {
    DWORD count = 0;
    (void)GetComputerNameExW(ComputerNameDnsHostname, nullptr, &count);
    if (count == 0U) {
        reason = "The operating system could not provide a host name.";
        return std::nullopt;
    }
    std::wstring wide_name(static_cast<std::size_t>(count), L'\0');
    if (!GetComputerNameExW(ComputerNameDnsHostname, wide_name.data(), &count) || count == 0U) {
        reason = "The operating system could not provide a host name.";
        return std::nullopt;
    }
    wide_name.resize(static_cast<std::size_t>(count));
    const int bytes = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide_name.data(),
                                          static_cast<int>(wide_name.size()), nullptr, 0,
                                          nullptr, nullptr);
    if (bytes <= 0) {
        reason = "The host name could not be converted to UTF-8.";
        return std::nullopt;
    }
    std::string name(static_cast<std::size_t>(bytes), '\0');
    if (WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, wide_name.data(),
                            static_cast<int>(wide_name.size()), name.data(), bytes,
                            nullptr, nullptr) != bytes) {
        reason = "The host name could not be converted to UTF-8.";
        return std::nullopt;
    }
    return name;
}

inline void ReadWindowsProcess(ProcessInfoSnapshot& snapshot, const bool include_memory) {
    snapshot.process_id = static_cast<std::uint64_t>(GetCurrentProcessId());
    Available(snapshot, "processId");

    std::string reason;
    snapshot.node_name = ReadNodeName(reason);
    if (snapshot.node_name) Available(snapshot, "nodeName");
    else Unavailable(snapshot, "nodeName", reason.c_str());

    FILETIME creation{}, exit{}, kernel{}, user{};
    if (GetProcessTimes(GetCurrentProcess(), &creation, &exit, &kernel, &user)) {
        ULARGE_INTEGER created{};
        created.LowPart = creation.dwLowDateTime;
        created.HighPart = creation.dwHighDateTime;
        constexpr std::uint64_t kWindowsEpochTicks = 116444736000000000ULL;
        if (created.QuadPart >= kWindowsEpochTicks) {
            const auto start_ms = static_cast<std::int64_t>((created.QuadPart - kWindowsEpochTicks) / 10000ULL);
            snapshot.start_time_unix_ms = start_ms;
            Available(snapshot, "startTimeUtc");
            const auto now_ms = CurrentUnixMilliseconds();
            if (now_ms && *now_ms >= start_ms) {
                snapshot.uptime_ms = static_cast<std::uint64_t>(*now_ms - start_ms);
                Available(snapshot, "uptimeMs");
            } else {
                Unavailable(snapshot, "uptimeMs", "The system clock is earlier than the process start time.");
            }
        } else {
            Unavailable(snapshot, "startTimeUtc", "The process creation time could not be converted to UTC.");
            Unavailable(snapshot, "uptimeMs", "The process creation time could not be converted to UTC.");
        }
    } else {
        Unavailable(snapshot, "startTimeUtc", "The operating system could not read the process creation time.");
        Unavailable(snapshot, "uptimeMs", "The operating system could not read the process creation time.");
    }

    if (!include_memory) {
        Unavailable(snapshot, "residentSetBytes", "Memory collection was not requested.");
        Unavailable(snapshot, "privateBytes", "Memory collection was not requested.");
        Unavailable(snapshot, "privateFootprintBytes", "Memory collection was not requested.");
        return;
    }

    using GetMemoryInfo = BOOL (WINAPI*)(HANDLE, PPROCESS_MEMORY_COUNTERS, DWORD);
    const auto kernel_module = GetModuleHandleW(L"kernel32.dll");
    const auto get_memory_info = kernel_module == nullptr ? nullptr :
        reinterpret_cast<GetMemoryInfo>(GetProcAddress(kernel_module, "K32GetProcessMemoryInfo"));
    if (get_memory_info == nullptr) {
        Unavailable(snapshot, "residentSetBytes", "The operating system process-memory API is unavailable.");
        Unavailable(snapshot, "privateBytes", "The operating system process-memory API is unavailable.");
    } else {
        PROCESS_MEMORY_COUNTERS_EX counters{};
        counters.cb = sizeof(counters);
        if (get_memory_info(GetCurrentProcess(), reinterpret_cast<PPROCESS_MEMORY_COUNTERS>(&counters),
                            sizeof(counters))) {
            snapshot.resident_set_bytes = static_cast<std::uint64_t>(counters.WorkingSetSize);
            snapshot.private_bytes = static_cast<std::uint64_t>(counters.PrivateUsage);
            Available(snapshot, "residentSetBytes");
            Available(snapshot, "privateBytes");
        } else {
            Unavailable(snapshot, "residentSetBytes", "The operating system could not read the process working set.");
            Unavailable(snapshot, "privateBytes", "The operating system could not read the process private usage.");
        }
    }
    Unavailable(snapshot, "privateFootprintBytes", "Windows does not expose a separate process physical-footprint counter.");
}

#elif defined(__APPLE__)

inline std::optional<std::string> ReadNodeName(std::string& reason) {
    char name[256]{};
    if (gethostname(name, sizeof(name)) != 0 || name[sizeof(name) - 1U] != '\0') {
        reason = "The operating system could not provide a host name.";
        return std::nullopt;
    }
    return std::string(name);
}

inline void ReadMacProcess(ProcessInfoSnapshot& snapshot, const bool include_memory) {
    const auto pid = getpid();
    snapshot.process_id = static_cast<std::uint64_t>(pid);
    Available(snapshot, "processId");

    std::string reason;
    snapshot.node_name = ReadNodeName(reason);
    if (snapshot.node_name) Available(snapshot, "nodeName");
    else Unavailable(snapshot, "nodeName", reason.c_str());

    proc_bsdinfo bsd{};
    const int bsd_bytes = proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &bsd, sizeof(bsd));
    if (bsd_bytes == static_cast<int>(sizeof(bsd)) && bsd.pbi_start_tvsec >= 0 && bsd.pbi_start_tvusec >= 0) {
        const auto start_ms = static_cast<std::int64_t>(bsd.pbi_start_tvsec) * 1000LL +
                              static_cast<std::int64_t>(bsd.pbi_start_tvusec) / 1000LL;
        snapshot.start_time_unix_ms = start_ms;
        Available(snapshot, "startTimeUtc");
        const auto now_ms = CurrentUnixMilliseconds();
        if (now_ms && *now_ms >= start_ms) {
            snapshot.uptime_ms = static_cast<std::uint64_t>(*now_ms - start_ms);
            Available(snapshot, "uptimeMs");
        } else {
            Unavailable(snapshot, "uptimeMs", "The system clock is earlier than the process start time.");
        }
    } else {
        Unavailable(snapshot, "startTimeUtc", "The operating system could not read the process creation time.");
        Unavailable(snapshot, "uptimeMs", "The operating system could not read the process creation time.");
    }

    if (!include_memory) {
        Unavailable(snapshot, "residentSetBytes", "Memory collection was not requested.");
        Unavailable(snapshot, "privateBytes", "Memory collection was not requested.");
        Unavailable(snapshot, "privateFootprintBytes", "Memory collection was not requested.");
        return;
    }

    task_basic_info_64_data_t basic{};
    mach_msg_type_number_t basic_count = TASK_BASIC_INFO_64_COUNT;
    const auto basic_result = task_info(mach_task_self(), TASK_BASIC_INFO_64,
                                        reinterpret_cast<task_info_t>(&basic), &basic_count);
    if (basic_result == KERN_SUCCESS) {
        snapshot.resident_set_bytes = static_cast<std::uint64_t>(basic.resident_size);
        Available(snapshot, "residentSetBytes");
    } else {
        Unavailable(snapshot, "residentSetBytes", "The operating system could not read the process resident size.");
    }

    task_vm_info_data_t vm{};
    mach_msg_type_number_t vm_count = TASK_VM_INFO_COUNT;
    const auto vm_result = task_info(mach_task_self(), TASK_VM_INFO,
                                     reinterpret_cast<task_info_t>(&vm), &vm_count);
    if (vm_result == KERN_SUCCESS) {
        snapshot.private_footprint_bytes = static_cast<std::uint64_t>(vm.phys_footprint);
        Available(snapshot, "privateFootprintBytes");
        Unavailable(snapshot, "privateBytes", "macOS exposes process physical footprint, not a comparable private-bytes counter.");
    } else {
        Unavailable(snapshot, "privateBytes", "The operating system could not read process private memory.");
        Unavailable(snapshot, "privateFootprintBytes", "The operating system could not read the process physical footprint.");
    }
}

#elif defined(__linux__)

inline std::optional<std::string> ReadNodeName(std::string& reason) {
    char name[256]{};
    if (gethostname(name, sizeof(name)) != 0 || name[sizeof(name) - 1U] != '\0') {
        reason = "The operating system could not provide a host name.";
        return std::nullopt;
    }
    return std::string(name);
}

inline bool ReadLinuxStartTicks(std::uint64_t& start_ticks) {
    std::ifstream input("/proc/self/stat");
    std::string line;
    if (!input || !std::getline(input, line)) return false;
    const auto close_paren = line.rfind(')');
    if (close_paren == std::string::npos || close_paren + 1U >= line.size()) return false;
    std::istringstream fields(line.substr(close_paren + 1U));
    std::string token;
    for (unsigned int field = 3U; field <= 22U; ++field) {
        if (!(fields >> token)) return false;
        if (field == 22U) {
            try {
                std::size_t used = 0;
                const auto parsed = std::stoull(token, &used, 10);
                if (used != token.size()) return false;
                start_ticks = parsed;
                return true;
            } catch (...) {
                return false;
            }
        }
    }
    return false;
}

inline bool ReadLinuxBootTimeSeconds(std::uint64_t& boot_seconds) {
    std::ifstream input("/proc/stat");
    std::string key;
    std::string value;
    while (input >> key) {
        std::getline(input, value);
        if (key == "btime") {
            std::istringstream parsed(value);
            return static_cast<bool>(parsed >> boot_seconds);
        }
    }
    return false;
}

inline void ReadLinuxProcess(ProcessInfoSnapshot& snapshot, const bool include_memory) {
    snapshot.process_id = static_cast<std::uint64_t>(getpid());
    Available(snapshot, "processId");

    std::string reason;
    snapshot.node_name = ReadNodeName(reason);
    if (snapshot.node_name) Available(snapshot, "nodeName");
    else Unavailable(snapshot, "nodeName", reason.c_str());

    std::uint64_t start_ticks = 0;
    std::uint64_t boot_seconds = 0;
    const long ticks_per_second = sysconf(_SC_CLK_TCK);
    if (ticks_per_second > 0 && ReadLinuxStartTicks(start_ticks) && ReadLinuxBootTimeSeconds(boot_seconds) &&
        boot_seconds <= static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max() / 1000LL)) {
        const auto fractional_ms = (start_ticks * 1000ULL) / static_cast<std::uint64_t>(ticks_per_second);
        const auto start_ms = static_cast<std::int64_t>(boot_seconds * 1000ULL + fractional_ms);
        snapshot.start_time_unix_ms = start_ms;
        Available(snapshot, "startTimeUtc");
        const auto now_ms = CurrentUnixMilliseconds();
        if (now_ms && *now_ms >= start_ms) {
            snapshot.uptime_ms = static_cast<std::uint64_t>(*now_ms - start_ms);
            Available(snapshot, "uptimeMs");
        } else {
            Unavailable(snapshot, "uptimeMs", "The system clock is earlier than the process start time.");
        }
    } else {
        Unavailable(snapshot, "startTimeUtc", "The operating system process start time is unavailable through procfs.");
        Unavailable(snapshot, "uptimeMs", "The operating system process start time is unavailable through procfs.");
    }

    if (!include_memory) {
        Unavailable(snapshot, "residentSetBytes", "Memory collection was not requested.");
        Unavailable(snapshot, "privateBytes", "Memory collection was not requested.");
        Unavailable(snapshot, "privateFootprintBytes", "Memory collection was not requested.");
        return;
    }

    std::ifstream statm("/proc/self/statm");
    std::uint64_t total_pages = 0;
    std::uint64_t resident_pages = 0;
    const long page_size = sysconf(_SC_PAGESIZE);
    if (statm >> total_pages >> resident_pages && page_size > 0 &&
        resident_pages <= std::numeric_limits<std::uint64_t>::max() / static_cast<std::uint64_t>(page_size)) {
        snapshot.resident_set_bytes = resident_pages * static_cast<std::uint64_t>(page_size);
        Available(snapshot, "residentSetBytes");
    } else {
        Unavailable(snapshot, "residentSetBytes", "The operating system could not read the process resident set from procfs.");
    }

    std::ifstream rollup("/proc/self/smaps_rollup");
    std::string line;
    std::uint64_t private_kib = 0;
    bool clean_seen = false;
    bool dirty_seen = false;
    while (std::getline(rollup, line)) {
        std::istringstream entry(line);
        std::string key;
        std::uint64_t kib = 0;
        std::string unit;
        if (!(entry >> key >> kib >> unit) || unit != "kB") continue;
        if (key == "Private_Clean:") {
            private_kib += kib;
            clean_seen = true;
        } else if (key == "Private_Dirty:") {
            private_kib += kib;
            dirty_seen = true;
        }
    }
    if (clean_seen && dirty_seen && private_kib <= std::numeric_limits<std::uint64_t>::max() / 1024ULL) {
        snapshot.private_bytes = private_kib * 1024ULL;
        Available(snapshot, "privateBytes");
    } else {
        Unavailable(snapshot, "privateBytes", "The operating system could not read private process pages from procfs.");
    }
    Unavailable(snapshot, "privateFootprintBytes", "Linux does not expose a separate process physical-footprint counter.");
}

#else

inline void ReadUnsupportedProcess(ProcessInfoSnapshot& snapshot, const bool) {
    Unavailable(snapshot, "processId", "This operating system is not supported.");
    Unavailable(snapshot, "nodeName", "This operating system is not supported.");
    Unavailable(snapshot, "startTimeUtc", "This operating system is not supported.");
    Unavailable(snapshot, "uptimeMs", "This operating system is not supported.");
    Unavailable(snapshot, "residentSetBytes", "This operating system is not supported.");
    Unavailable(snapshot, "privateBytes", "This operating system is not supported.");
    Unavailable(snapshot, "privateFootprintBytes", "This operating system is not supported.");
}

#endif

} // namespace process_info_detail

ProcessInfoSnapshot ReadCurrentProcessInfo(const bool include_memory) {
    ProcessInfoSnapshot snapshot;
    using process_info_detail::Unavailable;
    Unavailable(snapshot, "processId", "The operating system could not read the process identifier.");
    Unavailable(snapshot, "nodeName", "The operating system could not provide a host name.");
    Unavailable(snapshot, "startTimeUtc", "The operating system could not read the process creation time.");
    Unavailable(snapshot, "uptimeMs", "The operating system could not read the process age.");
    Unavailable(snapshot, "residentSetBytes", "The operating system could not read process memory.");
    Unavailable(snapshot, "privateBytes", "The operating system could not read process private memory.");
    Unavailable(snapshot, "privateFootprintBytes", "The operating system could not read process physical footprint.");
#if defined(_WIN32)
    process_info_detail::ReadWindowsProcess(snapshot, include_memory);
#elif defined(__APPLE__)
    process_info_detail::ReadMacProcess(snapshot, include_memory);
#elif defined(__linux__)
    process_info_detail::ReadLinuxProcess(snapshot, include_memory);
#else
    process_info_detail::ReadUnsupportedProcess(snapshot, include_memory);
#endif
    return snapshot;
}

std::string GetProcessInfoJson(const std::string& component_version,
                              const bool include_memory) {
    const auto snapshot = ReadCurrentProcessInfo(include_memory);
    auto unavailable = snapshot.unavailable;
    std::string start_time = "null";
    if (snapshot.start_time_unix_ms) {
        std::string formatted;
        if (process_info_detail::ToUtcIso8601(*snapshot.start_time_unix_ms, formatted)) {
            start_time = process_info_detail::JsonString(formatted);
        } else {
            unavailable["startTimeUtc"] = "The process start time could not be formatted as UTC.";
        }
    }
    std::ostringstream out;
    out << "{\"schemaVersion\":1"
        << ",\"componentVersion\":" << process_info_detail::JsonString(component_version)
        << ",\"scope\":\"currentProcess\""
        << ",\"processId\":" << process_info_detail::JsonUnsigned(snapshot.process_id)
        << ",\"nodeName\":" << (snapshot.node_name ? process_info_detail::JsonString(*snapshot.node_name) : "null")
        << ",\"startTimeUtc\":" << start_time
        << ",\"uptimeMs\":" << process_info_detail::JsonUnsigned(snapshot.uptime_ms)
        << ",\"residentSetBytes\":" << process_info_detail::JsonUnsigned(snapshot.resident_set_bytes)
        << ",\"privateBytes\":" << process_info_detail::JsonUnsigned(snapshot.private_bytes)
        << ",\"privateFootprintBytes\":" << process_info_detail::JsonUnsigned(snapshot.private_footprint_bytes)
        << ",\"unavailable\":{";
    bool first = true;
    for (const auto& entry : unavailable) {
        if (!first) out << ',';
        first = false;
        out << process_info_detail::JsonString(entry.first) << ':'
            << process_info_detail::JsonString(entry.second);
    }
    out << "}}";
    return out.str();
}

} // namespace cpu_frequency
