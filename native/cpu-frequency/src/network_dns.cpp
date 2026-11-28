#include "cpu_frequency/network_dns.hpp"

#include <algorithm>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <iomanip>
#include <locale>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netdb.h>
#include <netinet/in.h>
#include <sys/socket.h>
#endif

namespace cpu_frequency {
namespace {

using Clock = std::chrono::steady_clock;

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

std::string EscapeJson(const std::string& value) {
    std::ostringstream out;
    for (const char raw : value) {
        const auto ch = static_cast<unsigned char>(raw);
        switch (ch) {
        case '"': out << "\\\""; break;
        case '\\': out << "\\\\"; break;
        case '\b': out << "\\b"; break;
        case '\f': out << "\\f"; break;
        case '\n': out << "\\n"; break;
        case '\r': out << "\\r"; break;
        case '\t': out << "\\t"; break;
        default:
            if (ch < 0x20U) {
                out << "\\u00" << std::hex << std::setw(2) << std::setfill('0')
                    << static_cast<unsigned int>(ch) << std::dec;
            } else {
                out << static_cast<char>(ch);
            }
        }
    }
    return out.str();
}

std::string AddrInfoError(const int code) {
#if defined(_WIN32)
    const char* message = gai_strerrorA(code);
#else
    const char* message = gai_strerror(code);
#endif
    if (message != nullptr) return message;
    return "getaddrinfo failed with code " + std::to_string(code);
}

std::string NumericAddress(const addrinfo& entry) {
    char buffer[INET6_ADDRSTRLEN]{};
    const void* source = nullptr;
    if (entry.ai_addr == nullptr) return {};
    if (entry.ai_family == AF_INET && entry.ai_addrlen >= static_cast<decltype(entry.ai_addrlen)>(sizeof(sockaddr_in))) {
        source = &reinterpret_cast<const sockaddr_in*>(entry.ai_addr)->sin_addr;
    } else if (entry.ai_family == AF_INET6 &&
               entry.ai_addrlen >= static_cast<decltype(entry.ai_addrlen)>(sizeof(sockaddr_in6))) {
        source = &reinterpret_cast<const sockaddr_in6*>(entry.ai_addr)->sin6_addr;
    } else {
        return {};
    }

    if (inet_ntop(entry.ai_family, source, buffer, static_cast<decltype(sizeof(buffer))>(sizeof(buffer))) == nullptr) {
        return {};
    }

    std::string result(buffer);
    if (entry.ai_family == AF_INET6) {
        const auto* address = reinterpret_cast<const sockaddr_in6*>(entry.ai_addr);
        if (address->sin6_scope_id != 0U) result += "%" + std::to_string(address->sin6_scope_id);
    }
    return result;
}

void CollectAddresses(addrinfo* entries, DnsResolveResult& result) {
    for (auto* entry = entries; entry != nullptr; entry = entry->ai_next) {
        std::string family;
        if (entry->ai_family == AF_INET) {
            family = "IPv4";
        } else if (entry->ai_family == AF_INET6) {
            family = "IPv6";
        } else {
            continue;
        }

        const auto numeric = NumericAddress(*entry);
        if (numeric.empty()) continue;
        const auto found = std::find_if(result.addresses.begin(), result.addresses.end(),
                                        [&](const DnsAddress& existing) {
                                            return existing.family == family && existing.address == numeric;
                                        });
        if (found != result.addresses.end()) continue;
        result.addresses.push_back({numeric, family});
        if (family == "IPv4") {
            ++result.ipv4_address_count;
        } else {
            ++result.ipv6_address_count;
        }
    }
}

std::uint64_t ResolveOnce(const std::string& hostname, DnsResolveResult& result) {
    addrinfo hints{};
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;

    addrinfo* raw_entries = nullptr;
    const auto start = Clock::now();
    const int status = getaddrinfo(hostname.c_str(), nullptr, &hints, &raw_entries);
    const auto finish = Clock::now();
    const auto elapsed = std::chrono::duration_cast<std::chrono::nanoseconds>(finish - start).count();
    AddrInfoOwner entries(raw_entries);
    if (status != 0) {
        throw std::runtime_error("getaddrinfo failed for '" + hostname + "': " + AddrInfoError(status));
    }

    CollectAddresses(entries.get(), result);
    return static_cast<std::uint64_t>(elapsed);
}

} // namespace

DnsResolveResult ResolveHost(const std::string& hostname, const std::uint32_t repeat_count) {
    if (hostname.empty()) throw std::invalid_argument("hostname must not be empty");
    if (hostname.find('\0') != std::string::npos) {
        throw std::invalid_argument("hostname must not contain a null byte");
    }
    if (repeat_count < 1U || repeat_count > 100U) {
        throw std::invalid_argument("repeat_count must be in the range 1..100");
    }

#if defined(_WIN32)
    const WinsockSession winsock;
#endif

    DnsResolveResult result;
    result.hostname = hostname;
    result.initial_lookup_ns = ResolveOnce(hostname, result);
    result.repeat_lookup_ns.reserve(repeat_count);
    for (std::uint32_t i = 0; i < repeat_count; ++i) {
        result.repeat_lookup_ns.push_back(ResolveOnce(hostname, result));
    }
    return result;
}

std::string ToJson(const DnsResolveResult& result) {
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << "{\"schemaVersion\":1"
        << ",\"hostname\":\"" << EscapeJson(result.hostname) << '"'
        << ",\"measuredPhase\":\"getaddrinfo_end_to_end\""
        << ",\"initialLookupNs\":" << result.initial_lookup_ns
        << ",\"repeatLookupNs\":[";
    for (std::size_t i = 0; i < result.repeat_lookup_ns.size(); ++i) {
        if (i != 0U) out << ',';
        out << result.repeat_lookup_ns[i];
    }
    out << "]"
        << ",\"repeatCount\":" << result.repeat_lookup_ns.size()
        << ",\"addresses\":[";
    for (std::size_t i = 0; i < result.addresses.size(); ++i) {
        if (i != 0U) out << ',';
        const auto& address = result.addresses[i];
        out << "{\"address\":\"" << EscapeJson(address.address)
            << "\",\"family\":\"" << EscapeJson(address.family) << "\"}";
    }
    out << "]"
        << ",\"addressCount\":" << result.addresses.size()
        << ",\"ipv4AddressCount\":" << result.ipv4_address_count
        << ",\"ipv6AddressCount\":" << result.ipv6_address_count
        << ",\"cacheStateControlled\":false"
        << ",\"resolverOrOsMayCache\":true"
        << ",\"dnsServerVisible\":false"
        << ",\"cacheHitVisible\":false} ";
    auto json = out.str();
    if (!json.empty() && json.back() == ' ') json.pop_back();
    return json;
}

} // namespace cpu_frequency
