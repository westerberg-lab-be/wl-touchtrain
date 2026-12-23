#pragma once

#include <condition_variable>
#include <deque>
#include <functional>
#include <mutex>
#include <string>
#include <string_view>
#include <thread>

/// The one thread that writes to the disk, so that nothing else waits for it.
namespace kiosk {

/// One line to the program's log (the system's journal), with the time it adds.
void warn(const std::string& what);

/// Jobs, done in order. A job reports its own failures; what it throws is only warned of.
class Storage {
 public:
  Storage() : thread_([this] { work(); }) {}
  /// Does what is left, then ends.
  ~Storage();
  Storage(const Storage&) = delete;
  Storage& operator=(const Storage&) = delete;

  void post(std::function<void()> job);

 private:
  void work();

  std::mutex lock_;
  std::condition_variable more_;
  std::deque<std::function<void()>> jobs_;
  bool ending_ = false;
  std::thread thread_;
};

/// A new file, written whole lines at a time. After a failure it writes nothing more, and has said so.
class LineFile {
 public:
  /// Makes the folder too. Never replaces a file: `append` adds to one, otherwise one already there is a failure. `header` is the
  /// first line of a file that is empty.
  LineFile(const std::string& path, bool append, const std::string& header = {});
  ~LineFile();
  LineFile(const LineFile&) = delete;
  LineFile& operator=(const LineFile&) = delete;

  void line(std::string text);
  bool open() const { return fd_ >= 0; }

 private:
  void give_up();

  const std::string path_;
  int fd_ = -1;
};

}  // namespace kiosk
