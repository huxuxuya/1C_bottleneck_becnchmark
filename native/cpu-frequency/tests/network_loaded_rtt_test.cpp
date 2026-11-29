#include "cpu_frequency/network_loaded_rtt.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <iostream>
#include <mutex>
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
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace {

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
        if (WSAStartup(MAKEWORD(2, 2), &data) != 0) throw std::runtime_error("WSAStartup failed");
    }
    ~WinsockSession() { WSACleanup(); }
    WinsockSession(const WinsockSession&) = delete;
    WinsockSession& operator=(const WinsockSession&) = delete;
};
#endif

void CloseSocket(const SocketHandle socket) noexcept {
    if (socket == kInvalidSocket) return;
#if defined(_WIN32)
    closesocket(socket);
#else
    close(socket);
#endif
}

class SocketOwner {
public:
    explicit SocketOwner(const SocketHandle socket = kInvalidSocket) noexcept : socket_(socket) {}
    ~SocketOwner() { CloseSocket(socket_); }
    SocketOwner(const SocketOwner&) = delete;
    SocketOwner& operator=(const SocketOwner&) = delete;
    SocketHandle get() const noexcept { return socket_; }
    SocketHandle release() noexcept {
        const auto socket = socket_;
        socket_ = kInvalidSocket;
        return socket;
    }

private:
    SocketHandle socket_;
};

void Require(const bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

template <typename Function>
void RequireInvalidArgument(Function&& function, const std::string& message) {
    try {
        function();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error(message);
}

void ReceiveExact(const SocketHandle socket, char* data, const std::size_t size) {
    std::size_t received = 0;
    while (received < size) {
#if defined(_WIN32)
        const int count = recv(socket, data + received,
                               static_cast<int>(std::min<std::size_t>(size - received, 1U << 20U)), 0);
#else
        const auto count = recv(socket, data + received, size - received, 0);
#endif
        if (count > 0) {
            received += static_cast<std::size_t>(count);
        } else if (count == 0) {
            throw std::runtime_error("test endpoint observed premature client close");
        } else {
#if defined(_WIN32)
            const int error = WSAGetLastError();
            if (error == WSAEINTR) continue;
            throw std::runtime_error("test endpoint recv failed: " + std::to_string(error));
#else
            if (errno == EINTR) continue;
            throw std::runtime_error("test endpoint recv failed: " + std::string(std::strerror(errno)));
#endif
        }
    }
}

void SendExact(const SocketHandle socket, const char* data, const std::size_t size) {
    std::size_t sent = 0;
    while (sent < size) {
#if defined(_WIN32)
        const int count = send(socket, data + sent,
                               static_cast<int>(std::min<std::size_t>(size - sent, 1U << 20U)), 0);
#else
        const auto count = send(socket, data + sent, size - sent,
#if defined(MSG_NOSIGNAL)
                                MSG_NOSIGNAL
#else
                                0
#endif
        );
#endif
        if (count > 0) {
            sent += static_cast<std::size_t>(count);
        } else if (count == 0) {
            throw std::runtime_error("test endpoint send returned zero");
        } else {
#if defined(_WIN32)
            const int error = WSAGetLastError();
            if (error == WSAEINTR) continue;
            throw std::runtime_error("test endpoint send failed: " + std::to_string(error));
#else
            if (errno == EINTR) continue;
            throw std::runtime_error("test endpoint send failed: " + std::string(std::strerror(errno)));
#endif
        }
    }
}

void WriteUint64BigEndian(char* destination, const std::uint64_t value) noexcept {
    for (std::size_t index = 0; index < 8U; ++index) {
        const auto shift = static_cast<unsigned int>((7U - index) * 8U);
        destination[index] = static_cast<char>((value >> shift) & 0xffU);
    }
}

class LocalLoadedRttEndpoint {
public:
    explicit LocalLoadedRttEndpoint(const std::uint64_t maximum_load_bytes = 256ULL * 1024ULL * 1024ULL,
                                    const std::uint32_t read_delay_us = 0U,
                                    const std::uint32_t echo_delay_ms = 0U,
                                    const std::uint32_t expected_connections = 2U)
        : maximum_load_bytes_(maximum_load_bytes), read_delay_us_(read_delay_us),
          echo_delay_ms_(echo_delay_ms), expected_connections_(expected_connections) {
        SocketOwner listener(::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP));
        if (listener.get() == kInvalidSocket) throw std::runtime_error("could not create loopback listener");
        sockaddr_in address{};
        address.sin_family = AF_INET;
        address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        address.sin_port = 0;
        if (bind(listener.get(), reinterpret_cast<const sockaddr*>(&address),
                 static_cast<int>(sizeof(address))) != 0) {
            throw std::runtime_error("could not bind loopback listener");
        }
        if (listen(listener.get(), 4) != 0) throw std::runtime_error("could not listen on loopback socket");
        SocketLength address_length = static_cast<SocketLength>(sizeof(address));
        if (getsockname(listener.get(), reinterpret_cast<sockaddr*>(&address), &address_length) != 0) {
            throw std::runtime_error("could not read loopback port");
        }
        port_ = ntohs(address.sin_port);
        listener_ = listener.release();
        server_ = std::thread([this] { Serve(); });
    }

    ~LocalLoadedRttEndpoint() {
        CloseSocket(listener_);
        if (server_.joinable()) server_.join();
    }

    LocalLoadedRttEndpoint(const LocalLoadedRttEndpoint&) = delete;
    LocalLoadedRttEndpoint& operator=(const LocalLoadedRttEndpoint&) = delete;
    std::uint32_t port() const noexcept { return port_; }

    void JoinAndCheck() {
        if (server_.joinable()) server_.join();
        std::lock_guard<std::mutex> lock(error_mutex_);
        if (server_error_) std::rethrow_exception(server_error_);
    }

private:
    void ServeEcho(const SocketHandle client) {
        SocketOwner socket(client);
        while (true) {
            std::array<char, 8U> sequence{};
#if defined(_WIN32)
            const int first = recv(socket.get(), sequence.data(), static_cast<int>(sequence.size()), 0);
#else
            const auto first = recv(socket.get(), sequence.data(), sequence.size(), 0);
#endif
            if (first == 0) return;
            if (first < 0) {
#if defined(_WIN32)
                if (WSAGetLastError() == WSAEINTR) continue;
                throw std::runtime_error("echo recv failed");
#else
                if (errno == EINTR) continue;
                throw std::runtime_error("echo recv failed");
#endif
            }
            const auto received = static_cast<std::size_t>(first);
            if (received < sequence.size()) ReceiveExact(socket.get(), sequence.data() + received, sequence.size() - received);
            if (echo_delay_ms_ > 0U) {
                std::this_thread::sleep_for(std::chrono::milliseconds(echo_delay_ms_));
                char probe = 0;
#if defined(_WIN32)
                const int peer_state = recv(socket.get(), &probe, 1, MSG_PEEK);
#else
                const auto peer_state = recv(socket.get(), &probe, 1, MSG_PEEK);
#endif
                if (peer_state == 0) return;
                if (peer_state < 0) throw std::runtime_error("echo peer state check failed");
            }
            SendExact(socket.get(), sequence.data(), sequence.size());
        }
    }

    void ServeLoad(const SocketHandle client) {
        SocketOwner socket(client);
        std::array<char, 64U * 1024U> buffer{};
        std::uint64_t received = 0;
        while (true) {
#if defined(_WIN32)
            const int count = recv(socket.get(), buffer.data(), static_cast<int>(buffer.size()), 0);
#else
            const auto count = recv(socket.get(), buffer.data(), buffer.size(), 0);
#endif
            if (count == 0) break;
            if (count < 0) {
#if defined(_WIN32)
                if (WSAGetLastError() == WSAEINTR) continue;
                throw std::runtime_error("load recv failed");
#else
                if (errno == EINTR) continue;
                throw std::runtime_error("load recv failed");
#endif
            }
            received += static_cast<std::uint64_t>(count);
            if (received > maximum_load_bytes_) throw std::runtime_error("load exceeded test endpoint limit");
            if (read_delay_us_ > 0U) std::this_thread::sleep_for(std::chrono::microseconds(read_delay_us_));
        }
        std::array<char, 12U> acknowledgement{};
        std::memcpy(acknowledgement.data(), "LACK", 4U);
        WriteUint64BigEndian(acknowledgement.data() + 4U, received);
        SendExact(socket.get(), acknowledgement.data(), acknowledgement.size());
    }

    void ServeClient(const SocketHandle client) noexcept {
        SocketOwner socket(client);
        try {
            std::array<char, 4U> role{};
            ReceiveExact(socket.get(), role.data(), role.size());
            const auto handle = socket.release();
            if (std::memcmp(role.data(), "ECHO", 4U) == 0) ServeEcho(handle);
            else if (std::memcmp(role.data(), "LOAD", 4U) == 0) ServeLoad(handle);
            else {
                CloseSocket(handle);
                throw std::runtime_error("unknown test endpoint role");
            }
        } catch (...) {
            std::lock_guard<std::mutex> lock(error_mutex_);
            if (!server_error_) server_error_ = std::current_exception();
        }
    }

    void Serve() noexcept {
        std::vector<std::thread> clients;
        try {
            clients.reserve(2U);
            for (std::uint32_t index = 0; index < expected_connections_; ++index) {
                fd_set read_set;
                FD_ZERO(&read_set);
                FD_SET(listener_, &read_set);
                timeval timeout{};
                timeout.tv_sec = 10;
#if defined(_WIN32)
                const int ready = select(0, &read_set, nullptr, nullptr, &timeout);
#else
                const int ready = select(listener_ + 1, &read_set, nullptr, nullptr, &timeout);
#endif
                if (ready <= 0) throw std::runtime_error("timed out waiting for the 072 client connections");
                const SocketHandle client = accept(listener_, nullptr, nullptr);
                if (client == kInvalidSocket) throw std::runtime_error("test endpoint accept failed");
                clients.emplace_back([this, client] { ServeClient(client); });
            }
            for (auto& client : clients) {
                if (client.joinable()) client.join();
            }
        } catch (...) {
            for (auto& client : clients) {
                if (client.joinable()) client.join();
            }
            std::lock_guard<std::mutex> lock(error_mutex_);
            if (!server_error_) server_error_ = std::current_exception();
        }
    }

    SocketHandle listener_ = kInvalidSocket;
    std::uint32_t port_ = 0;
    std::uint64_t maximum_load_bytes_ = 0;
    std::uint32_t read_delay_us_ = 0;
    std::uint32_t echo_delay_ms_ = 0;
    std::uint32_t expected_connections_ = 0;
    std::thread server_;
    std::mutex error_mutex_;
    std::exception_ptr server_error_;
};

void TestInvalidArguments() {
    using cpu_frequency::MeasureLoadedRtt;
    cpu_frequency::LoadedRttConfig config{"localhost", 1U};
    RequireInvalidArgument([&] { auto invalid = config; invalid.hostname.clear(); (void)MeasureLoadedRtt(invalid); },
                           "empty hostname must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.port = 0U; (void)MeasureLoadedRtt(invalid); },
                           "zero port must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.port = 65'536U; (void)MeasureLoadedRtt(invalid); },
                           "port above 65535 must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.hostname = std::string("local\0host", 10U); (void)MeasureLoadedRtt(invalid); },
                           "embedded null bytes must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.baseline_samples = 0U; (void)MeasureLoadedRtt(invalid); },
                           "zero baseline samples must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.baseline_samples = 501U; (void)MeasureLoadedRtt(invalid); },
                           "oversized baseline sample count must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.loaded_duration_ms = 19U; (void)MeasureLoadedRtt(invalid); },
                           "too-short loaded duration must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.loaded_duration_ms = 30'001U; (void)MeasureLoadedRtt(invalid); },
                           "oversized loaded duration must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.max_load_bytes = 0U; (void)MeasureLoadedRtt(invalid); },
                           "zero load bytes must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.max_load_bytes = 256ULL * 1024ULL * 1024ULL + 1U; (void)MeasureLoadedRtt(invalid); },
                           "oversized load bytes must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.max_loaded_samples = 0U; (void)MeasureLoadedRtt(invalid); },
                           "zero loaded RTT sample count must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.max_loaded_samples = 10'001U; (void)MeasureLoadedRtt(invalid); },
                           "oversized loaded RTT sample count must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.timeout_ms = 0U; (void)MeasureLoadedRtt(invalid); },
                           "zero timeout must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.timeout_ms = 15'001U; (void)MeasureLoadedRtt(invalid); },
                           "oversized timeout must be rejected");
}

cpu_frequency::LoadedRttConfig LocalConfig(const LocalLoadedRttEndpoint& endpoint) {
    cpu_frequency::LoadedRttConfig config;
    config.hostname = "localhost";
    config.port = endpoint.port();
    config.baseline_samples = 6U;
    config.loaded_duration_ms = 250U;
    config.max_load_bytes = 256ULL * 1024ULL * 1024ULL;
    config.max_loaded_samples = 1'000U;
    config.timeout_ms = 2'000U;
    return config;
}

void TestLocalBaselineAndLoadedRtt() {
    LocalLoadedRttEndpoint endpoint(256ULL * 1024ULL * 1024ULL, 100U);
    const auto result = cpu_frequency::MeasureLoadedRtt(LocalConfig(endpoint));
    endpoint.JoinAndCheck();
    Require(result.baseline_complete, "baseline echo samples should complete");
    Require(result.baseline_sample_count == 6U, "baseline sample count is wrong");
    Require(result.baseline_median_rtt_ns > 0U && result.baseline_p95_rtt_ns > 0U,
            "baseline RTT percentiles should be populated");
    Require(result.loaded_sample_count > 0U, "at least one RTT should be sampled during the load stream");
    Require(result.loaded_median_rtt_ns > 0U && result.loaded_p95_rtt_ns > 0U,
            "loaded RTT percentiles should be populated");
    Require(result.load_bytes_sent > 0U, "background load should send bytes");
    Require(result.load_bytes_acknowledged == result.load_bytes_sent,
            "receiver acknowledgement should match background bytes");
    Require(result.loaded_complete, "the local loaded RTT phase should complete without errors");
    Require(result.errors.empty(), "the local loaded RTT phase should not report errors");

    const auto json = cpu_frequency::ToJson(result);
    Require(json.find("\"probeCode\":\"NET_LOADED_RTT\"") != std::string::npos,
            "probe code missing from JSON");
    Require(json.find("\"baselineMedianRttNs\":") != std::string::npos,
            "baseline median missing from JSON");
    Require(json.find("\"loadedP95RttNs\":") != std::string::npos,
            "loaded p95 missing from JSON");
    Require(json.find("\"loadBytesAcknowledged\":" + std::to_string(result.load_bytes_sent)) != std::string::npos,
            "acknowledged load byte count missing from JSON");
}

void TestLoadErrorIsReturned() {
    LocalLoadedRttEndpoint endpoint(1'024U);
    auto config = LocalConfig(endpoint);
    config.max_load_bytes = 128U * 1024U;
    const auto result = cpu_frequency::MeasureLoadedRtt(config);
    Require(result.baseline_complete, "baseline should complete before the load endpoint rejects payload");
    Require(!result.errors.empty(), "background load failure should be returned in the result");
    Require(!result.loaded_complete, "loaded phase should not report complete after receiver failure");
    const auto json = cpu_frequency::ToJson(result);
    Require(json.find("\"errorCount\":0") == std::string::npos,
            "JSON must expose background load errors");
    Require(json.find("\"errors\":[\"") != std::string::npos,
            "JSON must serialize background load error details");
}

void TestEchoTimeoutIsReturned() {
    LocalLoadedRttEndpoint endpoint(256ULL * 1024ULL * 1024ULL, 0U, 200U, 1U);
    auto config = LocalConfig(endpoint);
    config.baseline_samples = 1U;
    config.timeout_ms = 50U;
    const auto result = cpu_frequency::MeasureLoadedRtt(config);
    endpoint.JoinAndCheck();
    Require(!result.baseline_complete, "baseline should be incomplete when the echo endpoint times out");
    Require(!result.errors.empty(), "echo timeout should be returned in the result");
}

} // namespace

int main() {
    try {
#if defined(_WIN32)
        const WinsockSession winsock;
#endif
        TestInvalidArguments();
        TestLocalBaselineAndLoadedRtt();
        TestLoadErrorIsReturned();
        TestEchoTimeoutIsReturned();
        std::cout << "PASS: loaded RTT validation, localhost overlap, timeout, and error reporting\n";
        return EXIT_SUCCESS;
    } catch (const std::exception& error) {
        std::cerr << "FAIL: " << error.what() << '\n';
        return EXIT_FAILURE;
    }
}
