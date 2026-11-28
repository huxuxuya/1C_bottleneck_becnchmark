#include "cpu_frequency/network_dns.hpp"

#include <cstdlib>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string>

namespace {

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

} // namespace

int main() {
    try {
        using cpu_frequency::ResolveHost;
        RequireInvalidArgument([] { (void)ResolveHost("", 1U); }, "empty hostname must be rejected");
        RequireInvalidArgument([] { (void)ResolveHost("localhost", 0U); }, "zero repeats must be rejected");
        RequireInvalidArgument([] { (void)ResolveHost("localhost", 101U); }, "more than 100 repeats must be rejected");
        RequireInvalidArgument([] { (void)ResolveHost(std::string("local\0host", 10U), 1U); },
                               "embedded null bytes must be rejected");

        const auto result = ResolveHost("localhost", 2U);
        Require(result.hostname == "localhost", "hostname was not preserved");
        Require(result.repeat_lookup_ns.size() == 2U, "expected two subsequent lookup samples");
        Require(!result.addresses.empty(), "localhost should resolve to at least one address without network access");
        Require(result.addresses.size() == static_cast<std::size_t>(result.ipv4_address_count) +
                                             static_cast<std::size_t>(result.ipv6_address_count),
                "address family counts do not match the unique address list");
        std::set<std::pair<std::string, std::string>> unique_addresses;
        for (const auto& address : result.addresses) {
            unique_addresses.emplace(address.family, address.address);
        }
        Require(unique_addresses.size() == result.addresses.size(), "resolved address list contains duplicates");

        const auto json = cpu_frequency::ToJson(result);
        Require(json.find("\"schemaVersion\":1") != std::string::npos, "DNS JSON schema version missing");
        Require(json.find("\"measuredPhase\":\"getaddrinfo_end_to_end\"") != std::string::npos,
                "DNS JSON must identify the measured phase");
        Require(json.find("\"initialLookupNs\":") != std::string::npos, "initial lookup timing missing");
        Require(json.find("\"repeatLookupNs\":[") != std::string::npos, "repeat lookup timings missing");
        Require(json.find("\"addresses\":[{") != std::string::npos, "resolved address list missing");
        Require(json.find("\"resolverOrOsMayCache\":true") != std::string::npos,
                "JSON must disclose possible resolver or OS caching");
        Require(json.find("\"dnsServerVisible\":false") != std::string::npos &&
                    json.find("\"cacheHitVisible\":false") != std::string::npos,
                "JSON must disclose that DNS server and cache-hit information are unavailable");

        std::cout << json << '\n';
        std::cout << "PASS: DNS resolution validation and localhost serialization\n";
        return EXIT_SUCCESS;
    } catch (const std::exception& error) {
        std::cerr << "FAIL: " << error.what() << '\n';
        return EXIT_FAILURE;
    }
}
