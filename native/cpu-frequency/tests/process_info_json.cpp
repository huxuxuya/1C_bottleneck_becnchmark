#include "cpu_frequency/process_info.hpp"

#include <iostream>

int main() {
    std::cout << cpu_frequency::GetProcessInfoJson("test-native", false) << '\n';
    std::cout << cpu_frequency::GetProcessInfoJson("test-native", true) << '\n';
    return 0;
}
