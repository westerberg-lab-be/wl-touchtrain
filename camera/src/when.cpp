#include "kiosk/when.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <cerrno>
#include <cstdio>
#include <ctime>
#include <fstream>
#include <random>
#include <system_error>

#ifdef __APPLE__
#include <sys/sysctl.h>
#endif

namespace kiosk {
namespace {

std::int64_t read(clockid_t clock) {
  timespec t{};
  if (clock_gettime(clock, &t) != 0) throw std::system_error(errno, std::generic_category(), "clock_gettime");
  return static_cast<std::int64_t>(t.tv_sec) * 1'000'000'000 + t.tv_nsec;
}

std::string written(std::int64_t utc, const char* form) {
  const auto seconds = static_cast<std::time_t>(utc / 1'000'000'000);
  std::tm parts{};
  gmtime_r(&seconds, &parts);
  std::array<char, 32> text{};
  return {text.data(), std::strftime(text.data(), text.size(), form, &parts)};
}

}  // namespace

std::int64_t monotonic_ns() {
#ifdef __APPLE__
  return read(CLOCK_UPTIME_RAW);  // what Python's time.monotonic reads there; only the tests run on one
#else
  return read(CLOCK_MONOTONIC);
#endif
}

std::int64_t utc_ns() { return read(CLOCK_REALTIME); }

std::string boot_id() {
  std::string id;
#ifdef __APPLE__
  std::array<char, 64> text{};
  std::size_t size = text.size();
  if (sysctlbyname("kern.bootsessionuuid", text.data(), &size, nullptr, 0) == 0) id = text.data();
#else
  std::ifstream("/proc/sys/kernel/random/boot_id") >> id;
#endif
  std::transform(id.begin(), id.end(), id.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
  return id;
}

std::string run_name(std::int64_t utc) {
  std::array<char, 8> end{};
  std::snprintf(end.data(), end.size(), "-%04x", std::random_device{}() & 0xFFFFU);
  return written(utc, "%Y%m%dT%H%M%SZ") + end.data();
}

std::string day_name(std::int64_t utc) { return written(utc, "%Y-%m-%d"); }

}  // namespace kiosk
