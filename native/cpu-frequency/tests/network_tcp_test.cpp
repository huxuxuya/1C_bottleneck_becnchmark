#include "cpu_frequency/network_tcp.hpp"

#include <algorithm>
#include <array>
#include <atomic>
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
        if (WSAStartup(MAKEWORD(2, 2), &data) != 0) {
            throw std::runtime_error("WSAStartup failed");
        }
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
        const auto result = socket_;
        socket_ = kInvalidSocket;
        return result;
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
            throw std::runtime_error("receiver observed premature client close");
        } else {
#if defined(_WIN32)
            const int error = WSAGetLastError();
            if (error == WSAEINTR) continue;
            throw std::runtime_error("receiver recv failed: " + std::to_string(error));
#else
            if (errno == EINTR) continue;
            throw std::runtime_error("receiver recv failed: " + std::string(std::strerror(errno)));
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
            throw std::runtime_error("receiver send returned zero");
        } else {
#if defined(_WIN32)
            const int error = WSAGetLastError();
            if (error == WSAEINTR) continue;
            throw std::runtime_error("receiver send failed: " + std::to_string(error));
#else
            if (errno == EINTR) continue;
            throw std::runtime_error("receiver send failed: " + std::string(std::strerror(errno)));
#endif
        }
    }
}

std::uint64_t ReadUint64BigEndian(const char* source) noexcept {
    std::uint64_t value = 0;
    for (std::size_t index = 0; index < 8U; ++index) {
        value = (value << 8U) | static_cast<unsigned char>(source[index]);
    }
    return value;
}

void WriteUint64BigEndian(char* destination, const std::uint64_t value) noexcept {
    for (std::size_t index = 0; index < 8U; ++index) {
        const auto shift = static_cast<unsigned int>((7U - index) * 8U);
        destination[index] = static_cast<char>((value >> shift) & 0xffU);
    }
}

class LocalTcpReceiver {
public:
    explicit LocalTcpReceiver(const std::uint32_t expected_streams,
                              const std::uint32_t acknowledgement_delay_ms = 0U,
                              const bool corrupt_acknowledgement = false)
        : expected_streams_(expected_streams), acknowledgement_delay_ms_(acknowledgement_delay_ms),
          corrupt_acknowledgement_(corrupt_acknowledgement) {
        SocketOwner listener(::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP));
        if (listener.get() == kInvalidSocket) throw std::runtime_error("could not create test listener");

        sockaddr_in address{};
        address.sin_family = AF_INET;
        address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        address.sin_port = 0;
        if (bind(listener.get(), reinterpret_cast<const sockaddr*>(&address),
                 static_cast<int>(sizeof(address))) != 0) {
            throw std::runtime_error("could not bind test listener");
        }
        if (listen(listener.get(), static_cast<int>(expected_streams_)) != 0) {
            throw std::runtime_error("could not listen on test socket");
        }
        SocketLength address_length = static_cast<SocketLength>(sizeof(address));
        if (getsockname(listener.get(), reinterpret_cast<sockaddr*>(&address), &address_length) != 0) {
            throw std::runtime_error("could not read test listener port");
        }
        port_ = ntohs(address.sin_port);
        listener_ = listener.release();
        server_ = std::thread([this] { Serve(); });
    }

    ~LocalTcpReceiver() {
        CloseSocket(listener_);
        if (server_.joinable()) server_.join();
    }

    LocalTcpReceiver(const LocalTcpReceiver&) = delete;
    LocalTcpReceiver& operator=(const LocalTcpReceiver&) = delete;

    std::uint32_t port() const noexcept { return port_; }

    void JoinAndCheck() {
        if (server_.joinable()) server_.join();
        std::lock_guard<std::mutex> lock(error_mutex_);
        if (server_error_) std::rethrow_exception(server_error_);
    }

private:
    void ServeClient(const SocketHandle client) noexcept {
        SocketOwner socket(client);
        try {
            std::array<char, 12U> header{};
            ReceiveExact(socket.get(), header.data(), header.size());
            if (std::memcmp(header.data(), "TCP1", 4U) != 0) {
                throw std::runtime_error("client sent an invalid TCP1 header");
            }
            const auto payload_size = ReadUint64BigEndian(header.data() + 4U);
            std::array<char, 16U * 1024U> buffer{};
            std::uint64_t received = 0;
            while (received < payload_size) {
                const auto chunk = static_cast<std::size_t>(std::min<std::uint64_t>(
                    payload_size - received, static_cast<std::uint64_t>(buffer.size())));
                ReceiveExact(socket.get(), buffer.data(), chunk);
                for (std::size_t index = 0; index < chunk; ++index) {
                    if (static_cast<unsigned char>(buffer[index]) != 0x5aU) {
                        throw std::runtime_error("payload pattern was corrupted");
                    }
                }
                received += static_cast<std::uint64_t>(chunk);
            }
            if (acknowledgement_delay_ms_ > 0U) {
                std::this_thread::sleep_for(std::chrono::milliseconds(acknowledgement_delay_ms_));
                return;
            }
            std::array<char, 12U> acknowledgement{};
            std::memcpy(acknowledgement.data(), corrupt_acknowledgement_ ? "BAD1" : "ACK1", 4U);
            WriteUint64BigEndian(acknowledgement.data() + 4U, received);
            SendExact(socket.get(), acknowledgement.data(), acknowledgement.size());
        } catch (...) {
            std::lock_guard<std::mutex> lock(error_mutex_);
            if (!server_error_) server_error_ = std::current_exception();
        }
    }

    void Serve() noexcept {
        std::vector<std::thread> clients;
        try {
            clients.reserve(expected_streams_);
            for (std::uint32_t index = 0; index < expected_streams_; ++index) {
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
                if (ready <= 0) throw std::runtime_error("timed out waiting for test TCP client");
                const SocketHandle client = accept(listener_, nullptr, nullptr);
                if (client == kInvalidSocket) throw std::runtime_error("test receiver accept failed");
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
    std::uint32_t expected_streams_ = 0;
    std::uint32_t acknowledgement_delay_ms_ = 0;
    bool corrupt_acknowledgement_ = false;
    std::thread server_;
    std::mutex error_mutex_;
    std::exception_ptr server_error_;
};

void TestInvalidArguments() {
    using cpu_frequency::MeasureTcpThroughput;
    cpu_frequency::TcpThroughputConfig config{"localhost", 1U, 128U, 1U};
    RequireInvalidArgument([&] { auto invalid = config; invalid.hostname.clear(); (void)MeasureTcpThroughput(invalid); },
                           "empty hostname must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.port = 0U; (void)MeasureTcpThroughput(invalid); },
                           "zero port must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.port = 65'536U; (void)MeasureTcpThroughput(invalid); },
                           "port above 65535 must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.bytes_per_stream = 0U; (void)MeasureTcpThroughput(invalid); },
                           "zero bytes must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.bytes_per_stream = 64ULL * 1024ULL * 1024ULL + 1U; (void)MeasureTcpThroughput(invalid); },
                           "oversized stream payload must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.streams = 17U; (void)MeasureTcpThroughput(invalid); },
                           "more than 16 streams must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.bytes_per_stream = 32ULL * 1024ULL * 1024ULL; invalid.streams = 16U; (void)MeasureTcpThroughput(invalid); },
                           "aggregate payload above limit must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.timeout_ms = 0U; (void)MeasureTcpThroughput(invalid); },
                           "zero timeout must be rejected");
    RequireInvalidArgument([&] { auto invalid = config; invalid.hostname = std::string("local\0host", 10U); (void)MeasureTcpThroughput(invalid); },
                           "embedded null bytes must be rejected");
}

void TestLocalTransfer(const std::uint32_t streams, const std::uint64_t bytes_per_stream) {
    LocalTcpReceiver receiver(streams);
    cpu_frequency::TcpThroughputConfig config;
    config.hostname = "localhost";
    config.port = receiver.port();
    config.bytes_per_stream = bytes_per_stream;
    config.streams = streams;
    const auto result = cpu_frequency::MeasureTcpThroughput(config);
    receiver.JoinAndCheck();

    Require(result.hostname == "localhost", "hostname was not preserved");
    Require(result.port == receiver.port(), "port was not preserved");
    Require(result.streams == streams, "stream count was not preserved");
    Require(result.bytes_per_stream == bytes_per_stream, "per-stream byte count was not preserved");
    Require(result.payload_bytes == bytes_per_stream * streams, "aggregate payload byte count is wrong");
    Require(result.elapsed_ns > 0U, "elapsed time must be positive");
    Require(std::isfinite(result.bytes_per_second) && result.bytes_per_second > 0.0,
            "throughput must be finite and positive");
    Require(std::isfinite(result.mebibytes_per_second) && result.mebibytes_per_second > 0.0,
            "MiB/s throughput must be finite and positive");

    const auto json = cpu_frequency::ToJson(result);
    Require(json.find("\"probeCode\":\"NET_TCP_FLOW_LIMIT\"") != std::string::npos,
            "probe code missing from JSON");
    Require(json.find("\"completedStreams\":" + std::to_string(streams)) != std::string::npos,
            "completed stream count missing from JSON");
    Require(json.find("\"acknowledgedBytes\":" + std::to_string(result.payload_bytes)) != std::string::npos,
            "acknowledged byte count missing from JSON");
    Require(json.find("\"connectIncluded\":false") != std::string::npos,
            "JSON must disclose that connection setup is excluded");
}

void TestTransferTimeout() {
    LocalTcpReceiver receiver(1U, 250U);
    cpu_frequency::TcpThroughputConfig config;
    config.hostname = "127.0.0.1";
    config.port = receiver.port();
    config.bytes_per_stream = 64U * 1024U;
    config.streams = 1U;
    config.timeout_ms = 100U;
    try {
        (void)cpu_frequency::MeasureTcpThroughput(config);
    } catch (const std::runtime_error& error) {
        Require(std::string(error.what()).find("timed out") != std::string::npos,
                "timeout should report a timeout error");
        return;
    }
    throw std::runtime_error("delayed receiver acknowledgement should time out");
}

void TestReceiverError() {
    LocalTcpReceiver receiver(1U, 0U, true);
    cpu_frequency::TcpThroughputConfig config;
    config.hostname = "127.0.0.1";
    config.port = receiver.port();
    config.bytes_per_stream = 1024U;
    config.streams = 1U;
    try {
        (void)cpu_frequency::MeasureTcpThroughput(config);
    } catch (const std::runtime_error& error) {
        Require(std::string(error.what()).find("acknowledgement") != std::string::npos,
                "malformed receiver acknowledgement should be reported");
        receiver.JoinAndCheck();
        return;
    }
    throw std::runtime_error("malformed receiver acknowledgement should fail the transfer");
}

} // namespace

int main() {
    try {
#if defined(_WIN32)
        const WinsockSession winsock;
#endif
        TestInvalidArguments();
        TestLocalTransfer(1U, 256U * 1024U);
        TestLocalTransfer(4U, 128U * 1024U);
        TestTransferTimeout();
        TestReceiverError();
        std::cout << "PASS: TCP throughput validation, localhost transfers, timeout, and receiver error handling\n";
        return EXIT_SUCCESS;
    } catch (const std::exception& error) {
        std::cerr << "FAIL: " << error.what() << '\n';
        return EXIT_FAILURE;
    }
}
