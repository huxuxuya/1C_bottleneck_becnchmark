#include "cpu_frequency/workloads.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <iomanip>
#include <locale>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <unistd.h>
#endif

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

double MeasurePipePingPongUs(const std::uint32_t round_trips) {
#if defined(_WIN32)
    HANDLE r1 = nullptr, w1 = nullptr, r2 = nullptr, w2 = nullptr;
    if (!CreatePipe(&r1, &w1, nullptr, 0) || !CreatePipe(&r2, &w2, nullptr, 0)) {
        if (r1) CloseHandle(r1);
        if (w1) CloseHandle(w1);
        if (r2) CloseHandle(r2);
        if (w2) CloseHandle(w2);
        return -1.0;
    }
    std::thread peer([r1, w2, round_trips] {
        char ch = 0;
        DWORD n = 0;
        for (std::uint32_t i = 0; i < round_trips; ++i) {
            if (!ReadFile(r1, &ch, 1, &n, nullptr) || n != 1) break;
            if (!WriteFile(w2, &ch, 1, &n, nullptr) || n != 1) break;
        }
    });
    char ch = 'x';
    DWORD n = 0;
    const auto t0 = Clock::now();
    for (std::uint32_t i = 0; i < round_trips; ++i) {
        if (!WriteFile(w1, &ch, 1, &n, nullptr) || n != 1) break;
        if (!ReadFile(r2, &ch, 1, &n, nullptr) || n != 1) break;
    }
    const auto t1 = Clock::now();
    peer.join();
    CloseHandle(r1); CloseHandle(w1); CloseHandle(r2); CloseHandle(w2);
    return std::chrono::duration<double, std::micro>(t1 - t0).count() /
           static_cast<double>(round_trips);
#else
    int p1[2]{-1, -1};
    int p2[2]{-1, -1};
    if (pipe(p1) != 0 || pipe(p2) != 0) {
        if (p1[0] >= 0) close(p1[0]);
        if (p1[1] >= 0) close(p1[1]);
        if (p2[0] >= 0) close(p2[0]);
        if (p2[1] >= 0) close(p2[1]);
        return -1.0;
    }
    std::thread peer([p1, p2, round_trips] {
        char ch = 0;
        for (std::uint32_t i = 0; i < round_trips; ++i) {
            if (read(p1[0], &ch, 1) != 1) break;
            if (write(p2[1], &ch, 1) != 1) break;
        }
    });
    char ch = 'x';
    const auto t0 = Clock::now();
    for (std::uint32_t i = 0; i < round_trips; ++i) {
        if (write(p1[1], &ch, 1) != 1) break;
        if (read(p2[0], &ch, 1) != 1) break;
    }
    const auto t1 = Clock::now();
    peer.join();
    close(p1[0]); close(p1[1]); close(p2[0]); close(p2[1]);
    return std::chrono::duration<double, std::micro>(t1 - t0).count() /
           static_cast<double>(round_trips);
#endif
}

double MeasureMutexContentionOpsPerSec(const unsigned int threads,
                                       const std::uint32_t ops_per_thread,
                                       const bool sharded) {
    constexpr std::size_t kShards = 16U;
    std::mutex single_mtx;
    std::uint64_t single_counter = 0U;
    std::array<std::mutex, kShards> shard_mtx{};
    std::array<std::uint64_t, kShards> shard_counter{};

    std::vector<std::thread> pool;
    pool.reserve(threads);
    const auto t0 = Clock::now();
    for (unsigned int ti = 0; ti < threads; ++ti) {
        pool.emplace_back([&, ti] {
            if (sharded) {
                const std::size_t s = static_cast<std::size_t>(ti) % kShards;
                for (std::uint32_t i = 0; i < ops_per_thread; ++i) {
                    std::lock_guard<std::mutex> lock(shard_mtx[s]);
                    shard_counter[s] += 1U;
                }
            } else {
                for (std::uint32_t i = 0; i < ops_per_thread; ++i) {
                    std::lock_guard<std::mutex> lock(single_mtx);
                    single_counter += 1U;
                }
            }
        });
    }
    for (auto& th : pool) th.join();
    const auto t1 = Clock::now();
    const double sec = std::chrono::duration<double>(t1 - t0).count();
    const double total_ops = static_cast<double>(threads) * static_cast<double>(ops_per_thread);
    return sec > 0.0 ? (total_ops / sec) : 0.0;
}

} // namespace

std::string RunSyncBenchJson() {
    const unsigned int hw = std::max(2U, std::min(std::thread::hardware_concurrency(), 4U));
    const double pipe_rtt_us = MeasurePipePingPongUs(5'000U);
    const double single_ops = MeasureMutexContentionOpsPerSec(hw, 50'000U, false);
    const double sharded_ops = MeasureMutexContentionOpsPerSec(hw, 50'000U, true);

    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(12)
        << "{\"profile\":\"sync_bench\",\"available\":true"
        << ",\"threads\":" << hw
        << ",\"pipePingPongRttUs\":" << pipe_rtt_us
        << ",\"singleMutexOpsPerSec\":" << single_ops
        << ",\"shardedMutexOpsPerSec\":" << sharded_ops
        << ",\"shardedSpeedup\":" << (single_ops > 0.0 ? sharded_ops / single_ops : 0.0) << '}';
    return out.str();
}

} // namespace cpu_frequency
