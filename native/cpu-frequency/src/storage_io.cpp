#include "cpu_frequency/storage_io.hpp"
#include "cpu_frequency/json_util.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cinttypes>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>
#include <mutex>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <system_error>
#include <thread>
#include <utility>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <io.h>
#include <malloc.h>
#else
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#if defined(__linux__)
#include <sys/sysmacros.h>
#include <linux/fs.h>
#include <sys/ioctl.h>
#endif
#if defined(__APPLE__)
#include <sys/mount.h>
#include <sys/param.h>
#endif
#endif

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;
namespace fs = std::filesystem;

constexpr std::uint64_t kKiB = 1024ULL;
constexpr std::uint64_t kMiB = 1024ULL * kKiB;
constexpr std::uint64_t kGiB = 1024ULL * kMiB;

std::string JsonString(const std::string& value) { return detail::QuoteJsonString(value); }

std::string JsonBool(bool value) { return value ? "true" : "false"; }

std::uint64_t NowNs() {
    return static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count());
}

std::uint64_t ElapsedNs(Clock::time_point start, Clock::time_point end) {
    const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();
    return ns > 0 ? static_cast<std::uint64_t>(ns) : 0ULL;
}

// Точное значение из уже отсортированного вектора (линейная интерполяция,
// как в исходном Percentile); группы вызовов сортируют один раз на вектор.
std::uint64_t PercentileFromSorted(const std::vector<std::uint64_t>& sorted_values,
                                   const double percentile) {
    if (sorted_values.empty()) return 0;
    if (percentile <= 0.0) return sorted_values.front();
    if (percentile >= 1.0) return sorted_values.back();
    const double rank = percentile * static_cast<double>(sorted_values.size() - 1U);
    const auto lo = static_cast<std::size_t>(std::floor(rank));
    const auto hi = static_cast<std::size_t>(std::ceil(rank));
    if (lo == hi) return sorted_values[lo];
    const double frac = rank - static_cast<double>(lo);
    const auto delta = sorted_values[hi] - sorted_values[lo];
    return sorted_values[lo] + static_cast<std::uint64_t>(static_cast<double>(delta) * frac);
}

std::uint64_t Percentile(std::vector<std::uint64_t> values, double percentile) {
    std::sort(values.begin(), values.end());
    return PercentileFromSorted(values, percentile);
}

std::vector<std::uint64_t> SortedCopy(std::vector<std::uint64_t> values) {
    std::sort(values.begin(), values.end());
    return values;
}

std::uint64_t Median(std::vector<std::uint64_t> values) { return Percentile(std::move(values), 0.5); }

StorageProbeResult Unavailable(std::uint32_t probe, std::string code, std::string name,
                                std::string metric, std::string unit, std::string reason) {
    StorageProbeResult r;
    r.probe_number = probe;
    r.probe_code = std::move(code);
    r.probe_name = std::move(name);
    r.available = false;
    r.status = "Недоступно";
    r.primary_metric = std::move(metric);
    r.primary_unit = std::move(unit);
    r.details = std::move(reason);
    r.measurements_json = "{}";
    return r;
}

struct TempFileGuard {
    fs::path path;
    bool owns = false;
    TempFileGuard() = default;
    explicit TempFileGuard(fs::path p, bool own) : path(std::move(p)), owns(own) {}
    ~TempFileGuard() {
        if (!owns || path.empty()) return;
        std::error_code ec;
        fs::remove(path, ec);
    }
    TempFileGuard(const TempFileGuard&) = delete;
    TempFileGuard& operator=(const TempFileGuard&) = delete;
    TempFileGuard(TempFileGuard&& other) noexcept : path(std::move(other.path)), owns(other.owns) {
        other.owns = false;
    }
    TempFileGuard& operator=(TempFileGuard&& other) noexcept {
        if (this != &other) {
            if (owns && !path.empty()) { std::error_code ec; fs::remove(path, ec); }
            path = std::move(other.path);
            owns = other.owns;
            other.owns = false;
        }
        return *this;
    }
};

fs::path ResolveTargetFile(const std::string& target_path, const std::string& suffix, bool& created) {
    created = false;
    if (target_path.empty()) {
        throw std::invalid_argument("target_path must not be empty");
    }
    std::error_code ec;
    fs::path p(target_path);
    if (fs::exists(p, ec) && fs::is_directory(p, ec)) {
        auto name = "cpufreq-" + suffix + "-" + std::to_string(static_cast<unsigned long long>(NowNs())) + ".bin";
        created = true;
        return p / name;
    }
    if (fs::exists(p, ec) && fs::is_regular_file(p, ec)) {
        return p;
    }
    // If parent exists, treat as file path to create
    auto parent = p.parent_path();
    if (!parent.empty() && fs::exists(parent, ec) && fs::is_directory(parent, ec)) {
        created = true;
        return p;
    }
    // Try as directory to create? No, be explicit.
    throw std::invalid_argument("target_path must be an existing directory or an existing/creatable file path");
}

struct FileHandle {
#if defined(_WIN32)
    HANDLE h = INVALID_HANDLE_VALUE;
#else
    int fd = -1;
#endif
    bool ok() const {
#if defined(_WIN32)
        return h != INVALID_HANDLE_VALUE;
#else
        return fd >= 0;
#endif
    }
    void close() {
#if defined(_WIN32)
        if (h != INVALID_HANDLE_VALUE) { CloseHandle(h); h = INVALID_HANDLE_VALUE; }
#else
        if (fd >= 0) { ::close(fd); fd = -1; }
#endif
    }
    ~FileHandle() { close(); }
    FileHandle() = default;
    FileHandle(const FileHandle&) = delete;
    FileHandle& operator=(const FileHandle&) = delete;
    FileHandle(FileHandle&& o) noexcept {
#if defined(_WIN32)
        h = o.h; o.h = INVALID_HANDLE_VALUE;
#else
        fd = o.fd; o.fd = -1;
#endif
    }
    FileHandle& operator=(FileHandle&& o) noexcept {
        if (this != &o) {
            close();
#if defined(_WIN32)
            h = o.h; o.h = INVALID_HANDLE_VALUE;
#else
            fd = o.fd; o.fd = -1;
#endif
        }
        return *this;
    }
};

bool WriteAll(FileHandle& f, const void* data, std::size_t bytes) {
    const auto* p = static_cast<const std::uint8_t*>(data);
    std::size_t done = 0;
    while (done < bytes) {
#if defined(_WIN32)
        DWORD w = 0;
        const DWORD chunk = static_cast<DWORD>(std::min<std::size_t>(bytes - done, 1U << 20));
        if (!WriteFile(f.h, p + done, chunk, &w, nullptr) || w == 0) return false;
        done += w;
#else
        const auto w = ::write(f.fd, p + done, bytes - done);
        if (w < 0) {
            if (errno == EINTR) continue;
            return false;
        }
        if (w == 0) return false;
        done += static_cast<std::size_t>(w);
#endif
    }
    return true;
}

bool ReadAll(FileHandle& f, void* data, std::size_t bytes) {
    auto* p = static_cast<std::uint8_t*>(data);
    std::size_t done = 0;
    while (done < bytes) {
#if defined(_WIN32)
        DWORD r = 0;
        const DWORD chunk = static_cast<DWORD>(std::min<std::size_t>(bytes - done, 1U << 20));
        if (!ReadFile(f.h, p + done, chunk, &r, nullptr)) return false;
        if (r == 0) return false;
        done += r;
#else
        const auto r = ::read(f.fd, p + done, bytes - done);
        if (r < 0) {
            if (errno == EINTR) continue;
            return false;
        }
        if (r == 0) return false;
        done += static_cast<std::size_t>(r);
#endif
    }
    return true;
}

bool SeekFile(FileHandle& f, std::uint64_t offset) {
#if defined(_WIN32)
    LARGE_INTEGER li;
    li.QuadPart = static_cast<LONGLONG>(offset);
    return SetFilePointerEx(f.h, li, nullptr, FILE_BEGIN) != 0;
#else
    return ::lseek(f.fd, static_cast<off_t>(offset), SEEK_SET) >= 0;
#endif
}

bool FlushFile(FileHandle& f) {
#if defined(_WIN32)
    return FlushFileBuffers(f.h) != 0;
#else
    return ::fsync(f.fd) == 0;
#endif
}

bool FlushData(FileHandle& f) {
#if defined(_WIN32)
    return FlushFileBuffers(f.h) != 0;
#elif defined(__APPLE__)
    return ::fcntl(f.fd, F_FULLFSYNC) == 0;
#else
    return ::fdatasync(f.fd) == 0;
#endif
}

std::uint64_t FileSize(FileHandle& f) {
#if defined(_WIN32)
    LARGE_INTEGER sz;
    if (!GetFileSizeEx(f.h, &sz)) return 0;
    return sz.QuadPart < 0 ? 0 : static_cast<std::uint64_t>(sz.QuadPart);
#else
    struct stat st {};
    if (::fstat(f.fd, &st) != 0) return 0;
    return st.st_size < 0 ? 0 : static_cast<std::uint64_t>(st.st_size);
#endif
}

FileHandle OpenFile(const fs::path& path, bool write, bool create, bool direct, bool truncate = false) {
    FileHandle f;
#if defined(_WIN32)
    DWORD access = write ? (GENERIC_READ | GENERIC_WRITE) : GENERIC_READ;
    DWORD share = FILE_SHARE_READ | FILE_SHARE_WRITE;
    DWORD disp = create ? (truncate ? CREATE_ALWAYS : OPEN_ALWAYS) : OPEN_EXISTING;
    DWORD flags = FILE_ATTRIBUTE_NORMAL;
    if (direct) flags |= FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH;
    f.h = CreateFileW(path.c_str(), access, share, nullptr, disp, flags, nullptr);
#else
    int flags = write ? O_RDWR : O_RDONLY;
    if (create) flags |= O_CREAT;
    if (truncate) flags |= O_TRUNC;
#if defined(O_CLOEXEC)
    flags |= O_CLOEXEC;
#endif
#if defined(__linux__)
    if (direct) flags |= O_DIRECT;
#elif defined(__APPLE__)
    // F_NOCACHE applied after open
#endif
    f.fd = ::open(path.c_str(), flags, 0644);
#if defined(__APPLE__)
    if (f.fd >= 0 && direct) {
        (void)::fcntl(f.fd, F_NOCACHE, 1);
    }
#endif
#endif
    return f;
}

bool PreallocateFile(FileHandle& f, std::uint64_t size) {
#if defined(_WIN32)
    LARGE_INTEGER li; li.QuadPart = static_cast<LONGLONG>(size);
    if (!SetFilePointerEx(f.h, li, nullptr, FILE_BEGIN)) return false;
    if (!SetEndOfFile(f.h)) return false;
    li.QuadPart = 0;
    return SetFilePointerEx(f.h, li, nullptr, FILE_BEGIN) != 0;
#elif defined(__APPLE__)
    fstore_t store{};
    store.fst_flags = F_ALLOCATECONTIG;
    store.fst_posmode = F_PEOFPOSMODE;
    store.fst_offset = 0;
    store.fst_length = static_cast<off_t>(size);
    if (::fcntl(f.fd, F_PREALLOCATE, &store) == -1) {
        store.fst_flags = F_ALLOCATEALL;
        if (::fcntl(f.fd, F_PREALLOCATE, &store) == -1) {
            // fallback to ftruncate
        }
    }
    return ::ftruncate(f.fd, static_cast<off_t>(size)) == 0;
#else
    if (::posix_fallocate(f.fd, 0, static_cast<off_t>(size)) == 0) return true;
    return ::ftruncate(f.fd, static_cast<off_t>(size)) == 0;
#endif
}

struct AlignedBuffer {
    void* ptr = nullptr;
    std::size_t size = 0;
#if defined(_WIN32)
    void* base = nullptr;
#endif
    AlignedBuffer() = default;
    explicit AlignedBuffer(std::size_t bytes, std::size_t alignment = 4096) {
        size = bytes;
#if defined(_WIN32)
        base = _aligned_malloc(bytes, alignment);
        ptr = base;
#else
        if (posix_memalign(&ptr, alignment, bytes) != 0) ptr = nullptr;
#endif
    }
    ~AlignedBuffer() {
#if defined(_WIN32)
        if (base) _aligned_free(base);
#else
        if (ptr) std::free(ptr);
#endif
    }
    AlignedBuffer(const AlignedBuffer&) = delete;
    AlignedBuffer& operator=(const AlignedBuffer&) = delete;
    AlignedBuffer(AlignedBuffer&& o) noexcept { ptr = o.ptr; size = o.size; o.ptr = nullptr; o.size = 0;
#if defined(_WIN32)
        base = o.base; o.base = nullptr;
#endif
    }
    AlignedBuffer& operator=(AlignedBuffer&& o) noexcept {
        if (this != &o) {
#if defined(_WIN32)
            if (base) _aligned_free(base);
            base = o.base; o.base = nullptr;
#else
            if (ptr) std::free(ptr);
#endif
            ptr = o.ptr; size = o.size; o.ptr = nullptr; o.size = 0;
        }
        return *this;
    }
    bool ok() const { return ptr != nullptr; }
};

void FillPattern(void* buf, std::size_t bytes, std::uint64_t seed) {
    auto* p = static_cast<std::uint8_t*>(buf);
    std::uint64_t x = seed == 0 ? 0xD1B54A32D192ED03ULL : seed;
    for (std::size_t i = 0; i < bytes; ++i) {
        x ^= x >> 12; x ^= x << 25; x ^= x >> 27;
        p[i] = static_cast<std::uint8_t>((x * 2685821657736338717ULL) >> 56);
    }
}

std::uint64_t ChecksumBuffer(const void* buf, std::size_t bytes) {
    const auto* p = static_cast<const std::uint8_t*>(buf);
    std::uint64_t c = 1469598103934665603ULL;
    for (std::size_t i = 0; i < bytes; ++i) {
        c ^= p[i];
        c *= 1099511628211ULL;
    }
    return c;
}

std::uint64_t DeviceId(const fs::path& path) {
    std::error_code ec;
    fs::path probe = path;
    if (fs::exists(probe, ec) && fs::is_regular_file(probe, ec)) probe = probe.parent_path();
    if (probe.empty()) probe = fs::current_path(ec);
#if defined(_WIN32)
    auto s = probe.wstring();
    if (s.size() >= 2 && s[1] == L':') {
        wchar_t root[] = {s[0], L':', L'\\', L'\0'};
        DWORD serial = 0;
        if (GetVolumeInformationW(root, nullptr, 0, &serial, nullptr, nullptr, nullptr, 0)) return serial;
    }
    return 0;
#else
    struct stat st {};
    if (::stat(probe.c_str(), &st) == 0) return static_cast<std::uint64_t>(st.st_dev);
    return 0;
#endif
}

std::string ProbeCode(std::uint32_t n) {
    char buf[16];
    std::snprintf(buf, sizeof(buf), "STORAGE_%03u", static_cast<unsigned>(n));
    return buf;
}

std::string ProbeName(std::uint32_t n) {
    switch (n) {
    case 36: return "036. Случайное одиночное чтение";
    case 37: return "037. Случайная одиночная запись";
    case 38: return "038. Долговечное подтверждение";
    case 39: return "039. Предел случайных IOPS";
    case 40: return "040. Последовательное чтение";
    case 41: return "041. Устойчивая запись";
    case 43: return "043. Общий путь томов";
    case 44: return "044. Кэш ОС";
    case 46: return "046. Расширение файла";
    default: return "Storage probe";
    }
}

StorageProbeResult ResultBase(std::uint32_t n) {
    StorageProbeResult r;
    r.probe_number = n;
    r.probe_code = ProbeCode(n);
    r.probe_name = ProbeName(n);
    r.available = true;
    r.status = "Измерено";
    return r;
}

// --- 036: random single read, QD=1, direct ---
StorageProbeResult Run036(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 8 * kKiB : config.arg1;
    const std::uint64_t ops = config.arg2 == 0 ? 256 : config.arg2;
    const std::uint64_t file_size = config.arg3 == 0 ? 64 * kMiB : config.arg3;
    if (block < 512 || (block & (block - 1)) != 0 || block > 1 * kMiB) {
        throw std::invalid_argument("036: arg1 block size must be power-of-two 512..1MiB");
    }
    if (ops < 8 || ops > 100000) throw std::invalid_argument("036: arg2 ops must be 8..100000");
    if (file_size < block * 8 || file_size > 2ULL * kGiB) throw std::invalid_argument("036: arg3 file size invalid");

    bool created = false;
    auto path = ResolveTargetFile(config.target_path, "036", created);
    TempFileGuard guard(path, created);
    AlignedBuffer buf(static_cast<std::size_t>(block));
    if (!buf.ok()) return Unavailable(36, ProbeCode(36), ProbeName(36), "p50ReadUs", "мкс", "Не удалось выделить выровненный буфер");

    // Prepare file (buffered, no direct) then close.
    {
        auto wf = OpenFile(path, true, true, false, created);
        if (!wf.ok()) return Unavailable(36, ProbeCode(36), ProbeName(36), "p50ReadUs", "мкс", "Не удалось создать/открыть файл для подготовки");
        if (!PreallocateFile(wf, file_size)) return Unavailable(36, ProbeCode(36), ProbeName(36), "p50ReadUs", "мкс", "Не удалось выделить размер файла");
        FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x036);
        std::uint64_t written = 0;
        while (written < file_size) {
            const auto chunk = static_cast<std::size_t>(std::min<std::uint64_t>(block, file_size - written));
            if (chunk != block) std::memset(buf.ptr, 0, static_cast<std::size_t>(block));
            if (chunk != block) FillPattern(buf.ptr, chunk, 0x036 + written);
            if (!WriteAll(wf, buf.ptr, static_cast<std::size_t>(block))) return Unavailable(36, ProbeCode(36), ProbeName(36), "p50ReadUs", "мкс", "Ошибка записи при подготовке файла");
            written += block;
        }
        wf.close();
    }

    auto rf = OpenFile(path, false, false, true, false);
    if (!rf.ok()) return Unavailable(36, ProbeCode(36), ProbeName(36), "p50ReadUs", "мкс", "Не удалось открыть файл с O_DIRECT/NO_BUFFERING; прямая диагностика недоступна на этом пути");

    const std::uint64_t blocks = file_size / block;
    std::mt19937_64 rng(0x036036036ULL);
    std::uniform_int_distribution<std::uint64_t> dist(0, blocks - 1);
    std::vector<std::uint64_t> samples;
    samples.reserve(static_cast<std::size_t>(ops));
    std::uint64_t checksum = 0;
    for (std::uint64_t i = 0; i < ops; ++i) {
        const std::uint64_t off = dist(rng) * block;
        auto t0 = Clock::now();
        if (!SeekFile(rf, off) || !ReadAll(rf, buf.ptr, static_cast<std::size_t>(block))) {
            return Unavailable(36, ProbeCode(36), ProbeName(36), "p50ReadUs", "мкс", "Ошибка прямого чтения; проверьте размер блока, выравнивание и поддержку O_DIRECT на пути");
        }
        auto t1 = Clock::now();
        samples.push_back(ElapsedNs(t0, t1) / 1000ULL);
        checksum ^= ChecksumBuffer(buf.ptr, static_cast<std::size_t>(block)) + i;
    }
    const auto samples_sorted = SortedCopy(samples);
    auto p50 = PercentileFromSorted(samples_sorted, 0.50);
    auto p95 = PercentileFromSorted(samples_sorted, 0.95);
    auto p99 = PercentileFromSorted(samples_sorted, 0.99);
    auto r = ResultBase(36);
    r.primary_metric = "p50ReadUs";
    r.primary_value = static_cast<double>(p50);
    r.primary_unit = "мкс";
    r.checksum = checksum;
    std::ostringstream d;
    d << "Случайное чтение QD=1, block=" << block << "B, ops=" << ops << ", file=" << file_size << "B, direct=true";
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"operations\":" << ops << ",\"fileBytes\":" << file_size
      << ",\"direct\":true,\"qd\":1,\"p50ReadUs\":" << p50 << ",\"p95ReadUs\":" << p95
      << ",\"p99ReadUs\":" << p99 << "}";
    r.measurements_json = m.str();
    return r;
}

// --- 037: random single write, QD=1, direct ---
StorageProbeResult Run037(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 8 * kKiB : config.arg1;
    const std::uint64_t ops = config.arg2 == 0 ? 256 : config.arg2;
    const std::uint64_t file_size = config.arg3 == 0 ? 64 * kMiB : config.arg3;
    if (block < 512 || (block & (block - 1)) != 0 || block > 1 * kMiB) {
        throw std::invalid_argument("037: arg1 block size must be power-of-two 512..1MiB");
    }
    if (ops < 8 || ops > 100000) throw std::invalid_argument("037: arg2 ops must be 8..100000");
    if (file_size < block * 8 || file_size > 2ULL * kGiB) throw std::invalid_argument("037: arg3 file size invalid");

    bool created = false;
    auto path = ResolveTargetFile(config.target_path, "037", created);
    TempFileGuard guard(path, created);
    AlignedBuffer buf(static_cast<std::size_t>(block));
    if (!buf.ok()) return Unavailable(37, ProbeCode(37), ProbeName(37), "p50WriteUs", "мкс", "Не удалось выделить выровненный буфер");
    FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x037);

    auto f = OpenFile(path, true, true, true, created);
    if (!f.ok()) return Unavailable(37, ProbeCode(37), ProbeName(37), "p50WriteUs", "мкс", "Не удалось открыть файл с O_DIRECT/NO_BUFFERING");
    if (!PreallocateFile(f, file_size)) return Unavailable(37, ProbeCode(37), ProbeName(37), "p50WriteUs", "мкс", "Не удалось выделить размер файла");

    const std::uint64_t blocks = file_size / block;
    std::mt19937_64 rng(0x037037037ULL);
    std::uniform_int_distribution<std::uint64_t> dist(0, blocks - 1);
    std::vector<std::uint64_t> samples;
    samples.reserve(static_cast<std::size_t>(ops));
    std::uint64_t checksum = 0;
    for (std::uint64_t i = 0; i < ops; ++i) {
        const std::uint64_t off = dist(rng) * block;
        auto* p8 = static_cast<std::uint8_t*>(buf.ptr);
        p8[0] = static_cast<std::uint8_t>(i & 0xff);
        auto t0 = Clock::now();
        if (!SeekFile(f, off) || !WriteAll(f, buf.ptr, static_cast<std::size_t>(block))) {
            return Unavailable(37, ProbeCode(37), ProbeName(37), "p50WriteUs", "мкс", "Ошибка прямой записи");
        }
        auto t1 = Clock::now();
        samples.push_back(ElapsedNs(t0, t1) / 1000ULL);
        checksum += i + p8[0];
    }
    const auto samples_sorted = SortedCopy(samples);
    auto p50 = PercentileFromSorted(samples_sorted, 0.50);
    auto p95 = PercentileFromSorted(samples_sorted, 0.95);
    auto p99 = PercentileFromSorted(samples_sorted, 0.99);
    auto r = ResultBase(37);
    r.primary_metric = "p50WriteUs";
    r.primary_value = static_cast<double>(p50);
    r.primary_unit = "мкс";
    r.checksum = checksum;
    std::ostringstream d;
    d << "Случайная перезапись QD=1, block=" << block << "B, ops=" << ops << ", file=" << file_size << "B, direct=true";
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"operations\":" << ops << ",\"fileBytes\":" << file_size
      << ",\"direct\":true,\"qd\":1,\"p50WriteUs\":" << p50 << ",\"p95WriteUs\":" << p95
      << ",\"p99WriteUs\":" << p99 << "}";
    r.measurements_json = m.str();
    return r;
}

// --- 038: small sequential writes with explicit durable flush per cycle ---
// Cold/warm separation: the cold pass always writes to a fresh file (cache
// state is fixed by metadata, not by the OS cache state, which the probe
// cannot control without root); the warm pass is a repeat pass over the same
// file through the same open handle. The cold/warm marker is carried in the
// result (cache_state) and in measurements_json; flat percentiles describe
// the cold pass and remain backward compatible for JSON consumers.
StorageProbeResult Run038(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 8 * kKiB : config.arg1;
    const std::uint64_t ops = config.arg2 == 0 ? 64 : config.arg2;
    const std::uint64_t file_size = config.arg3 == 0 ? std::max<std::uint64_t>(block * ops, 1 * kMiB) : config.arg3;
    if (block < 512 || block > 64 * kKiB) throw std::invalid_argument("038: arg1 block size must be 512..64KiB");
    if (ops < 4 || ops > 10000) throw std::invalid_argument("038: arg2 ops must be 4..10000");
    if (file_size < block * ops || file_size > 2ULL * kGiB) throw std::invalid_argument("038: arg3 file size invalid");

    bool created = false;
    auto path = ResolveTargetFile(config.target_path, "038", created);
    // 038 always creates a fresh file to fix the cold state by metadata
    // (drop-cache without root is not reliably available); a user-provided
    // existing file is never truncated, the probe uses a fresh sibling.
    if (!created) {
        std::error_code ec;
        auto tmp = path.parent_path() / ("cpufreq-038-" + std::to_string(static_cast<unsigned long long>(NowNs())) + ".bin");
        path = tmp;
        created = true;
    }
    TempFileGuard guard(path, true);
    AlignedBuffer buf(static_cast<std::size_t>(block));
    if (!buf.ok()) return Unavailable(38, ProbeCode(38), ProbeName(38), "p50FlushUs", "мкс", "Не удалось выделить буфер");
    FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x038);

    auto f = OpenFile(path, true, true, false, true);
    if (!f.ok()) return Unavailable(38, ProbeCode(38), ProbeName(38), "p50FlushUs", "мкс", "Не удалось открыть файл для записи");
    if (!PreallocateFile(f, file_size)) return Unavailable(38, ProbeCode(38), ProbeName(38), "p50FlushUs", "мкс", "Не удалось выделить размер файла");

    auto run_pass = [&](std::vector<std::uint64_t>& write_us,
                        std::vector<std::uint64_t>& flush_us,
                        std::vector<std::uint64_t>& cycle_us) -> bool {
        write_us.reserve(static_cast<std::size_t>(ops));
        flush_us.reserve(static_cast<std::size_t>(ops));
        cycle_us.reserve(static_cast<std::size_t>(ops));
        for (std::uint64_t i = 0; i < ops; ++i) {
            const std::uint64_t off = (i * block) % (file_size - block + 1);
            auto* p8 = static_cast<std::uint8_t*>(buf.ptr);
            p8[0] = static_cast<std::uint8_t>(i & 0xff);
            auto t0 = Clock::now();
            if (!SeekFile(f, off) || !WriteAll(f, buf.ptr, static_cast<std::size_t>(block))) {
                return false;
            }
            auto t1 = Clock::now();
            if (!FlushData(f)) {
                return false;
            }
            auto t2 = Clock::now();
            write_us.push_back(ElapsedNs(t0, t1) / 1000ULL);
            flush_us.push_back(ElapsedNs(t1, t2) / 1000ULL);
            cycle_us.push_back(ElapsedNs(t0, t2) / 1000ULL);
        }
        return true;
    };

    std::vector<std::uint64_t> write_us, flush_us, cycle_us;
    std::vector<std::uint64_t> warm_write_us, warm_flush_us, warm_cycle_us;
    if (!run_pass(write_us, flush_us, cycle_us)) {
        return Unavailable(38, ProbeCode(38), ProbeName(38), "p50FlushUs", "мкс",
                           "Ошибка записи или flush/fsync на холодном проходе; путь не подтвердил долговечную запись");
    }
    // Warm pass: repeat over the same file through the same handle.
    if (!run_pass(warm_write_us, warm_flush_us, warm_cycle_us)) {
        return Unavailable(38, ProbeCode(38), ProbeName(38), "p50FlushUs", "мкс",
                           "Ошибка записи или flush/fsync на тёплом проходе по тому же файлу");
    }

    std::uint64_t checksum = 0;
    for (std::size_t i = 0; i < cycle_us.size(); ++i) {
        checksum += static_cast<std::uint64_t>(i) + cycle_us[i];
    }
    for (std::size_t i = 0; i < warm_cycle_us.size(); ++i) {
        checksum += static_cast<std::uint64_t>(i) + warm_cycle_us[i];
    }

    const auto write_sorted = SortedCopy(write_us);
    const auto flush_sorted = SortedCopy(flush_us);
    const auto cycle_sorted = SortedCopy(cycle_us);
    const auto warm_write_sorted = SortedCopy(warm_write_us);
    const auto warm_flush_sorted = SortedCopy(warm_flush_us);
    const auto warm_cycle_sorted = SortedCopy(warm_cycle_us);
    const auto flush_p50 = PercentileFromSorted(flush_sorted, 0.50);

    auto r = ResultBase(38);
    r.cache_state = "cold+warm";
    r.primary_metric = "p50FlushUs";
    r.primary_value = static_cast<double>(flush_p50);
    r.primary_unit = "мкс";
    r.checksum = checksum;
    std::ostringstream d;
    d << "Последовательные малые записи с явным flush; cold: свежий файл; warm: повторный проход по тому же файлу; "
      << "block=" << block << "B, ops=" << ops << " на проход, file=" << file_size << "B";
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"operations\":" << ops << ",\"fileBytes\":" << file_size
      << ",\"cacheState\":\"cold+warm\""
      << ",\"freshFile\":true"
      << ",\"warmRepeat\":true"
      << ",\"coldMarker\":\"cold: свежий файл\""
      << ",\"warmMarker\":\"warm: повторный проход по тому же файлу\""
      << ",\"p50WriteUs\":" << PercentileFromSorted(write_sorted, 0.50) << ",\"p95WriteUs\":" << PercentileFromSorted(write_sorted, 0.95)
      << ",\"p50FlushUs\":" << PercentileFromSorted(flush_sorted, 0.50) << ",\"p95FlushUs\":" << PercentileFromSorted(flush_sorted, 0.95)
      << ",\"p99FlushUs\":" << PercentileFromSorted(flush_sorted, 0.99)
      << ",\"p50CycleUs\":" << PercentileFromSorted(cycle_sorted, 0.50) << ",\"p95CycleUs\":" << PercentileFromSorted(cycle_sorted, 0.95)
      << ",\"warmPass\":{"
      << "\"p50WriteUs\":" << PercentileFromSorted(warm_write_sorted, 0.50) << ",\"p95WriteUs\":" << PercentileFromSorted(warm_write_sorted, 0.95)
      << ",\"p50FlushUs\":" << PercentileFromSorted(warm_flush_sorted, 0.50) << ",\"p95FlushUs\":" << PercentileFromSorted(warm_flush_sorted, 0.95)
      << ",\"p99FlushUs\":" << PercentileFromSorted(warm_flush_sorted, 0.99)
      << ",\"p50CycleUs\":" << PercentileFromSorted(warm_cycle_sorted, 0.50) << ",\"p95CycleUs\":" << PercentileFromSorted(warm_cycle_sorted, 0.95)
      << "}}";
    r.measurements_json = m.str();
    return r;
}

// --- 039: random IOPS QD ladder ---
StorageProbeResult Run039(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 8 * kKiB : config.arg1;
    const std::uint64_t file_size = config.arg2 == 0 ? 256 * kMiB : config.arg2;
    const std::uint64_t duration_ms = config.arg3 == 0 ? 500 : config.arg3;
    if (block < 512 || (block & (block - 1)) != 0 || block > 1 * kMiB) throw std::invalid_argument("039: arg1 block size must be power-of-two 512..1MiB");
    if (file_size < 1 * kMiB || file_size > 4ULL * kGiB) throw std::invalid_argument("039: arg2 file size invalid");
    if (duration_ms < 100 || duration_ms > 10000) throw std::invalid_argument("039: arg3 duration ms must be 100..10000");

    bool created = false;
    auto path = ResolveTargetFile(config.target_path, "039", created);
    TempFileGuard guard(path, created);
    // Prepare file
    {
        AlignedBuffer buf(static_cast<std::size_t>(block));
        if (!buf.ok()) return Unavailable(39, ProbeCode(39), ProbeName(39), "maxIops", "IOPS", "Не удалось выделить буфер");
        auto wf = OpenFile(path, true, true, false, created);
        if (!wf.ok()) return Unavailable(39, ProbeCode(39), ProbeName(39), "maxIops", "IOPS", "Не удалось создать файл");
        if (!PreallocateFile(wf, file_size)) return Unavailable(39, ProbeCode(39), ProbeName(39), "maxIops", "IOPS", "Не удалось выделить размер файла");
        FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x039);
        for (std::uint64_t off = 0; off < file_size; off += block) {
            if (!WriteAll(wf, buf.ptr, static_cast<std::size_t>(std::min<std::uint64_t>(block, file_size - off)))) {
                return Unavailable(39, ProbeCode(39), ProbeName(39), "maxIops", "IOPS", "Ошибка подготовки файла");
            }
        }
        wf.close();
    }

    const std::vector<std::uint32_t> qds = {1, 4, 16, 32};
    const std::uint64_t blocks = file_size / block;
    std::ostringstream steps;
    steps << "[";
    double max_iops = 0.0;
    std::uint64_t total_checksum = 0;
    bool first = true;
    for (auto qd : qds) {
        std::atomic<bool> stop{false};
        std::atomic<std::uint64_t> ops_done{0};
        std::atomic<std::uint64_t> checksum{0};
        std::mutex lat_mu;
        std::vector<std::uint64_t> latencies;
        latencies.reserve(4096);
        std::vector<std::thread> threads;
        threads.reserve(qd);
        auto start = Clock::now();
        auto deadline = start + std::chrono::milliseconds(duration_ms);
        for (std::uint32_t t = 0; t < qd; ++t) {
            threads.emplace_back([&, t]() {
                AlignedBuffer buf(static_cast<std::size_t>(block));
                if (!buf.ok()) { stop.store(true); return; }
                auto f = OpenFile(path, false, false, true, false);
                if (!f.ok()) { stop.store(true); return; }
                std::mt19937_64 rng(0x039000ULL + t);
                std::uniform_int_distribution<std::uint64_t> dist(0, blocks - 1);
                std::uint64_t local_ops = 0;
                std::uint64_t local_checksum = 0;
                std::vector<std::uint64_t> local_lat;
                local_lat.reserve(512);
                while (!stop.load(std::memory_order_relaxed)) {
                    const std::uint64_t off = dist(rng) * block;
                    auto t0 = Clock::now();
                    if (!SeekFile(f, off) || !ReadAll(f, buf.ptr, static_cast<std::size_t>(block))) { stop.store(true); break; }
                    auto t1 = Clock::now();
                    local_lat.push_back(ElapsedNs(t0, t1) / 1000ULL);
                    local_checksum ^= ChecksumBuffer(buf.ptr, 64) + local_ops;
                    ++local_ops;
                    if ((local_ops & 31ULL) == 0ULL && Clock::now() >= deadline) break;
                }
                ops_done.fetch_add(local_ops, std::memory_order_relaxed);
                checksum.fetch_add(local_checksum, std::memory_order_relaxed);
                std::lock_guard<std::mutex> lk(lat_mu);
                latencies.insert(latencies.end(), local_lat.begin(), local_lat.end());
            });
        }
        for (auto& th : threads) th.join();
        auto end = Clock::now();
        const double elapsed_s = std::chrono::duration<double>(end - start).count();
        const auto done = ops_done.load();
        const double iops = elapsed_s > 0 ? static_cast<double>(done) / elapsed_s : 0.0;
        if (iops > max_iops) max_iops = iops;
        total_checksum ^= checksum.load();
        auto p95 = Percentile(latencies, 0.95);
        if (!first) steps << ",";
        first = false;
        steps << "{\"qd\":" << qd << ",\"iops\":" << std::setprecision(12) << iops
              << ",\"p95ReadUs\":" << p95 << ",\"operations\":" << done << "}";
        if (stop.load()) {
            // direct read failed at this QD; report what we have
            break;
        }
    }
    steps << "]";
    auto r = ResultBase(39);
    r.primary_metric = "maxIops";
    r.primary_value = max_iops;
    r.primary_unit = "IOPS";
    r.checksum = total_checksum;
    std::ostringstream d;
    d << "Случайное чтение, block=" << block << "B, QD ladder [1,4,16,32], duration=" << duration_ms << "ms/step, direct=true";
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"fileBytes\":" << file_size << ",\"durationMsPerStep\":" << duration_ms
      << ",\"direct\":true,\"qdSteps\":" << steps.str() << "}";
    r.measurements_json = m.str();
    return r;
}

// --- 040: sequential read throughput ---
StorageProbeResult Run040(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 1 * kMiB : config.arg1;
    const std::uint64_t file_size = config.arg2 == 0 ? 256 * kMiB : config.arg2;
    const bool direct = config.arg3 != 0;
    if (block < 4 * kKiB || block > 16 * kMiB) throw std::invalid_argument("040: arg1 block size must be 4KiB..16MiB");
    if (file_size < block * 4 || file_size > 4ULL * kGiB) throw std::invalid_argument("040: arg2 file size invalid");

    bool created = false;
    auto path = ResolveTargetFile(config.target_path, "040", created);
    TempFileGuard guard(path, created);
    AlignedBuffer buf(static_cast<std::size_t>(block));
    if (!buf.ok()) return Unavailable(40, ProbeCode(40), ProbeName(40), "readMiBps", "МиБ/с", "Не удалось выделить буфер");

    // Prepare
    {
        auto wf = OpenFile(path, true, true, false, created);
        if (!wf.ok()) return Unavailable(40, ProbeCode(40), ProbeName(40), "readMiBps", "МиБ/с", "Не удалось создать файл");
        if (!PreallocateFile(wf, file_size)) return Unavailable(40, ProbeCode(40), ProbeName(40), "readMiBps", "МиБ/с", "Не удалось выделить размер файла");
        FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x040);
        for (std::uint64_t off = 0; off < file_size; off += block) {
            const auto chunk = static_cast<std::size_t>(std::min<std::uint64_t>(block, file_size - off));
            if (!WriteAll(wf, buf.ptr, chunk)) return Unavailable(40, ProbeCode(40), ProbeName(40), "readMiBps", "МиБ/с", "Ошибка подготовки файла");
        }
        wf.close();
    }

    auto rf = OpenFile(path, false, false, direct, false);
    if (!rf.ok()) return Unavailable(40, ProbeCode(40), ProbeName(40), "readMiBps", "МиБ/с", direct ? "Не удалось открыть файл с O_DIRECT/NO_BUFFERING" : "Не удалось открыть файл для чтения");

    std::uint64_t total = 0;
    std::uint64_t checksum = 0;
    auto t0 = Clock::now();
    while (total < file_size) {
        const auto chunk = static_cast<std::size_t>(std::min<std::uint64_t>(block, file_size - total));
        if (!ReadAll(rf, buf.ptr, chunk)) return Unavailable(40, ProbeCode(40), ProbeName(40), "readMiBps", "МиБ/с", "Ошибка последовательного чтения");
        checksum ^= ChecksumBuffer(buf.ptr, std::min<std::size_t>(chunk, 4096)) + total;
        total += chunk;
    }
    auto t1 = Clock::now();
    const double elapsed_s = std::chrono::duration<double>(t1 - t0).count();
    const double mibps = elapsed_s > 0 ? (static_cast<double>(total) / (1024.0 * 1024.0)) / elapsed_s : 0.0;
    auto r = ResultBase(40);
    r.primary_metric = "readMiBps";
    r.primary_value = mibps;
    r.primary_unit = "МиБ/с";
    r.checksum = checksum;
    std::ostringstream d;
    d << "Последовательное чтение, block=" << block << "B, file=" << file_size << "B, direct=" << (direct ? "true" : "false");
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"fileBytes\":" << file_size << ",\"direct\":" << (direct ? "true" : "false")
      << ",\"elapsedNs\":" << ElapsedNs(t0, t1) << ",\"readMiBps\":" << std::setprecision(12) << mibps << "}";
    r.measurements_json = m.str();
    return r;
}

// --- 041: sustained sequential write ---
StorageProbeResult Run041(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 1 * kMiB : config.arg1;
    const std::uint64_t duration_ms = config.arg2 == 0 ? 3000 : config.arg2;
    const bool sync_each = config.arg3 != 0;
    if (block < 4 * kKiB || block > 16 * kMiB) throw std::invalid_argument("041: arg1 block size must be 4KiB..16MiB");
    if (duration_ms < 500 || duration_ms > 30000) throw std::invalid_argument("041: arg2 duration ms must be 500..30000");

    bool created = false;
    auto path = ResolveTargetFile(config.target_path, "041", created);
    TempFileGuard guard(path, created);
    AlignedBuffer buf(static_cast<std::size_t>(block));
    if (!buf.ok()) return Unavailable(41, ProbeCode(41), ProbeName(41), "writeMiBps", "МиБ/с", "Не удалось выделить буфер");
    FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x041);

    auto f = OpenFile(path, true, true, false, created);
    if (!f.ok()) return Unavailable(41, ProbeCode(41), ProbeName(41), "writeMiBps", "МиБ/с", "Не удалось открыть файл для записи");

    std::uint64_t total = 0;
    std::uint64_t checksum = 0;
    std::vector<double> series;
    series.reserve(64);
    auto start = Clock::now();
    auto deadline = start + std::chrono::milliseconds(duration_ms);
    auto window_start = start;
    std::uint64_t window_bytes = 0;
    while (Clock::now() < deadline) {
        if (!WriteAll(f, buf.ptr, static_cast<std::size_t>(block))) {
            return Unavailable(41, ProbeCode(41), ProbeName(41), "writeMiBps", "МиБ/с", "Ошибка последовательной записи");
        }
        if (sync_each && !FlushData(f)) {
            return Unavailable(41, ProbeCode(41), ProbeName(41), "writeMiBps", "МиБ/с", "Ошибка flush при устойчивой записи");
        }
        total += block;
        window_bytes += block;
        checksum += total;
        auto now = Clock::now();
        const double ws = std::chrono::duration<double>(now - window_start).count();
        if (ws >= 0.25) {
            series.push_back((static_cast<double>(window_bytes) / (1024.0 * 1024.0)) / ws);
            window_start = now;
            window_bytes = 0;
        }
    }
    if (sync_each) { (void)FlushData(f); }
    auto end = Clock::now();
    if (window_bytes > 0) {
        const double ws = std::chrono::duration<double>(end - window_start).count();
        if (ws > 0) series.push_back((static_cast<double>(window_bytes) / (1024.0 * 1024.0)) / ws);
    }
    const double elapsed_s = std::chrono::duration<double>(end - start).count();
    const double mibps = elapsed_s > 0 ? (static_cast<double>(total) / (1024.0 * 1024.0)) / elapsed_s : 0.0;
    double min_series = mibps, max_series = mibps;
    for (double v : series) { min_series = std::min(min_series, v); max_series = std::max(max_series, v); }
    auto r = ResultBase(41);
    r.primary_metric = "writeMiBps";
    r.primary_value = mibps;
    r.primary_unit = "МиБ/с";
    r.checksum = checksum;
    std::ostringstream d;
    d << "Устойчивая последовательная запись, block=" << block << "B, duration=" << duration_ms << "ms, syncEach=" << (sync_each ? "true" : "false");
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"durationMs\":" << duration_ms << ",\"syncEach\":" << (sync_each ? "true" : "false")
      << ",\"bytesWritten\":" << total << ",\"writeMiBps\":" << std::setprecision(12) << mibps
      << ",\"minSeriesMiBps\":" << min_series << ",\"maxSeriesMiBps\":" << max_series << ",\"seriesMiBps\":[";
    for (size_t i = 0; i < series.size(); ++i) { if (i) m << ","; m << std::setprecision(12) << series[i]; }
    m << "]}";
    r.measurements_json = m.str();
    return r;
}

// --- 043: shared path interference (two explicit paths) ---
StorageProbeResult Run043(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 1 * kMiB : config.arg1;
    const std::uint64_t duration_ms = config.arg2 == 0 ? 1000 : config.arg2;
    if (block < 4 * kKiB || block > 16 * kMiB) throw std::invalid_argument("043: arg1 block size must be 4KiB..16MiB");
    if (duration_ms < 200 || duration_ms > 10000) throw std::invalid_argument("043: arg2 duration ms must be 200..10000");
    if (config.second_path.empty()) {
        return Unavailable(43, ProbeCode(43), ProbeName(43), "interferenceRatio", "ratio",
                           "Нужны два явно заданных пути (target_path и second_path) для сравнения; временный каталог не подтверждает разделение томов");
    }

    bool created_a = false, created_b = false;
    fs::path path_a, path_b;
    try {
        path_a = ResolveTargetFile(config.target_path, "043a", created_a);
        path_b = ResolveTargetFile(config.second_path, "043b", created_b);
    } catch (const std::exception& e) {
        return Unavailable(43, ProbeCode(43), ProbeName(43), "interferenceRatio", "ratio", std::string("Пути недоступны: ") + e.what());
    }
    TempFileGuard guard_a(path_a, created_a);
    TempFileGuard guard_b(path_b, created_b);

    const auto dev_a = DeviceId(path_a);
    const auto dev_b = DeviceId(path_b);
    const bool same_device = (dev_a != 0 && dev_a == dev_b);

    auto write_bench = [&](const fs::path& p, bool create) -> std::pair<double, std::uint64_t> {
        AlignedBuffer buf(static_cast<std::size_t>(block));
        if (!buf.ok()) return {-1.0, 0};
        FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x043);
        auto f = OpenFile(p, true, true, false, create);
        if (!f.ok()) return {-1.0, 0};
        std::uint64_t total = 0; std::uint64_t checksum = 0;
        auto start = Clock::now();
        auto deadline = start + std::chrono::milliseconds(duration_ms);
        while (Clock::now() < deadline) {
            if (!WriteAll(f, buf.ptr, static_cast<std::size_t>(block))) return {-1.0, checksum};
            total += block; checksum += total;
        }
        auto end = Clock::now();
        double s = std::chrono::duration<double>(end - start).count();
        return {s > 0 ? (static_cast<double>(total) / (1024.0 * 1024.0)) / s : 0.0, checksum};
    };

    // Baseline A alone
    auto [base_a, c1] = write_bench(path_a, created_a);
    if (base_a < 0) return Unavailable(43, ProbeCode(43), ProbeName(43), "interferenceRatio", "ratio", "Не удалось выполнить базовый замер на path A");

    // A with B in parallel
    std::atomic<double> b_mibps{0.0};
    std::atomic<std::uint64_t> b_csum{0};
    std::atomic<bool> b_ok{true};
    std::thread bg([&]() {
        auto [v, c] = write_bench(path_b, created_b);
        if (v < 0) b_ok.store(false);
        b_mibps.store(v);
        b_csum.store(c);
    });
    auto [cont_a, c2] = write_bench(path_a, false);
    bg.join();
    if (cont_a < 0 || !b_ok.load()) return Unavailable(43, ProbeCode(43), ProbeName(43), "interferenceRatio", "ratio", "Ошибка параллельного замера");

    const double ratio = base_a > 0 ? cont_a / base_a : 0.0;
    auto r = ResultBase(43);
    r.primary_metric = "interferenceRatio";
    r.primary_value = ratio;
    r.primary_unit = "ratio";
    r.checksum = c1 ^ c2 ^ b_csum.load();
    std::ostringstream d;
    d << "Сравнение пропускной способности A без нагрузки и с параллельной записью в B; sameDevice=" << (same_device ? "true" : "false");
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"durationMs\":" << duration_ms
      << ",\"sameDevice\":" << (same_device ? "true" : "false")
      << ",\"deviceA\":" << dev_a << ",\"deviceB\":" << dev_b
      << ",\"baselineAMiBps\":" << std::setprecision(12) << base_a
      << ",\"contendedAMiBps\":" << cont_a
      << ",\"backgroundBMiBps\":" << b_mibps.load()
      << ",\"interferenceRatio\":" << ratio << "}";
    r.measurements_json = m.str();
    return r;
}

// --- 044: OS page cache effect (buffered vs direct) ---
StorageProbeResult Run044(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 1 * kMiB : config.arg1;
    const std::uint64_t file_size = config.arg2 == 0 ? 256 * kMiB : config.arg2;
    if (block < 4 * kKiB || block > 16 * kMiB) throw std::invalid_argument("044: arg1 block size must be 4KiB..16MiB");
    if (file_size < block * 4 || file_size > 2ULL * kGiB) throw std::invalid_argument("044: arg2 file size invalid");

    bool created = false;
    auto path = ResolveTargetFile(config.target_path, "044", created);
    TempFileGuard guard(path, created);
    AlignedBuffer buf(static_cast<std::size_t>(block));
    if (!buf.ok()) return Unavailable(44, ProbeCode(44), ProbeName(44), "cacheSpeedupRatio", "ratio", "Не удалось выделить буфер");

    // Prepare file
    {
        auto wf = OpenFile(path, true, true, false, created);
        if (!wf.ok()) return Unavailable(44, ProbeCode(44), ProbeName(44), "cacheSpeedupRatio", "ratio", "Не удалось создать файл");
        if (!PreallocateFile(wf, file_size)) return Unavailable(44, ProbeCode(44), ProbeName(44), "cacheSpeedupRatio", "ratio", "Не удалось выделить размер файла");
        FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x044);
        for (std::uint64_t off = 0; off < file_size; off += block) {
            const auto chunk = static_cast<std::size_t>(std::min<std::uint64_t>(block, file_size - off));
            if (!WriteAll(wf, buf.ptr, chunk)) return Unavailable(44, ProbeCode(44), ProbeName(44), "cacheSpeedupRatio", "ratio", "Ошибка подготовки файла");
        }
        wf.close();
    }

    auto read_pass = [&](bool direct) -> std::pair<double, std::uint64_t> {
        auto f = OpenFile(path, false, false, direct, false);
        if (!f.ok()) return {-1.0, 0};
        std::uint64_t total = 0, checksum = 0;
        auto t0 = Clock::now();
        while (total < file_size) {
            const auto chunk = static_cast<std::size_t>(std::min<std::uint64_t>(block, file_size - total));
            if (!ReadAll(f, buf.ptr, chunk)) return {-1.0, checksum};
            checksum ^= ChecksumBuffer(buf.ptr, std::min<std::size_t>(chunk, 4096)) + total;
            total += chunk;
        }
        auto t1 = Clock::now();
        double s = std::chrono::duration<double>(t1 - t0).count();
        return {s > 0 ? (static_cast<double>(total) / (1024.0 * 1024.0)) / s : 0.0, checksum};
    };

    auto [direct_mibps, c_direct] = read_pass(true);
    if (direct_mibps < 0) return Unavailable(44, ProbeCode(44), ProbeName(44), "cacheSpeedupRatio", "ratio", "Прямое чтение O_DIRECT/NO_BUFFERING недоступно на этом пути");
    // Buffered warm: first pass warms cache, second is measured
    auto [warm1, c_w1] = read_pass(false);
    auto [buffered_mibps, c_buf] = read_pass(false);
    if (warm1 < 0 || buffered_mibps < 0) return Unavailable(44, ProbeCode(44), ProbeName(44), "cacheSpeedupRatio", "ratio", "Буферизованное чтение не удалось");

    const double ratio = direct_mibps > 0 ? buffered_mibps / direct_mibps : 0.0;
    auto r = ResultBase(44);
    r.primary_metric = "cacheSpeedupRatio";
    r.primary_value = ratio;
    r.primary_unit = "ratio";
    r.checksum = c_direct ^ c_w1 ^ c_buf;
    std::ostringstream d;
    d << "Повторное чтение buffered vs direct; ratio>1 указывает на эффект page cache ОС";
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"fileBytes\":" << file_size
      << ",\"directMiBps\":" << std::setprecision(12) << direct_mibps
      << ",\"bufferedWarmupMiBps\":" << warm1
      << ",\"bufferedMiBps\":" << buffered_mibps
      << ",\"cacheSpeedupRatio\":" << ratio << "}";
    r.measurements_json = m.str();
    return r;
}

// --- 046: file growth cost (append without preallocation) ---
StorageProbeResult Run046(const StorageProbeConfig& config) {
    const std::uint64_t block = config.arg1 == 0 ? 64 * kKiB : config.arg1;
    const std::uint64_t ops = config.arg2 == 0 ? 128 : config.arg2;
    if (block < 4 * kKiB || block > 4 * kMiB) throw std::invalid_argument("046: arg1 block size must be 4KiB..4MiB");
    if (ops < 8 || ops > 10000) throw std::invalid_argument("046: arg2 ops must be 8..10000");

    bool created = false;
    auto path = ResolveTargetFile(config.target_path, "046", created);
    // 046 always creates a fresh file to measure growth
    if (!created) {
        // Use a temp sibling to avoid overwriting user file
        std::error_code ec;
        auto tmp = path.parent_path() / ("cpufreq-046-" + std::to_string(static_cast<unsigned long long>(NowNs())) + ".bin");
        path = tmp;
        created = true;
    } else {
        std::error_code ec; fs::remove(path, ec);
    }
    TempFileGuard guard(path, true);

    AlignedBuffer buf(static_cast<std::size_t>(block));
    if (!buf.ok()) return Unavailable(46, ProbeCode(46), ProbeName(46), "p99AppendUs", "мкс", "Не удалось выделить буфер");
    FillPattern(buf.ptr, static_cast<std::size_t>(block), 0x046);

    auto f = OpenFile(path, true, true, false, true);
    if (!f.ok()) return Unavailable(46, ProbeCode(46), ProbeName(46), "p99AppendUs", "мкс", "Не удалось создать файл");

    std::vector<std::uint64_t> append_us;
    append_us.reserve(static_cast<std::size_t>(ops));
    std::uint64_t checksum = 0;
    for (std::uint64_t i = 0; i < ops; ++i) {
        auto* p8 = static_cast<std::uint8_t*>(buf.ptr);
        p8[0] = static_cast<std::uint8_t>(i & 0xff);
        auto t0 = Clock::now();
        if (!WriteAll(f, buf.ptr, static_cast<std::size_t>(block))) {
            return Unavailable(46, ProbeCode(46), ProbeName(46), "p99AppendUs", "мкс", "Ошибка записи при расширении файла");
        }
        // flush data to make growth cost more visible; metadata still may cost extra
        if (!FlushData(f)) {
            return Unavailable(46, ProbeCode(46), ProbeName(46), "p99AppendUs", "мкс", "Ошибка flush при расширении файла");
        }
        auto t1 = Clock::now();
        auto us = ElapsedNs(t0, t1) / 1000ULL;
        append_us.push_back(us);
        checksum += us + i;
    }

    const auto append_sorted = SortedCopy(append_us);
    auto p50 = PercentileFromSorted(append_sorted, 0.50);
    auto p95 = PercentileFromSorted(append_sorted, 0.95);
    auto p99 = PercentileFromSorted(append_sorted, 0.99);
    auto mx = PercentileFromSorted(append_sorted, 1.0);
    auto r = ResultBase(46);
    r.primary_metric = "p99AppendUs";
    r.primary_value = static_cast<double>(p99);
    r.primary_unit = "мкс";
    r.checksum = checksum;
    std::ostringstream d;
    d << "Последовательное расширение файла без preallocation, block=" << block << "B, ops=" << ops
      << ", flush=fdatasync/F_FULLFSYNC/FlushFileBuffers после каждого append";
    r.details = d.str();
    std::ostringstream m;
    m << "{\"blockBytes\":" << block << ",\"operations\":" << ops << ",\"preallocated\":false,\"flushEach\":true"
      << ",\"p50AppendUs\":" << p50 << ",\"p95AppendUs\":" << p95
      << ",\"p99AppendUs\":" << p99 << ",\"maxAppendUs\":" << mx << "}";
    r.measurements_json = m.str();
    return r;
}

} // namespace

StorageProbeResult RunStorageProbe(const StorageProbeConfig& config) {
    if (config.target_path.empty()) {
        throw std::invalid_argument("target_path must not be empty");
    }
    switch (config.probe_number) {
    case 36: return Run036(config);
    case 37: return Run037(config);
    case 38: return Run038(config);
    case 39: return Run039(config);
    case 40: return Run040(config);
    case 41: return Run041(config);
    case 43: return Run043(config);
    case 44: return Run044(config);
    case 46: return Run046(config);
    default:
        throw std::invalid_argument("unsupported storage probe number: " + std::to_string(config.probe_number));
    }
}

std::string ToJson(const StorageProbeResult& r) {
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(12)
        << "{\"schemaVersion\":1"
        << ",\"probeNumber\":" << r.probe_number
        << ",\"probeCode\":\"" << detail::EscapeJson(r.probe_code) << "\""
        << ",\"probeName\":\"" << detail::EscapeJson(r.probe_name) << "\""
        << ",\"available\":" << (r.available ? "true" : "false")
        << ",\"status\":\"" << detail::EscapeJson(r.status) << "\""
        << ",\"primaryMetric\":\"" << detail::EscapeJson(r.primary_metric) << "\""
        << ",\"primaryValue\":" << r.primary_value
        << ",\"primaryUnit\":\"" << detail::EscapeJson(r.primary_unit) << "\""
        << (r.cache_state.empty() ? std::string() : ",\"cacheState\":\"" + detail::EscapeJson(r.cache_state) + "\"")
        << ",\"checksum\":" << r.checksum
        << ",\"details\":\"" << detail::EscapeJson(r.details) << "\""
        << ",\"measurements\":" << r.measurements_json << "}";
    return out.str();
}

} // namespace cpu_frequency
