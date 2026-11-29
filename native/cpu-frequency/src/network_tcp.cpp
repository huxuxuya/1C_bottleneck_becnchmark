#include "cpu_frequency/network_tcp.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <exception>
#include <iomanip>
#include <locale>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <cerrno>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

constexpr std::uint64_t kBytesPerStreamLimit = 64ULL * 1024ULL * 1024ULL;
constexpr std::uint64_t kTotalBytesLimit = 256ULL * 1024ULL * 1024ULL;
constexpr std::uint32_t kMaximumStreams = 16U;
constexpr std::uint32_t kMinimumTimeoutMs = 1U;
constexpr std::uint32_t kMaximumTimeoutMs = 120'000U;
constexpr std::size_t kHeaderSize = 12U;
constexpr std::size_t kBufferSize = 64U * 1024U;

#if defined(_WIN32)
using SocketHandle = SOCKET;
constexpr SocketHandle kInvalidSocket = INVALID_SOCKET;
using SocketLength = int;
#else
using SocketHandle = int;
constexpr SocketHandle kInvalidSocket = -1;
using SocketLength = socklen_t;
#endif

#if defined(_WIN32)
class WinsockSession {
public:
    WinsockSession() {
        WSADATA data{};
        const int status = WSAStartup(MAKEWORD(2, 2), &data);
        if (status != 0) {
            throw std::runtime_error("WSAStartup failed with code " + std::to_string(status));
        }
    }

    ~WinsockSession() { WSACleanup(); }
    WinsockSession(const WinsockSession&) = delete;
    WinsockSession& operator=(const WinsockSession&) = delete;
};
#endif

class SocketOwner {
public:
    explicit SocketOwner(const SocketHandle socket = kInvalidSocket) noexcept : socket_(socket) {}
    ~SocketOwner() { Close(); }

    SocketOwner(const SocketOwner&) = delete;
    SocketOwner& operator=(const SocketOwner&) = delete;

    SocketOwner(SocketOwner&& other) noexcept : socket_(other.Release()) {}
    SocketOwner& operator=(SocketOwner&& other) noexcept {
        if (this != &other) {
            Close();
            socket_ = other.Release();
        }
        return *this;
    }

    SocketHandle get() const noexcept { return socket_; }
    explicit operator bool() const noexcept { return socket_ != kInvalidSocket; }

    SocketHandle Release() noexcept {
        const auto result = socket_;
        socket_ = kInvalidSocket;
        return result;
    }

    void Close() noexcept {
        if (socket_ == kInvalidSocket) return;
#if defined(_WIN32)
        closesocket(socket_);
#else
        close(socket_);
#endif
        socket_ = kInvalidSocket;
    }

private:
    SocketHandle socket_;
};

int LastSocketError() noexcept {
#if defined(_WIN32)
    return WSAGetLastError();
#else
    return errno;
#endif
}

bool IsInterrupted(const int error) noexcept {
#if defined(_WIN32)
    return error == WSAEINTR;
#else
    return error == EINTR;
#endif
}

bool IsWouldBlock(const int error) noexcept {
#if defined(_WIN32)
    return error == WSAEWOULDBLOCK || error == WSAEINPROGRESS || error == WSAEALREADY;
#else
    return error == EAGAIN || error == EWOULDBLOCK || error == EINPROGRESS || error == EALREADY;
#endif
}

std::string SocketErrorText(const int error) {
#if defined(_WIN32)
    return "socket error " + std::to_string(error);
#else
    return std::string(std::strerror(error));
#endif
}

std::string EscapeJson(const std::string& value) {
    std::ostringstream out;
    for (const char raw : value) {
        const auto character = static_cast<unsigned char>(raw);
        switch (character) {
        case '"': out << "\\\""; break;
        case '\\': out << "\\\\"; break;
        case '\b': out << "\\b"; break;
        case '\f': out << "\\f"; break;
        case '\n': out << "\\n"; break;
        case '\r': out << "\\r"; break;
        case '\t': out << "\\t"; break;
        default:
            if (character < 0x20U) {
                out << "\\u00" << std::hex << std::setw(2) << std::setfill('0')
                    << static_cast<unsigned int>(character) << std::dec;
            } else {
                out << static_cast<char>(character);
            }
        }
    }
    return out.str();
}

void ValidateConfig(const TcpThroughputConfig& config) {
    if (config.hostname.empty() || config.hostname.size() > 253U ||
        config.hostname.find('\0') != std::string::npos) {
        throw std::invalid_argument("hostname must contain 1..253 non-null ASCII characters");
    }
    for (const char raw_character : config.hostname) {
        const auto character = static_cast<unsigned char>(raw_character);
        const bool alpha = (character >= 'A' && character <= 'Z') ||
                           (character >= 'a' && character <= 'z');
        const bool digit = character >= '0' && character <= '9';
        const bool punctuation = character == '.' || character == '-' ||
                                character == ':' || character == '%';
        if (!alpha && !digit && !punctuation) {
            throw std::invalid_argument("hostname must use ASCII letters, digits, '.', '-', ':' or '%'");
        }
    }
    if (config.port == 0U || config.port > 65'535U) {
        throw std::invalid_argument("port must be in the range 1..65535");
    }
    if (config.bytes_per_stream == 0U || config.bytes_per_stream > kBytesPerStreamLimit) {
        throw std::invalid_argument("bytes_per_stream must be in the range 1..67108864");
    }
    if (config.streams == 0U || config.streams > kMaximumStreams) {
        throw std::invalid_argument("streams must be in the range 1..16");
    }
    if (config.bytes_per_stream > kTotalBytesLimit / config.streams) {
        throw std::invalid_argument("total payload must not exceed 268435456 bytes");
    }
    if (config.timeout_ms < kMinimumTimeoutMs || config.timeout_ms > kMaximumTimeoutMs) {
        throw std::invalid_argument("timeout_ms must be in the range 1..120000");
    }
}

class AddrInfoOwner {
public:
    explicit AddrInfoOwner(addrinfo* value) noexcept : value_(value) {}
    ~AddrInfoOwner() { if (value_ != nullptr) freeaddrinfo(value_); }
    AddrInfoOwner(const AddrInfoOwner&) = delete;
    AddrInfoOwner& operator=(const AddrInfoOwner&) = delete;
    addrinfo* get() const noexcept { return value_; }

private:
    addrinfo* value_;
};

struct EndpointAddress {
    sockaddr_storage address{};
    SocketLength length = 0;
    int family = AF_UNSPEC;
    int socket_type = SOCK_STREAM;
    int protocol = IPPROTO_TCP;
};

std::vector<EndpointAddress> ResolveEndpoint(const TcpThroughputConfig& config) {
    addrinfo hints{};
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;

    addrinfo* raw_addresses = nullptr;
    const auto port = std::to_string(config.port);
    const int status = getaddrinfo(config.hostname.c_str(), port.c_str(), &hints, &raw_addresses);
    AddrInfoOwner addresses(raw_addresses);
    if (status != 0) {
#if defined(_WIN32)
        const char* message = gai_strerrorA(status);
#else
        const char* message = gai_strerror(status);
#endif
        throw std::runtime_error("getaddrinfo failed for '" + config.hostname + "': " +
                                 (message == nullptr ? "unknown resolver error" : message));
    }

    std::vector<EndpointAddress> result;
    for (auto* entry = addresses.get(); entry != nullptr; entry = entry->ai_next) {
        if (entry->ai_addr == nullptr || entry->ai_addrlen <= 0 ||
            static_cast<std::size_t>(entry->ai_addrlen) > sizeof(sockaddr_storage)) {
            continue;
        }
        EndpointAddress address;
        std::memcpy(&address.address, entry->ai_addr, static_cast<std::size_t>(entry->ai_addrlen));
        address.length = static_cast<SocketLength>(entry->ai_addrlen);
        address.family = entry->ai_family;
        address.socket_type = entry->ai_socktype;
        address.protocol = entry->ai_protocol;
        result.push_back(address);
    }
    if (result.empty()) throw std::runtime_error("hostname resolved to no TCP addresses");
    return result;
}

void SetNonBlocking(const SocketHandle socket) {
#if defined(_WIN32)
    u_long enabled = 1;
    if (ioctlsocket(socket, FIONBIO, &enabled) != 0) {
        throw std::runtime_error("could not set nonblocking socket mode: " +
                                 SocketErrorText(LastSocketError()));
    }
#else
    const int flags = fcntl(socket, F_GETFL, 0);
    if (flags < 0 || fcntl(socket, F_SETFL, flags | O_NONBLOCK) < 0) {
        throw std::runtime_error("could not set nonblocking socket mode: " +
                                 SocketErrorText(LastSocketError()));
    }
#if defined(SO_NOSIGPIPE)
    const int enabled = 1;
    if (setsockopt(socket, SOL_SOCKET, SO_NOSIGPIPE, &enabled, sizeof(enabled)) < 0) {
        throw std::runtime_error("could not disable SIGPIPE on socket: " +
                                 SocketErrorText(LastSocketError()));
    }
#endif
#endif
}

enum class WaitDirection { Read, Write };

void WaitForSocket(const SocketHandle socket,
                   const WaitDirection direction,
                   const Clock::time_point deadline,
                   const std::atomic<bool>& cancelled) {
    while (true) {
        if (cancelled.load(std::memory_order_relaxed)) {
            throw std::runtime_error("TCP transfer cancelled after another stream failed");
        }
        const auto now = Clock::now();
        if (now >= deadline) throw std::runtime_error("TCP transfer timed out");
        const auto remaining = std::chrono::duration_cast<std::chrono::microseconds>(deadline - now);
        timeval timeout{};
        timeout.tv_sec = static_cast<decltype(timeout.tv_sec)>(remaining.count() / 1'000'000);
        timeout.tv_usec = static_cast<decltype(timeout.tv_usec)>(remaining.count() % 1'000'000);

        fd_set read_set;
        fd_set write_set;
        FD_ZERO(&read_set);
        FD_ZERO(&write_set);
        if (direction == WaitDirection::Read) FD_SET(socket, &read_set);
        else FD_SET(socket, &write_set);
#if defined(_WIN32)
        const int ready = select(0, &read_set, &write_set, nullptr, &timeout);
#else
        const int ready = select(socket + 1, &read_set, &write_set, nullptr, &timeout);
#endif
        if (ready > 0) return;
        if (ready == 0) throw std::runtime_error("TCP transfer timed out");
        const int error = LastSocketError();
        if (IsInterrupted(error)) continue;
        throw std::runtime_error("select failed: " + SocketErrorText(error));
    }
}

SocketOwner Connect(const std::vector<EndpointAddress>& addresses,
                    const TcpThroughputConfig& config,
                    const std::atomic<bool>& cancelled) {
    const auto deadline = Clock::now() + std::chrono::milliseconds(config.timeout_ms);
    int last_error = 0;
    for (const auto& address : addresses) {
        if (cancelled.load(std::memory_order_relaxed)) {
            throw std::runtime_error("TCP transfer cancelled after another stream failed");
        }
        SocketOwner socket(::socket(address.family, address.socket_type, address.protocol));
        if (!socket) {
            last_error = LastSocketError();
            continue;
        }
        try {
            SetNonBlocking(socket.get());
        } catch (...) {
            throw;
        }

        const int status = ::connect(socket.get(), reinterpret_cast<const sockaddr*>(&address.address),
                                     address.length);
        if (status == 0) return socket;
        last_error = LastSocketError();
        if (!IsWouldBlock(last_error)) continue;
        WaitForSocket(socket.get(), WaitDirection::Write, deadline, cancelled);

        int connect_error = 0;
        SocketLength error_length = static_cast<SocketLength>(sizeof(connect_error));
        if (getsockopt(socket.get(), SOL_SOCKET, SO_ERROR,
                       reinterpret_cast<char*>(&connect_error), &error_length) != 0) {
            throw std::runtime_error("getsockopt(SO_ERROR) failed: " +
                                     SocketErrorText(LastSocketError()));
        }
        if (connect_error == 0) return socket;
        last_error = connect_error;
    }
    if (Clock::now() >= deadline) throw std::runtime_error("TCP connect timed out");
    throw std::runtime_error("TCP connect failed: " + SocketErrorText(last_error));
}

void SendExact(const SocketHandle socket,
               const char* data,
               const std::size_t size,
               const Clock::time_point deadline,
               const std::atomic<bool>& cancelled) {
    std::size_t sent = 0;
    while (sent < size) {
        WaitForSocket(socket, WaitDirection::Write, deadline, cancelled);
        const auto remaining = size - sent;
#if defined(_WIN32)
        const int chunk = static_cast<int>(std::min<std::size_t>(remaining, 1U << 20U));
        const int written = send(socket, data + sent, chunk, 0);
#else
        const auto written = send(socket, data + sent, remaining,
#if defined(MSG_NOSIGNAL)
                                  MSG_NOSIGNAL
#else
                                  0
#endif
        );
#endif
        if (written > 0) {
            sent += static_cast<std::size_t>(written);
            continue;
        }
        if (written == 0) throw std::runtime_error("TCP peer closed while sending");
        const int error = LastSocketError();
        if (IsInterrupted(error) || IsWouldBlock(error)) continue;
        throw std::runtime_error("send failed: " + SocketErrorText(error));
    }
}

void ReceiveExact(const SocketHandle socket,
                  char* data,
                  const std::size_t size,
                  const Clock::time_point deadline,
                  const std::atomic<bool>& cancelled) {
    std::size_t received = 0;
    while (received < size) {
        WaitForSocket(socket, WaitDirection::Read, deadline, cancelled);
        const auto remaining = size - received;
#if defined(_WIN32)
        const int chunk = static_cast<int>(std::min<std::size_t>(remaining, 1U << 20U));
        const int count = recv(socket, data + received, chunk, 0);
#else
        const auto count = recv(socket, data + received, remaining, 0);
#endif
        if (count > 0) {
            received += static_cast<std::size_t>(count);
            continue;
        }
        if (count == 0) throw std::runtime_error("TCP peer closed before acknowledging the transfer");
        const int error = LastSocketError();
        if (IsInterrupted(error) || IsWouldBlock(error)) continue;
        throw std::runtime_error("recv failed: " + SocketErrorText(error));
    }
}

void WriteUint64BigEndian(char* destination, const std::uint64_t value) noexcept {
    for (std::size_t index = 0; index < 8U; ++index) {
        const auto shift = static_cast<unsigned int>((7U - index) * 8U);
        destination[index] = static_cast<char>((value >> shift) & 0xffU);
    }
}

std::uint64_t ReadUint64BigEndian(const char* source) noexcept {
    std::uint64_t value = 0;
    for (std::size_t index = 0; index < 8U; ++index) {
        value = (value << 8U) | static_cast<unsigned char>(source[index]);
    }
    return value;
}

struct TransferGate {
    std::mutex mutex;
    std::condition_variable condition;
    std::size_t ready_streams = 0;
    bool released = false;
    bool failed = false;
    Clock::time_point start{};
    Clock::time_point deadline{};
};

struct TransferState {
    std::atomic<bool> cancelled{false};
    TransferGate gate;
    std::mutex result_mutex;
    std::exception_ptr first_error;
    Clock::time_point latest_completion{};
};

void RecordFailure(TransferState& state, const std::exception_ptr error) noexcept {
    {
        std::lock_guard<std::mutex> lock(state.result_mutex);
        if (!state.first_error) state.first_error = error;
    }
    state.cancelled.store(true, std::memory_order_relaxed);
    {
        std::lock_guard<std::mutex> lock(state.gate.mutex);
        state.gate.failed = true;
        state.gate.released = true;
    }
    state.gate.condition.notify_all();
}

void RunStream(const std::vector<EndpointAddress>& addresses,
               const TcpThroughputConfig& config,
               TransferState& state) noexcept {
    try {
        auto socket = Connect(addresses, config, state.cancelled);
        const auto setup_deadline = Clock::now() + std::chrono::milliseconds(config.timeout_ms);
        std::array<char, kHeaderSize> header{};
        std::memcpy(header.data(), "TCP1", 4U);
        WriteUint64BigEndian(header.data() + 4U, config.bytes_per_stream);
        SendExact(socket.get(), header.data(), header.size(), setup_deadline, state.cancelled);

        Clock::time_point transfer_deadline{};
        {
            std::unique_lock<std::mutex> lock(state.gate.mutex);
            if (state.gate.failed) return;
            ++state.gate.ready_streams;
            if (state.gate.ready_streams == config.streams) {
                state.gate.start = Clock::now();
                state.gate.deadline = state.gate.start + std::chrono::milliseconds(config.timeout_ms);
                state.gate.released = true;
                state.gate.condition.notify_all();
            } else {
                state.gate.condition.wait(lock, [&state] {
                    return state.gate.released || state.gate.failed;
                });
            }
            if (state.gate.failed) return;
            transfer_deadline = state.gate.deadline;
        }

        std::array<char, kBufferSize> payload{};
        payload.fill(static_cast<char>(0x5a));
        std::uint64_t remaining = config.bytes_per_stream;
        while (remaining > 0U) {
            const auto chunk = static_cast<std::size_t>(
                std::min<std::uint64_t>(remaining, static_cast<std::uint64_t>(payload.size())));
            SendExact(socket.get(), payload.data(), chunk, transfer_deadline, state.cancelled);
            remaining -= static_cast<std::uint64_t>(chunk);
        }

        std::array<char, kHeaderSize> acknowledgement{};
        ReceiveExact(socket.get(), acknowledgement.data(), acknowledgement.size(),
                     transfer_deadline, state.cancelled);
        if (std::memcmp(acknowledgement.data(), "ACK1", 4U) != 0 ||
            ReadUint64BigEndian(acknowledgement.data() + 4U) != config.bytes_per_stream) {
            throw std::runtime_error("TCP receiver acknowledgement did not match the payload");
        }
        const auto completed_at = Clock::now();
        std::lock_guard<std::mutex> lock(state.result_mutex);
        state.latest_completion = std::max(state.latest_completion, completed_at);
    } catch (...) {
        RecordFailure(state, std::current_exception());
    }
}

} // namespace

TcpThroughputResult MeasureTcpThroughput(const TcpThroughputConfig& config) {
    ValidateConfig(config);
#if defined(_WIN32)
    const WinsockSession winsock;
#endif
    const auto addresses = ResolveEndpoint(config);
    TransferState state;
    std::vector<std::thread> workers;
    workers.reserve(config.streams);
    try {
        for (std::uint32_t index = 0; index < config.streams; ++index) {
            workers.emplace_back([&addresses, &config, &state] {
                RunStream(addresses, config, state);
            });
        }
    } catch (...) {
        RecordFailure(state, std::current_exception());
    }
    for (auto& worker : workers) {
        if (worker.joinable()) worker.join();
    }

    {
        std::lock_guard<std::mutex> lock(state.result_mutex);
        if (state.first_error) std::rethrow_exception(state.first_error);
    }
    if (workers.size() != config.streams) {
        throw std::runtime_error("could not start all TCP stream workers");
    }

    Clock::time_point start;
    Clock::time_point finish;
    {
        std::lock_guard<std::mutex> lock(state.gate.mutex);
        if (!state.gate.released || state.gate.failed || state.gate.ready_streams != config.streams) {
            throw std::runtime_error("TCP streams did not reach the transfer barrier");
        }
        start = state.gate.start;
        finish = state.latest_completion;
    }
    const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(finish - start).count();
    if (elapsed <= 0) throw std::runtime_error("TCP transfer completed before the timer could measure it");

    TcpThroughputResult result;
    result.hostname = config.hostname;
    result.port = config.port;
    result.bytes_per_stream = config.bytes_per_stream;
    result.streams = config.streams;
    result.timeout_ms = config.timeout_ms;
    result.payload_bytes = config.bytes_per_stream * config.streams;
    result.elapsed_ns = static_cast<std::uint64_t>(elapsed);
    result.bytes_per_second = static_cast<double>(result.payload_bytes) * 1'000'000'000.0 /
                              static_cast<double>(result.elapsed_ns);
    result.mebibytes_per_second = result.bytes_per_second / (1024.0 * 1024.0);
    return result;
}

std::string ToJson(const TcpThroughputResult& result) {
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(12)
        << "{\"schemaVersion\":1"
        << ",\"probeCode\":\"NET_TCP_FLOW_LIMIT\""
        << ",\"hostname\":\"" << EscapeJson(result.hostname) << '"'
        << ",\"port\":" << result.port
        << ",\"streams\":" << result.streams
        << ",\"bytesPerStream\":" << result.bytes_per_stream
        << ",\"payloadBytes\":" << result.payload_bytes
        << ",\"acknowledgedBytes\":" << result.payload_bytes
        << ",\"completedStreams\":" << result.streams
        << ",\"elapsedNs\":" << result.elapsed_ns
        << ",\"throughputBytesPerSecond\":" << result.bytes_per_second
        << ",\"throughputMiBPerSecond\":" << result.mebibytes_per_second
        << ",\"timeoutMs\":" << result.timeout_ms
        << ",\"measuredPhase\":\"payload_send_and_receiver_ack\""
        << ",\"dnsIncluded\":false"
        << ",\"connectIncluded\":false"
        << ",\"interpretation\":\"functional TCP goodput to the configured receiver; loopback is not a network-link benchmark\"} ";
    auto json = out.str();
    if (!json.empty() && json.back() == ' ') json.pop_back();
    return json;
}

} // namespace cpu_frequency
