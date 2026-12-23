#pragma once

#include <cstdint>
#include <string>

namespace kiosk {

/// CLOCK_MONOTONIC, ns: the clock of every `at`.
std::int64_t monotonic_ns();
std::int64_t utc_ns();

/// This start of the computer: the running clock begins again at each. Empty if the system does not say.
std::string boot_id();

/// A name for a run begun at this time, never given twice: 20270301T081502Z-3f9a.
std::string run_name(std::int64_t utc);
/// The day of a time, in UTC: 2027-03-01.
std::string day_name(std::int64_t utc);

}  // namespace kiosk
