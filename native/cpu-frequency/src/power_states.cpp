#include "cpu_frequency/workloads.hpp"
#include "cpu_frequency/json_util.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <iomanip>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

double ElapsedUs(const Clock::time_point t0, const Clock::time_point t1) {
    return static_cast<double>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()) / 1000.0;
}

std::string FormatFixed(const double value, const int precision) {
    std::ostringstream ss;
    ss << std::fixed << std::setprecision(precision) << value;
    return ss.str();
}

// Dependent integer loop to measure actual core execution speed (cannot be parallelized or optimized away).
std::uint64_t RunDependentBurst(const std::uint64_t iterations, std::uint64_t seed) {
    std::uint64_t x = seed ^ 0x9e3779b97f4a7c15ULL;
    for (std::uint64_t i = 0U; i < iterations; ++i) {
        x = (x * 6364136223846793005ULL) + 1442695040888963407ULL;
        x ^= (x >> 31U);
    }
    return x;
}

double Percentile(std::vector<double> vals, const double p) {
    if (vals.empty()) return 0.0;
    std::sort(vals.begin(), vals.end());
    const double idx = p * static_cast<double>(vals.size() - 1U);
    const std::size_t lo = static_cast<std::size_t>(idx);
    const std::size_t hi = std::min(lo + 1U, vals.size() - 1U);
    const double frac = idx - static_cast<double>(lo);
    return vals[lo] * (1.0 - frac) + vals[hi] * frac;
}

double MeanRange(const std::vector<double>& vals, const std::size_t begin, const std::size_t end) {
    if (begin >= end || end > vals.size()) return 0.0;
    double sum = 0.0;
    for (std::size_t i = begin; i < end; ++i) sum += vals[i];
    return sum / static_cast<double>(end - begin);
}

std::uint64_t CalibrateIterationsForUs(const double target_us) {
    volatile std::uint64_t sink = 0U;
    std::uint64_t iters = 20'000U;
    for (int attempt = 0; attempt < 5; ++attempt) {
        const auto t0 = Clock::now();
        sink ^= RunDependentBurst(iters, static_cast<std::uint64_t>(attempt + 1));
        const double us = ElapsedUs(t0, Clock::now());
        if (us >= 200.0) {
            const double scaled = static_cast<double>(iters) * (target_us / us);
            return std::max<std::uint64_t>(5'000U, static_cast<std::uint64_t>(scaled));
        }
        iters *= 4U;
    }
    return iters;
}

} // namespace

std::string RunPowerStatesJson(const std::uint32_t duration_ms) {
    volatile std::uint64_t sink = 0U;

    // Warm up briefly to establish peak-clock baseline.
    sink ^= RunDependentBurst(500'000U, 1ULL);
    const std::uint64_t burst_iters = CalibrateIterationsForUs(400.0);
    const std::uint64_t quantum_iters = CalibrateIterationsForUs(1000.0);

    std::vector<double> warm_samples;
    warm_samples.reserve(8U);
    for (std::uint64_t i = 0U; i < 8U; ++i) {
        const auto t0 = Clock::now();
        sink ^= RunDependentBurst(burst_iters, i + 10ULL);
        warm_samples.push_back(ElapsedUs(t0, Clock::now()));
    }
    const double warm_burst_us = Percentile(warm_samples, 0.5);

    // 1. C-state wake latency ladder.
    struct StepSpec {
        std::uint32_t idle_us;
        std::uint32_t samples;
    };
    const std::array<StepSpec, 6> kSteps = {{
        {50U, 10U},
        {200U, 10U},
        {1'000U, 10U},
        {5'000U, 8U},
        {20'000U, 6U},
        {100'000U, 4U},
    }};

    std::ostringstream ladder_json;
    ladder_json << '[';
    double shallow_median = -1.0;
    double deep_median = 0.0;
    double max_deep_p95 = 0.0;

    for (std::size_t s = 0U; s < kSteps.size(); ++s) {
        const auto& step = kSteps[s];
        std::vector<double> overshoots;
        std::vector<double> cold_bursts;
        overshoots.reserve(step.samples);
        cold_bursts.reserve(step.samples);

        for (std::uint32_t k = 0U; k < step.samples; ++k) {
            const auto t0 = Clock::now();
            std::this_thread::sleep_for(std::chrono::microseconds(step.idle_us));
            const auto t1 = Clock::now();
            const double actual_us = ElapsedUs(t0, t1);
            const double overshoot_us = std::max(0.0, actual_us - static_cast<double>(step.idle_us));
            overshoots.push_back(overshoot_us);

            const auto b0 = Clock::now();
            sink ^= RunDependentBurst(burst_iters, static_cast<std::uint64_t>(s * 100U + k));
            cold_bursts.push_back(ElapsedUs(b0, Clock::now()));
        }

        const double med_ov = Percentile(overshoots, 0.5);
        const double p95_ov = Percentile(overshoots, 0.95);
        const double max_ov = Percentile(overshoots, 1.0);
        const double med_cb = Percentile(cold_bursts, 0.5);

        if (step.idle_us <= 200U && (shallow_median < 0.0 || med_ov < shallow_median)) {
            shallow_median = med_ov;
        }
        if (step.idle_us >= 5'000U) {
            deep_median = std::max(deep_median, med_ov);
            max_deep_p95 = std::max(max_deep_p95, p95_ov);
        }

        if (s > 0U) ladder_json << ',';
        ladder_json << "{\"idleUs\":" << step.idle_us
                    << ",\"samples\":" << step.samples
                    << ",\"medianOvershootUs\":" << FormatFixed(med_ov, 1)
                    << ",\"p95OvershootUs\":" << FormatFixed(p95_ov, 1)
                    << ",\"maxOvershootUs\":" << FormatFixed(max_ov, 1)
                    << ",\"medianColdBurstUs\":" << FormatFixed(med_cb, 1)
                    << ",\"coldBurstRatio\":" << FormatFixed(
                        warm_burst_us > 0.0 ? med_cb / warm_burst_us : 0.0, 3)
                    << '}';
    }
    ladder_json << ']';

    const double base_shallow = std::max(1.0, shallow_median < 0.0 ? 1.0 : shallow_median);
    const double cstate_jump_ratio = deep_median / base_shallow;
    const bool cstate_detected = (deep_median - std::max(0.0, shallow_median) >= 30.0) &&
                                 (cstate_jump_ratio >= 1.5);

    // 2. P-state frequency ramp-up curve after 150 ms idle.
    constexpr std::size_t kQuanta = 24U;
    std::vector<double> quanta_us;
    quanta_us.reserve(kQuanta);
    std::this_thread::sleep_for(std::chrono::milliseconds(150));
    for (std::size_t q = 0U; q < kQuanta; ++q) {
        const auto t0 = Clock::now();
        sink ^= RunDependentBurst(quantum_iters, 900ULL + static_cast<std::uint64_t>(q));
        quanta_us.push_back(ElapsedUs(t0, Clock::now()));
    }
    const double first_q_us = quanta_us.front();
    const double early_mean_us = MeanRange(quanta_us, 0U, 3U);
    const double steady_mean_us = MeanRange(quanta_us, 16U, kQuanta);
    const double ramp_up_ratio = steady_mean_us > 0.0 ? early_mean_us / steady_mean_us : 1.0;
    const bool pstate_ramp_detected = ramp_up_ratio >= 1.12;

    // 3. Short boost sustain curve (optional, bounded).
    const std::uint32_t sustain_ms = duration_ms == 0U ? 2'000U : std::min<std::uint32_t>(duration_ms, 30'000U);
    constexpr double kWindowMs = 100.0;
    std::vector<double> window_ops_per_sec;
    const auto sustain_start = Clock::now();
    const auto sustain_end = sustain_start + std::chrono::milliseconds(sustain_ms);
    std::uint64_t win_idx = 0U;
    while (Clock::now() < sustain_end) {
        const auto w0 = Clock::now();
        const auto w_deadline = w0 + std::chrono::milliseconds(static_cast<std::int64_t>(kWindowMs));
        std::uint64_t w_ops = 0U;
        while (Clock::now() < w_deadline) {
            sink ^= RunDependentBurst(quantum_iters, 5000ULL + win_idx + w_ops);
            w_ops += quantum_iters;
        }
        const double w_sec = ElapsedUs(w0, Clock::now()) / 1'000'000.0;
        if (w_sec > 0.0) {
            window_ops_per_sec.push_back(static_cast<double>(w_ops) / w_sec);
        }
        ++win_idx;
    }

    double peak_ops = 0.0;
    for (const double v : window_ops_per_sec) peak_ops = std::max(peak_ops, v);
    const std::size_t tail_count = std::min<std::size_t>(3U, window_ops_per_sec.size());
    const double tail_ops = tail_count > 0U
        ? MeanRange(window_ops_per_sec, window_ops_per_sec.size() - tail_count, window_ops_per_sec.size())
        : 0.0;
    const double sustained_ratio = peak_ops > 0.0 ? tail_ops / peak_ops : 0.0;

    std::ostringstream out;
    out << "{\"probe\":\"power_states\""
        << ",\"available\":true"
        << ",\"checksum\":" << static_cast<std::uint64_t>(sink)
        << ",\"warmBurstUs\":" << FormatFixed(warm_burst_us, 1)
        << ",\"burstIterations\":" << burst_iters
        << ",\"quantumIterations\":" << quantum_iters
        << ",\"cstateJumpRatio\":" << FormatFixed(cstate_jump_ratio, 2)
        << ",\"deepMaxP95OvershootUs\":" << FormatFixed(max_deep_p95, 1)
        << ",\"cstateTransitionDetected\":" << (cstate_detected ? "true" : "false")
        << ",\"cstateLadder\":" << ladder_json.str()
        << ",\"firstQuantumUs\":" << FormatFixed(first_q_us, 1)
        << ",\"earlyMeanUs\":" << FormatFixed(early_mean_us, 1)
        << ",\"steadyMeanUs\":" << FormatFixed(steady_mean_us, 1)
        << ",\"rampUpRatio\":" << FormatFixed(ramp_up_ratio, 3)
        << ",\"pstateRampDetected\":" << (pstate_ramp_detected ? "true" : "false")
        << ",\"quantaUs\":[";
    for (std::size_t i = 0U; i < quanta_us.size(); ++i) {
        if (i > 0U) out << ',';
        out << FormatFixed(quanta_us[i], 1);
    }
    out << "],\"sustainDurationMs\":" << sustain_ms
        << ",\"peakOpsPerSec\":" << FormatFixed(peak_ops, 0)
        << ",\"tailOpsPerSec\":" << FormatFixed(tail_ops, 0)
        << ",\"sustainedRatio\":" << FormatFixed(sustained_ratio, 3)
        << ",\"windowOpsPerSec\":[";
    for (std::size_t i = 0U; i < window_ops_per_sec.size(); ++i) {
        if (i > 0U) out << ',';
        out << FormatFixed(window_ops_per_sec[i], 0);
    }
    out << "]}";
    return out.str();
}

} // namespace cpu_frequency
