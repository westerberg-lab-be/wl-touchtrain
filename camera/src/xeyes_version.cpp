// What wl-xeyes' simulated camera calls its firmware. Its own version.cpp asks git which commit it is built from; here CMakeLists.txt
// pins it.
#include <xeyes/version.hpp>

std::string_view xeyes::version() noexcept { return "wl-xeyes " XEYES_COMMIT; }
