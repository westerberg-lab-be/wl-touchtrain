#pragma once

#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "kiosk/feed.hpp"

/// Who drank each reward: one answer apiece, by a deadline (docs/identity-feed-note.md). The reference, with the reasons for each
/// rule, is wl_xarcade/faceid/answers.py: tests/test_camera_answers.py holds the two to the same answers.
namespace kiosk {

inline constexpr std::int64_t kSecond = 1'000'000'000;
// Placeholders until a camera and the animals are measured.
inline constexpr std::int64_t kWindowNs = 3 * kSecond;         ///< judged after dose_end
inline constexpr std::int64_t kNoEndNs = 30 * kSecond;         ///< a dose_end later than this, or missing, counts as this
inline constexpr std::int64_t kAnswerNs = 2 * kSecond;         ///< an answer is sent at most this long after its window,
inline constexpr std::int64_t kDecideNs = 1'700'000'000;       ///< so it is decided by here, whatever the camera does,
inline constexpr std::int64_t kSettleNs = 500'000'000;         ///< and not before here
inline constexpr std::int64_t kStaleNs = 2 * kSecond;          ///< a longer gap between looks is a stopped camera
inline constexpr std::int64_t kKeepLooksNs = 600 * kSecond;    ///< how far back a reward heard of late can still be judged

/// What one frame showed at the spout. `drinkers` are recognized animals, `confidence` the lowest of theirs; `unsure` is a
/// drinker, or perhaps one, that could not be told.
struct Look {
  std::int64_t at = 0;
  std::string run;
  std::int64_t frame = 0;
  bool spout_seen = false;
  std::vector<std::string> drinkers;
  bool unknown_drinker = false;
  bool unsure = false;
  std::optional<double> confidence;
};

/// Refuses what `feed::encode` would refuse in the answer made from it. Throws `feed::FeedError`.
void check(const Look& look);

/// Reads no clock and does no I/O: `now` is an argument, on the same clock as every `at` (CLOCK_MONOTONIC, ns). Each call returns the
/// answers that have fallen due.
class Answers {
 public:
  using Due = std::vector<feed::Drank>;

  Answers(std::int64_t started_at, bool judges_drinking) : since_(started_at), judges_(judges_drinking) {}

  /// The host said hello. A new session forgets every reward; the same one, after a reconnect, forgets none. `unanswered` is every
  /// reward the host has no answer for: those already judged get the same answer again.
  Due connect(std::int64_t now, const std::string& session, const std::vector<std::string>& animals, std::vector<feed::Unanswered> unanswered);
  /// Nothing is judged until the host is back to say what it could not send.
  void disconnect() { connected_ = false; }
  Due dose(const feed::Dose& dose, std::int64_t now);
  /// Ends the newest dose with its number. The first end stands; one that fits no dose changes nothing.
  Due dose_end(const feed::DoseEnd& end, std::int64_t now);
  Due look(const Look& look, std::int64_t now);
  Due tick(std::int64_t now);

 private:
  struct Reward {
    std::int64_t n, at;
    std::optional<std::int64_t> end_at;   ///< its dose_end's
    std::optional<std::int64_t> next_at;  ///< the next dose's
    std::optional<feed::Drank> answer;
  };
  using Looks = std::vector<const Look*>;

  Reward& add(std::int64_t n, std::int64_t at);
  std::optional<feed::Drank> judge(const Reward& r, std::int64_t now) const;

  std::int64_t since_;  ///< there is a record of looks from here on
  bool judges_;
  bool connected_ = false;
  std::optional<std::string> session_;
  std::set<std::string> animals_;  ///< the session's
  std::map<std::pair<std::int64_t, std::int64_t>, std::unique_ptr<Reward>> rewards_;
  std::vector<Reward*> open_;  ///< unanswered, in order of `at`
  std::vector<Look> looks_;
};

}  // namespace kiosk
