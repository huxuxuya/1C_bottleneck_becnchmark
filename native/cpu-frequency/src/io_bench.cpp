#include "cpu_frequency/workloads.hpp"
#include "cpu_frequency/json_util.hpp"

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <iomanip>
#include <locale>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <malloc.h>
#else
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

struct LatencySummary {
    std::uint64_t ops = 0U;
    double mean_us = 0.0;
    double p50_us = 0.0;
    double p95_us = 0.0;
    double p99_us = 0.0;
    double max_us = 0.0;
    double iops = 0.0;
    double mib_per_sec = 0.0;
};

LatencySummary SummarizeLatencies(std::vector<std::uint64_t>& samples_ns,
                                  const std::uint64_t total_wall_ns,
                                  const std::uint64_t bytes_per_op) {
    LatencySummary out;
    out.ops = static_cast<std::uint64_t>(samples_ns.size());
    if (samples_ns.empty()) return out;
    std::sort(samples_ns.begin(), samples_ns.end());
    double sum_ns = 0.0;
    for (const auto v : samples_ns) sum_ns += static_cast<double>(v);
    auto pct = [&samples_ns](const double q) -> double {
        const auto max_idx = samples_ns.size() - 1U;
        const auto idx = static_cast<std::size_t>(q * static_cast<double>(max_idx));
        return static_cast<double>(samples_ns[idx]) / 1000.0;
    };
    out.mean_us = (sum_ns / static_cast<double>(samples_ns.size())) / 1000.0;
    out.p50_us = pct(0.50);
    out.p95_us = pct(0.95);
    out.p99_us = pct(0.99);
    out.max_us = static_cast<double>(samples_ns.back()) / 1000.0;
    if (total_wall_ns > 0U) {
        const double sec = static_cast<double>(total_wall_ns) / 1e9;
        out.iops = static_cast<double>(out.ops) / sec;
        out.mib_per_sec = (static_cast<double>(out.ops) * static_cast<double>(bytes_per_op)) /
                          (1024.0 * 1024.0) / sec;
    }
    return out;
}

void AppendLatencyJson(std::ostringstream& out, const LatencySummary& s) {
    out << "{\"ops\":" << s.ops
        << ",\"meanLatencyUs\":" << s.mean_us
        << ",\"p50LatencyUs\":" << s.p50_us
        << ",\"p95LatencyUs\":" << s.p95_us
        << ",\"p99LatencyUs\":" << s.p99_us
        << ",\"maxLatencyUs\":" << s.max_us
        << ",\"iops\":" << s.iops
        << ",\"throughputMiBps\":" << s.mib_per_sec << '}';
}

struct AlignedBuffer {
    unsigned char* ptr = nullptr;
    std::size_t size = 0U;

    AlignedBuffer(const std::size_t bytes, const std::size_t align) : size(bytes) {
#if defined(_WIN32)
        ptr = static_cast<unsigned char*>(_aligned_malloc(bytes, align));
#else
        void* raw = nullptr;
        if (posix_memalign(&raw, align, bytes) == 0) {
            ptr = static_cast<unsigned char*>(raw);
        }
#endif
        if (ptr != nullptr) {
            for (std::size_t i = 0; i < bytes; ++i) {
                ptr[i] = static_cast<unsigned char>((i * 131U + 17U) & 0xFFU);
            }
        }
    }
    ~AlignedBuffer() {
        if (ptr != nullptr) {
#if defined(_WIN32)
            _aligned_free(ptr);
#else
            std::free(ptr);
#endif
        }
    }
    AlignedBuffer(const AlignedBuffer&) = delete;
    AlignedBuffer& operator=(const AlignedBuffer&) = delete;
};

struct TempFileGuard {
    std::filesystem::path path;
    ~TempFileGuard() {
        if (!path.empty()) {
            std::error_code ec;
            std::filesystem::remove(path, ec);
        }
    }
};

std::filesystem::path MakeTempFilePath(const std::string& tag) {
    std::error_code ec;
    auto dir = std::filesystem::temp_directory_path(ec);
    if (ec || dir.empty()) dir = ".";
    const auto stamp = static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            Clock::now().time_since_epoch()).count());
#if defined(_WIN32)
    const auto pid = static_cast<std::uint64_t>(GetCurrentProcessId());
#else
    const auto pid = static_cast<std::uint64_t>(getpid());
#endif
    return dir / ("1c_bench_" + tag + "_" + std::to_string(pid) + "_" + std::to_string(stamp) + ".tmp");
}

struct DirectFileHandle {
#if defined(_WIN32)
    HANDLE handle = INVALID_HANDLE_VALUE;
#else
    int fd = -1;
#endif
    bool direct_io = false;
    std::string io_mode = "unavailable";
    std::string fsync_mode = "unavailable";
    std::string reason;

    ~DirectFileHandle() { Close(); }

    void Close() {
#if defined(_WIN32)
        if (handle != INVALID_HANDLE_VALUE) {
            CloseHandle(handle);
            handle = INVALID_HANDLE_VALUE;
        }
#else
        if (fd >= 0) {
            close(fd);
            fd = -1;
        }
#endif
    }

    bool IsOpen() const {
#if defined(_WIN32)
        return handle != INVALID_HANDLE_VALUE;
#else
        return fd >= 0;
#endif
    }

    bool OpenDirect(const std::filesystem::path& path, const bool create_new) {
#if defined(_WIN32)
        const DWORD disp = create_new ? CREATE_ALWAYS : OPEN_EXISTING;
        handle = CreateFileW(path.c_str(), GENERIC_READ | GENERIC_WRITE,
                             FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, disp,
                             FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH, nullptr);
        if (handle == INVALID_HANDLE_VALUE) {
            reason = "CreateFileW with FILE_FLAG_NO_BUFFERING failed (err=" +
                     std::to_string(GetLastError()) + ")";
            return false;
        }
        direct_io = true;
        io_mode = "NO_BUFFERING";
        fsync_mode = "FlushFileBuffers";
        return true;
#elif defined(__linux__)
        int flags = O_RDWR | O_DIRECT;
        if (create_new) flags |= O_CREAT | O_TRUNC;
        fd = open(path.c_str(), flags, 0600);
        if (fd < 0) {
            const int err = errno;
            reason = (err == EINVAL || err == EOPNOTSUPP)
                ? "O_DIRECT unsupported on filesystem (e.g. tmpfs)"
                : ("open(O_DIRECT) failed (errno=" + std::to_string(err) + ")");
            return false;
        }
        direct_io = true;
        io_mode = "O_DIRECT";
        fsync_mode = "fdatasync";
        return true;
#elif defined(__APPLE__)
        int flags = O_RDWR;
        if (create_new) flags |= O_CREAT | O_TRUNC;
        fd = open(path.c_str(), flags, 0600);
        if (fd < 0) {
            reason = "open() failed (errno=" + std::to_string(errno) + ")";
            return false;
        }
        if (fcntl(fd, F_NOCACHE, 1) != 0) {
            reason = "fcntl(F_NOCACHE) failed (errno=" + std::to_string(errno) + ")";
            Close();
            return false;
        }
        direct_io = true;
        io_mode = "F_NOCACHE";
        fsync_mode = "F_FULLFSYNC";
        return true;
#else
        (void)path;
        (void)create_new;
        reason = "Direct I/O not implemented for this OS";
        return false;
#endif
    }

    bool PWrite(const void* buf, const std::size_t len, const std::uint64_t offset) const {
#if defined(_WIN32)
        OVERLAPPED ov{};
        ov.Offset = static_cast<DWORD>(offset & 0xFFFFFFFFULL);
        ov.OffsetHigh = static_cast<DWORD>((offset >> 32U) & 0xFFFFFFFFULL);
        DWORD written = 0;
        return WriteFile(handle, buf, static_cast<DWORD>(len), &written, &ov) != FALSE &&
               written == static_cast<DWORD>(len);
#else
        const auto n = pwrite(fd, buf, len, static_cast<off_t>(offset));
        return n == static_cast<ssize_t>(len);
#endif
    }

    bool PRead(void* buf, const std::size_t len, const std::uint64_t offset) const {
#if defined(_WIN32)
        OVERLAPPED ov{};
        ov.Offset = static_cast<DWORD>(offset & 0xFFFFFFFFULL);
        ov.OffsetHigh = static_cast<DWORD>((offset >> 32U) & 0xFFFFFFFFULL);
        DWORD read_bytes = 0;
        return ReadFile(handle, buf, static_cast<DWORD>(len), &read_bytes, &ov) != FALSE &&
               read_bytes == static_cast<DWORD>(len);
#else
        const auto n = pread(fd, buf, len, static_cast<off_t>(offset));
        return n == static_cast<ssize_t>(len);
#endif
    }

    bool Sync() {
#if defined(_WIN32)
        return FlushFileBuffers(handle) != FALSE;
#elif defined(__linux__)
        return fdatasync(fd) == 0;
#elif defined(__APPLE__)
        if (fcntl(fd, F_FULLFSYNC) == 0) return true;
        fsync_mode = "fsync_fallback";
        return fsync(fd) == 0;
#else
        return false;
#endif
    }
};

std::uint64_t QueryAlignmentBytes(const std::filesystem::path& path) {
#if defined(_WIN32)
    DWORD sectors_per_cluster = 0, bytes_per_sector = 0, free_clusters = 0, total_clusters = 0;
    const auto root = path.root_path();
    if (GetDiskFreeSpaceW(root.empty() ? nullptr : root.c_str(),
                          &sectors_per_cluster, &bytes_per_sector,
                          &free_clusters, &total_clusters) && bytes_per_sector >= 4096U) {
        return bytes_per_sector;
    }
    return 4096U;
#else
    (void)path;
    return 4096U;
#endif
}

bool PrefillFile(DirectFileHandle& file,
                 const std::uint64_t total_bytes,
                 const std::size_t align) {
    constexpr std::size_t kChunk = 1024U * 1024U;
    AlignedBuffer buf(kChunk, align);
    if (buf.ptr == nullptr) return false;
    for (std::uint64_t off = 0U; off < total_bytes; off += kChunk) {
        const auto to_write = static_cast<std::size_t>(
            std::min<std::uint64_t>(kChunk, total_bytes - off));
        if (!file.PWrite(buf.ptr, to_write, off)) return false;
    }
    return file.Sync();
}

std::string RunMetadataOpsJson(const std::uint32_t file_count) {
    const std::uint32_t count = std::max<std::uint32_t>(50U, std::min<std::uint32_t>(file_count, 2000U));
    std::error_code ec;
    auto base = std::filesystem::temp_directory_path(ec) / ("1c_bench_meta_" + std::to_string(
        std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count()));
    std::filesystem::create_directories(base, ec);
    struct DirGuard {
        std::filesystem::path dir;
        ~DirGuard() {
            std::error_code e;
            std::filesystem::remove_all(dir, e);
        }
    } guard{base};

    std::vector<std::filesystem::path> paths;
    paths.reserve(count);
    for (std::uint32_t i = 0; i < count; ++i) {
        paths.push_back(base / ("f_" + std::to_string(i) + ".dat"));
    }

    const auto t0 = Clock::now();
    for (const auto& p : paths) {
#if defined(_WIN32)
        HANDLE h = CreateFileW(p.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
                               FILE_ATTRIBUTE_NORMAL, nullptr);
        if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
#else
        const int fd = open(p.c_str(), O_CREAT | O_WRONLY | O_TRUNC, 0600);
        if (fd >= 0) close(fd);
#endif
    }
    const auto t1 = Clock::now();
    std::uint64_t stat_ok = 0U;
    for (const auto& p : paths) {
        if (std::filesystem::exists(p, ec)) ++stat_ok;
    }
    const auto t2 = Clock::now();
    std::vector<std::filesystem::path> renamed;
    renamed.reserve(count);
    for (std::size_t i = 0; i < paths.size(); ++i) {
        auto dst = base / ("r_" + std::to_string(i) + ".dat");
        std::filesystem::rename(paths[i], dst, ec);
        renamed.push_back(std::move(dst));
    }
    const auto t3 = Clock::now();
    for (const auto& p : renamed) {
        std::filesystem::remove(p, ec);
    }
    const auto t4 = Clock::now();

    auto ops_per_sec = [count](const Clock::time_point a, const Clock::time_point b) -> double {
        const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(b - a).count();
        return ns > 0 ? (static_cast<double>(count) * 1e9 / static_cast<double>(ns)) : 0.0;
    };

    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(12)
        << "{\"profile\":\"disk_meta\",\"available\":true,\"fileCount\":" << count
        << ",\"statOk\":" << stat_ok
        << ",\"createOpsPerSec\":" << ops_per_sec(t0, t1)
        << ",\"statOpsPerSec\":" << ops_per_sec(t1, t2)
        << ",\"renameOpsPerSec\":" << ops_per_sec(t2, t3)
        << ",\"unlinkOpsPerSec\":" << ops_per_sec(t3, t4) << '}';
    return out.str();
}

} // namespace

DiagnosticResult RunDirectDisk4kDiagnostic(const DiagnosticConfig& config) {
    constexpr std::uint64_t kDefaultFileMiB = 32U;
    constexpr std::uint64_t kDefaultReads = 1000U;
    constexpr std::uint64_t kDefaultWrites = 500U;
    const std::uint64_t file_mib = config.arg1 == 0U
        ? kDefaultFileMiB
        : std::max<std::uint64_t>(8U, std::min<std::uint64_t>(config.arg1, 256U));
    const std::uint64_t read_ops = config.arg2 == 0U
        ? kDefaultReads
        : std::max<std::uint64_t>(100U, std::min<std::uint64_t>(config.arg2, 5000U));
    const std::uint64_t write_ops = config.arg3 == 0U
        ? kDefaultWrites
        : std::max<std::uint64_t>(50U, std::min<std::uint64_t>(config.arg3, 2500U));

    TempFileGuard guard{MakeTempFilePath("d026")};
    const std::size_t block_size = static_cast<std::size_t>(QueryAlignmentBytes(guard.path));
    const std::uint64_t file_bytes = file_mib * 1024ULL * 1024ULL;
    const std::uint64_t num_blocks = file_bytes / block_size;

    DirectFileHandle file;
    DiagnosticResult result;
    result.probe_code = "DISK_026_DIRECT_RANDOM_4K";
    result.probe_name = "026D. Диск 4K Direct I/O";
    result.primary_metric = "randomReadP99LatencyUs";
    result.primary_unit = "us";

    if (!file.OpenDirect(guard.path, true)) {
        result.available = false;
        result.details = "Direct I/O недоступен без подмены кэшированным I/O: " + file.reason;
        std::ostringstream m;
        m.imbue(std::locale::classic());
        m << "{\"directIoAvailable\":false,\"ioMode\":\"unavailable\",\"fsyncMode\":\"unavailable\""
          << ",\"reason\":" << detail::QuoteJsonString(file.reason) << '}';
        result.measurements_json = m.str();
        return result;
    }

    if (!PrefillFile(file, file_bytes, block_size)) {
        result.available = false;
        result.details = "Не удалось подготовить тестовый файл Direct I/O";
        std::ostringstream m;
        m.imbue(std::locale::classic());
        m << "{\"directIoAvailable\":false,\"ioMode\":" << detail::QuoteJsonString(file.io_mode)
          << ",\"reason\":\"prefill failed\"}";
        result.measurements_json = m.str();
        return result;
    }

    AlignedBuffer buf(block_size, block_size);
    if (buf.ptr == nullptr) {
        result.available = false;
        result.details = "Не удалось выделить выровненный буфер";
        return result;
    }

    std::mt19937_64 rng(0xD026BEEF12345678ULL);
    std::uniform_int_distribution<std::uint64_t> dist(0U, num_blocks - 1U);

    std::vector<std::uint64_t> read_ns;
    read_ns.reserve(static_cast<std::size_t>(read_ops));
    std::uint64_t checksum = 0U;
    const auto r_start = Clock::now();
    for (std::uint64_t i = 0; i < read_ops; ++i) {
        const std::uint64_t off = dist(rng) * block_size;
        const auto t0 = Clock::now();
        const bool ok = file.PRead(buf.ptr, block_size, off);
        const auto t1 = Clock::now();
        if (!ok) break;
        checksum ^= static_cast<std::uint64_t>(buf.ptr[0]) + i;
        read_ns.push_back(static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()));
    }
    const auto r_end = Clock::now();

    std::vector<std::uint64_t> write_ns;
    write_ns.reserve(static_cast<std::size_t>(write_ops));
    const auto w_start = Clock::now();
    for (std::uint64_t i = 0; i < write_ops; ++i) {
        buf.ptr[0] = static_cast<unsigned char>(i & 0xFFU);
        const std::uint64_t off = dist(rng) * block_size;
        const auto t0 = Clock::now();
        const bool ok = file.PWrite(buf.ptr, block_size, off);
        const auto t1 = Clock::now();
        if (!ok) break;
        write_ns.push_back(static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()));
    }
    const bool sync_ok = file.Sync();
    const auto w_end = Clock::now();

    const auto read_wall = static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(r_end - r_start).count());
    const auto write_wall = static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(w_end - w_start).count());

    const auto read_sum = SummarizeLatencies(read_ns, read_wall, block_size);
    const auto write_sum = SummarizeLatencies(write_ns, write_wall, block_size);

    result.available = read_sum.ops > 0U && write_sum.ops > 0U;
    result.primary_value = read_sum.p99_us;
    result.checksum = checksum;
    result.details = "Случайное чтение и запись в обход кэша ОС (" + file.io_mode +
                     "), sync=" + file.fsync_mode;

    std::ostringstream m;
    m.imbue(std::locale::classic());
    m << std::setprecision(12)
      << "{\"directIoAvailable\":true"
      << ",\"ioMode\":" << detail::QuoteJsonString(file.io_mode)
      << ",\"fsyncMode\":" << detail::QuoteJsonString(file.fsync_mode)
      << ",\"blockSizeBytes\":" << block_size
      << ",\"fileSizeMiB\":" << file_mib
      << ",\"syncOk\":" << (sync_ok ? "true" : "false")
      << ",\"randomReadP99LatencyUs\":" << read_sum.p99_us
      << ",\"read\":";
    AppendLatencyJson(m, read_sum);
    m << ",\"write\":";
    AppendLatencyJson(m, write_sum);
    m << '}';
    result.measurements_json = m.str();
    return result;
}

std::string RunIoBenchmarkJson(const std::string& mode, const std::uint32_t duration_ms) {
    if (mode == "disk_meta") {
        return RunMetadataOpsJson(duration_ms == 0U ? 500U : duration_ms);
    }
    if (mode == "disk_4k") {
        return ToJson(RunDirectDisk4kDiagnostic({32U, 800U, 400U}));
    }

    TempFileGuard guard{MakeTempFilePath(mode)};
    const std::size_t align = static_cast<std::size_t>(QueryAlignmentBytes(guard.path));
    constexpr std::uint64_t kFileBytes = 32ULL * 1024ULL * 1024ULL;
    DirectFileHandle file;
    if (!file.OpenDirect(guard.path, true)) {
        std::ostringstream out;
        out << "{\"profile\":" << detail::QuoteJsonString(mode)
            << ",\"available\":false,\"directIoAvailable\":false"
            << ",\"ioMode\":\"unavailable\",\"reason\":"
            << detail::QuoteJsonString(file.reason) << '}';
        return out.str();
    }

    if (mode == "disk_seq") {
        constexpr std::size_t kBlock = 1024U * 1024U;
        AlignedBuffer buf(kBlock, align);
        if (buf.ptr == nullptr) return "{\"profile\":\"disk_seq\",\"available\":false}";
        const auto w0 = Clock::now();
        for (std::uint64_t off = 0U; off < kFileBytes; off += kBlock) {
            if (!file.PWrite(buf.ptr, kBlock, off)) break;
        }
        (void)file.Sync();
        const auto w1 = Clock::now();
        const auto r0 = Clock::now();
        for (std::uint64_t off = 0U; off < kFileBytes; off += kBlock) {
            if (!file.PRead(buf.ptr, kBlock, off)) break;
        }
        const auto r1 = Clock::now();
        const double w_sec = std::chrono::duration<double>(w1 - w0).count();
        const double r_sec = std::chrono::duration<double>(r1 - r0).count();
        const double mib = static_cast<double>(kFileBytes) / (1024.0 * 1024.0);
        std::ostringstream out;
        out.imbue(std::locale::classic());
        out << std::setprecision(12)
            << "{\"profile\":\"disk_seq\",\"available\":true,\"directIoAvailable\":true"
            << ",\"ioMode\":" << detail::QuoteJsonString(file.io_mode)
            << ",\"seqWriteMiBps\":" << (w_sec > 0.0 ? mib / w_sec : 0.0)
            << ",\"seqReadMiBps\":" << (r_sec > 0.0 ? mib / r_sec : 0.0) << '}';
        return out.str();
    }

    if (!PrefillFile(file, kFileBytes, align)) {
        return "{\"profile\":" + detail::QuoteJsonString(mode) + ",\"available\":false}";
    }

    if (mode == "disk_fsync") {
        constexpr std::size_t kBlock = 4096U;
        constexpr std::size_t kOps = 200U;
        AlignedBuffer buf(kBlock, align);
        std::vector<std::uint64_t> sync_ns;
        sync_ns.reserve(kOps);
        const auto t_all0 = Clock::now();
        for (std::size_t i = 0; i < kOps; ++i) {
            buf.ptr[0] = static_cast<unsigned char>(i & 0xFFU);
            const std::uint64_t off = (static_cast<std::uint64_t>(i) % (kFileBytes / kBlock)) * kBlock;
            const auto t0 = Clock::now();
            const bool ok = file.PWrite(buf.ptr, kBlock, off) && file.Sync();
            const auto t1 = Clock::now();
            if (!ok) break;
            sync_ns.push_back(static_cast<std::uint64_t>(
                std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()));
        }
        const auto t_all1 = Clock::now();
        const auto sum = SummarizeLatencies(sync_ns, static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(t_all1 - t_all0).count()), kBlock);
        std::ostringstream out;
        out.imbue(std::locale::classic());
        out << std::setprecision(12)
            << "{\"profile\":\"disk_fsync\",\"available\":" << (sum.ops > 0U ? "true" : "false")
            << ",\"directIoAvailable\":true,\"ioMode\":" << detail::QuoteJsonString(file.io_mode)
            << ",\"fsyncMode\":" << detail::QuoteJsonString(file.fsync_mode)
            << ",\"metrics\":";
        AppendLatencyJson(out, sum);
        out << '}';
        return out.str();
    }

    // disk_mixed: 8K 70/30 read/write
    constexpr std::size_t kBlock = 8192U;
    constexpr std::size_t kOps = 800U;
    AlignedBuffer buf(kBlock, align);
    std::mt19937_64 rng(0x8A7030ULL);
    const std::uint64_t max_blk = (kFileBytes / kBlock) - 1U;
    std::uniform_int_distribution<std::uint64_t> dist(0U, max_blk);
    std::uniform_int_distribution<int> pct(0, 99);
    std::vector<std::uint64_t> ns;
    ns.reserve(kOps);
    const auto t_all0 = Clock::now();
    for (std::size_t i = 0; i < kOps; ++i) {
        const std::uint64_t off = dist(rng) * kBlock;
        const bool is_read = pct(rng) < 70;
        const auto t0 = Clock::now();
        const bool ok = is_read ? file.PRead(buf.ptr, kBlock, off) : file.PWrite(buf.ptr, kBlock, off);
        const auto t1 = Clock::now();
        if (!ok) break;
        ns.push_back(static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()));
    }
    const auto t_all1 = Clock::now();
    const auto sum = SummarizeLatencies(ns, static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(t_all1 - t_all0).count()), kBlock);
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(12)
        << "{\"profile\":\"disk_mixed\",\"available\":" << (sum.ops > 0U ? "true" : "false")
        << ",\"directIoAvailable\":true,\"ioMode\":" << detail::QuoteJsonString(file.io_mode)
        << ",\"blockSizeBytes\":8192,\"readRatioPercent\":70,\"metrics\":";
    AppendLatencyJson(out, sum);
    out << '}';
    return out.str();
}

} // namespace cpu_frequency
