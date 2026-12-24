#include "kiosk/recognize.hpp"

#include <fstream>
#include <stdexcept>
#include <thread>

#include <nlohmann/json.hpp>

namespace kiosk {
namespace {

using namespace std::chrono_literals;
using json = nlohmann::json;

constexpr std::int64_t kSlow = 500'000'000;               // for one picture: with over a second no animal is ever sure
constexpr std::int64_t kSlowAgain = 600 * kSecond;         // with none slow for so long, it is news again
constexpr int kFeedWidth = 800;    // the console's picture is halved until it is no wider,
constexpr int kFeedQuality = 75;   // and so stays far below the feed's limit

void only(const json& obj, const std::set<std::string>& allowed, const std::string& what) {
  if (!obj.is_object()) throw std::runtime_error(what + " is an object");
  for (const auto& [key, value] : obj.items())
    if (!allowed.contains(key)) throw std::runtime_error(what + " has no " + key);
}

class Scripted final : public Recognizer {
 public:
  explicit Scripted(const json& script) {
    only(script, {"animals", "judges_drinking", "steps", "takes_ms"}, "a script");
    animals_ = script.value("animals", std::set<std::string>{});
    judges_ = script.value("judges_drinking", false);
    takes_ = std::chrono::milliseconds(script.value("takes_ms", 0));  // each picture: a slow recognizer
    feed::check_ids({animals_.begin(), animals_.end()}, "animals");
    for (const auto& step : script.value("steps", json::array())) {
      only(step, {"at_ms", "seen", "animal", "confidence", "animals", "drinkers", "unknown_drinker", "unsure", "spout_seen"}, "a step");
      const double at_ms = step.at("at_ms").get<double>();
      if (steps_.empty() ? at_ms != 0 : at_ms <= steps_.back().first) throw std::runtime_error("steps begin at_ms 0 and go forward");
      const double confidence = step.value("confidence", 0.95);
      feed::check_confidence(confidence);
      Seen seen;
      seen.reading.seen = step.value("seen", "nobody");
      if (step.contains("animal")) seen.reading.animal = step["animal"].get<std::string>();
      if (seen.reading.seen == "confirmed") seen.reading.confidence = confidence;
      seen.reading.animals = step.value("animals", std::vector<std::string>{});
      seen.look.spout_seen = step.value("spout_seen", true);
      seen.look.drinkers = step.value("drinkers", std::vector<std::string>{});
      seen.look.unknown_drinker = step.value("unknown_drinker", false);
      seen.look.unsure = step.value("unsure", false);
      if (!seen.look.drinkers.empty()) seen.look.confidence = confidence;
      seen.face = seen.reading.seen != "nobody";
      seen.unsure_face = seen.reading.seen == "unknown";
      Seen tried = seen;
      tried.reading.run = tried.look.run = "check";
      feed::encode(tried.reading);
      check(tried.look);
      steps_.emplace_back(at_ms, std::move(seen));
    }
    if (steps_.empty()) throw std::runtime_error("a script has steps");
  }
  std::string model() const override { return "scripted"; }
  std::set<std::string> animals() const override { return animals_; }
  bool judges_drinking() const override { return judges_; }
  Seen see(const Picture& p) override {
    std::this_thread::sleep_for(takes_);
    if (!begun_) begun_ = p.at;
    const double passed_ms = static_cast<double>(p.at - *begun_) / 1e6;
    const Seen* now = &steps_.front().second;
    for (const auto& [at_ms, seen] : steps_)
      if (at_ms <= passed_ms) now = &seen;
    return *now;
  }

 private:
  std::set<std::string> animals_;
  bool judges_ = false;
  std::chrono::milliseconds takes_{};
  std::vector<std::pair<double, Seen>> steps_;
  std::optional<std::int64_t> begun_;
};

/// Half as wide and high, each pixel the mean of four.
Picture half(const Picture& p) {
  Picture out;
  out.width = p.width / 2;
  out.height = p.height / 2;
  out.pixels.resize(static_cast<std::size_t>(out.width) * static_cast<std::size_t>(out.height));
  const auto wide = static_cast<std::size_t>(p.width);
  std::size_t to = 0;
  for (std::size_t y = 0; y < static_cast<std::size_t>(out.height); ++y) {
    const std::uint8_t* above = p.pixels.data() + 2 * y * wide;
    for (std::size_t x = 0; x < static_cast<std::size_t>(out.width); ++x, above += 2)
      out.pixels[to++] = static_cast<std::uint8_t>((above[0] + above[1] + above[wide] + above[wide + 1] + 2) / 4);
  }
  return out;
}

/// For the console: small enough for the feed.
std::shared_ptr<const std::string> small_jpeg(const Picture& p) {
  if (p.width <= kFeedWidth || p.height < 2) return std::make_shared<const std::string>(jpeg(p, kFeedQuality));
  Picture smaller = half(p);
  while (smaller.width > kFeedWidth && smaller.height >= 2) smaller = half(smaller);
  return std::make_shared<const std::string>(jpeg(smaller, kFeedQuality));
}

}  // namespace

std::unique_ptr<Recognizer> scripted(const std::string& path) {
  std::ifstream file(path);
  if (!file) throw std::runtime_error("cannot read " + path);
  return std::make_unique<Scripted>(json::parse(file));
}

std::optional<Frame> Recognized::next() {
  if (unheard_) unheard_->tick(monotonic_ns());
  auto picture = pictures_.newest(last_, 100ms);
  if (!picture) return std::nullopt;
  last_ = picture;
  const std::int64_t began = monotonic_ns();
  Seen seen = recognizer_.see(*picture);
  if (const std::int64_t took = monotonic_ns() - began; took > kSlow) {  // otherwise it would only look like animals nobody knows
    if (!slow_at_ || began - *slow_at_ > kSlowAgain) warn("recognition is too slow: a picture took " + std::to_string(took / 1'000'000) + " ms");
    slow_at_ = began;
  }
  seen.reading.at = seen.look.at = picture->at;
  seen.reading.run = seen.look.run = picture->run;
  seen.reading.frame = seen.look.frame = picture->frame;
  if (unheard_) unheard_->look(seen.look, monotonic_ns());
  if (seen.face || !face_at_) face_at_ = picture->at;
  pictures_.may_renew(picture->at - *face_at_ >= quiet_);
  if (seen.face) keeper_.offer(picture, Why::training);
  if (seen.unsure_face) keeper_.offer(picture, Why::unsure);
  return Frame{std::move(seen.reading), std::move(seen.look), small_jpeg(*picture)};
}

}  // namespace kiosk
