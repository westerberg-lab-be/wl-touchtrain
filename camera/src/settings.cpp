#include "kiosk/settings.hpp"

#include <cmath>
#include <limits>
#include <optional>
#include <set>
#include <sstream>

#include <toml++/toml.hpp>

namespace kiosk {
namespace {

/// One table of the file. Each setting is taken once; `done` refuses what nobody took.
class Section {
 public:
  Section(const toml::table& file, std::string name) : name_(std::move(name)) {
    const auto* table = file[name_].as_table();
    if (!table) throw SettingsError(name_ + " is missing: every setting has to be given");
    table_ = *table;
  }

  std::string text(const std::string& key) {
    const auto value = take(key).value_exact<std::string>();
    if (!value || value->empty()) refuse(key, "is text");
    return *value;
  }
  /// The only kind there is so far.
  void only(const std::string& key, const std::string& kind) {
    if (text(key) != kind) refuse(key, "can only be \"" + kind + "\" so far");
  }
  bool yes(const std::string& key) {
    const auto value = take(key).value_exact<bool>();
    if (!value) refuse(key, "is true or false");
    return *value;
  }
  int whole(const std::string& key, int least, int most = std::numeric_limits<int>::max()) {
    const auto value = take(key).value_exact<std::int64_t>();
    if (!value || *value < least || *value > most)
      refuse(key, "is a whole number from " + std::to_string(least) + (most < std::numeric_limits<int>::max() ? " to " + std::to_string(most) : ""));
    return static_cast<int>(*value);
  }
  /// Above 0, and from `least` to `most`.
  double number(const std::string& key, double least = 0, double most = 1e6) {
    const auto& node = take(key);
    const auto value = node.is_number() ? node.value<double>() : std::nullopt;
    if (!value || !std::isfinite(*value) || *value <= 0 || *value < least || *value > most) {
      std::ostringstream why;
      why << (least > 0 ? "is a number, at least " : "is a number above ") << least;
      if (most < 1e6) why << " and up to " << most;
      refuse(key, why.str());
    }
    return *value;
  }
  std::chrono::nanoseconds seconds(const std::string& key, double least = 0, double unit = 1) {
    return std::chrono::nanoseconds(static_cast<std::int64_t>(number(key, least) * unit * 1e9));
  }
  [[noreturn]] void refuse(const std::string& key, const std::string& why) const { throw SettingsError(name_ + "." + key + " " + why); }
  void done() const {
    for (const auto& [key, value] : table_)
      if (!taken_.contains(std::string(key.str()))) refuse(std::string(key.str()), "is not a setting");
  }

 private:
  const toml::node& take(const std::string& key) {
    taken_.insert(key);
    const auto* node = table_.get(key);
    if (!node) refuse(key, "is missing: every setting has to be given");
    return *node;
  }

  const std::string name_;
  toml::table table_;
  std::set<std::string> taken_;
};

}  // namespace

Settings load_settings(const std::string& path) {
  toml::table file;
  try {
    file = toml::parse_file(path);
  } catch (const toml::parse_error& e) {
    std::ostringstream where;
    where << path << ": " << e.description() << " (" << e.source().begin << ")";
    throw SettingsError(where.str());
  }
  Section recognition(file, "recognition");
  const std::string kind = recognition.text("kind");
  if (kind != "scripted" && kind != "networks") recognition.refuse("kind", "is \"networks\" or \"scripted\"");
  std::set<std::string_view> sections{"feed", "camera", "simulated", "recognition", "pictures"};
  if (kind == "networks") sections.insert("spout");
  for (const auto& [key, value] : file)
    if (!sections.contains(key.str())) throw SettingsError(std::string(key.str()) + " is not a setting" + (key == "spout" ? " of scripted recognition" : ""));

  Settings s{};
  Section feed(file, "feed");
  s.socket = feed.text("socket");
  feed.done();

  Section camera(file, "camera");
  camera.only("kind", "simulated");
  s.camera = {camera.number("rate_hz"), camera.number("exposure_ms"), camera.seconds("pause_s", 1.0), camera.seconds("silent_s"), camera.seconds("ring_s"),
              camera.seconds("run_h", 0, 3600)};
  s.quiet = camera.seconds("quiet_s");
  camera.done();

  Section simulated(file, "simulated");
  s.simulated_width = simulated.whole("width", 1, 65535);
  s.simulated_height = simulated.whole("height", 1, 65535);
  s.simulated_lose_every = simulated.whole("lose_every", 0);
  simulated.done();

  if (kind == "scripted") {
    s.script = recognition.text("script");
  } else {
    Section spout(file, "spout");
    s.networks = {recognition.text("folder"), recognition.whole("threads", 1, 64),
                  {spout.number("x"), spout.number("y"), spout.number("reach"), spout.text("picture"), spout.number("dark_below", 0, 255), spout.number("unlike_above", 0, 2)}};
    spout.done();
  }
  recognition.done();

  Section pictures(file, "pictures");
  s.pictures = pictures.text("folder");
  s.keep.quality = pictures.whole("jpeg_quality", 1, 100);
  s.keep.training = pictures.yes("training");
  s.keep.reward_half = pictures.yes("reward_half");
  s.keep.training_per_s = pictures.number("training_per_s");
  s.keep.reward_per_s = pictures.number("reward_per_s");
  s.keep.unsure_per_s = pictures.number("unsure_per_s");
  s.keep.before = pictures.seconds("before_s");
  s.keep.after = pictures.seconds("after_s");
  s.keep.min_free_gb = pictures.number("min_free_gb");
  s.keep.most_waiting = pictures.whole("most_waiting", 1);
  pictures.done();
  if (s.camera.ring <= s.keep.before) camera.refuse("ring_s", "is more than pictures.before_s, or a reward's first pictures are gone");
  return s;
}

}  // namespace kiosk
