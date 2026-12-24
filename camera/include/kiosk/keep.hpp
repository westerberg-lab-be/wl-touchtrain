#pragma once

#include <atomic>
#include <cstdint>
#include <deque>
#include <functional>
#include <limits>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <vector>

#include "kiosk/feed.hpp"
#include "kiosk/pictures.hpp"
#include "kiosk/storage.hpp"

/// Which pictures are kept on the disk (the design's §6). It never deletes one, and never makes its caller wait for the disk.
namespace kiosk {

/// The picture as a JPEG file's bytes. Throws `std::runtime_error`.
std::string jpeg(const Picture& picture, int quality);
/// Half as wide and high, each pixel the mean of four. At least 2 x 2.
Picture half(const Picture& picture);
/// A JPEG file's size and pixels, in gray. Throws `std::runtime_error`.
Picture read_jpeg(const std::string& path);

enum class Why { training, reward, unsure };

struct KeepSettings {
  int quality;    ///< JPEG's, 1 to 100
  bool training;  ///< whether training pictures are kept
  double training_per_s, reward_per_s, unsure_per_s;
  std::chrono::nanoseconds before, after;  ///< how long before a reward, and after its end, its pictures are kept
  double min_free_gb;                      ///< with less than this free on the disk, no picture is kept
  int most_waiting;                        ///< pictures the disk may be behind by: more are left out
  bool reward_half = false;                ///< a reward's pictures at half width and height, except while training pictures are kept
};

class Keeper {
 public:
  using Between = std::function<std::vector<PicturePtr>(std::int64_t from, std::int64_t to)>;

  /// Pictures go to `folder`/<day>/<run>-<frame>.jpg, and a line for each to `folder`/<day>/kept.csv. `between` gives the pictures still
  /// held, for the time before a reward.
  Keeper(Storage& storage, std::string folder, KeepSettings settings, Between between);

  // From any thread.
  /// Every picture as it comes: kept if a reward is on.
  void picture(const PicturePtr& p);
  void offer(const PicturePtr& p, Why why);
  void dose(const feed::Dose& d);
  void dose_end(const feed::DoseEnd& e);
  /// Its rewards are those wl-xcon could not tell of while it was away.
  void hello(const feed::HostHello& h);

 private:
  /// One reward's pictures. Each has its own, so that of two close together neither takes the other's; a picture may be in both.
  struct Reward {
    std::int64_t n, at;
    std::optional<std::int64_t> end_at;
    std::int64_t slot = std::numeric_limits<std::int64_t>::min();  ///< the last slot of time with a picture in it
  };
  /// Lets one through so often, by the pictures' own times.
  struct Pace {
    std::int64_t gap;
    std::optional<std::int64_t> due{};
    bool take(std::int64_t at);
  };
  /// The storage thread's own.
  struct Disk {
    std::string day;
    std::unique_ptr<LineFile> list;
    bool full = false, failed = false;
    std::set<std::string> halves;  ///< the day's pictures that are at half size so far
    std::atomic<int> waiting{0};
  };

  void add(std::int64_t n, std::int64_t at);
  void ended(std::int64_t n, std::int64_t at);
  void look_back();
  void consider(const PicturePtr& p);
  std::int64_t until(const Reward& r) const;
  void keep(const PicturePtr& p, Why why, std::optional<std::int64_t> reward);
  static void write(Disk& disk, const std::string& folder, const KeepSettings& settings, const Picture& p, const std::string& row, bool smaller);

  Storage& storage_;
  const std::string folder_;
  const KeepSettings settings_;
  const Between between_;
  const std::shared_ptr<Disk> disk_ = std::make_shared<Disk>();

  std::mutex lock_;
  Pace training_, unsure_;
  std::deque<Reward> rewards_;  ///< the last ones, kept a while after their pictures are in: they may be told again
  std::optional<std::int64_t> left_out_;  ///< when a picture last was, for the disk being slow
};

}  // namespace kiosk
