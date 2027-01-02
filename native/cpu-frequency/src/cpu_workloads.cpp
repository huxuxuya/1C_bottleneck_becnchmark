#include "cpu_frequency/workloads.hpp"
#include "cpu_frequency/json_util.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <iomanip>
#include <locale>
#include <numeric>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

volatile std::uint64_t g_cpu_sink = 0U;

std::uint64_t KernelIntBranch(const std::size_t items) {
    std::vector<std::uint32_t> data(items);
    std::uint32_t s = 0x12345678U;
    for (std::size_t i = 0; i < items; ++i) {
        s ^= s << 13U;
        s ^= s >> 17U;
        s ^= s << 5U;
        data[i] = s;
    }
    std::sort(data.begin(), data.end());
    std::uint64_t sum = 0U;
    for (std::size_t i = 0; i < items; i += 4U) {
        const auto key = data[(i * 7U) % items] ^ 0x55AAU;
        if (std::binary_search(data.begin(), data.end(), key)) sum += 1U;
        sum += data[i] & 0xFFU;
    }
    return sum;
}

std::uint64_t KernelFpSimd(const std::size_t n) {
    std::vector<double> a(n, 1.0001), b(n, 0.9999), c(n, 0.5);
    for (std::size_t rep = 0; rep < 32U; ++rep) {
        for (std::size_t i = 0; i < n; ++i) {
            c[i] = c[i] * a[i] + b[i];
        }
    }
    double total = 0.0;
    for (double v : c) total += v;
    return static_cast<std::uint64_t>(total);
}

std::uint32_t RotR(const std::uint32_t x, const unsigned int n) {
    return (x >> n) | (x << (32U - n));
}

void Sha256Compress(std::array<std::uint32_t, 8>& h, const std::array<std::uint32_t, 16>& block) {
    static constexpr std::array<std::uint32_t, 64> k = {
        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
    std::array<std::uint32_t, 64> w{};
    for (std::size_t i = 0; i < 16U; ++i) w[i] = block[i];
    for (std::size_t i = 16U; i < 64U; ++i) {
        const auto s0 = RotR(w[i - 15U], 7U) ^ RotR(w[i - 15U], 18U) ^ (w[i - 15U] >> 3U);
        const auto s1 = RotR(w[i - 2U], 17U) ^ RotR(w[i - 2U], 19U) ^ (w[i - 2U] >> 10U);
        w[i] = w[i - 16U] + s0 + w[i - 7U] + s1;
    }
    auto a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
    for (std::size_t i = 0; i < 64U; ++i) {
        const auto S1 = RotR(e, 6U) ^ RotR(e, 11U) ^ RotR(e, 25U);
        const auto ch = (e & f) ^ ((~e) & g);
        const auto t1 = hh + S1 + ch + k[i] + w[i];
        const auto S0 = RotR(a, 2U) ^ RotR(a, 13U) ^ RotR(a, 22U);
        const auto maj = (a & b) ^ (a & c) ^ (b & c);
        const auto t2 = S0 + maj;
        hh = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d;
    h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
}

std::uint64_t KernelSha256(const std::size_t blocks) {
    std::array<std::uint32_t, 8> h = {
        0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
        0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    std::array<std::uint32_t, 16> blk{};
    for (std::size_t i = 0; i < blocks; ++i) {
        blk[0] = static_cast<std::uint32_t>(i);
        blk[1] = static_cast<std::uint32_t>(i * 2654435761U);
        Sha256Compress(h, blk);
    }
    return (static_cast<std::uint64_t>(h[0]) << 32U) | h[7];
}

// Compact RLE/LZ-style byte compression+decompression kernel (zero external deps).
std::uint64_t KernelCompressLz(const std::size_t size) {
    std::vector<unsigned char> src(size);
    for (std::size_t i = 0; i < size; ++i) {
        src[i] = static_cast<unsigned char>((i % 19U < 12U) ? ('A' + (i % 4U)) : ((i * 37U) & 0xFFU));
    }
    std::vector<unsigned char> comp;
    comp.reserve(size * 2U);
    std::uint64_t checksum = 0U;
    for (int round = 0; round < 6; ++round) {
        comp.clear();
        std::size_t i = 0U;
        while (i < src.size()) {
            std::size_t run = 1U;
            while (i + run < src.size() && src[i + run] == src[i] && run < 255U) ++run;
            comp.push_back(static_cast<unsigned char>(run));
            comp.push_back(src[i]);
            i += run;
        }
        std::size_t out_pos = 0U;
        for (std::size_t j = 0; j + 1U < comp.size(); j += 2U) {
            const std::size_t run = comp[j];
            const unsigned char val = comp[j + 1U];
            out_pos += run;
            checksum += val;
        }
        checksum ^= out_pos;
    }
    return checksum;
}

std::uint64_t KernelTextParse(const std::size_t records) {
    std::string payload;
    payload.reserve(records * 40U);
    for (std::size_t i = 0; i < records; ++i) {
        payload += "{\"id\":";
        payload += std::to_string(i);
        payload += ",\"v\":";
        payload += std::to_string((i * 17U) % 1000U);
        payload += "}\n";
    }
    std::uint64_t sum = 0U;
    std::size_t pos = 0U;
    while (pos < payload.size()) {
        const auto vpos = payload.find("\"v\":", pos);
        if (vpos == std::string::npos) break;
        pos = vpos + 4U;
        std::uint64_t val = 0U;
        while (pos < payload.size() && payload[pos] >= '0' && payload[pos] <= '9') {
            val = val * 10U + static_cast<std::uint64_t>(payload[pos] - '0');
            ++pos;
        }
        sum += val;
    }
    return sum;
}

template <typename Fn>
double TimeKernelMs(Fn&& fn) {
    const auto t0 = Clock::now();
    g_cpu_sink ^= fn();
    const auto t1 = Clock::now();
    return std::chrono::duration<double, std::milli>(t1 - t0).count();
}

} // namespace

std::string RunCpuWorkloadsJson(const std::uint32_t max_threads) {
    const unsigned int hw = std::max(1U, std::thread::hardware_concurrency());
    const unsigned int cap = max_threads == 0U ? std::min(hw, 8U) : std::max(1U, std::min(max_threads, 32U));

    const double ms_int = TimeKernelMs([] { return KernelIntBranch(65'536U); });
    const double ms_fp = TimeKernelMs([] { return KernelFpSimd(65'536U); });
    const double ms_sha = TimeKernelMs([] { return KernelSha256(40'000U); });
    const double ms_lz = TimeKernelMs([] { return KernelCompressLz(262'144U); });
    const double ms_parse = TimeKernelMs([] { return KernelTextParse(15'000U); });

    // Multi-core scaling ladder on SHA-256 kernel: 1, 2, 4, ..., cap.
    std::vector<unsigned int> steps;
    for (unsigned int t = 1U; t < cap; t *= 2U) steps.push_back(t);
    steps.push_back(cap);

    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(12)
        << "{\"profile\":\"cpu_workloads\",\"available\":true"
        << ",\"kernels\":{"
        << "\"intBranchMs\":" << ms_int
        << ",\"fpSimdMs\":" << ms_fp
        << ",\"sha256Ms\":" << ms_sha
        << ",\"compressLzMs\":" << ms_lz
        << ",\"textParseMs\":" << ms_parse
        << "},\"scaling\":[";

    double base_ops_per_sec = 0.0;
    for (std::size_t idx = 0; idx < steps.size(); ++idx) {
        const unsigned int threads = steps[idx];
        constexpr std::size_t kBlocksPerThread = 25'000U;
        std::vector<std::thread> pool;
        pool.reserve(threads);
        std::vector<std::uint64_t> sums(threads, 0U);
        const auto t0 = Clock::now();
        for (unsigned int ti = 0; ti < threads; ++ti) {
            pool.emplace_back([&sums, ti, kBlocksPerThread] { sums[ti] = KernelSha256(kBlocksPerThread); });
        }
        for (auto& th : pool) th.join();
        const auto t1 = Clock::now();
        for (auto v : sums) g_cpu_sink ^= v;
        const double sec = std::chrono::duration<double>(t1 - t0).count();
        const double ops_sec = sec > 0.0
            ? (static_cast<double>(threads) * static_cast<double>(kBlocksPerThread)) / sec
            : 0.0;
        if (idx == 0U) base_ops_per_sec = ops_sec;
        const double speedup = base_ops_per_sec > 0.0 ? (ops_sec / base_ops_per_sec) : 0.0;
        if (idx > 0U) out << ',';
        out << "{\"threads\":" << threads
            << ",\"elapsedMs\":" << (sec * 1000.0)
            << ",\"blocksPerSec\":" << ops_sec
            << ",\"speedup\":" << speedup << '}';
    }
    out << "]}";
    return out.str();
}

} // namespace cpu_frequency
