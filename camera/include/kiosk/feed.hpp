#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>

/// The identity feed's messages, to and from lines of JSON (docs/identity-feed-note.md). The reference is
/// wl_xarcade/faceid/feed.py: tests/test_camera_feed.py holds the two to one answer.
///
/// `encode` and `decode` hold a message to the same rules, so neither side can send or accept one that could not be true.
namespace kiosk::feed {

inline constexpr int kProto = 1;
inline constexpr std::size_t kMaxLine = 512 * 1024;  ///< bytes, the newline included
inline constexpr std::size_t kMaxJpeg = 256 * 1024;  ///< bytes, before base64
inline constexpr std::size_t kMaxText = 200;         ///< characters in a name, a session or a reason

/// A line or message that breaks the format. `kind` is what an `error` message says of it.
struct FeedError : std::runtime_error {
  FeedError(std::string kind_, const std::string& why) : std::runtime_error(kind_ + ": " + why), kind(std::move(kind_)) {}
  std::string kind;
};

/// A reward wl-xcon has had no answer for, as it says so in its hello.
struct Unanswered {
  std::int64_t n = 0;
  std::int64_t at = 0;                 ///< its dose's
  std::optional<std::int64_t> end_at;  ///< its dose_end's, if it has ended
};

struct HostHello {
  std::string session, group;
  std::vector<std::string> animals;  ///< the session's animals, new ones included
  std::vector<Unanswered> unanswered;
};

struct Dose {
  std::int64_t n = 0;  ///< wl-xcon's reward number; (n, at) is the key
  std::int64_t at = 0;
};

struct DoseEnd {
  std::int64_t n = 0;
  std::int64_t at = 0;  ///< when wl-xcon learned the outcome
  std::string given;
};

struct ServiceHello {
  std::string service, model;
  bool judges_drinking = false;
  std::vector<std::string> unknown_animals;
  std::int64_t stale_ms = 0, answer_ms = 0;
};

struct Reading {
  std::string seen = "nobody";
  std::optional<std::string> animal;
  std::optional<double> confidence;
  std::int64_t at = 0;  ///< when the frame reached the PC
  std::string run;      ///< names one unbroken frame count
  std::int64_t frame = 0;
  std::vector<std::string> animals;  ///< recognized animals in view, for `several`
  std::optional<std::string> jpeg;
};

struct Drank {
  std::int64_t n = 0, dose_at = 0;
  std::string result;
  std::optional<std::string> animal;
  std::vector<std::string> animals;  ///< recognized animals seen drinking
  bool unknown_drinker = false;      ///< another drinker was not recognized
  std::optional<double> confidence;
  std::optional<std::string> reason, run;
  std::optional<std::array<std::int64_t, 2>> frames;  ///< first and last frame judged
  std::optional<std::int64_t> judged_until;           ///< the last instant judged. Not sent
};

struct Error {
  std::string reason;
};

using Msg = std::variant<HostHello, Dose, DoseEnd, ServiceHello, Reading, Drank, Error>;

enum class Sender { host, service };

/// One line, newline included. Throws `FeedError`.
std::string encode(const Msg& msg);
/// The message in one line from `sender`. Throws `FeedError`.
Msg decode(std::string_view line, Sender sender);

std::string to_base64(std::string_view bytes);
/// Nothing if `text` is not whole, padded base64.
std::optional<std::string> from_base64(std::string_view text);

// The rules a `Look` shares. Each throws `FeedError` of kind bad_value.
void check_int(std::int64_t value, std::string_view name, std::int64_t least = 0);
void check_text(const std::string& value, std::string_view name);
void check_ids(const std::vector<std::string>& value, std::string_view name);
void check_confidence(const std::optional<double>& value);

}  // namespace kiosk::feed
