cmake_minimum_required(VERSION 3.20)

project(NetworkTls076Probe LANGUAGES CXX)

find_package(OpenSSL 1.1.1 REQUIRED COMPONENTS SSL Crypto)
find_package(Threads REQUIRED)
include(CTest)

add_executable(network_tls_076_test
    ../../src/network_tls.cpp
    ../../tests/network_tls_076_test.cpp)
target_include_directories(network_tls_076_test PRIVATE ../../include)
target_compile_features(network_tls_076_test PRIVATE cxx_std_17)
target_link_libraries(network_tls_076_test PRIVATE OpenSSL::SSL OpenSSL::Crypto Threads::Threads)
if(WIN32)
    target_link_libraries(network_tls_076_test PRIVATE ws2_32)
endif()
if(MSVC)
    target_compile_options(network_tls_076_test PRIVATE /W4 /permissive- /EHsc)
else()
    target_compile_options(network_tls_076_test PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion)
endif()

if(BUILD_TESTING)
    add_test(NAME network_tls_076_contract COMMAND network_tls_076_test)
endif()
