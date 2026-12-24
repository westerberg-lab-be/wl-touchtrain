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
#include <fstream>
#include <iterator>
#include <limits>
#include <stdexcept>

#include "kiosk/answers.hpp"
#include "kiosk/when.hpp"

namespace kiosk {
namespace {

const char* name_of(Why why) { return why == Why::training ? "training" : why == Why::reward ? "reward" : "unsure"; }

std::int64_t gap(double per_s) { return static_cast<std::int64_t>(1e9 / per_s); }

constexpr std::int64_t kCaughtUp = 10 * kSecond;     // with none left out for so long, a slow disk is news again
constexpr std::int64_t kRemembered = 600 * kSecond;  // how long a reward may be told again

std::int64_t plus(std::int64_t a, std::int64_t b) {
  std::int64_t sum = 0;
  return __builtin_add_overflow(a, b, &sum) ? std::numeric_limits<std::int64_t>::max() : sum;
}

/// All of it or nothing: under another name until it is whole.
void write_whole(const std::string& path, const std::string& bytes) {
  const std::string part = path + ".part";
  std::FILE* file = std::fopen(part.c_str(), "wbe");
  bool good = file && std::fwrite(bytes.data(), 1, bytes.size(), file) == bytes.size();
  if (file) good = std::fflush(file) == 0 && ::fsync(fileno(file)) == 0 && good;  // before its name, or a power cut leaves the name alone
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

Picture read_jpeg(const std::string& path) {
  std::ifstream file(path, std::ios::binary);
  const std::string bytes{std::istreambuf_iterator<char>(file), {}};
  if (!file || bytes.empty()) throw std::runtime_error("cannot read " + path);
  const std::unique_ptr<void, decltype(&tj3Destroy)> tool(tj3Init(TJINIT_DECOMPRESS), &tj3Destroy);
  if (!tool) throw std::runtime_error("no JPEG decoder");
  const auto* data = reinterpret_cast<const unsigned char*>(bytes.data());
  Picture p;
  bool good = tj3Set(tool.get(), TJPARAM_STOPONWARNING, 1) == 0 && tj3DecompressHeader(tool.get(), data, bytes.size()) == 0;
  if (good) {
    p.width = tj3Get(tool.get(), TJPARAM_JPEGWIDTH);
    p.height = tj3Get(tool.get(), TJPARAM_JPEGHEIGHT);
    p.pixels.resize(static_cast<std::size_t>(p.width) * static_cast<std::size_t>(p.height));
    good = tj3Decompress8(tool.get(), data, bytes.size(), p.pixels.data(), 0, TJPF_GRAY) == 0;
  }
  if (!good) throw std::runtime_error(path + ": " + tj3GetErrorStr(tool.get()));
  return p;
}

Keeper::Keeper(Storage& storage, std::string folder, KeepSettings settings, Between between)
    : storage_(storage), folder_(std::move(folder)), settings_(settings), between_(std::move(between)),
      training_{gap(settings.training_per_s)}, unsure_{gap(settings.unsure_per_s)} {}

bool Keeper::Pace::take(std::int64_t at) {
  if (due && at < *due) return false;
  // By a timetable, so that waiting for the next picture each time does not add up to a lower rate.
  due = (due && at - *due < gap ? *due : at) + gap;
  return true;
}

void Keeper::offer(const PicturePtr& p, Why why) {
  const std::lock_guard hold(lock_);
  if (settings_.training != (why == Why::training)) return;  // unsure faces are for after training, which keeps them anyway
  if ((why == Why::training ? training_ : unsure_).take(p->at)) keep(p, why, {});
}

void Keeper::picture(const PicturePtr& p) {
  const std::lock_guard hold(lock_);
  std::erase_if(rewards_, [&](const Reward& r) { return plus(until(r), kRemembered) < p->at; });
  consider(p);
}

void Keeper::dose(const feed::Dose& d) {
  const std::lock_guard hold(lock_);
  add(d.n, d.at);
  look_back();
}

void Keeper::dose_end(const feed::DoseEnd& e) {
  const std::lock_guard hold(lock_);
  ended(e.n, e.at);
}

void Keeper::hello(const feed::HostHello& h) {
  const std::lock_guard hold(lock_);
  for (const auto& u : h.unanswered) {
    add(u.n, u.at);
    if (u.end_at) ended(u.n, *u.end_at);
  }
  look_back();  // once all are known, with their ends
}

void Keeper::add(std::int64_t n, std::int64_t at) {
  for (const auto& r : rewards_)
    if (r.n == n && r.at == at) return;  // told again
  rewards_.push_back({n, at, {}});
}

void Keeper::ended(std::int64_t n, std::int64_t at) {
  for (auto r = rewards_.rbegin(); r != rewards_.rend(); ++r) {
    if (r->n != n) continue;
    if (!r->end_at && at >= r->at) r->end_at = at;
    return;
  }
}

/// The pictures from before a reward, and all since if it was told late.
void Keeper::look_back() {
  for (const auto& p : between_(0, std::numeric_limits<std::int64_t>::max())) consider(p);
}

/// When a reward's pictures end. An end that never comes counts as it does in who drank.
std::int64_t Keeper::until(const Reward& r) const {
  return plus(std::min(r.end_at.value_or(std::numeric_limits<std::int64_t>::max()), plus(r.at, kNoEndNs)), settings_.after.count());
}

/// For each reward it belongs to, the first picture in each slot of time: slots of one clock, so that two rewards share pictures.
void Keeper::consider(const PicturePtr& p) {
  const std::int64_t slot = p->at / gap(settings_.reward_per_s);
  for (auto& r : rewards_) {
    if (p->at < r.at - settings_.before.count() || p->at > until(r) || slot <= r.slot) continue;
    r.slot = slot;
    keep(p, Why::reward, r.n);
  }
}

void Keeper::keep(const PicturePtr& p, Why why, std::optional<std::int64_t> reward) {
  if (disk_->waiting >= settings_.most_waiting) {
    if (!left_out_ || p->at - *left_out_ > kCaughtUp) warn("the disk is too slow: leaving pictures out");
    left_out_ = p->at;
    return;
  }
  ++disk_->waiting;
  std::string row = p->run + "," + std::to_string(p->frame) + "," + std::to_string(p->at) + "," + std::to_string(p->utc_ns) + "," + name_of(why) +
                    "," + (reward ? std::to_string(*reward) : "");
  const bool posted = storage_.post([disk = disk_, folder = folder_, settings = settings_, p, row = std::move(row),
                                     smaller = why == Why::reward && settings_.reward_half && !settings_.training && p->width >= 2 && p->height >= 2] {
    try {
      write(*disk, folder, settings, *p, row, smaller);
      disk->failed = false;
    } catch (const std::exception& e) {
      if (!disk->failed) warn(std::string("a picture was not kept: ") + e.what());
      disk->failed = true;
    }
    --disk->waiting;
  });
  if (!posted) --disk_->waiting;
}

void Keeper::write(Disk& disk, const std::string& folder, const KeepSettings& settings, const Picture& p, const std::string& row,
                   bool smaller) {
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
  if (disk.day != day) disk.halves.clear();
  if (!std::filesystem::exists(path) || (!smaller && disk.halves.contains(path))) {  // otherwise it was kept for another reason
    write_whole(path, jpeg(smaller ? half(p) : p, settings.quality));
    if (smaller) disk.halves.insert(path);
    else disk.halves.erase(path);
  }
  if (disk.day != day) {
    disk.list = std::make_unique<LineFile>(there + "/kept.csv", true, "run,frame,mono_ns,utc_ns,why,reward");
    disk.day = day;
  }
  disk.list->line(row);
}

}  // namespace kiosk
