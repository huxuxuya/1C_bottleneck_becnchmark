#include "cpu_frequency/workloads.hpp"

#include <algorithm>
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

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

} // namespace

std::string RunStressRunnerJson(const std::uint32_t duration_ms,
                                const std::uint32_t window_ms) {
    const std::uint32_t total_ms = std::max<std::uint32_t>(1'000U, std::min<std::uint32_t>(duration_ms, 600'000U));
    const std::uint32_t win_ms = std::max<std::uint32_t>(250U, std::min<std::uint32_t>(window_ms, total_ms));
    const std::uint32_t windows = std::max<std::uint32_t>(1U, total_ms / win_ms);

    std::atomic<bool> stop{false};
    std::atomic<std::uint64_t> window_ops{0U};
    std::mutex shared_mtx;
    std::uint64_t shared_counter = 0U;

    // Combined CPU + memory + lock contention workers.
    const unsigned int cpu_workers = std::max(1U, std::min(std::thread::hardware_concurrency(), 2U));
    std::vector<std::thread> workers;
    workers.reserve(cpu_workers + 2U);

    for (unsigned int wi = 0; wi < cpu_workers; ++wi) {
        workers.emplace_back([&stop, &window_ops, wi] {
            std::uint64_t x = 0x9E3779B97F4A7C15ULL + wi;
            while (!stop.load(std::memory_order_relaxed)) {
                for (int i = 0; i < 1000; ++i) {
                    x ^= x << 13U;
                    x ^= x >> 7U;
                    x ^= x << 17U;
                }
                window_ops.fetch_add(1U, std::memory_order_relaxed);
            }
            if (x == 0U) window_ops.fetch_add(0U, std::memory_order_relaxed);
        });
    }

    workers.emplace_back([&stop, &window_ops] {
        std::vector<double> a(262'144U, 1.0), b(262'144U, 2.0), c(262'144U, 3.0);
        while (!stop.load(std::memory_order_relaxed)) {
            for (std::size_t i = 0; i < a.size(); ++i) a[i] = b[i] + 3.0 * c[i];
            window_ops.fetch_add(1U, std::memory_order_relaxed);
        }
    });

    workers.emplace_back([&stop, &shared_mtx, &shared_counter] {
        while (!stop.load(std::memory_order_relaxed)) {
            for (int i = 0; i < 200; ++i) {
                std::lock_guard<std::mutex> lock(shared_mtx);
                shared_counter += 1U;
            }
        }
    });

    std::vector<double> window_rates;
    window_rates.reserve(windows);
    for (std::uint32_t w = 0; w < windows; ++w) {
        window_ops.store(0U, std::memory_order_relaxed);
        const auto t0 = Clock::now();
        std::this_thread::sleep_for(std::chrono::milliseconds(win_ms));
        const auto t1 = Clock::now();
        const auto ops = window_ops.load(std::memory_order_relaxed);
        const double sec = std::chrono::duration<double>(t1 - t0).count();
        window_rates.push_back(sec > 0.0 ? static_cast<double>(ops) / sec : 0.0);
    }

    stop.store(true, std::memory_order_relaxed);
    for (auto& th : workers) th.join();

    const double first_rate = window_rates.empty() ? 0.0 : window_rates.front();
    const double last_rate = window_rates.empty() ? 0.0 : window_rates.back();
    const double sustained_ratio = first_rate > 0.0 ? (last_rate / first_rate) : 0.0;

    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(12)
        << "{\"profile\":\"stress_soak\",\"available\":true"
        << ",\"durationMs\":" << (windows * win_ms)
        << ",\"windowMs\":" << win_ms
        << ",\"windowCount\":" << windows
        << ",\"sustainedRatio\":" << sustained_ratio
        << ",\"windowOpsPerSec\":[";
    for (std::size_t i = 0; i < window_rates.size(); ++i) {
        if (i > 0U) out << ',';
        out << window_rates[i];
    }
    out << "]}";
    return out.str();
}

} // namespace cpu_frequency
