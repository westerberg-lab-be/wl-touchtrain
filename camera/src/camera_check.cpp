// The camera thread on a simulated camera: `camera-check FOLDER`, its settings as one JSON line on stdin. It prints a line for each
// picture its reader gets. See tests/test_camera_log.py.

#include <iostream>

#include <nlohmann/json.hpp>

#include "kiosk/pictures.hpp"
#include "kiosk/when.hpp"

using json = nlohmann::json;

namespace {

std::chrono::nanoseconds seconds(double s) { return std::chrono::nanoseconds(static_cast<std::int64_t>(s * 1e9)); }

xeyes::CameraFacts facts(double rate_hz, double exposure_ms) {
  xeyes::CameraFacts f{};
  f.name = "simulated";
  f.width = 32;
  f.height = 24;
  f.rate_hz = rate_hz;
  f.exposure_ms = exposure_ms;
  f.bits = 8;
  return f;
}

/// The simulated camera, with faults it has no name for: one that does not open, and pictures cut short.
class Odd final : public xeyes::Camera {
 public:
  Odd(xeyes::SimCamera& inner, int fail_opens, std::uint64_t short_every) : Camera(inner.facts()), inner_(inner), fail_opens_(fail_opens), short_every_(short_every) {}
  xeyes::CameraReport report() const override { return inner_.report(); }

 private:
  void do_open() override {
    if (fail_opens_-- > 0) throw xeyes::CameraError("not plugged in");
    inner_.open();
  }
  bool do_set(std::string_view name, double value) noexcept override {
    const bool took = inner_.set(name, value);
    facts_ = inner_.facts();
    return took;
  }
  void do_arm() override { inner_.arm(); }
  xeyes::Next do_next(std::chrono::nanoseconds wait) noexcept override {
    auto next = inner_.next(wait);
    if (auto* image = std::get_if<xeyes::Image>(&next); image && short_every_ && image->header.frame % short_every_ == short_every_ - 1)
      image->pixels = image->pixels.first(100);
    return next;
  }
  void do_stop() noexcept override { inner_.stop(); }

  xeyes::SimCamera& inner_;
  int fail_opens_;
  std::uint64_t short_every_;
};

}  // namespace

int main(int, char** argv) {
  try {
    std::string line;
    std::getline(std::cin, line);
    const json config = json::parse(line);
    xeyes::Faults faults;
    faults.drop_every = config.value("drop_every", 0U);
    if (config.contains("die_at")) faults.die_at = config["die_at"].get<std::uint64_t>();
    if (config.contains("freeze_at")) faults.freeze_at = config["freeze_at"].get<std::uint64_t>();
    std::vector<std::vector<std::uint8_t>> images;
    for (std::uint8_t k = 0; k < 10; ++k) images.emplace_back(32 * 24, k);  // each picture is its number's last digit
    xeyes::SimCamera simulated(facts(30, 1), images, 30, faults);
    Odd camera(simulated, config.value("fail_opens", 0), config.value("short_every", 0U));

    kiosk::Storage storage;
    kiosk::Pictures pictures(camera, storage, argv[1],
                             {config["rate_hz"], config["exposure_ms"], seconds(config["pause_s"]), seconds(config["silent_s"]), seconds(config["ring_s"])});
    pictures.start();
    const std::int64_t end = kiosk::monotonic_ns() + seconds(config["seconds"]).count();
    kiosk::PicturePtr last;
    while (kiosk::monotonic_ns() < end) {
      const auto got = pictures.newest(last, std::chrono::milliseconds(50));
      if (!got) continue;
      last = got;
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
