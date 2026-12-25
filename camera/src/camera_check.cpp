// The camera thread on a simulated camera: `camera-check FOLDER`, its settings as one JSON line on stdin. It prints a line for each
// picture its reader gets. See tests/test_camera_log.py.

#include <iostream>

#include <nlohmann/json.hpp>

#include "kiosk/keep.hpp"
#include "kiosk/pictures.hpp"
#include "kiosk/when.hpp"

using json = nlohmann::json;

namespace {

std::chrono::nanoseconds seconds(double s) { return std::chrono::nanoseconds(static_cast<std::int64_t>(s * 1e9)); }

xcore::CameraFacts facts(double rate_hz, double exposure_ms) {
  xcore::CameraFacts f{};
  f.name = "simulated";
  f.width = 32;
  f.height = 24;
  f.rate_hz = rate_hz;
  f.exposure_ms = exposure_ms;
  f.bits = 8;
  return f;
}

/// The simulated camera, with faults it has no name for: one that does not open, pictures cut short, and a count that begins again,
/// broken ones with a wrong number, and no time.
class Odd final : public xcore::Camera {
 public:
  Odd(xcore::SimCamera& inner, int fail_opens, std::uint64_t short_every, std::uint64_t wrap_at,
      std::optional<std::uint64_t> broken_frame, bool no_time)
      : Camera(inner.facts()), inner_(inner), fail_opens_(fail_opens), short_every_(short_every), wrap_at_(wrap_at),
        broken_frame_(broken_frame), no_time_(no_time) {}
  xcore::CameraReport report() const override { return inner_.report(); }

 private:
  void do_open() override {
    if (fail_opens_-- > 0) throw xcore::CameraError("not plugged in");
    inner_.open();
  }
  bool do_set(std::string_view name, double value) noexcept override {
    const bool took = inner_.set(name, value);
    facts_ = inner_.facts();
    return took;
  }
  void do_arm() override { inner_.arm(); }
  xcore::Next do_next(std::chrono::nanoseconds wait) noexcept override {
    auto next = inner_.next(wait);
    if (auto* image = std::get_if<xcore::Image>(&next)) {
      if (short_every_ && image->header.frame % short_every_ == short_every_ - 1) image->pixels = image->pixels.first(100);
      if (wrap_at_) image->header.frame %= wrap_at_;
      if (no_time_) image->header.camera_ns = xcore::kCameraTimeUnknown;
    }
    if (auto* broken = std::get_if<xcore::Broken>(&next)) {
      if (broken_frame_) broken->header.frame = *broken_frame_;
      if (no_time_) broken->header.camera_ns = xcore::kCameraTimeUnknown, broken->header.arrived_ns = 0;
    }
    return next;
  }
  void do_stop() noexcept override { inner_.stop(); }

  xcore::SimCamera& inner_;
  int fail_opens_;
  std::uint64_t short_every_, wrap_at_;
  std::optional<std::uint64_t> broken_frame_;
  bool no_time_;
};

}  // namespace

int main(int, char** argv) {
  try {
    std::string line;
    std::getline(std::cin, line);
    const json config = json::parse(line);
    xcore::Faults faults;
    faults.drop_every = config.value("drop_every", 0U);
    faults.broken_every = config.value("broken_every", 0U);
    if (config.contains("clock_step_ns")) faults.clock_step_at = 0, faults.clock_step_ns = config["clock_step_ns"].get<std::int64_t>();
    std::optional<std::uint64_t> broken_frame;
    if (config.contains("broken_frame")) broken_frame = config["broken_frame"].get<std::uint64_t>();
    if (config.contains("die_at")) faults.die_at = config["die_at"].get<std::uint64_t>();
    if (config.contains("freeze_at")) faults.freeze_at = config["freeze_at"].get<std::uint64_t>();
    std::vector<std::vector<std::uint8_t>> images;
    for (std::uint8_t k = 0; k < 10; ++k) images.emplace_back(32 * 24, 20 * k);  // each picture shows its number's last digit
    xcore::SimCamera simulated(facts(30, 1), images, 30, faults);
    Odd camera(simulated, config.value("fail_opens", 0), config.value("short_every", 0U), config.value("wrap_at", 0U),
               broken_frame, config.value("no_time", false));

    kiosk::Storage storage(config.value("most_jobs", std::size_t{100'000}));
    if (config.contains("stall_s")) storage.post([&] { std::this_thread::sleep_for(seconds(config["stall_s"])); });
    std::unique_ptr<kiosk::Keeper> keeper;
    kiosk::Pictures pictures(camera, storage, argv[1],
                             {config["rate_hz"], config["exposure_ms"], seconds(config["pause_s"]), seconds(config["silent_s"]), seconds(config["ring_s"])},
                             [&](const kiosk::PicturePtr& p) { if (keeper) keeper->picture(p); });
    if (config.contains("keep")) {
      const json& k = config["keep"];
      keeper = std::make_unique<kiosk::Keeper>(
          storage, argv[1], kiosk::KeepSettings{k["quality"], k["training"], k["training_per_s"], k["reward_per_s"], k["unsure_per_s"], seconds(k["before_s"]),
                                                seconds(k["after_s"]), k["min_free_gb"], k["most_waiting"], k.value("reward_half", false)},
          [&](std::int64_t from, std::int64_t to) { return pictures.between(from, to); });
    }
    pictures.start();
    const std::int64_t begun = kiosk::monotonic_ns() + seconds(config["pause_s"]).count(), end = begun + seconds(config["seconds"]).count();
    auto events = config.value("events", json::array());  // rewards, each told at `t` of its time `at`, in s from the start
    kiosk::PicturePtr last;
    while (kiosk::monotonic_ns() < end) {
      while (!events.empty() && kiosk::monotonic_ns() >= begun + seconds(events[0]["t"]).count()) {
        const json e = events[0];
        events.erase(0);
        const std::int64_t at = begun + seconds(e["at"]).count();
        if (e["do"] == "dose") keeper->dose({e["n"], at});
        if (e["do"] == "dose_end") keeper->dose_end({e["n"], at, "yes"});
      }
      const auto got = pictures.newest(last, std::chrono::milliseconds(20));
      if (!got) continue;
      last = got;
      for (const std::string why : config.value("offer", json::array())) keeper->offer(got, why == "unsure" ? kiosk::Why::unsure : kiosk::Why::training);
      std::cout << json{{"run", got->run}, {"frame", got->frame}, {"at", got->at}, {"pixel", got->pixels.at(5)},
                        {"held", pictures.between(0, end * 2).size()}}
                << std::endl;
      std::this_thread::sleep_for(std::chrono::milliseconds(config["reader_ms"].get<int>()));
    }
    pictures.stop();
  } catch (const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
  }
}
