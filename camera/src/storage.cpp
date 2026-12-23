#include "kiosk/storage.hpp"

#include <fcntl.h>
#include <unistd.h>

#include <cerrno>
#include <cstring>
#include <exception>
#include <filesystem>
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

void Storage::post(std::function<void()> job) {
  {
    const std::lock_guard hold(lock_);
    jobs_.push_back(std::move(job));
  }
  more_.notify_all();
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

LineFile::LineFile(const std::string& path, bool append, const std::string& header) : path_(path) {
  std::error_code failed;
  std::filesystem::create_directories(std::filesystem::path(path).parent_path(), failed);
  fd_ = ::open(path.c_str(), O_WRONLY | O_CREAT | O_CLOEXEC | (append ? O_APPEND : O_EXCL), 0660);
  if (fd_ < 0) {
    give_up();
  } else if (!header.empty() && lseek(fd_, 0, SEEK_END) == 0) {
    line(header);
  }
}

LineFile::~LineFile() {
  if (fd_ >= 0) ::close(fd_);
}

void LineFile::give_up() {
  warn("no log: " + path_ + ": " + std::strerror(errno));
  if (fd_ >= 0) ::close(fd_);
  fd_ = -1;
}

void LineFile::line(std::string text) {
  if (fd_ < 0) return;
  text += '\n';
  for (std::size_t done = 0; done < text.size();) {
    const auto wrote = ::write(fd_, text.data() + done, text.size() - done);
    if (wrote < 0 && errno == EINTR) continue;
    if (wrote < 0) {
      give_up();
      return;
    }
    done += static_cast<std::size_t>(wrote);
  }
}

}  // namespace kiosk
