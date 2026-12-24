// The kiosk's camera program: kiosk-camera --settings FILE. docs/superpowers/specs/2026-12-23-camera-program-design.md.

#include <atomic>
#include <csignal>
#include <cstdlib>
#include <memory>
#include <thread>

#include "kiosk/recognize.hpp"
#include "kiosk/settings.hpp"

namespace {

std::atomic<bool> asked_to_stop{false};
static_assert(std::atomic<bool>::is_always_lock_free);

std::unique_ptr<xeyes::Camera> simulated(const kiosk::Settings& s) {
  xeyes::CameraFacts facts{};
  facts.name = "simulated";
  facts.width = s.simulated_width;
  facts.height = s.simulated_height;
  facts.rate_hz = s.camera.rate_hz;
  facts.exposure_ms = s.camera.exposure_ms;
  facts.bits = 8;
  xeyes::Faults faults;
  if (s.simulated_lose_every > 0) faults.die_at = static_cast<std::uint64_t>(s.simulated_lose_every);
  std::vector<std::vector<std::uint8_t>> gray{std::vector<std::uint8_t>(static_cast<std::size_t>(facts.width * facts.height), 128)};
  return std::make_unique<xeyes::SimCamera>(facts, std::move(gray), facts.rate_hz, faults);
}

/// From its end the program has 10 s to finish. A disk or a camera that hangs would otherwise keep it, with its socket gone, and the
/// system would never start it again.
struct Deadline {
  Deadline() = default;
  Deadline(const Deadline&) = delete;
  Deadline& operator=(const Deadline&) = delete;
  ~Deadline() {
    std::thread([] {
      std::this_thread::sleep_for(std::chrono::seconds(10));
      kiosk::warn("the camera or the disk did not end in 10 s: ending without it");
      std::_Exit(1);
    }).detach();
  }
};

void run(const kiosk::Settings& s) {
  std::unique_ptr<kiosk::Recognizer> recognizer;
  if (s.networks) {
    recognizer = kiosk::looking(*s.networks, s.simulated_width, s.simulated_height);
  } else {
    try {
      recognizer = kiosk::scripted(s.script);
    } catch (const std::exception& e) {
      throw kiosk::SettingsError("recognition.script: " + std::string(e.what()));
    }
  }
  kiosk::warn(std::string("the camera is simulated") + (s.networks ? "" : " and what it sees is scripted") + ": no animal is being looked at");
  const auto camera = simulated(s);

  // Each is used by those after it, so they end in the other order, and the disk's work is done last.
  kiosk::Storage storage;
  std::unique_ptr<kiosk::Pictures> pictures;
  kiosk::Keeper keeper(storage, s.pictures, s.keep, [&](std::int64_t from, std::int64_t to) { return pictures->between(from, to); });
  pictures = std::make_unique<kiosk::Pictures>(*camera, storage, s.pictures, s.camera, [&](const kiosk::PicturePtr& p) { keeper.picture(p); });
  std::optional<kiosk::Unheard> unheard;
  if (!recognizer->judges_drinking()) {
    const std::string sum = recognizer->checksum().substr(0, 8);
    unheard.emplace(storage, s.pictures, recognizer->model() + (sum.empty() ? "" : "@" + sum), kiosk::monotonic_ns());
  }
  kiosk::Recognized source(*pictures, *recognizer, keeper, s.quiet, unheard ? &*unheard : nullptr);
  kiosk::Service service(source, s.socket, kiosk::monotonic_ns, "kiosk-camera", [&](const kiosk::feed::Msg& msg) {
    if (const auto* dose = std::get_if<kiosk::feed::Dose>(&msg)) keeper.dose(*dose);
    if (const auto* end = std::get_if<kiosk::feed::DoseEnd>(&msg)) keeper.dose_end(*end);
    if (const auto* hello = std::get_if<kiosk::feed::HostHello>(&msg)) keeper.hello(*hello);
    if (unheard) unheard->message(msg, kiosk::monotonic_ns());
  });
  {
    const Deadline deadline;  // its time begins when this block is left, by whatever way
    service.start();
    pictures->start();
    while (!asked_to_stop && !service.wait(std::chrono::milliseconds(100))) {}
  }
  service.stop();
  pictures->stop();
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 3 || std::string(argv[1]) != "--settings") {
    kiosk::warn("kiosk-camera --settings FILE");
    return 2;
  }
  for (const int number : {SIGINT, SIGTERM}) std::signal(number, [](int) { asked_to_stop = true; });
  try {
    run(kiosk::load_settings(argv[2]));
  } catch (const std::exception& e) {
    kiosk::warn(std::string("ending: ") + e.what());
    return 1;
  }
}
