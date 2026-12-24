#pragma once

#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <exception>
#include <atomic>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <vector>

#include <xeyes/camera.hpp>

#include "kiosk/storage.hpp"

/// The camera's thread: takes each picture, logs it, and holds the last few seconds of them. Nothing makes it wait. A camera that
/// is lost, silent or not there is tried again for as long as the program runs; while it is, there are no pictures.
namespace kiosk {

struct Picture {
  std::string run;             ///< names one unbroken count
  std::int64_t frame = 0;      ///< the camera's count, from 0 at each run
  std::int64_t camera_ns = 0;  ///< the exposure's start, on the camera's clock
  std::int64_t at = 0;         ///< when it reached this computer: CLOCK_MONOTONIC
  std::int64_t utc_ns = 0;     ///< the same moment in UTC
  std::uint32_t exposure_ns = 0;
  std::optional<double> gain_db;
  int width = 0, height = 0;
  std::vector<std::uint8_t> pixels;  ///< gray, 8 bits, row by row from the top
};
using PicturePtr = std::shared_ptr<const Picture>;

struct CameraSettings {
  double rate_hz, exposure_ms;
  std::chrono::nanoseconds pause;   ///< between runs, with no exposures: the recorder shows a run's first edge by it
  std::chrono::nanoseconds silent;  ///< with no picture for this long, the camera is started again
  std::chrono::nanoseconds ring;    ///< how far back pictures are held
  std::chrono::nanoseconds longest = std::chrono::hours(24 * 365);  ///< a run this old ends as soon as it may
};

class Pictures {
 public:
  /// Logs go to `folder`/<day>/<run>.csv (docs/picture-log-note.md). `on_picture` is called on the camera's thread for each whole
  /// picture: it must not wait.
  Pictures(xeyes::Camera& camera, Storage& storage, std::string folder, CameraSettings settings,
           std::function<void(const PicturePtr&)> on_picture = {});
  ~Pictures() { stop(); }
  Pictures(const Pictures&) = delete;
  Pictures& operator=(const Pictures&) = delete;

  void start();
  void stop();
  /// Whether a run that is old enough may give way to a new one now: nobody is there to miss.
  void may_renew(bool may) { may_renew_ = may; }

  /// The newest picture, if it is not `after`, waiting up to `limit` for one. Throws what ended the camera's thread, if anything did.
  PicturePtr newest(const PicturePtr& after, std::chrono::nanoseconds limit);
  /// Those held that came in [from, to], oldest first.
  std::vector<PicturePtr> between(std::int64_t from, std::int64_t to) const;

 private:
  using Log = std::shared_ptr<LineFile>;  ///< touched only by the storage thread

  void work();
  void one_run();
  void complain(const std::string& what);
  std::string take(const Log& log, const std::string& run, std::int64_t& taken);
  void put(const Log& log, std::string line);
  void rest(std::chrono::nanoseconds time);
  bool stopping() const;

  xeyes::Camera& camera_;
  Storage& storage_;
  const std::string folder_;
  const CameraSettings settings_;
  const std::function<void(const PicturePtr&)> on_picture_;
  std::string said_;  ///< the last thing warned of, so that it is not said each time

  mutable std::mutex lock_;
  std::condition_variable changed_;
  std::deque<PicturePtr> ring_;
  std::exception_ptr error_;
  bool stopping_ = false;
  std::atomic<bool> may_renew_{false};
  std::thread thread_;
};

}  // namespace kiosk
