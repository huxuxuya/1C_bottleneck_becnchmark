#pragma once

#include <iomanip>
#include <sstream>
#include <string>

// Общая реализация экранирования JSON-строк нативных проб (раньше дословно
// копировалась в diagnostics/storage/system_info/network_*).
// QuoteJsonString оборачивает результат в кавычки; исключение для пустой
// строки (null в system_info) остаётся у вызывающего.
namespace cpu_frequency {
namespace detail {

inline std::string EscapeJson(const std::string& value) {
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

inline std::string QuoteJsonString(const std::string& value) {
    return "\"" + EscapeJson(value) + "\"";
}

}  // namespace detail
}  // namespace cpu_frequency
