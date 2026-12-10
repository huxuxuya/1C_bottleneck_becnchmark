// Разрешает висячую ссылку на arc4random, которую тянет статически
// слинкованный libstdc++ GCC 12+ (Debian bookworm, GLIBC 2.36) при сборке
// Linux-компонент. На стендах с glibc < 2.36 (например Ubuntu 22.04,
// GLIBC 2.35) без этого определения dlopen компоненты падает с
// «version `GLIBC_2.36' not found», а клиент 1С сообщает
// «Нативная проба CPU не поддерживается этой платформой».
//
// Ссылка в текущем коде не вызывается (мёртвый shim статической
// libstdc++), но присутствует в .dynsym и блокирует загрузку.
// Определяем arc4random здесь с hidden-видимостью (пресет цели
// CXX_VISIBILITY_PRESET=hidden): компоновщик связывает ссылку на наше
// определение, версия GLIBC_2.36 исчезает из .gnu.version_r, а при
// гипотетическом вызове возвращается значение из getrandom(2).

#include <cerrno>
#include <cstdint>
#include <ctime>
#include <sys/random.h>
#include <unistd.h>

extern "C" std::uint32_t arc4random()
{
    std::uint64_t raw = 0;
    ssize_t got = 0;
    do {
        got = ::getrandom(&raw, sizeof(raw), 0);
    } while (got < 0 && errno == EINTR);
    if (got == static_cast<ssize_t>(sizeof(raw))) {
        return static_cast<std::uint32_t>(raw);
    }
    // getrandom недоступен: запасная энтропия — адрес в памяти и время.
    return static_cast<std::uint32_t>(
        reinterpret_cast<std::uintptr_t>(&raw)
        ^ static_cast<std::uint32_t>(::time(nullptr)));
}