#include "cpu_frequency/network_tls.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iomanip>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <openssl/err.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#else
#include <arpa/inet.h>
#include <cerrno>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#if defined(__linux__)
#include <pthread.h>
#include <signal.h>
#endif
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

constexpr std::uint32_t kMaximumTimeoutMs = 120'000U;
constexpr std::size_t kMaximumResponseHeaderBytes = 64U * 1024U;

#if defined(_WIN32)
using SocketHandle = SOCKET;
using SocketLength = int;
constexpr SocketHandle kInvalidSocket = INVALID_SOCKET;
#else
using SocketHandle = int;
using SocketLength = socklen_t;
constexpr SocketHandle kInvalidSocket = -1;
#endif

std::uint64_t ElapsedNs(const Clock::time_point start) noexcept {
    const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
    return elapsed > 0 ? static_cast<std::uint64_t>(elapsed) : 0U;
}

std::string OpenSslError(const std::string& operation) {
    const auto code = ERR_get_error();
    if (code == 0U) return operation + " failed";
    std::array<char, 256U> buffer{};
    ERR_error_string_n(code, buffer.data(), buffer.size());
    return operation + " failed: " + buffer.data();
}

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
    explicit SocketOwner(const SocketHandle value = kInvalidSocket) noexcept : value_(value) {}
    ~SocketOwner() { Close(); }
    SocketOwner(const SocketOwner&) = delete;
    SocketOwner& operator=(const SocketOwner&) = delete;
    SocketOwner(SocketOwner&& other) noexcept : value_(other.Release()) {}
    SocketOwner& operator=(SocketOwner&& other) noexcept {
        if (this != &other) {
            Close();
            value_ = other.Release();
        }
        return *this;
    }
    SocketHandle get() const noexcept { return value_; }
    explicit operator bool() const noexcept { return value_ != kInvalidSocket; }
    SocketHandle Release() noexcept {
        const auto result = value_;
        value_ = kInvalidSocket;
        return result;
    }
    void Close() noexcept {
        if (value_ == kInvalidSocket) return;
#if defined(_WIN32)
        closesocket(value_);
#else
        close(value_);
#endif
        value_ = kInvalidSocket;
    }

private:
    SocketHandle value_;
};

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

using SslContextPtr = std::unique_ptr<SSL_CTX, decltype(&SSL_CTX_free)>;
using SslPtr = std::unique_ptr<SSL, decltype(&SSL_free)>;
using SslSessionPtr = std::unique_ptr<SSL_SESSION, decltype(&SSL_SESSION_free)>;

#if defined(__linux__)
class SigpipeBlocker {
public:
    SigpipeBlocker() {
        sigemptyset(&blocked_);
        sigaddset(&blocked_, SIGPIPE);
        if (pthread_sigmask(SIG_BLOCK, &blocked_, &previous_) != 0) {
            throw std::runtime_error("could not block SIGPIPE for TLS socket I/O");
        }
        sigset_t pending{};
        if (sigpending(&pending) != 0) {
            pthread_sigmask(SIG_SETMASK, &previous_, nullptr);
            throw std::runtime_error("could not inspect pending signals before TLS socket I/O");
        }
        had_pending_sigpipe_ = sigismember(&pending, SIGPIPE) == 1;
    }

    ~SigpipeBlocker() {
        if (!had_pending_sigpipe_) {
            timespec no_wait{};
            while (sigtimedwait(&blocked_, nullptr, &no_wait) >= 0) {}
        }
        pthread_sigmask(SIG_SETMASK, &previous_, nullptr);
    }

    SigpipeBlocker(const SigpipeBlocker&) = delete;
    SigpipeBlocker& operator=(const SigpipeBlocker&) = delete;

private:
    sigset_t blocked_{};
    sigset_t previous_{};
    bool had_pending_sigpipe_ = false;
};
#endif

struct EndpointAddress {
    sockaddr_storage value{};
    SocketLength length = 0;
    int family = AF_UNSPEC;
    int socket_type = SOCK_STREAM;
    int protocol = IPPROTO_TCP;
};

std::vector<EndpointAddress> Resolve(const TlsSetupConfig& config, std::uint64_t& elapsed_ns) {
    addrinfo hints{};
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;

    addrinfo* raw = nullptr;
    const auto port_text = std::to_string(config.port);
    const auto start = Clock::now();
    const int status = getaddrinfo(config.hostname.c_str(), port_text.c_str(), &hints, &raw);
    elapsed_ns = ElapsedNs(start);
    AddrInfoOwner addresses(raw);
    if (status != 0) {
#if defined(_WIN32)
        const char* detail = gai_strerrorA(status);
#else
        const char* detail = gai_strerror(status);
#endif
        throw std::runtime_error("getaddrinfo failed: " + std::string(detail == nullptr ? "unknown resolver error" : detail));
    }

    std::vector<EndpointAddress> result;
    for (auto* entry = addresses.get(); entry != nullptr; entry = entry->ai_next) {
        if (entry->ai_addr == nullptr || entry->ai_addrlen <= 0 ||
            static_cast<std::size_t>(entry->ai_addrlen) > sizeof(sockaddr_storage)) continue;
        EndpointAddress address;
        std::memcpy(&address.value, entry->ai_addr, static_cast<std::size_t>(entry->ai_addrlen));
        address.length = static_cast<SocketLength>(entry->ai_addrlen);
        address.family = entry->ai_family;
        address.socket_type = entry->ai_socktype;
        address.protocol = entry->ai_protocol;
        result.push_back(address);
    }
    if (result.empty()) throw std::runtime_error("DNS returned no usable TCP addresses");
    return result;
}

void SetSocketTimeouts(const SocketHandle socket, const std::uint32_t timeout_ms) {
#if defined(_WIN32)
    const DWORD timeout = static_cast<DWORD>(timeout_ms);
    if (setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO,
                   reinterpret_cast<const char*>(&timeout), static_cast<int>(sizeof(timeout))) != 0 ||
        setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO,
                   reinterpret_cast<const char*>(&timeout), static_cast<int>(sizeof(timeout))) != 0) {
        throw std::runtime_error("could not configure socket I/O timeout");
    }
#else
    timeval timeout{};
    timeout.tv_sec = static_cast<time_t>(timeout_ms / 1000U);
    timeout.tv_usec = static_cast<suseconds_t>((timeout_ms % 1000U) * 1000U);
    if (setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO, &timeout, static_cast<socklen_t>(sizeof(timeout))) != 0 ||
        setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO, &timeout, static_cast<socklen_t>(sizeof(timeout))) != 0) {
        throw std::runtime_error("could not configure socket I/O timeout: " + std::string(std::strerror(errno)));
    }
#endif
}

SocketOwner Connect(const std::vector<EndpointAddress>& addresses,
                    const std::uint32_t timeout_ms,
                    std::uint64_t& connect_ns) {
    const auto start = Clock::now();
    std::string last_error = "no address accepted a TCP connection";
    for (const auto& address : addresses) {
        SocketOwner socket(::socket(address.family, address.socket_type, address.protocol));
        if (!socket) {
#if defined(_WIN32)
            last_error = "socket creation failed with code " + std::to_string(WSAGetLastError());
#else
            last_error = "socket creation failed: " + std::string(std::strerror(errno));
#endif
            continue;
        }
#if defined(SO_NOSIGPIPE)
        const int no_sigpipe = 1;
        if (setsockopt(socket.get(), SOL_SOCKET, SO_NOSIGPIPE, &no_sigpipe,
                       static_cast<SocketLength>(sizeof(no_sigpipe))) != 0) {
            last_error = "could not disable SIGPIPE on TLS socket";
            continue;
        }
#endif

        SetSocketTimeouts(socket.get(), timeout_ms);
#if defined(_WIN32)
        u_long nonblocking = 1UL;
        if (ioctlsocket(socket.get(), FIONBIO, &nonblocking) != 0) {
            last_error = "could not enable nonblocking connect";
            continue;
        }
        const int connect_status = ::connect(socket.get(), reinterpret_cast<const sockaddr*>(&address.value), address.length);
        if (connect_status != 0 && WSAGetLastError() != WSAEWOULDBLOCK &&
            WSAGetLastError() != WSAEINPROGRESS) {
            last_error = "TCP connect failed with code " + std::to_string(WSAGetLastError());
            continue;
        }
#else
        const int old_flags = fcntl(socket.get(), F_GETFL, 0);
        if (old_flags < 0 || fcntl(socket.get(), F_SETFL, old_flags | O_NONBLOCK) != 0) {
            last_error = "could not enable nonblocking connect: " + std::string(std::strerror(errno));
            continue;
        }
        const int connect_status = ::connect(socket.get(), reinterpret_cast<const sockaddr*>(&address.value), address.length);
        if (connect_status != 0 && errno != EINPROGRESS && errno != EWOULDBLOCK) {
            last_error = "TCP connect failed: " + std::string(std::strerror(errno));
            continue;
        }
#endif
        if (connect_status != 0) {
            fd_set writable;
            FD_ZERO(&writable);
            FD_SET(socket.get(), &writable);
            timeval timeout{};
            timeout.tv_sec = static_cast<long>(timeout_ms / 1000U);
            timeout.tv_usec = static_cast<decltype(timeout.tv_usec)>((timeout_ms % 1000U) * 1000U);
#if defined(_WIN32)
            const int ready = select(0, nullptr, &writable, nullptr, &timeout);
#else
            const int ready = select(socket.get() + 1, nullptr, &writable, nullptr, &timeout);
#endif
            if (ready <= 0) {
                last_error = ready == 0 ? "TCP connect timed out" : "select failed during TCP connect";
                continue;
            }
            int socket_error = 0;
#if defined(_WIN32)
            int error_length = static_cast<int>(sizeof(socket_error));
            if (getsockopt(socket.get(), SOL_SOCKET, SO_ERROR,
                           reinterpret_cast<char*>(&socket_error), &error_length) != 0) {
                socket_error = WSAGetLastError();
            }
            nonblocking = 0UL;
            ioctlsocket(socket.get(), FIONBIO, &nonblocking);
#else
            SocketLength error_length = static_cast<SocketLength>(sizeof(socket_error));
            if (getsockopt(socket.get(), SOL_SOCKET, SO_ERROR, &socket_error, &error_length) != 0) {
                socket_error = errno;
            }
            fcntl(socket.get(), F_SETFL, old_flags);
#endif
            if (socket_error != 0) {
#if defined(_WIN32)
                last_error = "TCP connect failed with code " + std::to_string(socket_error);
#else
                last_error = "TCP connect failed: " + std::string(std::strerror(socket_error));
#endif
                continue;
            }
        } else {
#if defined(_WIN32)
            nonblocking = 0UL;
            ioctlsocket(socket.get(), FIONBIO, &nonblocking);
#else
            fcntl(socket.get(), F_SETFL, old_flags);
#endif
        }
        connect_ns = ElapsedNs(start);
        return socket;
    }
    connect_ns = ElapsedNs(start);
    throw std::runtime_error(last_error);
}

bool IsIpAddress(const std::string& hostname) noexcept {
    in_addr ipv4{};
    in6_addr ipv6{};
    return inet_pton(AF_INET, hostname.c_str(), &ipv4) == 1 ||
           inet_pton(AF_INET6, hostname.c_str(), &ipv6) == 1;
}

SslContextPtr CreateContext(const TlsSetupConfig& config) {
    SslContextPtr context(SSL_CTX_new(TLS_client_method()), SSL_CTX_free);
    if (!context) throw std::runtime_error(OpenSslError("SSL_CTX_new"));
    SSL_CTX_set_verify(context.get(), SSL_VERIFY_PEER, nullptr);
    SSL_CTX_set_session_cache_mode(context.get(), SSL_SESS_CACHE_CLIENT);
    if (SSL_CTX_set_default_verify_paths(context.get()) != 1) {
        if (config.ca_file.empty()) throw std::runtime_error(OpenSslError("loading system CA paths"));
        ERR_clear_error();
    }
    if (!config.ca_file.empty() && SSL_CTX_load_verify_locations(context.get(), config.ca_file.c_str(), nullptr) != 1) {
        throw std::runtime_error(OpenSslError("loading configured CA file"));
    }
    return context;
}

SslPtr CreateSsl(SSL_CTX* context, const SocketHandle socket, const std::string& hostname) {
    SslPtr ssl(SSL_new(context), SSL_free);
    if (!ssl) throw std::runtime_error(OpenSslError("SSL_new"));
#if defined(_WIN32)
    if (SSL_set_fd(ssl.get(), static_cast<int>(socket)) != 1) {
#else
    if (SSL_set_fd(ssl.get(), socket) != 1) {
#endif
        throw std::runtime_error(OpenSslError("SSL_set_fd"));
    }
    auto* verify_parameters = SSL_get0_param(ssl.get());
    if (IsIpAddress(hostname)) {
        if (X509_VERIFY_PARAM_set1_ip_asc(verify_parameters, hostname.c_str()) != 1) {
            throw std::runtime_error(OpenSslError("configuring IP certificate verification"));
        }
    } else {
        if (SSL_set_tlsext_host_name(ssl.get(), hostname.c_str()) != 1 ||
            X509_VERIFY_PARAM_set1_host(verify_parameters, hostname.c_str(), 0U) != 1) {
            throw std::runtime_error(OpenSslError("configuring TLS SNI and hostname verification"));
        }
    }
    constexpr std::array<unsigned char, 9U> kHttp11Alpn{{8U, 'h', 't', 't', 'p', '/', '1', '.', '1'}};
    if (SSL_set_alpn_protos(ssl.get(), kHttp11Alpn.data(), static_cast<unsigned int>(kHttp11Alpn.size())) != 0) {
        throw std::runtime_error(OpenSslError("configuring HTTP/1.1 ALPN"));
    }
    return ssl;
}

std::string HostHeader(const std::string& hostname, const std::uint32_t port) {
    const bool ipv6 = hostname.find(':') != std::string::npos && hostname.front() != '[';
    std::string host = ipv6 ? "[" + hostname + "]" : hostname;
    host += ":" + std::to_string(port);
    return host;
}

void WriteAll(SSL* ssl, const std::string& data) {
    std::size_t sent = 0;
    while (sent < data.size()) {
        std::size_t written = 0;
        const int status = SSL_write_ex(ssl, data.data() + sent, data.size() - sent, &written);
        if (status != 1 || written == 0U) throw std::runtime_error(OpenSslError("writing HTTPS request"));
        sent += written;
    }
}

void ReadMore(SSL* ssl, std::string& destination, const std::size_t requested) {
    std::array<char, 4096U> buffer{};
    const auto count = std::min(requested, buffer.size());
    std::size_t received = 0;
    const int status = SSL_read_ex(ssl, buffer.data(), count, &received);
    if (status != 1 || received == 0U) throw std::runtime_error(OpenSslError("reading HTTPS response"));
    destination.append(buffer.data(), received);
    if (destination.size() > kMaximumResponseHeaderBytes) {
        throw std::runtime_error("HTTP response headers exceeded 65536 bytes");
    }
}

struct HttpResponseHead {
    std::uint32_t status = 0;
    bool keep_alive = true;
};

HttpResponseHead ReadHeadAfterFirstByte(SSL* ssl, std::string response) {
    while (response.find("\r\n\r\n") == std::string::npos) {
        ReadMore(ssl, response, 4096U);
    }
    const auto first_line_end = response.find("\r\n");
    if (first_line_end == std::string::npos || response.compare(0U, 5U, "HTTP/") != 0) {
        throw std::runtime_error("server returned an invalid HTTP response status line");
    }
    const auto first_space = response.find(' ');
    if (first_space == std::string::npos || first_space + 4U > first_line_end) {
        throw std::runtime_error("server returned an invalid HTTP status code");
    }
    std::uint32_t code = 0;
    for (std::size_t index = first_space + 1U; index < first_space + 4U; ++index) {
        const auto character = static_cast<unsigned char>(response[index]);
        if (!std::isdigit(character)) throw std::runtime_error("server returned an invalid HTTP status code");
        code = code * 10U + static_cast<std::uint32_t>(character - static_cast<unsigned char>('0'));
    }

    bool keep_alive = response.compare(0U, 8U, "HTTP/1.0") != 0;
    auto cursor = first_line_end + 2U;
    while (cursor < response.size()) {
        const auto line_end = response.find("\r\n", cursor);
        if (line_end == std::string::npos || line_end == cursor) break;
        std::string line = response.substr(cursor, line_end - cursor);
        std::transform(line.begin(), line.end(), line.begin(), [](const unsigned char value) {
            return static_cast<char>(std::tolower(value));
        });
        constexpr char kConnectionHeader[] = "connection:";
        if (line.compare(0U, sizeof(kConnectionHeader) - 1U, kConnectionHeader) == 0) {
            const auto value_start = line.find_first_not_of(" \t", sizeof(kConnectionHeader) - 1U);
            const auto value = value_start == std::string::npos ? std::string{} : line.substr(value_start);
            if (value.find("close") != std::string::npos) keep_alive = false;
            if (value.find("keep-alive") != std::string::npos) keep_alive = true;
        }
        cursor = line_end + 2U;
    }
    return {code, keep_alive};
}

HttpResponseHead RequestAndMeasureFirstByte(SSL* ssl,
                                            const TlsSetupConfig& config,
                                            std::uint64_t& first_byte_ns) {
    const std::string request = "HEAD " + config.request_target + " HTTP/1.1\r\nHost: " +
        HostHeader(config.hostname, config.port) + "\r\nUser-Agent: CpuFrequencyProbe/0.8\r\n" +
        "Accept: */*\r\nConnection: keep-alive\r\n\r\n";
    WriteAll(ssl, request);

    char first_byte = 0;
    std::size_t received = 0;
    const auto start = Clock::now();
    const int status = SSL_read_ex(ssl, &first_byte, 1U, &received);
    first_byte_ns = ElapsedNs(start);
    if (status != 1 || received != 1U) throw std::runtime_error(OpenSslError("waiting for first HTTP response byte"));
    return ReadHeadAfterFirstByte(ssl, std::string(1U, first_byte));
}

void CheckPeerCertificate(SSL* ssl) {
    if (SSL_get_verify_result(ssl) != X509_V_OK) {
        throw std::runtime_error("TLS peer certificate validation failed");
    }
}

TlsSetupResult Run(const TlsSetupConfig& config) {
#if defined(_WIN32)
    WinsockSession winsock;
#endif
    TlsSetupResult result;
    result.hostname = config.hostname;
    result.port = config.port;
    result.request_target = config.request_target;

    std::uint64_t dns_ns = 0;
    const auto addresses = Resolve(config, dns_ns);
    result.dns_resolution_ns = dns_ns;
    const auto context = CreateContext(config);

    // First connection: no offered session. It also provides an HTTP keep-alive
    // connection and, when the server supports it, a reusable TLS session.
    std::uint64_t connect_ns = 0;
    auto first_socket = Connect(addresses, config.timeout_ms, connect_ns);
    result.fresh.tcp_connect_ns = connect_ns;
    SetSocketTimeouts(first_socket.get(), config.timeout_ms);
    auto first_ssl = CreateSsl(context.get(), first_socket.get(), config.hostname);
    auto start = Clock::now();
    if (SSL_connect(first_ssl.get()) != 1) throw std::runtime_error(OpenSslError("TLS handshake"));
    result.fresh.tls_handshake_ns = ElapsedNs(start);
    CheckPeerCertificate(first_ssl.get());
    result.certificate_verified = true;
    result.fresh.tls_version = SSL_get_version(first_ssl.get());
    result.fresh.tls_session_reused = SSL_session_reused(first_ssl.get()) == 1;
    const auto fresh_response = RequestAndMeasureFirstByte(
        first_ssl.get(), config, result.fresh.time_to_first_response_byte_ns);
    result.fresh.http_status = fresh_response.status;

    SslSessionPtr session(SSL_get1_session(first_ssl.get()), SSL_SESSION_free);
    if (session && SSL_SESSION_is_resumable(session.get()) == 1) result.session_available = true;

    // Reuse the live TLS socket for a second HEAD request. This has no new TCP
    // or TLS handshake; the only timed interval is request-to-first-byte.
    if (fresh_response.keep_alive) {
        result.open_connection.connection_reused = true;
        result.open_connection.tls_version = SSL_get_version(first_ssl.get());
        const auto reused_response = RequestAndMeasureFirstByte(
            first_ssl.get(), config, result.open_connection.time_to_first_response_byte_ns);
        result.open_connection.http_status = reused_response.status;
        if (!reused_response.keep_alive) {
            result.open_connection.available = false;
            result.open_connection.unavailable_reason = "server closed the connection after the reused request";
        }
    } else {
        result.open_connection.available = false;
        result.open_connection.unavailable_reason = "server response disabled HTTP keep-alive";
    }

    // Send close_notify before freeing SSL. OpenSSL may otherwise invalidate
    // the session object that is about to be offered on the next connection.
    (void)SSL_shutdown(first_ssl.get());
    first_ssl.reset();
    first_socket.Close();

    if (!result.session_available) {
        result.resumed_candidate.available = false;
        result.resumed_candidate.unavailable_reason = "server did not provide a resumable TLS session";
        return result;
    }

    std::uint64_t resumed_connect_ns = 0;
    auto resumed_socket = Connect(addresses, config.timeout_ms, resumed_connect_ns);
    result.resumed_candidate.tcp_connect_ns = resumed_connect_ns;
    SetSocketTimeouts(resumed_socket.get(), config.timeout_ms);
    auto resumed_ssl = CreateSsl(context.get(), resumed_socket.get(), config.hostname);
    if (SSL_set_session(resumed_ssl.get(), session.get()) != 1) {
        throw std::runtime_error(OpenSslError("offering TLS session for resumption"));
    }
    result.resumed_candidate.session_resumption_attempted = true;
    start = Clock::now();
    if (SSL_connect(resumed_ssl.get()) != 1) throw std::runtime_error(OpenSslError("TLS resumption handshake"));
    result.resumed_candidate.tls_handshake_ns = ElapsedNs(start);
    CheckPeerCertificate(resumed_ssl.get());
    result.resumed_candidate.tls_session_reused = SSL_session_reused(resumed_ssl.get()) == 1;
    result.resumed_candidate.tls_version = SSL_get_version(resumed_ssl.get());
    const auto resumed_response = RequestAndMeasureFirstByte(
        resumed_ssl.get(), config, result.resumed_candidate.time_to_first_response_byte_ns);
    result.resumed_candidate.http_status = resumed_response.status;
    if (!resumed_response.keep_alive) {
        // Reuse is only measured on the first connection; a close response here
        // does not invalidate the independent new-connection samples.
    }
    return result;
}

std::string JsonEscape(const std::string& text) {
    std::ostringstream out;
    for (const char raw : text) {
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

void ValidateConfig(const TlsSetupConfig& config) {
    if (config.hostname.empty() || config.hostname.size() > 253U ||
        config.hostname.find('\0') != std::string::npos || config.hostname.find_first_of("\r\n /\\") != std::string::npos) {
        throw std::invalid_argument("hostname must be 1..253 ASCII DNS/IP characters");
    }
    for (const char raw : config.hostname) {
        const auto character = static_cast<unsigned char>(raw);
        const bool alpha = (character >= 'A' && character <= 'Z') || (character >= 'a' && character <= 'z');
        const bool digit = character >= '0' && character <= '9';
        if (!alpha && !digit && character != '.' && character != '-' && character != ':' && character != '%') {
            throw std::invalid_argument("hostname must use ASCII letters, digits, '.', '-', ':' or '%'; use punycode");
        }
    }
    if (config.port == 0U || config.port > 65'535U) throw std::invalid_argument("port must be in the range 1..65535");
    if (config.request_target.empty() || config.request_target.front() != '/' ||
        config.request_target.size() > 8'192U || config.request_target.find_first_of("\r\n #") != std::string::npos) {
        throw std::invalid_argument("request_target must be an absolute path without spaces or line breaks");
    }
    if (config.timeout_ms == 0U || config.timeout_ms > kMaximumTimeoutMs) {
        throw std::invalid_argument("timeout_ms must be in the range 1..120000");
    }
    if (config.ca_file.find('\0') != std::string::npos) throw std::invalid_argument("ca_file must not contain NUL");
}

} // namespace

TlsSetupResult MeasureTlsSetup(const TlsSetupConfig& config) {
    ValidateConfig(config);
    OPENSSL_init_ssl(0U, nullptr);
    ERR_clear_error();
#if defined(__linux__)
    SigpipeBlocker sigpipe_blocker;
#endif
    return Run(config);
}

std::string ToJson(const TlsSetupResult& result) {
    const auto emit_sample = [](std::ostringstream& out, const TlsConnectionSample& sample) {
        if (!sample.available) {
            out << "null";
            return;
        }
        out << "{\"connection_reused\":" << (sample.connection_reused ? "true" : "false")
            << ",\"session_resumption_attempted\":" << (sample.session_resumption_attempted ? "true" : "false")
            << ",\"tls_session_reused\":" << (sample.tls_session_reused ? "true" : "false")
            << ",\"tls_version\":\"" << JsonEscape(sample.tls_version) << "\""
            << ",\"tcp_connect_ns\":";
        if (sample.connection_reused) out << "null";
        else out << sample.tcp_connect_ns;
        out << ",\"tls_handshake_ns\":";
        if (sample.connection_reused) out << "null";
        else out << sample.tls_handshake_ns;
        out << ",\"time_to_first_response_byte_ns\":" << sample.time_to_first_response_byte_ns
            << ",\"http_status\":" << sample.http_status << "}";
    };

    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << "{\"schemaVersion\":1,\"probeId\":\"NET_TLS_SETUP\",\"hostname\":\""
        << JsonEscape(result.hostname) << "\",\"port\":" << result.port
        << ",\"request_target\":\"" << JsonEscape(result.request_target)
        << "\",\"dns_resolution_ns\":" << result.dns_resolution_ns
        << ",\"certificate_verified\":" << (result.certificate_verified ? "true" : "false")
        << ",\"tls_session_available\":" << (result.session_available ? "true" : "false")
        << ",\"fresh_connection\":";
    emit_sample(out, result.fresh);
    out << ",\"open_connection\":";
    emit_sample(out, result.open_connection);
    if (!result.open_connection.available && !result.open_connection.unavailable_reason.empty()) {
        out << ",\"open_connection_unavailable_reason\":\""
            << JsonEscape(result.open_connection.unavailable_reason) << "\"";
    }
    out << ",\"resumed_candidate\":";
    emit_sample(out, result.resumed_candidate);
    if (!result.resumed_candidate.available && !result.resumed_candidate.unavailable_reason.empty()) {
        out << ",\"resumed_candidate_unavailable_reason\":\""
            << JsonEscape(result.resumed_candidate.unavailable_reason) << "\"";
    }
    out << "}";
    return out.str();
}

} // namespace cpu_frequency
