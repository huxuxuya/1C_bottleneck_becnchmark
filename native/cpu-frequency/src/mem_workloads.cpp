#include "cpu_frequency/workloads.hpp"

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iomanip>
#include <locale>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

volatile double g_mem_sink = 0.0;
volatile std::uint64_t g_alloc_sink = 0U;

double MeasureStreamGiBps(const std::size_t elems,
                          const int mode,
                          const unsigned int threads) {
    // 0 = Copy, 1 = Scale, 2 = Triad
    std::vector<double> a(elems, 1.0), b(elems, 2.0), c(elems, 3.0);
    constexpr double kScalar = 3.0;
    constexpr int kReps = 4;
    const auto t0 = Clock::now();
    for (int rep = 0; rep < kReps; ++rep) {
        std::vector<std::thread> pool;
        pool.reserve(threads);
        const std::size_t chunk = (elems + threads - 1U) / threads;
        for (unsigned int ti = 0; ti < threads; ++ti) {
            const std::size_t begin = static_cast<std::size_t>(ti) * chunk;
            const std::size_t end = std::min(elems, begin + chunk);
            pool.emplace_back([&a, &b, &c, begin, end, mode, kScalar] {
                if (mode == 0) {
                    for (std::size_t i = begin; i < end; ++i) c[i] = a[i];
                } else if (mode == 1) {
                    for (std::size_t i = begin; i < end; ++i) b[i] = kScalar * c[i];
                } else {
                    for (std::size_t i = begin; i < end; ++i) a[i] = b[i] + kScalar * c[i];
                }
            });
        }
        for (auto& th : pool) th.join();
    }
    const auto t1 = Clock::now();
    g_mem_sink += a[elems / 2U] + b[elems / 2U] + c[elems / 2U];
    const double sec = std::chrono::duration<double>(t1 - t0).count();
    const double arrays = (mode == 2) ? 3.0 : 2.0;
    const double bytes = arrays * static_cast<double>(elems) * sizeof(double) * static_cast<double>(kReps);
    return sec > 0.0 ? (bytes / (1024.0 * 1024.0 * 1024.0) / sec) : 0.0;
}

double MeasureAllocChurnOpsPerSec(const std::size_t ops) {
    constexpr std::size_t kKeep = 64U;
    std::vector<void*> ring(kKeep, nullptr);
    const auto t0 = Clock::now();
    for (std::size_t i = 0; i < ops; ++i) {
        const std::size_t slot = i % kKeep;
        if (ring[slot] != nullptr) {
            delete[] static_cast<unsigned char*>(ring[slot]);
        }
        const std::size_t sz = 16U << (i % 7U); // 16 B .. 1024 B
        auto* p = new unsigned char[sz];
        p[0] = static_cast<unsigned char>(i & 0xFFU);
        p[sz - 1U] = static_cast<unsigned char>((i >> 4U) & 0xFFU);
        ring[slot] = p;
    }
    for (auto* p : ring) {
        if (p != nullptr) {
            g_alloc_sink += static_cast<unsigned char*>(p)[0];
            delete[] static_cast<unsigned char*>(p);
        }
    }
    const auto t1 = Clock::now();
    const double sec = std::chrono::duration<double>(t1 - t0).count();
    return sec > 0.0 ? (static_cast<double>(ops) / sec) : 0.0;
}

} // namespace

std::string RunMemoryWorkloadsJson(const std::uint32_t max_threads) {
    const unsigned int hw = std::max(1U, std::thread::hardware_concurrency());
    const unsigned int threads = max_threads == 0U ? std::min(hw, 4U) : std::max(1U, std::min(max_threads, 16U));
    constexpr std::size_t kElems = 4'000'000U; // ~32 MiB per array -> exceeds L3 on most nodes

    const double copy_1t = MeasureStreamGiBps(kElems, 0, 1U);
    const double scale_1t = MeasureStreamGiBps(kElems, 1, 1U);
    const double triad_1t = MeasureStreamGiBps(kElems, 2, 1U);
    const double triad_nt = (threads > 1U) ? MeasureStreamGiBps(kElems, 2, threads) : triad_1t;
    const double alloc_ops = MeasureAllocChurnOpsPerSec(150'000U);

    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(12)
        << "{\"profile\":\"mem_workloads\",\"available\":true"
        << ",\"arrayElements\":" << kElems
        << ",\"threads\":" << threads
        << ",\"copy1tGiBps\":" << copy_1t
        << ",\"scale1tGiBps\":" << scale_1t
        << ",\"triad1tGiBps\":" << triad_1t
        << ",\"triadNtGiBps\":" << triad_nt
        << ",\"allocChurnOpsPerSec\":" << alloc_ops << '}';
    return out.str();
}

} // namespace cpu_frequency
