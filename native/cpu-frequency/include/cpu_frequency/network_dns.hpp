#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace cpu_frequency {

struct DnsAddress {
    std::string address;
    std::string family;
};

struct DnsResolveResult {
    std::string hostname;
    // The first getaddrinfo call is reported separately from repeat_lookup_ns.
    // It is not guaranteed to be a cold DNS query: the resolver or OS may cache it.
    std::uint64_t initial_lookup_ns = 0;
    std::vector<std::uint64_t> repeat_lookup_ns;
    std::vector<DnsAddress> addresses;
    std::uint32_t ipv4_address_count = 0;
    std::uint32_t ipv6_address_count = 0;
};

// repeat_count is the number of calls made after the initial getaddrinfo call.
// The measured interval is getaddrinfo end-to-end; DNS server and cache-hit
// information are not exposed by this API, and resolver/OS caches may apply.
DnsResolveResult ResolveHost(const std::string& hostname, std::uint32_t repeat_count = 5);

// Serializes a ResolveHost result as schemaVersion 1 JSON.
std::string ToJson(const DnsResolveResult& result);

} // namespace cpu_frequency
