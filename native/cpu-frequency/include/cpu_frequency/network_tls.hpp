#pragma once

#include <cstdint>
#include <string>

namespace cpu_frequency {

struct TlsSetupConfig {
    std::string hostname;
    std::uint32_t port = 0;
    std::string request_target = "/";
    std::string ca_file;
    std::uint32_t timeout_ms = 10'000;
};

struct TlsConnectionSample {
    bool available = true;
    bool connection_reused = false;
    bool session_resumption_attempted = false;
    bool tls_session_reused = false;
    std::string unavailable_reason;
    std::string tls_version;
    std::uint64_t tcp_connect_ns = 0;
    std::uint64_t tls_handshake_ns = 0;
    std::uint64_t time_to_first_response_byte_ns = 0;
    std::uint32_t http_status = 0;
};

struct TlsSetupResult {
    std::string hostname;
    std::uint32_t port = 0;
    std::string request_target;
    std::uint64_t dns_resolution_ns = 0;
    bool certificate_verified = false;
    bool session_available = false;
    TlsConnectionSample fresh;
    TlsConnectionSample open_connection;
    TlsConnectionSample resumed_candidate;
};

// Measures a verified HTTPS HEAD exchange over (1) a new TCP/TLS connection,
// (2) the same still-open TLS connection, and (3) a new TCP connection that
// offers the session from the first handshake. DNS lookup is reported apart
// from TCP connect. The response timer starts after the complete HEAD request
// has been written and stops on the first response byte.
TlsSetupResult MeasureTlsSetup(const TlsSetupConfig& config);

// Serializes a MeasureTlsSetup result as schemaVersion 1 JSON.
std::string ToJson(const TlsSetupResult& result);

} // namespace cpu_frequency
