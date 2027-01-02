#include "cpu_frequency/workloads.hpp"
#include "cpu_frequency/json_util.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <locale>
#include <optional>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <iphlpapi.h>
#include <tcpestats.h>
#else
#include <arpa/inet.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <unistd.h>
#if defined(__APPLE__)
#include <netinet/tcp_var.h>
#include <sys/sysctl.h>
#endif
#endif

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

#if defined(_WIN32)
using SocketHandle = SOCKET;
constexpr SocketHandle kInvalidSocket = INVALID_SOCKET;
void CloseSocket(const SocketHandle s) {
    if (s != kInvalidSocket) closesocket(s);
}
struct WsaScope {
    bool ok = false;
    WsaScope() {
        WSADATA data{};
        ok = (WSAStartup(MAKEWORD(2, 2), &data) == 0);
    }
    ~WsaScope() {
        if (ok) WSACleanup();
    }
};
#else
using SocketHandle = int;
constexpr SocketHandle kInvalidSocket = -1;
void CloseSocket(const SocketHandle s) {
    if (s != kInvalidSocket) close(s);
}
struct WsaScope {
    bool ok = true;
};
#endif

struct SocketGuard {
    SocketHandle fd = kInvalidSocket;
    explicit SocketGuard(const SocketHandle handle = kInvalidSocket) : fd(handle) {}
    ~SocketGuard() { CloseSocket(fd); }
    SocketGuard(const SocketGuard&) = delete;
    SocketGuard& operator=(const SocketGuard&) = delete;
};

struct TcpRetransCounters {
    std::uint64_t out_segs = 0U;
    std::uint64_t retrans_segs = 0U;
    std::string source;
};

std::optional<TcpRetransCounters> ReadTcpRetransCounters() {
#if defined(__linux__)
    std::ifstream snmp("/proc/net/snmp");
    if (!snmp) return std::nullopt;
    std::string header;
    std::string values;
    while (std::getline(snmp, header)) {
        if (header.rfind("Tcp:", 0U) != 0U) continue;
        if (!std::getline(snmp, values) || values.rfind("Tcp:", 0U) != 0U) return std::nullopt;
        std::istringstream hs(header);
        std::istringstream vs(values);
        std::string htok;
        std::string vtok;
        hs >> htok;
        vs >> vtok;
        bool has_out = false;
        bool has_retrans = false;
        TcpRetransCounters out;
        out.source = "proc_net_snmp";
        while ((hs >> htok) && (vs >> vtok)) {
            if (htok == "OutSegs") {
                try {
                    out.out_segs = std::stoull(vtok);
                    has_out = true;
                } catch (...) {}
            } else if (htok == "RetransSegs") {
                try {
                    out.retrans_segs = std::stoull(vtok);
                    has_retrans = true;
                } catch (...) {}
            }
        }
        if (has_out && has_retrans) return out;
        return std::nullopt;
    }
    return std::nullopt;
#elif defined(_WIN32)
    MIB_TCPSTATS stats{};
    if (GetTcpStatisticsEx(&stats, AF_INET) != NO_ERROR) return std::nullopt;
    TcpRetransCounters out;
    out.out_segs = static_cast<std::uint64_t>(stats.dwOutSegs);
    out.retrans_segs = static_cast<std::uint64_t>(stats.dwRetransSegs);
    out.source = "iphlpapi_GetTcpStatisticsEx";
    return out;
#elif defined(__APPLE__)
    struct tcpstat stats{};
    std::size_t size = sizeof(stats);
    if (sysctlbyname("net.inet.tcp.stats", &stats, &size, nullptr, 0) != 0) {
        return std::nullopt;
    }
    if (size < offsetof(struct tcpstat, tcps_sndrexmitpack) + sizeof(stats.tcps_sndrexmitpack)) {
        return std::nullopt;
    }
    TcpRetransCounters out;
    out.out_segs = static_cast<std::uint64_t>(stats.tcps_sndpack);
    out.retrans_segs = static_cast<std::uint64_t>(stats.tcps_sndrexmitpack);
    out.source = "sysctl_net_inet_tcp_stats";
    return out;
#else
    return std::nullopt;
#endif
}

double PercentileUs(std::vector<std::uint64_t>& samples_ns, const double q) {
    if (samples_ns.empty()) return 0.0;
    std::sort(samples_ns.begin(), samples_ns.end());
    const auto idx = static_cast<std::size_t>(q * static_cast<double>(samples_ns.size() - 1U));
    return static_cast<double>(samples_ns[idx]) / 1000.0;
}

std::string LocalHostname() {
    char buf[256];
    std::memset(buf, 0, sizeof(buf));
    if (gethostname(buf, sizeof(buf) - 1U) == 0 && buf[0] != '\0') {
        return std::string(buf);
    }
    return "localhost";
}

bool SetTcpNoDelay(const SocketHandle fd) {
    int flag = 1;
#if defined(_WIN32)
    return setsockopt(fd, IPPROTO_TCP, TCP_NODELAY,
                      reinterpret_cast<const char*>(&flag), sizeof(flag)) == 0;
#else
    return setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &flag, sizeof(flag)) == 0;
#endif
}

bool SendAll(const SocketHandle fd, const char* data, const std::size_t length) {
    std::size_t sent = 0U;
    while (sent < length) {
#if defined(_WIN32)
        const auto chunk = send(fd, data + sent, static_cast<int>(length - sent), 0);
#elif defined(MSG_NOSIGNAL)
        const auto chunk = send(fd, data + sent, length - sent, MSG_NOSIGNAL);
#else
        const auto chunk = send(fd, data + sent, length - sent, 0);
#endif
        if (chunk <= 0) return false;
        sent += static_cast<std::size_t>(chunk);
    }
    return true;
}

bool RecvAll(const SocketHandle fd, char* data, const std::size_t length) {
    std::size_t received = 0U;
    while (received < length) {
#if defined(_WIN32)
        const auto chunk = recv(fd, data + received, static_cast<int>(length - received), 0);
#else
        const auto chunk = recv(fd, data + received, length - received, 0);
#endif
        if (chunk <= 0) return false;
        received += static_cast<std::size_t>(chunk);
    }
    return true;
}

SocketHandle BindLoopbackListener(std::uint16_t& port_out) {
    SocketHandle fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd == kInvalidSocket) return kInvalidSocket;
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = 0;
    if (bind(fd, reinterpret_cast<const sockaddr*>(&addr), sizeof(addr)) != 0 ||
        listen(fd, 8) != 0) {
        CloseSocket(fd);
        return kInvalidSocket;
    }
    sockaddr_in bound{};
#if defined(_WIN32)
    int len = sizeof(bound);
#else
    socklen_t len = sizeof(bound);
#endif
    if (getsockname(fd, reinterpret_cast<sockaddr*>(&bound), &len) != 0) {
        CloseSocket(fd);
        return kInvalidSocket;
    }
    port_out = ntohs(bound.sin_port);
    return fd;
}

SocketHandle ConnectLoopback(const std::uint16_t port) {
    SocketHandle fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd == kInvalidSocket) return kInvalidSocket;
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons(port);
    if (connect(fd, reinterpret_cast<const sockaddr*>(&addr), sizeof(addr)) != 0) {
        CloseSocket(fd);
        return kInvalidSocket;
    }
    (void)SetTcpNoDelay(fd);
    return fd;
}

std::vector<std::uint64_t> MeasureEchoPings(const std::uint16_t port, const std::size_t count) {
    std::vector<std::uint64_t> samples;
    SocketGuard client(ConnectLoopback(port));
    if (client.fd == kInvalidSocket) return samples;
    char ping[64];
    char pong[64];
    std::memset(ping, 0x5A, sizeof(ping));
    samples.reserve(count);
    for (std::size_t i = 0; i < count; ++i) {
        ping[0] = static_cast<char>(i & 0xFFU);
        const auto t0 = Clock::now();
        if (!SendAll(client.fd, ping, sizeof(ping)) || !RecvAll(client.fd, pong, sizeof(pong))) {
            break;
        }
        const auto t1 = Clock::now();
        samples.push_back(static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()));
    }
    return samples;
}

} // namespace

DiagnosticResult RunNetTcpRetransmitDiagnostic(const DiagnosticConfig& config) {
    const auto window_ms = config.arg1 == 0U ? 250U : std::clamp<std::uint64_t>(config.arg1, 50U, 5000U);
    DiagnosticResult result;
    result.probe_code = "NET_073_TCP_RETRANSMIT";
    result.probe_name = "073. Повторные передачи TCP";
    result.primary_metric = "retransmitPercent";
    result.primary_unit = "%";

    const auto before = ReadTcpRetransCounters();
    if (!before) {
        result.available = false;
        result.details = "ОС не предоставляет счётчики TCP retransmit без повышенных прав";
        result.measurements_json = "{\"available\":false,\"source\":\"unavailable\"}";
        return result;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(window_ms));
    const auto after = ReadTcpRetransCounters();
    if (!after || after->out_segs < before->out_segs || after->retrans_segs < before->retrans_segs) {
        result.available = false;
        result.details = "Не удалось получить корректную дельту счётчиков TCP retransmit";
        result.measurements_json = "{\"available\":false,\"source\":" +
                                   detail::QuoteJsonString(before->source) + "}";
        return result;
    }

    const auto out_delta = after->out_segs - before->out_segs;
    const auto retrans_delta = after->retrans_segs - before->retrans_segs;
    const double pct = out_delta > 0U
        ? (static_cast<double>(retrans_delta) * 100.0 / static_cast<double>(out_delta))
        : 0.0;

    result.available = true;
    result.primary_value = pct;
    result.checksum = out_delta + retrans_delta + 1U;
    result.details = "Дельта системных счётчиков TCP-стека ОС (" + after->source +
                     ") за окно " + std::to_string(window_ms) + " мс";
    std::ostringstream m;
    m.imbue(std::locale::classic());
    m << std::setprecision(12)
      << "{\"source\":" << detail::QuoteJsonString(after->source)
      << ",\"observationWindowMs\":" << window_ms
      << ",\"outSegsTotal\":" << after->out_segs
      << ",\"retransSegsTotal\":" << after->retrans_segs
      << ",\"outSegsDelta\":" << out_delta
      << ",\"retransSegsDelta\":" << retrans_delta
      << ",\"retransmitPercent\":" << pct << '}';
    result.measurements_json = m.str();
    return result;
}

DiagnosticResult RunNetDnsLookupDiagnostic(const DiagnosticConfig& config) {
    const auto attempts = config.arg1 == 0U ? 5U : std::clamp<std::uint64_t>(config.arg1, 1U, 20U);
    DiagnosticResult result;
    result.probe_code = "NET_075_DNS_LOOKUP";
    result.probe_name = "075. Разрешение DNS-имени";
    result.primary_metric = "medianLookupUs";
    result.primary_unit = "us";

    WsaScope wsa;
    if (!wsa.ok) {
        result.available = false;
        result.details = "Не удалось инициализировать Winsock2 для getaddrinfo";
        result.measurements_json = "{\"available\":false}";
        return result;
    }

    std::string host = LocalHostname();
    std::vector<std::uint64_t> samples_ns;
    samples_ns.reserve(static_cast<std::size_t>(attempts));
    std::uint64_t resolved = 0U;

    auto resolve_once = [](const std::string& name) -> std::optional<std::uint64_t> {
        addrinfo hints{};
        hints.ai_family = AF_UNSPEC;
        hints.ai_socktype = SOCK_STREAM;
        addrinfo* res = nullptr;
        const auto t0 = Clock::now();
        const int rc = getaddrinfo(name.c_str(), nullptr, &hints, &res);
        const auto t1 = Clock::now();
        if (res != nullptr) freeaddrinfo(res);
        if (rc != 0) return std::nullopt;
        return static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count());
    };

    for (std::uint64_t i = 0; i < attempts; ++i) {
        auto elapsed = resolve_once(host);
        if (!elapsed && i == 0U) {
            host = "localhost";
            elapsed = resolve_once(host);
        }
        if (elapsed) {
            ++resolved;
            samples_ns.push_back(*elapsed);
        }
    }

    if (samples_ns.empty()) {
        result.available = false;
        result.details = "Не удалось разрешить имя узла через системный getaddrinfo";
        result.measurements_json = "{\"available\":false,\"targetHost\":" +
                                   detail::QuoteJsonString(host) + "}";
        return result;
    }

    auto sorted = samples_ns;
    const double median_us = PercentileUs(sorted, 0.50);
    const double p95_us = PercentileUs(sorted, 0.95);
    const double max_us = static_cast<double>(sorted.back()) / 1000.0;

    result.available = true;
    result.primary_value = median_us;
    result.checksum = resolved;
    result.details = "Системный getaddrinfo() для " + host +
                     " (" + std::to_string(resolved) + "/" + std::to_string(attempts) + " успешно)";
    std::ostringstream m;
    m.imbue(std::locale::classic());
    m << std::setprecision(12)
      << "{\"targetHost\":" << detail::QuoteJsonString(host)
      << ",\"attempts\":" << attempts
      << ",\"resolvedCount\":" << resolved
      << ",\"medianLookupUs\":" << median_us
      << ",\"p95LookupUs\":" << p95_us
      << ",\"maxLookupUs\":" << max_us << '}';
    result.measurements_json = m.str();
    return result;
}

DiagnosticResult RunNetTcpLoopDiagnostic(const DiagnosticConfig& config) {
    const auto duration_ms = config.arg1 == 0U ? 300U : std::clamp<std::uint64_t>(config.arg1, 100U, 3000U);
    constexpr std::size_t kPingCount = 40U;
    constexpr std::size_t kChunkBytes = 64U * 1024U;

    DiagnosticResult result;
    result.probe_code = "NET_071_TCP_FLOW_AND_RTT";
    result.probe_name = "071/072. Поток TCP и RTT (loopback)";
    result.primary_metric = "singleFlowMbps";
    result.primary_unit = "Mbps";

    WsaScope wsa;
    if (!wsa.ok) {
        result.available = false;
        result.details = "Не удалось инициализировать Winsock2 для TCP loopback";
        result.measurements_json = "{\"available\":false,\"scope\":\"loopback\"}";
        return result;
    }

    std::uint16_t echo_port = 0U;
    std::uint16_t sink_port = 0U;
    SocketGuard echo_listener(BindLoopbackListener(echo_port));
    SocketGuard sink_listener(BindLoopbackListener(sink_port));
    if (echo_listener.fd == kInvalidSocket || sink_listener.fd == kInvalidSocket) {
        result.available = false;
        result.details = "Не удалось открыть локальный loopback TCP-сокет";
        result.measurements_json = "{\"available\":false,\"scope\":\"loopback\"}";
        return result;
    }

    std::atomic<bool> stop_flag{false};
    std::thread echo_thread([&]() {
        while (!stop_flag.load()) {
            fd_set rfds;
            FD_ZERO(&rfds);
            FD_SET(echo_listener.fd, &rfds);
            timeval tv{};
            tv.tv_sec = 0;
            tv.tv_usec = 50'000;
            if (select(
#if defined(_WIN32)
                    0,
#else
                    static_cast<int>(echo_listener.fd + 1),
#endif
                    &rfds, nullptr, nullptr, &tv) <= 0) {
                continue;
            }
            SocketGuard conn(accept(echo_listener.fd, nullptr, nullptr));
            if (conn.fd == kInvalidSocket) continue;
            (void)SetTcpNoDelay(conn.fd);
            char buf[64];
            while (RecvAll(conn.fd, buf, sizeof(buf))) {
                if (!SendAll(conn.fd, buf, sizeof(buf))) break;
            }
        }
    });

    std::atomic<std::uint64_t> sink_bytes{0U};
    std::thread sink_thread([&]() {
        std::vector<char> buf(kChunkBytes, 0);
        while (!stop_flag.load()) {
            fd_set rfds;
            FD_ZERO(&rfds);
            FD_SET(sink_listener.fd, &rfds);
            timeval tv{};
            tv.tv_sec = 0;
            tv.tv_usec = 50'000;
            if (select(
#if defined(_WIN32)
                    0,
#else
                    static_cast<int>(sink_listener.fd + 1),
#endif
                    &rfds, nullptr, nullptr, &tv) <= 0) {
                continue;
            }
            SocketGuard conn(accept(sink_listener.fd, nullptr, nullptr));
            if (conn.fd == kInvalidSocket) continue;
            for (;;) {
#if defined(_WIN32)
                const auto n = recv(conn.fd, buf.data(), static_cast<int>(buf.size()), 0);
#else
                const auto n = recv(conn.fd, buf.data(), buf.size(), 0);
#endif
                if (n <= 0) break;
                sink_bytes.fetch_add(static_cast<std::uint64_t>(n));
            }
        }
    });

    auto idle_samples = MeasureEchoPings(echo_port, kPingCount);

    std::uint64_t sent_bytes = 0U;
    std::uint64_t flow_elapsed_ns = 0U;
    std::thread load_thread([&]() {
        SocketGuard sender(ConnectLoopback(sink_port));
        if (sender.fd == kInvalidSocket) return;
        std::vector<char> payload(kChunkBytes, 0x33);
        const auto t0 = Clock::now();
        const auto deadline = t0 + std::chrono::milliseconds(duration_ms);
        while (Clock::now() < deadline) {
            if (!SendAll(sender.fd, payload.data(), payload.size())) break;
            sent_bytes += static_cast<std::uint64_t>(payload.size());
        }
        const auto t1 = Clock::now();
        flow_elapsed_ns = static_cast<std::uint64_t>(
            std::max<std::int64_t>(1, std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()));
    });

    auto loaded_samples = MeasureEchoPings(echo_port, kPingCount);
    load_thread.join();
    stop_flag.store(true);
    echo_thread.join();
    sink_thread.join();

    if (idle_samples.empty() || sent_bytes == 0U || flow_elapsed_ns == 0U) {
        result.available = false;
        result.details = "Не удалось завершить loopback TCP-замер";
        result.measurements_json = "{\"available\":false,\"scope\":\"loopback\"}";
        return result;
    }

    const double mbps = (static_cast<double>(sent_bytes) * 8.0 / 1e6) /
                        (static_cast<double>(flow_elapsed_ns) / 1e9);
    const double idle_p50_us = PercentileUs(idle_samples, 0.50);
    const double idle_p95_us = PercentileUs(idle_samples, 0.95);
    const double loaded_p50_us = loaded_samples.empty() ? 0.0 : PercentileUs(loaded_samples, 0.50);
    const double loaded_p95_us = loaded_samples.empty() ? 0.0 : PercentileUs(loaded_samples, 0.95);

    result.available = true;
    result.primary_value = mbps;
    result.checksum = sent_bytes + sink_bytes.load() + static_cast<std::uint64_t>(idle_samples.size());
    result.details = "Локальный TCP-стек ОС (scope=loopback, TCP_NODELAY); физическую сеть между ВМ не проверяет";
    std::ostringstream m;
    m.imbue(std::locale::classic());
    m << std::setprecision(12)
      << "{\"scope\":\"loopback\""
      << ",\"durationMs\":" << duration_ms
      << ",\"bytesSent\":" << sent_bytes
      << ",\"bytesReceived\":" << sink_bytes.load()
      << ",\"singleFlowMbps\":" << mbps
      << ",\"idleRttP50Us\":" << idle_p50_us
      << ",\"idleRttP95Us\":" << idle_p95_us
      << ",\"loadedRttP50Us\":" << loaded_p50_us
      << ",\"loadedRttP95Us\":" << loaded_p95_us << '}';
    result.measurements_json = m.str();
    return result;
}

} // namespace cpu_frequency
