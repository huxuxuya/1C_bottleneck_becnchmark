#include "cpu_frequency/network_loaded_rtt.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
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

constexpr std::uint64_t kMaximumLoadBytes = 256ULL * 1024ULL * 1024ULL;
constexpr std::uint32_t kMaximumBaselineSamples = 500U;
constexpr std::uint32_t kMaximumLoadedDurationMs = 30'000U;
constexpr std::uint32_t kMaximumLoadedSamples = 10'000U;
constexpr std::uint32_t kMaximumTimeoutMs = 15'000U;
constexpr std::size_t kEchoFrameSize = 8U;
constexpr std::size_t kLoadBufferSize = 64U * 1024U;
constexpr std::size_t kMaximumErrors = 16U;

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
        if (status != 0) throw std::runtime_error("WSAStartup failed with code " + std::to_string(status));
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
    void Close() noexcept {
        if (socket_ == kInvalidSocket) return;
#if defined(_WIN32)
        closesocket(socket_);
#else
        close(socket_);
#endif
        socket_ = kInvalidSocket;
    }
    SocketHandle Release() noexcept {
        const auto socket = socket_;
        socket_ = kInvalidSocket;
        return socket;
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
    return std::strerror(error);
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

void ValidateConfig(const LoadedRttConfig& config) {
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
    if (config.baseline_samples == 0U || config.baseline_samples > kMaximumBaselineSamples) {
        throw std::invalid_argument("baseline_samples must be in the range 1..500");
    }
    if (config.loaded_duration_ms < 20U || config.loaded_duration_ms > kMaximumLoadedDurationMs) {
        throw std::invalid_argument("loaded_duration_ms must be in the range 20..30000");
    }
    if (config.max_load_bytes == 0U || config.max_load_bytes > kMaximumLoadBytes) {
        throw std::invalid_argument("max_load_bytes must be in the range 1..268435456");
    }
    if (config.max_loaded_samples == 0U || config.max_loaded_samples > kMaximumLoadedSamples) {
        throw std::invalid_argument("max_loaded_samples must be in the range 1..10000");
    }
    if (config.timeout_ms == 0U || config.timeout_ms > kMaximumTimeoutMs) {
        throw std::invalid_argument("timeout_ms must be in the range 1..15000");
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

std::vector<EndpointAddress> ResolveEndpoint(const LoadedRttConfig& config) {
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
            static_cast<std::size_t>(entry->ai_addrlen) > sizeof(sockaddr_storage)) continue;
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
        throw std::runtime_error("could not set nonblocking socket mode: " + SocketErrorText(LastSocketError()));
    }
#else
    const int flags = fcntl(socket, F_GETFL, 0);
    if (flags < 0 || fcntl(socket, F_SETFL, flags | O_NONBLOCK) < 0) {
        throw std::runtime_error("could not set nonblocking socket mode: " + SocketErrorText(LastSocketError()));
    }
#if defined(SO_NOSIGPIPE)
    const int enabled = 1;
    if (setsockopt(socket, SOL_SOCKET, SO_NOSIGPIPE, &enabled, sizeof(enabled)) < 0) {
        throw std::runtime_error("could not disable SIGPIPE on socket: " + SocketErrorText(LastSocketError()));
    }
#endif
#endif
}

enum class WaitDirection { Read, Write };

bool WaitForSocket(const SocketHandle socket,
                   const WaitDirection direction,
                   const Clock::time_point deadline) {
    while (true) {
        const auto now = Clock::now();
        if (now >= deadline) return false;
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
        if (ready > 0) return true;
        if (ready == 0) return false;
        const int error = LastSocketError();
        if (IsInterrupted(error)) continue;
        throw std::runtime_error("select failed: " + SocketErrorText(error));
    }
}

SocketOwner Connect(const std::vector<EndpointAddress>& addresses,
                    const LoadedRttConfig& config) {
    const auto deadline = Clock::now() + std::chrono::milliseconds(config.timeout_ms);
    int last_error = 0;
    for (const auto& address : addresses) {
        SocketOwner socket(::socket(address.family, address.socket_type, address.protocol));
        if (!socket) {
            last_error = LastSocketError();
            continue;
        }
        SetNonBlocking(socket.get());
        const int status = ::connect(socket.get(), reinterpret_cast<const sockaddr*>(&address.address), address.length);
        if (status == 0) return socket;
        last_error = LastSocketError();
        if (!IsWouldBlock(last_error)) continue;
        if (!WaitForSocket(socket.get(), WaitDirection::Write, deadline)) {
            throw std::runtime_error("TCP connect timed out");
        }
        int connect_error = 0;
        SocketLength error_length = static_cast<SocketLength>(sizeof(connect_error));
        if (getsockopt(socket.get(), SOL_SOCKET, SO_ERROR,
                       reinterpret_cast<char*>(&connect_error), &error_length) != 0) {
            throw std::runtime_error("getsockopt(SO_ERROR) failed: " + SocketErrorText(LastSocketError()));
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
               const Clock::time_point deadline) {
    std::size_t sent = 0;
    while (sent < size) {
        if (!WaitForSocket(socket, WaitDirection::Write, deadline)) {
            throw std::runtime_error("TCP send timed out");
        }
#if defined(_WIN32)
        const int amount = static_cast<int>(std::min<std::size_t>(size - sent, 1U << 20U));
        const int written = send(socket, data + sent, amount, 0);
#else
        const auto written = send(socket, data + sent, size - sent,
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
                  const Clock::time_point deadline) {
    std::size_t received = 0;
    while (received < size) {
        if (!WaitForSocket(socket, WaitDirection::Read, deadline)) {
            throw std::runtime_error("TCP receive timed out");
        }
#if defined(_WIN32)
        const int amount = static_cast<int>(std::min<std::size_t>(size - received, 1U << 20U));
        const int count = recv(socket, data + received, amount, 0);
#else
        const auto count = recv(socket, data + received, size - received, 0);
#endif
        if (count > 0) {
            received += static_cast<std::size_t>(count);
            continue;
        }
        if (count == 0) throw std::runtime_error("TCP peer closed before the response was complete");
        const int error = LastSocketError();
        if (IsInterrupted(error) || IsWouldBlock(error)) continue;
        throw std::runtime_error("recv failed: " + SocketErrorText(error));
    }
}

void ShutdownWrite(const SocketHandle socket) {
#if defined(_WIN32)
    if (shutdown(socket, SD_SEND) != 0) {
#else
    if (shutdown(socket, SHUT_WR) != 0) {
#endif
        throw std::runtime_error("TCP write shutdown failed: " + SocketErrorText(LastSocketError()));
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

std::uint64_t EchoOnce(const SocketHandle socket,
                       const std::uint64_t sequence,
                       const std::uint32_t timeout_ms) {
    std::array<char, kEchoFrameSize> request{};
    WriteUint64BigEndian(request.data(), sequence);
    const auto start = Clock::now();
    const auto deadline = start + std::chrono::milliseconds(timeout_ms);
    SendExact(socket, request.data(), request.size(), deadline);
    std::array<char, kEchoFrameSize> response{};
    ReceiveExact(socket, response.data(), response.size(), deadline);
    if (ReadUint64BigEndian(response.data()) != sequence) {
        throw std::runtime_error("echo endpoint returned an unexpected sequence number");
    }
    const auto finish = Clock::now();
    const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(finish - start).count();
    return elapsed > 0 ? static_cast<std::uint64_t>(elapsed) : 1U;
}

std::pair<std::uint64_t, std::uint64_t> Summarize(std::vector<std::uint64_t> samples) {
    if (samples.empty()) return {0U, 0U};
    std::sort(samples.begin(), samples.end());
    std::uint64_t median = 0;
    const auto middle = samples.size() / 2U;
    if (samples.size() % 2U == 0U) {
        median = samples[middle - 1U] + (samples[middle] - samples[middle - 1U]) / 2U;
    } else {
        median = samples[middle];
    }
    const auto p95_index = static_cast<std::size_t>(std::ceil(0.95 * static_cast<double>(samples.size()))) - 1U;
    return {median, samples[std::min(p95_index, samples.size() - 1U)]};
}

std::string ExceptionText(const std::exception_ptr error) {
    if (!error) return {};
    try {
        std::rethrow_exception(error);
    } catch (const std::exception& exception) {
        return exception.what();
    } catch (...) {
        return "unknown error";
    }
}

void AddError(LoadedRttResult& result, const std::string& phase, const std::string& message) {
    if (result.errors.size() < kMaximumErrors) result.errors.push_back(phase + ": " + message);
}

struct StartGate {
    std::mutex mutex;
    std::condition_variable condition;
    bool released = false;
    Clock::time_point deadline{};
};

struct LoadState {
    std::atomic<bool> payload_active{false};
    std::atomic<bool> finished{false};
    std::uint64_t bytes_sent = 0;
    std::uint64_t bytes_acknowledged = 0;
    bool complete = false;
    std::string error;
};

void RunLoad(SocketOwner socket,
             const LoadedRttConfig& config,
             StartGate& gate,
             LoadState& state) noexcept {
    std::uint64_t sent_total = 0;
    try {
        Clock::time_point deadline;
        {
            std::unique_lock<std::mutex> lock(gate.mutex);
            gate.condition.wait(lock, [&gate] { return gate.released; });
            deadline = gate.deadline;
        }
        {
            std::lock_guard<std::mutex> lock(gate.mutex);
            state.payload_active.store(true, std::memory_order_release);
        }
        gate.condition.notify_all();

        std::array<char, kLoadBufferSize> payload{};
        payload.fill(static_cast<char>(0xa5));
        while (sent_total < config.max_load_bytes && Clock::now() < deadline) {
            if (!WaitForSocket(socket.get(), WaitDirection::Write, deadline)) break;
            const auto remaining = config.max_load_bytes - sent_total;
            const auto chunk = static_cast<std::size_t>(std::min<std::uint64_t>(
                remaining, static_cast<std::uint64_t>(payload.size())));
#if defined(_WIN32)
            const int amount = static_cast<int>(chunk);
            const int sent = send(socket.get(), payload.data(), amount, 0);
#else
            const auto sent = send(socket.get(), payload.data(), chunk,
#if defined(MSG_NOSIGNAL)
                                   MSG_NOSIGNAL
#else
                                   0
#endif
            );
#endif
            if (sent > 0) {
                sent_total += static_cast<std::uint64_t>(sent);
                state.bytes_sent = sent_total;
                continue;
            }
            if (sent == 0) throw std::runtime_error("load endpoint closed while receiving background data");
            const int error = LastSocketError();
            if (IsInterrupted(error) || IsWouldBlock(error)) continue;
            throw std::runtime_error("background send failed: " + SocketErrorText(error));
        }

        {
            std::lock_guard<std::mutex> lock(gate.mutex);
            state.payload_active.store(false, std::memory_order_release);
        }
        gate.condition.notify_all();
        ShutdownWrite(socket.get());
        const auto acknowledgement_deadline = Clock::now() + std::chrono::milliseconds(config.timeout_ms);
        std::array<char, 12U> acknowledgement{};
        ReceiveExact(socket.get(), acknowledgement.data(), acknowledgement.size(), acknowledgement_deadline);
        if (std::memcmp(acknowledgement.data(), "LACK", 4U) != 0) {
            throw std::runtime_error("load endpoint returned an invalid acknowledgement header");
        }
        const auto acknowledged = ReadUint64BigEndian(acknowledgement.data() + 4U);
        state.bytes_acknowledged = acknowledged;
        if (acknowledged != sent_total) {
            throw std::runtime_error("load endpoint byte count did not match the client transfer");
        }
        state.complete = true;
        {
            std::lock_guard<std::mutex> lock(gate.mutex);
            state.finished.store(true, std::memory_order_release);
        }
        gate.condition.notify_all();
    } catch (...) {
        state.bytes_sent = sent_total;
        {
            std::lock_guard<std::mutex> lock(gate.mutex);
            state.payload_active.store(false, std::memory_order_release);
            state.finished.store(true, std::memory_order_release);
        }
        state.error = ExceptionText(std::current_exception());
        gate.condition.notify_all();
    }
}

void RunMeasurement(const LoadedRttConfig& config, LoadedRttResult& result) {
#if defined(_WIN32)
    const WinsockSession winsock;
#endif
    const auto addresses = ResolveEndpoint(config);
    auto echo_socket = Connect(addresses, config);
    const auto setup_deadline = Clock::now() + std::chrono::milliseconds(config.timeout_ms);
    SendExact(echo_socket.get(), "ECHO", 4U, setup_deadline);
    (void)EchoOnce(echo_socket.get(), 0U, config.timeout_ms); // connection warmup

    std::vector<std::uint64_t> baseline_samples;
    baseline_samples.reserve(config.baseline_samples);
    for (std::uint32_t index = 0; index < config.baseline_samples; ++index) {
        try {
            baseline_samples.push_back(EchoOnce(echo_socket.get(),
                                                static_cast<std::uint64_t>(index) + 1U,
                                                config.timeout_ms));
        } catch (const std::exception& error) {
            AddError(result, "baseline echo", error.what());
            echo_socket.Close();
            break;
        }
    }
    result.baseline_sample_count = static_cast<std::uint32_t>(baseline_samples.size());
    const auto baseline = Summarize(baseline_samples);
    result.baseline_median_rtt_ns = baseline.first;
    result.baseline_p95_rtt_ns = baseline.second;
    result.baseline_complete = baseline_samples.size() == config.baseline_samples;
    if (!result.baseline_complete) return;

    SocketOwner load_socket;
    try {
        load_socket = Connect(addresses, config);
        SetNonBlocking(load_socket.get());
        const auto load_setup_deadline = Clock::now() + std::chrono::milliseconds(config.timeout_ms);
        SendExact(load_socket.get(), "LOAD", 4U, load_setup_deadline);
    } catch (const std::exception& error) {
        AddError(result, "load setup", error.what());
        return;
    }

    StartGate gate;
    LoadState load_state;
    std::thread load_worker;
    try {
        load_worker = std::thread([socket = std::move(load_socket), &config, &gate, &load_state]() mutable {
            RunLoad(std::move(socket), config, gate, load_state);
        });
    } catch (const std::exception& error) {
        AddError(result, "load worker", error.what());
        return;
    }

    const auto phase_start = Clock::now();
    const auto phase_deadline = phase_start + std::chrono::milliseconds(config.loaded_duration_ms);
    {
        std::lock_guard<std::mutex> lock(gate.mutex);
        gate.deadline = phase_deadline;
        gate.released = true;
    }
    gate.condition.notify_all();

    {
        std::unique_lock<std::mutex> lock(gate.mutex);
        (void)gate.condition.wait_until(lock, phase_deadline, [&load_state] {
            return load_state.payload_active.load(std::memory_order_acquire) ||
                   load_state.finished.load(std::memory_order_acquire);
        });
    }

    std::vector<std::uint64_t> loaded_samples;
    loaded_samples.reserve(std::min<std::uint32_t>(config.max_loaded_samples, 1024U));
    std::uint64_t sequence = static_cast<std::uint64_t>(config.baseline_samples) + 1U;
    const auto loaded_errors_before = result.errors.size();
    while (Clock::now() < phase_deadline && loaded_samples.size() < config.max_loaded_samples &&
           load_state.payload_active.load(std::memory_order_acquire)) {
        try {
            loaded_samples.push_back(EchoOnce(echo_socket.get(), sequence++, config.timeout_ms));
        } catch (const std::exception& error) {
            AddError(result, "loaded echo", error.what());
            echo_socket.Close();
            break;
        }
    }
    const auto loaded_samples_finish = Clock::now();
    if (load_worker.joinable()) load_worker.join();

    const auto loaded_measurement_elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(
        loaded_samples_finish - phase_start).count();
    result.loaded_measurement_duration_ns = loaded_measurement_elapsed > 0
        ? static_cast<std::uint64_t>(loaded_measurement_elapsed)
        : 0U;
    result.loaded_sample_count = static_cast<std::uint32_t>(loaded_samples.size());
    const auto loaded = Summarize(loaded_samples);
    result.loaded_median_rtt_ns = loaded.first;
    result.loaded_p95_rtt_ns = loaded.second;
    result.load_bytes_sent = load_state.bytes_sent;
    result.load_bytes_acknowledged = load_state.bytes_acknowledged;
    if (!load_state.error.empty()) AddError(result, "background load", load_state.error);
    if (loaded_samples.empty() && result.errors.size() == loaded_errors_before) {
        AddError(result, "loaded echo", "no RTT sample overlapped with the active background payload");
    }
    result.loaded_complete = !loaded_samples.empty() && load_state.complete &&
                             result.errors.size() == loaded_errors_before;
}

} // namespace

LoadedRttResult MeasureLoadedRtt(const LoadedRttConfig& config) {
    ValidateConfig(config);
    LoadedRttResult result;
    result.hostname = config.hostname;
    result.port = config.port;
    result.baseline_samples_requested = config.baseline_samples;
    result.loaded_duration_ms = config.loaded_duration_ms;
    result.max_loaded_samples = config.max_loaded_samples;
    result.max_load_bytes = config.max_load_bytes;
    result.timeout_ms = config.timeout_ms;
    try {
        RunMeasurement(config, result);
    } catch (const std::exception& error) {
        AddError(result, "setup", error.what());
    } catch (...) {
        AddError(result, "setup", "unknown error");
    }
    return result;
}

std::string ToJson(const LoadedRttResult& result) {
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << "{\"schemaVersion\":1"
        << ",\"probeCode\":\"NET_LOADED_RTT\""
        << ",\"hostname\":\"" << EscapeJson(result.hostname) << '"'
        << ",\"port\":" << result.port
        << ",\"baselineSamplesRequested\":" << result.baseline_samples_requested
        << ",\"baselineSampleCount\":" << result.baseline_sample_count
        << ",\"baselineComplete\":" << (result.baseline_complete ? "true" : "false")
        << ",\"baselineMedianRttNs\":" << result.baseline_median_rtt_ns
        << ",\"baselineP95RttNs\":" << result.baseline_p95_rtt_ns
        << ",\"loadedDurationMs\":" << result.loaded_duration_ms
        << ",\"maxLoadedSamples\":" << result.max_loaded_samples
        << ",\"loadedSampleCount\":" << result.loaded_sample_count
        << ",\"loadedComplete\":" << (result.loaded_complete ? "true" : "false")
        << ",\"loadedMedianRttNs\":" << result.loaded_median_rtt_ns
        << ",\"loadedP95RttNs\":" << result.loaded_p95_rtt_ns
        << ",\"loadedMeasurementDurationNs\":" << result.loaded_measurement_duration_ns
        << ",\"maxLoadBytes\":" << result.max_load_bytes
        << ",\"loadBytesSent\":" << result.load_bytes_sent
        << ",\"loadBytesAcknowledged\":" << result.load_bytes_acknowledged
        << ",\"timeoutMs\":" << result.timeout_ms
        << ",\"errorCount\":" << result.errors.size()
        << ",\"errors\":[";
    for (std::size_t index = 0; index < result.errors.size(); ++index) {
        if (index != 0U) out << ',';
        out << '"' << EscapeJson(result.errors[index]) << '"';
    }
    out << "]"
        << ",\"interpretation\":\"TCP echo RTT before and during a bounded concurrent upload to the configured controlled endpoint\"} ";
    auto json = out.str();
    if (!json.empty() && json.back() == ' ') json.pop_back();
    return json;
}

} // namespace cpu_frequency
