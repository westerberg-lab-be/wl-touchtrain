#include "kiosk/looking.hpp"

#include <cmath>
#include <vector>

#include "kiosk/judge.hpp"
#include "kiosk/keep.hpp"
#include "kiosk/networks.hpp"
#include "kiosk/settings.hpp"

namespace kiosk {
namespace {

template <class Make>
auto named(const std::string& setting, Make make) {
  try {
    return make();
  } catch (const std::exception& e) {
    throw SettingsError(setting + ": " + e.what());
  }
}

}  // namespace

struct SpoutView::Patch {
  std::vector<double> values;  ///< less their mean and to length 1, or all 0 if flat
  double mean = 0;
  bool flat = false;
};

SpoutView::Patch SpoutView::patch(const Picture& p) const {
  const auto& s = settings_;
  Patch out;
  for (auto y = static_cast<int>(s.y - s.reach); y < static_cast<int>(s.y + s.reach); ++y)
    for (auto x = static_cast<int>(s.x - s.reach); x < static_cast<int>(s.x + s.reach); ++x)
      out.values.push_back(p.pixels[static_cast<std::size_t>(y) * static_cast<std::size_t>(p.width) + static_cast<std::size_t>(x)]);
  const auto n = static_cast<double>(out.values.size());
  for (const double v : out.values) out.mean += v / n;
  double squares = 0;
  for (double& v : out.values) {
    v -= out.mean;
    squares += v * v;
  }
  out.flat = squares < n;  // within a gray or so of one another: noise, and nothing to compare
  for (double& v : out.values) v = out.flat ? 0 : v / std::sqrt(squares);
  return out;
}

SpoutView::SpoutView(const SpoutSettings& s, int width, int height) : settings_(s), width_(width), height_(height) {
  if (s.reach < 1) throw SettingsError("spout.reach is at least 1 pixel");
  if (s.x - s.reach < 0 || s.x + s.reach > width) throw SettingsError("spout.x: the spout and its reach are inside the picture");
  if (s.y - s.reach < 0 || s.y + s.reach > height) throw SettingsError("spout.y: the spout and its reach are inside the picture");
  const Picture p = named("spout.picture", [&] { return read_jpeg(s.picture); });
  if (p.width != width || p.height != height) throw SettingsError("spout.picture is not as large as the camera's pictures");
  Patch then = patch(p);
  if (then.flat || then.mean < s.dark_below) throw SettingsError("spout.picture is dark or plain at the spout: nothing there to know it by");
  there_ = std::move(then.values);
}

bool SpoutView::visible(const Picture& p) const {
  if (p.width != width_ || p.height != height_) return false;
  const Patch now = patch(p);
  double same = 0;
  for (std::size_t i = 0; i < there_.size(); ++i) same += there_[i] * now.values[i];
  return now.mean >= settings_.dark_below && 1 - same <= settings_.unlike_above;
}

namespace {

class Looking final : public Recognizer {
 public:
  Looking(const NetworkSettings& s, int width, int height)
      : spout_(s.spout, width, height),
        model_(named("recognition.folder", [&] { return load_model(s.folder); })),
        networks_(named("recognition.folder", [&] { return std::make_unique<Networks>(model_, s.threads); })),
        judge_(model_, {static_cast<float>(s.spout.x), static_cast<float>(s.spout.y), static_cast<float>(s.spout.reach)}) {}
  std::string model() const override { return model_.name; }
  std::string checksum() const override { return model_.checksum; }
  std::set<std::string> animals() const override { return {model_.animals.begin(), model_.animals.end()}; }
  bool judges_drinking() const override { return false; }
  Seen see(const Picture& p) override { return judge_.see(p.at, p.run, networks_->see(p), spout_.visible(p)); }

 private:
  const SpoutView spout_;
  const Model model_;
  const std::unique_ptr<Networks> networks_;
  Judge judge_;
};

}  // namespace

std::unique_ptr<Recognizer> looking(const NetworkSettings& settings, int width, int height) { return std::make_unique<Looking>(settings, width, height); }

}  // namespace kiosk
