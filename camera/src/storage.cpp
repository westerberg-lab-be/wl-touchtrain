#include "kiosk/storage.hpp"

#include <fcntl.h>
#include <unistd.h>

#include <cerrno>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <system_error>
#include <iostream>

namespace kiosk {

void warn(const std::string& what) { std::cerr << (what + "\n") << std::flush; }

Storage::~Storage() {
  {
    const std::lock_guard hold(lock_);
    ending_ = true;
  }
  more_.notify_all();
  thread_.join();
}

bool Storage::post(std::function<void()> job) {
  {
    const std::lock_guard hold(lock_);
    if (jobs_.size() >= most_) {
      if (!behind_) warn("the disk does not keep up: leaving out log lines and pictures");
      behind_ = true;
      return false;
    }
    if (jobs_.empty()) behind_ = false;
    jobs_.push_back(std::move(job));
  }
  more_.notify_all();
  return true;
}

void Storage::work() {
  while (true) {
    std::function<void()> job;
    {
      std::unique_lock hold(lock_);
      more_.wait(hold, [this] { return ending_ || !jobs_.empty(); });
      if (jobs_.empty()) return;
      job = std::move(jobs_.front());
      jobs_.pop_front();
    }
    try {
      job();
    } catch (const std::exception& e) {
      warn(std::string("storage: ") + e.what());
    }
  }
}

namespace {

[[noreturn]] void fail() { throw std::system_error(errno, std::generic_category()); }

/// A power cut can leave half a line at the end; the next would be joined to it.
void drop_half_line(const std::string& path) {
  std::ifstream file(path, std::ios::binary);
  if (!file) return;
  const std::string all{std::istreambuf_iterator<char>(file), {}};
  if (!all.empty() && all.back() != '\n') std::filesystem::resize_file(path, all.rfind('\n') + 1);  // 0 if there is no whole line
}

}  // namespace

LineFile::LineFile(std::string path, bool append, std::string header) : path_(std::move(path)), header_(std::move(header)), append_(append) {}

LineFile::~LineFile() {
  if (fd_ >= 0) ::close(fd_);
}

void LineFile::open() {
  std::filesystem::create_directories(std::filesystem::path(path_).parent_path());
  if (append_) drop_half_line(path_);
  fd_ = ::open(path_.c_str(), O_WRONLY | O_CREAT | O_CLOEXEC | O_APPEND | (append_ ? 0 : O_EXCL), 0660);
  if (fd_ < 0) fail();
}

void LineFile::write(const std::string& text) {
  const off_t before = ::lseek(fd_, 0, SEEK_END);
  for (std::size_t done = 0; done < text.size();) {
    const auto wrote = ::write(fd_, text.data() + done, text.size() - done);
    if (wrote < 0 && errno == EINTR) continue;
    if (wrote < 0) {
      const int why = errno;
      if (before >= 0 && ::ftruncate(fd_, before) != 0) warn(path_ + ": half a line is left in it");
      errno = why;
      fail();
    }
    done += static_cast<std::size_t>(wrote);
  }
}

void LineFile::line(const std::string& text) {
  try {
    if (fd_ < 0) open();
    if (!header_.empty() && ::lseek(fd_, 0, SEEK_END) == 0) write(header_ + "\n");
    write(text + "\n");
    if (failing_) warn(path_ + ": written again");
    failing_ = false;
  } catch (const std::exception& e) {
    if (!failing_) warn("no log: " + path_ + ": " + e.what());
    failing_ = true;
  }
}

}  // namespace kiosk
