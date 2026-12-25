#include "kiosk/pictures.hpp"

#include <algorithm>
#include <cstdio>
#include <limits>
#include <stdexcept>

#include <nlohmann/json.hpp>

#include "kiosk/when.hpp"

namespace kiosk {
namespace {

using namespace std::chrono_literals;
using json = nlohmann::ordered_json;

constexpr auto kLook = 100ms;  // the longest wait for a picture before looking whether to stop

template <class T>
json maybe(const std::optional<T>& value) {
  return value ? json(*value) : json(nullptr);
}

/// Now, on both clocks.
json now() { return {{"mono_ns", monotonic_ns()}, {"utc_ns", utc_ns()}}; }

/// When it reached this computer. A camera times it by the steady clock, which is not everywhere the one we keep.
std::int64_t arrival(const xcore::ImageHeader& h) {
#ifdef __linux__
  return h.arrived_ns ? h.arrived_ns : monotonic_ns();  // the same clock
#endif
  const std::int64_t mono = monotonic_ns();
  if (h.arrived_ns == 0) return mono;
  const auto steady = std::chrono::nanoseconds(std::chrono::steady_clock::now().time_since_epoch()).count();
  return mono - (steady - h.arrived_ns);
}

/// UTC less the clock we keep. Of three looks the quickest: this thread may be put aside between reading one clock and the other.
std::int64_t utc_ahead() {
  std::int64_t best = 0, shortest = std::numeric_limits<std::int64_t>::max();
  for (int k = 0; k < 3; ++k) {
    const std::int64_t before = monotonic_ns(), utc = utc_ns(), took = monotonic_ns() - before;
    if (took < shortest) best = utc - before - took / 2;
    shortest = std::min(shortest, took);
  }
  return best;
}

std::string seconds(std::chrono::nanoseconds time) {
  char text[32];
  std::snprintf(text, sizeof text, "%g s", std::chrono::duration<double>(time).count());
  return text;
}

}  // namespace

Pictures::Pictures(xcore::Camera& camera, Storage& storage, std::string folder, CameraSettings settings,
                   std::function<void(const PicturePtr&)> on_picture)
    : camera_(camera), storage_(storage), folder_(std::move(folder)), settings_(settings), on_picture_(std::move(on_picture)) {}

void Pictures::start() {
  thread_ = std::thread([this] {
    try {
      work();
    } catch (...) {
      const std::lock_guard hold(lock_);
      error_ = std::current_exception();
    }
    changed_.notify_all();
  });
}

void Pictures::stop() {
  if (!thread_.joinable()) return;
  {
    const std::lock_guard hold(lock_);
    stopping_ = true;
  }
  changed_.notify_all();
  thread_.join();
}

bool Pictures::stopping() const {
  const std::lock_guard hold(lock_);
  return stopping_;
}

void Pictures::rest(std::chrono::nanoseconds time) {
  std::unique_lock hold(lock_);
  changed_.wait_for(hold, time, [this] { return stopping_; });
}

void Pictures::complain(const std::string& what) {
  if (what != said_) warn("camera: " + what);
  said_ = what;
}

void Pictures::work() {
  // The program that ran before this one may have stopped a moment ago, and its last run needs the pause after it too.
  rest(settings_.pause);
  while (!stopping()) {
    try {
      one_run();
    } catch (const xcore::CameraError& e) {
      complain(e.what());
    }
    camera_.stop();
    rest(settings_.pause);
  }
}

void Pictures::put(const Log& log, std::string line) {
  storage_.post([log, line = std::move(line)] { log->line(line); });
}

void Pictures::one_run() {
  camera_.open();
  for (const auto& [name, value] : {std::pair{"rate_hz", settings_.rate_hz}, std::pair{"exposure_ms", settings_.exposure_ms}})
    if (!camera_.set(name, value)) throw std::runtime_error("the camera refuses " + std::string(name) + " " + std::to_string(value));
  const auto& facts = camera_.facts();
  const auto report = camera_.report();
  const std::int64_t utc = utc_ns();
  const std::string run = run_name(utc);

  json start{{"format", 2}, {"run", run}, {"boot_id", boot_id()}};
  start.update(now());
  start.update({{"rate_hz", facts.rate_hz}, {"exposure_ms", facts.exposure_ms}, {"width", facts.width}, {"height", facts.height},
                {"camera", {{"maker", maybe(report.maker)}, {"model", maybe(report.model)}, {"serial", maybe(report.serial)},
                            {"firmware", maybe(report.firmware)}, {"time_stamp_marks", maybe(report.time_stamp_marks)}}}});
  const Log log = std::make_shared<LineFile>(folder_ + "/" + day_name(utc) + "/" + run + ".csv", false,
                                             "# " + json{{"start", start}}.dump() + "\nframe,camera_ns,mono_ns,utc_ns,exposure_ns,complete");
  camera_.arm();

  std::int64_t taken = 0;
  const std::string why = take(log, run, taken);
  camera_.stop();
  json stop = now();
  stop.update({{"pictures", taken}, {"why", why}});
  put(log, "# " + json{{"stop", stop}}.dump());
  if (!stopping()) complain(why);
}

/// Takes pictures until something ends the run, and says what.
std::string Pictures::take(const Log& log, const std::string& run, std::int64_t& taken) {
  const auto begun = std::chrono::steady_clock::now();
  auto last = begun;  // when the last whole picture came
  bool broken = false;  // whether one that is not whole came since
  std::int64_t frame = -1;
  const auto row = [&](const xcore::ImageHeader& h, std::int64_t at, std::int64_t utc, bool whole) {
    put(log, (whole ? std::to_string(h.frame) : "") + "," + (xcore::knows_time(h.camera_ns) ? std::to_string(h.camera_ns) : "") + "," +
                 std::to_string(at) + "," + std::to_string(utc) + "," + (whole ? std::to_string(h.exposure_ns) : "") + "," + (whole ? "1" : "0"));
    ++taken;
  };
  const auto silent = [&]() -> std::string {
    if (std::chrono::steady_clock::now() - last < settings_.silent) return "";
    return (broken ? "no whole picture for " : "no picture for ") + seconds(settings_.silent);
  };
  const auto not_whole = [&](const xcore::ImageHeader& h) {
    broken = true;
    const std::int64_t at = arrival(h);
    row(h, at, at + utc_ahead(), false);  // nobody may rely on its number, so it gets none
    return silent();
  };
  // What each answer does; a text ends the run.
  const xcore::Answers answers{
      [&](const xcore::Image& image) -> std::string {
        const auto& h = image.header;
        // A camera says `Broken` for one that is cut. Should one ever not, nothing may read past its end.
        if (image.pixels.size() < xcore::pixel_bytes(h)) return not_whole(h);
        last = std::chrono::steady_clock::now();
        broken = false;
        const auto count = static_cast<std::int64_t>(h.frame);
        if (count <= frame) return "the count went from " + std::to_string(frame) + " to " + std::to_string(count);
        frame = count;
        said_.clear();  // it works again, so the next failure is news
        auto picture = std::make_shared<Picture>();
        picture->run = run;
        picture->frame = frame;
        picture->at = arrival(h);
        picture->utc_ns = picture->at + utc_ahead();
        row(h, picture->at, picture->utc_ns, true);
        picture->exposure_ns = h.exposure_ns;
        if (h.gain_mdb != xcore::kGainUnknown) picture->gain_db = h.gain_mdb / 1000.0;
        picture->width = h.width;
        picture->height = h.height;
        picture->pixels.resize(static_cast<std::size_t>(picture->width) * static_cast<std::size_t>(picture->height));
        xcore::to_eight(image.pixels, h.format, h.bits, picture->pixels);
        {
          const std::lock_guard hold(lock_);
          ring_.push_back(picture);
          while (picture->at - ring_.front()->at > settings_.ring.count()) ring_.pop_front();
        }
        changed_.notify_all();
        if (on_picture_) on_picture_(picture);
        return "";
      },
      [&](const xcore::Broken& cut) { return not_whole(cut.header); },
      [&](const xcore::Waited&) { return silent(); },
      [](const xcore::Lost& lost) { return "lost: " + std::string(lost.why); },
      [](const xcore::Ended& ended) { return "ended: " + std::string(ended.why); }};
  while (!stopping()) {
    if (may_renew_ && std::chrono::steady_clock::now() - begun >= settings_.longest) return "a run long enough, and nobody there";
    if (const std::string why = std::visit(answers, camera_.next(kLook)); !why.empty()) return why;
  }
  return "asked to stop";
}

PicturePtr Pictures::newest(const PicturePtr& after, std::chrono::nanoseconds limit) {
  std::unique_lock hold(lock_);
  const auto there = [&] { return error_ || (!ring_.empty() && ring_.back() != after); };
  changed_.wait_for(hold, limit, there);
  if (error_) std::rethrow_exception(error_);
  return there() ? ring_.back() : nullptr;
}

std::vector<PicturePtr> Pictures::between(std::int64_t from, std::int64_t to) const {
  const std::lock_guard hold(lock_);
  std::vector<PicturePtr> out;
  for (const auto& p : ring_)
    if (from <= p->at && p->at <= to) out.push_back(p);
  return out;
}

}  // namespace kiosk
