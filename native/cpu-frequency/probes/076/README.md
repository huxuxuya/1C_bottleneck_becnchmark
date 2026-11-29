# Probe 076 isolated Native core

This directory gives probe 076 its own CTest build so the implementation can
be reviewed and exercised without changing the shared Native API binder or the
main project CMake file.

Requirements: CMake 3.20+, a C++17 compiler, and OpenSSL 1.1.1 or newer
development headers and libraries (`find_package(OpenSSL COMPONENTS SSL Crypto)`). From this
directory:

```sh
cmake -S . -B /tmp/network-tls-076-build
cmake --build /tmp/network-tls-076-build
ctest --test-dir /tmp/network-tls-076-build --output-on-failure
```

`MeasureTlsSetup` performs three HTTPS HEAD exchanges against the supplied
host and port. It verifies the system trust store and hostname by default; an
optional PEM CA file adds a trust anchor for a controlled endpoint. It reports
DNS separately from TCP connect, the TLS handshake duration, and request to
first response byte. It measures a second request over the first still-open
TLS connection and offers the first TLS session on a new connection. A server
that closes the first HTTP connection or does not issue a resumable session is
reported explicitly in JSON.

No external endpoint, CA file, 1C Native API SDK, or 1C runtime is part of this
CTest. The local test creates its own temporary certificate and TLS 1.2 server.

## Main project integration needed

The current project has no TLS dependency. Integration requires adding
`src/network_tls.cpp` to `cpu_frequency_core`, finding and linking
`OpenSSL::SSL` and `OpenSSL::Crypto`, and making the OpenSSL headers/libraries
available for each target platform. The Debian native builder currently does
not install `libssl-dev`; its cross-build targets also need matching target
OpenSSL libraries (or a separately validated system TLS implementation).

The Native API binder can expose this JSON function as
`MeasureTlsSetup(hostname, port, requestTarget, caFile, timeoutMs)` with a
default empty CA file and a default timeout. It needs one new method id after
`MeasureLoadedRtt`, a five-parameter dispatch branch calling
`cpu_frequency::MeasureTlsSetup` and `cpu_frequency::ToJson`, plus the existing
name/parameter/default/return-value metadata. No runtime call from 1C has been
verified by this isolated implementation.
