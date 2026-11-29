#include "cpu_frequency/network_tls.hpp"

#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>

#include <array>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
using SocketHandle = SOCKET;
using SocketLength = int;
constexpr SocketHandle kInvalidSocket = INVALID_SOCKET;
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
using SocketHandle = int;
using SocketLength = socklen_t;
constexpr SocketHandle kInvalidSocket = -1;
#endif

namespace {

using KeyPtr = std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)>;
using X509Ptr = std::unique_ptr<X509, decltype(&X509_free)>;
using SslContextPtr = std::unique_ptr<SSL_CTX, decltype(&SSL_CTX_free)>;
using SslPtr = std::unique_ptr<SSL, decltype(&SSL_free)>;

void Require(const bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

void CloseSocket(const SocketHandle socket) noexcept {
    if (socket == kInvalidSocket) return;
#if defined(_WIN32)
    closesocket(socket);
#else
    close(socket);
#endif
}

std::string OpenSslError(const std::string& operation) {
    const auto code = ERR_get_error();
    if (code == 0U) return operation + " failed";
    std::array<char, 256U> buffer{};
    ERR_error_string_n(code, buffer.data(), buffer.size());
    return operation + " failed: " + buffer.data();
}

KeyPtr MakeKey() {
    EVP_PKEY_CTX* raw_context = EVP_PKEY_CTX_new_id(EVP_PKEY_RSA, nullptr);
    if (raw_context == nullptr) throw std::runtime_error(OpenSslError("EVP_PKEY_CTX_new_id"));
    std::unique_ptr<EVP_PKEY_CTX, decltype(&EVP_PKEY_CTX_free)> context(raw_context, EVP_PKEY_CTX_free);
    if (EVP_PKEY_keygen_init(context.get()) <= 0 || EVP_PKEY_CTX_set_rsa_keygen_bits(context.get(), 2048) <= 0) {
        throw std::runtime_error(OpenSslError("initializing test key generation"));
    }
    EVP_PKEY* key = nullptr;
    if (EVP_PKEY_keygen(context.get(), &key) <= 0 || key == nullptr) {
        throw std::runtime_error(OpenSslError("generating test key"));
    }
    return KeyPtr(key, EVP_PKEY_free);
}

void AddCertificateExtension(X509* certificate, const int nid, const char* value) {
    X509V3_CTX context{};
    X509V3_set_ctx(&context, certificate, certificate, nullptr, nullptr, 0);
    X509_EXTENSION* raw_extension = X509V3_EXT_conf_nid(nullptr, &context, nid, const_cast<char*>(value));
    if (raw_extension == nullptr) throw std::runtime_error(OpenSslError("creating test certificate extension"));
    std::unique_ptr<X509_EXTENSION, decltype(&X509_EXTENSION_free)> extension(raw_extension, X509_EXTENSION_free);
    if (X509_add_ext(certificate, extension.get(), -1) != 1) {
        throw std::runtime_error(OpenSslError("adding test certificate extension"));
    }
}

X509Ptr MakeCertificate(EVP_PKEY* key) {
    X509Ptr certificate(X509_new(), X509_free);
    if (!certificate) throw std::runtime_error(OpenSslError("X509_new"));
    if (X509_set_version(certificate.get(), 2L) != 1 || ASN1_INTEGER_set(X509_get_serialNumber(certificate.get()), 1L) != 1 ||
        X509_gmtime_adj(X509_getm_notBefore(certificate.get()), 0L) == nullptr ||
        X509_gmtime_adj(X509_getm_notAfter(certificate.get()), 24L * 60L * 60L) == nullptr ||
        X509_set_pubkey(certificate.get(), key) != 1) {
        throw std::runtime_error(OpenSslError("initializing test certificate"));
    }
    std::unique_ptr<X509_NAME, decltype(&X509_NAME_free)> subject(X509_NAME_new(), X509_NAME_free);
    if (!subject || X509_NAME_add_entry_by_txt(subject.get(), "CN", MBSTRING_ASC,
            reinterpret_cast<const unsigned char*>("127.0.0.1"), -1, -1, 0) != 1 ||
        X509_set_subject_name(certificate.get(), subject.get()) != 1 ||
        X509_set_issuer_name(certificate.get(), subject.get()) != 1) {
        throw std::runtime_error(OpenSslError("setting test certificate name"));
    }
    AddCertificateExtension(certificate.get(), NID_basic_constraints, "critical,CA:TRUE");
    AddCertificateExtension(certificate.get(), NID_key_usage, "critical,keyCertSign,digitalSignature,keyEncipherment");
    AddCertificateExtension(certificate.get(), NID_subject_alt_name, "IP:127.0.0.1");
    if (X509_sign(certificate.get(), key, EVP_sha256()) <= 0) {
        throw std::runtime_error(OpenSslError("signing test certificate"));
    }
    return certificate;
}

class LocalHttpsServer {
public:
    explicit LocalHttpsServer(const int expected_connections = 2,
                              const bool expect_client_verification_failure = false)
        : key_(MakeKey()), certificate_(MakeCertificate(key_.get())), context_(MakeContext(key_.get(), certificate_.get())) {
        expected_connections_ = expected_connections;
        expect_client_verification_failure_ = expect_client_verification_failure;
        listener_ = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        Require(listener_ != kInvalidSocket, "could not create local TLS listener");
        int reuse = 1;
#if defined(_WIN32)
        setsockopt(listener_, SOL_SOCKET, SO_REUSEADDR,
                   reinterpret_cast<const char*>(&reuse), static_cast<int>(sizeof(reuse)));
#else
        setsockopt(listener_, SOL_SOCKET, SO_REUSEADDR, &reuse, static_cast<socklen_t>(sizeof(reuse)));
#endif
        sockaddr_in address{};
        address.sin_family = AF_INET;
        address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        address.sin_port = 0;
        Require(bind(listener_, reinterpret_cast<const sockaddr*>(&address), static_cast<SocketLength>(sizeof(address))) == 0,
                "could not bind local TLS listener");
        Require(listen(listener_, 2) == 0, "could not listen on local TLS socket");
        SocketLength address_size = static_cast<SocketLength>(sizeof(address));
        Require(getsockname(listener_, reinterpret_cast<sockaddr*>(&address), &address_size) == 0,
                "could not read local TLS port");
        port_ = ntohs(address.sin_port);
        CreateCaFile();
        server_ = std::thread([this] { Serve(); });
    }

    ~LocalHttpsServer() {
        if (server_.joinable()) server_.join();
        CloseSocket(listener_);
        std::error_code ignored;
        std::filesystem::remove(ca_file_, ignored);
    }

    LocalHttpsServer(const LocalHttpsServer&) = delete;
    LocalHttpsServer& operator=(const LocalHttpsServer&) = delete;

    std::uint32_t port() const noexcept { return port_; }
    const std::string& ca_file() const noexcept { return ca_file_; }

    void JoinAndCheck() {
        if (server_.joinable()) server_.join();
        std::lock_guard<std::mutex> lock(error_mutex_);
        if (server_error_) std::rethrow_exception(server_error_);
    }

private:
    static SslContextPtr MakeContext(EVP_PKEY* key, X509* certificate) {
        SslContextPtr context(SSL_CTX_new(TLS_server_method()), SSL_CTX_free);
        if (!context) throw std::runtime_error(OpenSslError("SSL_CTX_new for test server"));
        if (SSL_CTX_set_max_proto_version(context.get(), TLS1_2_VERSION) != 1 ||
            SSL_CTX_use_certificate(context.get(), certificate) != 1 ||
            SSL_CTX_use_PrivateKey(context.get(), key) != 1 || SSL_CTX_check_private_key(context.get()) != 1) {
            throw std::runtime_error(OpenSslError("configuring local TLS server"));
        }
        SSL_CTX_set_session_cache_mode(context.get(), SSL_SESS_CACHE_SERVER);
        SSL_CTX_set_options(context.get(), SSL_OP_NO_TICKET);
        constexpr unsigned char kSessionIdContext[] = {'0', '7', '6', '-', 't', 'e', 's', 't'};
        if (SSL_CTX_set_session_id_context(context.get(), kSessionIdContext,
                static_cast<unsigned int>(sizeof(kSessionIdContext))) != 1) {
            throw std::runtime_error(OpenSslError("setting test TLS session context"));
        }
        return context;
    }

    void CreateCaFile() {
        const auto stamp = std::chrono::high_resolution_clock::now().time_since_epoch().count();
        ca_file_ = (std::filesystem::temp_directory_path() /
                    ("cpu_frequency_076_ca_" + std::to_string(stamp) + ".pem")).string();
        std::ofstream output(ca_file_, std::ios::binary);
        Require(static_cast<bool>(output), "could not create temporary CA file");
        BIO* raw_bio = BIO_new(BIO_s_mem());
        if (raw_bio == nullptr) throw std::runtime_error(OpenSslError("BIO_new"));
        std::unique_ptr<BIO, decltype(&BIO_free)> bio(raw_bio, BIO_free);
        if (PEM_write_bio_X509(bio.get(), certificate_.get()) != 1) {
            throw std::runtime_error(OpenSslError("writing test CA certificate"));
        }
        char* memory = nullptr;
        const auto length = BIO_get_mem_data(bio.get(), &memory);
        Require(length > 0 && memory != nullptr, "could not read temporary CA certificate");
        output.write(memory, static_cast<std::streamsize>(length));
        output.close();
        Require(static_cast<bool>(output), "could not finish temporary CA file");
    }

    static std::string ReadRequest(SSL* ssl) {
        std::string request;
        std::array<char, 1024U> buffer{};
        while (request.find("\r\n\r\n") == std::string::npos) {
            std::size_t received = 0;
            const int status = SSL_read_ex(ssl, buffer.data(), buffer.size(), &received);
            if (status != 1 || received == 0U) throw std::runtime_error(OpenSslError("reading local HTTP request"));
            request.append(buffer.data(), received);
            if (request.size() > 16U * 1024U) throw std::runtime_error("test request headers too large");
        }
        Require(request.compare(0U, 5U, "HEAD ") == 0, "probe did not issue an HTTP HEAD request");
        return request;
    }

    static void SendResponse(SSL* ssl) {
        constexpr char response[] = "HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: keep-alive\r\n\r\n";
        std::size_t sent = 0;
        while (sent < sizeof(response) - 1U) {
            std::size_t written = 0;
            if (SSL_write_ex(ssl, response + sent, sizeof(response) - 1U - sent, &written) != 1 || written == 0U) {
                throw std::runtime_error(OpenSslError("writing local HTTP response"));
            }
            sent += written;
        }
    }

    void Serve() noexcept {
        try {
            for (int connection_index = 0; connection_index < expected_connections_; ++connection_index) {
                const auto client = accept(listener_, nullptr, nullptr);
                if (client == kInvalidSocket) throw std::runtime_error("test TLS server accept failed");
                std::unique_ptr<void, void (*)(void*)> client_guard(
                    reinterpret_cast<void*>(static_cast<std::uintptr_t>(client)), [](void* value) {
                        CloseSocket(static_cast<SocketHandle>(reinterpret_cast<std::uintptr_t>(value)));
                    });
                SslPtr ssl(SSL_new(context_.get()), SSL_free);
                if (!ssl) throw std::runtime_error(OpenSslError("creating test SSL connection"));
#if defined(_WIN32)
                if (SSL_set_fd(ssl.get(), static_cast<int>(client)) != 1) {
#else
                if (SSL_set_fd(ssl.get(), client) != 1) {
#endif
                    throw std::runtime_error(OpenSslError("attaching test TLS socket"));
                }
                if (SSL_accept(ssl.get()) != 1) {
                    if (expect_client_verification_failure_) {
                        ERR_clear_error();
                        continue;
                    }
                    throw std::runtime_error(OpenSslError("test server TLS handshake"));
                }
                const int request_count = expected_connections_ > 1 && connection_index == 0 ? 2 : 1;
                for (int request_index = 0; request_index < request_count; ++request_index) {
                    (void)ReadRequest(ssl.get());
                    SendResponse(ssl.get());
                }
                (void)SSL_shutdown(ssl.get());
            }
        } catch (...) {
            std::lock_guard<std::mutex> lock(error_mutex_);
            server_error_ = std::current_exception();
        }
    }

    KeyPtr key_;
    X509Ptr certificate_;
    SslContextPtr context_;
    SocketHandle listener_ = kInvalidSocket;
    std::uint32_t port_ = 0;
    int expected_connections_ = 2;
    bool expect_client_verification_failure_ = false;
    std::string ca_file_;
    std::thread server_;
    std::mutex error_mutex_;
    std::exception_ptr server_error_;
};

template <typename Function>
void RequireInvalidArgument(Function&& function, const std::string& message) {
    try {
        function();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error(message);
}

void TestValidation() {
    cpu_frequency::TlsSetupConfig config;
    RequireInvalidArgument([&] { cpu_frequency::MeasureTlsSetup(config); }, "empty TLS hostname was accepted");
    config.hostname = "localhost";
    config.port = 443U;
    config.request_target = "/bad\r\nHost: invalid";
    RequireInvalidArgument([&] { cpu_frequency::MeasureTlsSetup(config); }, "unsafe request target was accepted");
    config.request_target = "/";
    config.timeout_ms = 0U;
    RequireInvalidArgument([&] { cpu_frequency::MeasureTlsSetup(config); }, "zero timeout was accepted");
}

void TestLocalTlsContract() {
    LocalHttpsServer server;
    cpu_frequency::TlsSetupConfig config;
    config.hostname = "127.0.0.1";
    config.port = server.port();
    config.request_target = "/health";
    config.ca_file = server.ca_file();
    config.timeout_ms = 2'000U;

    const auto result = cpu_frequency::MeasureTlsSetup(config);
    server.JoinAndCheck();

    Require(result.hostname == config.hostname && result.port == config.port, "result endpoint did not match config");
    Require(result.dns_resolution_ns > 0U, "DNS interval was not recorded");
    Require(result.certificate_verified, "test certificate was not verified through configured CA");
    Require(result.fresh.available && !result.fresh.tls_session_reused, "fresh sample did not represent a full handshake");
    Require(result.fresh.tcp_connect_ns > 0U && result.fresh.tls_handshake_ns > 0U &&
            result.fresh.time_to_first_response_byte_ns > 0U, "fresh sample is missing separated timing intervals");
    Require(result.fresh.http_status == 200U, "fresh response status was not captured");
    Require(result.open_connection.available && result.open_connection.connection_reused,
            "existing-connection sample did not reuse the open TLS connection");
    Require(result.open_connection.tcp_connect_ns == 0U && result.open_connection.tls_handshake_ns == 0U &&
            result.open_connection.time_to_first_response_byte_ns > 0U,
            "open-connection sample has inconsistent timing fields");
    Require(result.session_available, "TLS server did not provide a resumable session");
    Require(result.resumed_candidate.available && result.resumed_candidate.session_resumption_attempted,
            "resumed candidate did not offer the established TLS session");
    Require(result.resumed_candidate.tls_session_reused,
            "TLS server did not resume the offered session (fresh=" + result.fresh.tls_version +
                ", resumed=" + result.resumed_candidate.tls_version + ")");
    Require(result.resumed_candidate.tcp_connect_ns > 0U && result.resumed_candidate.tls_handshake_ns > 0U &&
            result.resumed_candidate.time_to_first_response_byte_ns > 0U,
            "resumed candidate is missing separated timing intervals");

    const auto json = cpu_frequency::ToJson(result);
    for (const std::string required : {
            "\"schemaVersion\":1", "\"probeId\":\"NET_TLS_SETUP\"", "\"dns_resolution_ns\":",
            "\"certificate_verified\":true", "\"fresh_connection\":{", "\"open_connection\":{",
            "\"resumed_candidate\":{", "\"tcp_connect_ns\":", "\"tls_handshake_ns\":",
            "\"time_to_first_response_byte_ns\":", "\"tls_session_reused\":true"}) {
        Require(json.find(required) != std::string::npos, "JSON result is missing contract field " + required);
    }
    Require(json.back() == '}', "JSON result is not closed");
}

void TestCertificateChecksCannotBeDisabled() {
    for (const bool use_wrong_hostname : {false, true}) {
        LocalHttpsServer server(1, true);
        cpu_frequency::TlsSetupConfig config;
        config.hostname = use_wrong_hostname ? "localhost" : "127.0.0.1";
        config.port = server.port();
        config.ca_file = use_wrong_hostname ? server.ca_file() : std::string{};
        config.timeout_ms = 2'000U;
        bool rejected = false;
        try {
            (void)cpu_frequency::MeasureTlsSetup(config);
        } catch (const std::runtime_error&) {
            rejected = true;
        }
        server.JoinAndCheck();
        Require(rejected, use_wrong_hostname
            ? "trusted certificate with the wrong hostname was accepted"
            : "untrusted self-signed certificate was accepted");
    }
}

} // namespace

int main() {
    try {
        OPENSSL_init_ssl(0U, nullptr);
        TestValidation();
        TestLocalTlsContract();
        TestCertificateChecksCannotBeDisabled();
        std::cout << "probe 076 TLS contract tests passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "probe 076 TLS contract test failed: " << error.what() << '\n';
        return 1;
    }
}
