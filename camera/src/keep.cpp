#include "kiosk/keep.hpp"

#include <fcntl.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <turbojpeg.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <limits>
#include <stdexcept>

#include "kiosk/answers.hpp"
#include "kiosk/when.hpp"

namespace kiosk {
namespace {

const char* name_of(Why why) { return why == Why::training ? "training" : why == Why::reward ? "reward" : "unsure"; }

std::int64_t gap(double per_s) { return static_cast<std::int64_t>(1e9 / per_s); }

/// All of it or nothing: under another name until it is whole.
void write_whole(const std::string& path, const std::string& bytes) {
  const std::string part = path + ".part";
  std::FILE* file = std::fopen(part.c_str(), "wbe");
  bool good = file && std::fwrite(bytes.data(), 1, bytes.size(), file) == bytes.size();
  if (file) good = std::fclose(file) == 0 && good;
  if (good && std::rename(part.c_str(), path.c_str()) == 0) return;
  const int why = errno;
  unlink(part.c_str());
  throw std::runtime_error(path + ": " + std::strerror(why));
}

}  // namespace

std::string jpeg(const Picture& p, int quality) {
  const std::unique_ptr<void, decltype(&tj3Destroy)> tool(tj3Init(TJINIT_COMPRESS), &tj3Destroy);
  if (!tool) throw std::runtime_error("no JPEG encoder");
  unsigned char* bytes = nullptr;
  std::size_t size = 0;
  const bool good = tj3Set(tool.get(), TJPARAM_QUALITY, quality) == 0 && tj3Set(tool.get(), TJPARAM_SUBSAMP, TJSAMP_GRAY) == 0 &&
                    tj3Compress8(tool.get(), p.pixels.data(), p.width, 0, p.height, TJPF_GRAY, &bytes, &size) == 0;
  std::string out;
  if (good) out.assign(reinterpret_cast<const char*>(bytes), size);
  tj3Free(bytes);
  if (!good) throw std::runtime_error(std::string("JPEG: ") + tj3GetErrorStr(tool.get()));
  return out;
}

Keeper::Keeper(Storage& storage, std::string folder, KeepSettings settings, Between between)
    : storage_(storage), folder_(std::move(folder)), settings_(settings), between_(std::move(between)),
      training_{gap(settings.training_per_s)}, reward_{gap(settings.reward_per_s)}, unsure_{gap(settings.unsure_per_s)} {}

bool Keeper::Pace::take(std::int64_t at) {
  if (due && at < *due) return false;
  // By a timetable, so that waiting for the next picture each time does not add up to a lower rate.
  due = (due && at - *due < gap ? *due : at) + gap;
  return true;
}

void Keeper::offer(const PicturePtr& p, Why why) {
  const std::lock_guard hold(lock_);
  if (why == Why::training && !settings_.training) return;
  if ((why == Why::training ? training_ : unsure_).take(p->at)) keep(p, why, {});
}

void Keeper::picture(const PicturePtr& p) {
  const std::lock_guard hold(lock_);
  consider(p);
}

void Keeper::dose(const feed::Dose& d) {
  const std::lock_guard hold(lock_);
  for (const auto& r : rewards_)
    if (r.n == d.n && r.at == d.at) return;  // told again
  rewards_.push_back({d.n, d.at, {}});
  // The time before it, and all since, if it was told late.
  for (const auto& p : between_(d.at - settings_.before.count(), std::numeric_limits<std::int64_t>::max())) consider(p);
}

void Keeper::dose_end(const feed::DoseEnd& e) {
  const std::lock_guard hold(lock_);
  for (auto r = rewards_.rbegin(); r != rewards_.rend(); ++r) {
    if (r->n != e.n) continue;
    if (!r->end_at && e.at >= r->at) r->end_at = e.at;
    return;
  }
}

/// When a reward's pictures end. An end that never comes counts as it does in who drank.
std::int64_t Keeper::until(const Reward& r) const {
  return std::min(r.end_at.value_or(std::numeric_limits<std::int64_t>::max()), r.at + kNoEndNs) + settings_.after.count();
}

void Keeper::consider(const PicturePtr& p) {
  if (p->at <= considered_) return;
  std::erase_if(rewards_, [&](const Reward& r) { return until(r) < p->at; });
  const Reward* newest = nullptr;
  for (const auto& r : rewards_)
    if (r.at - settings_.before.count() <= p->at && (!newest || r.at > newest->at)) newest = &r;
  if (!newest) return;
  considered_ = p->at;
  if (reward_.take(p->at)) keep(p, Why::reward, newest->n);
}

void Keeper::keep(const PicturePtr& p, Why why, std::optional<std::int64_t> reward) {
  if (disk_->waiting >= settings_.most_waiting) {
    if (!slow_) warn("the disk is too slow: leaving pictures out");
    slow_ = true;
    return;
  }
  if (disk_->waiting == 0) slow_ = false;
  ++disk_->waiting;
  std::string row = p->run + "," + std::to_string(p->frame) + "," + std::to_string(p->at) + "," + std::to_string(p->utc_ns) + "," + name_of(why) +
                    "," + (reward ? std::to_string(*reward) : "");
  storage_.post([disk = disk_, folder = folder_, settings = settings_, p, row = std::move(row)] {
    try {
      write(*disk, folder, settings, *p, row);
      disk->failed = false;
    } catch (const std::exception& e) {
      if (!disk->failed) warn(std::string("a picture was not kept: ") + e.what());
      disk->failed = true;
    }
    --disk->waiting;
  });
}

void Keeper::write(Disk& disk, const std::string& folder, const KeepSettings& settings, const Picture& p, const std::string& row) {
  const std::string day = day_name(p.utc_ns), there = folder + "/" + day;
  std::filesystem::create_directories(there);
  struct statvfs room{};
  if (statvfs(there.c_str(), &room) != 0) throw std::runtime_error(there + ": " + std::strerror(errno));
  const double free_gb = static_cast<double>(room.f_bavail) * static_cast<double>(room.f_frsize) / 1e9;
  if (free_gb < settings.min_free_gb) {
    if (!disk.full) warn("keeping no pictures: " + std::to_string(free_gb) + " GB is free, and the settings ask for more");
    disk.full = true;
    return;
  }
  disk.full = false;
  char name[32];
  std::snprintf(name, sizeof name, "-%08lld.jpg", static_cast<long long>(p.frame));
  const std::string path = there + "/" + p.run + name;
  if (!std::filesystem::exists(path)) write_whole(path, jpeg(p, settings.quality));  // there already if kept for another reason
  if (disk.day != day || !disk.list || !disk.list->open()) {
    disk.list = std::make_unique<LineFile>(there + "/kept.csv", true, "run,frame,mono_ns,utc_ns,why,reward");
    disk.day = day;
  }
  disk.list->line(row);
}

}  // namespace kiosk
