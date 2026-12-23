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
  /// `most`: jobs that may wait. A disk that hangs would otherwise fill the memory.
  explicit Storage(std::size_t most = 100'000) : most_(most), thread_([this] { work(); }) {}
  /// Does what is left, then ends.
  ~Storage();
  Storage(const Storage&) = delete;
  Storage& operator=(const Storage&) = delete;

  /// False if too many wait: the job is dropped.
  bool post(std::function<void()> job);

 private:
  void work();

  const std::size_t most_;
  std::mutex lock_;
  std::condition_variable more_;
  std::deque<std::function<void()>> jobs_;
  bool ending_ = false, behind_ = false;
  std::thread thread_;
};

/// A file of whole lines, for the storage thread. A line the disk refuses is lost, and only that line: the next is tried again, and
/// what was half written is taken back. It warns when that begins and when it is over.
class LineFile {
 public:
  /// Touches no disk yet: the first line makes the file, and its folder. Never replaces a file: `append` adds to one, otherwise one
  /// already there is a failure. `header` goes before the first line of an empty file.
  LineFile(std::string path, bool append, std::string header = {});
  ~LineFile();
  LineFile(const LineFile&) = delete;
  LineFile& operator=(const LineFile&) = delete;

  void line(const std::string& text);

 private:
  void open();
  void write(const std::string& text);

  const std::string path_, header_;
  bool append_, failing_ = false;
  int fd_ = -1;
};

}  // namespace kiosk
