#pragma once

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <exception>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <thread>
#include <vector>

#include "kiosk/answers.hpp"
#include "kiosk/feed.hpp"
#include "kiosk/when.hpp"

/// The identity service: a Unix socket that tells one host who is at the screen and who drank (docs/identity-feed-note.md). The
/// reference is wl_xarcade/faceid/service.py, whose own tests run against this one (tests/test_camera_service.py).
///
/// Two threads. One takes frames from a `Source` and never waits for the host. The other does all the socket work, never blocking on
/// any one connection, and keeps the answers' deadlines. If the host reads slowly the waiting reading is overwritten by the next;
/// answers queue. If either thread fails the service ends, and `wait` throws the reason, so a supervisor can start it again.
namespace kiosk {

/// One frame judged. `reading.jpeg` stays empty: the service decides which readings carry a picture.
struct Frame {
  feed::Reading reading;
  Look look;
  std::shared_ptr<const std::string> jpeg;
};

class Source {
 public:
  virtual ~Source() = default;
  virtual std::string model() const = 0;
  virtual std::set<std::string> animals() const = 0;  ///< those the model knows
  virtual bool judges_drinking() const = 0;
  /// The next frame, or nothing, at least twice a second, while there is none. Throws when it fails; it never ends otherwise.
  virtual std::optional<Frame> next() = 0;
};

class Service {
 public:
  using Clock = std::function<std::int64_t()>;

  /// `on_message` is told of each `hello`, `dose` and `dose_end` taken, on the socket thread: it must not wait.
  Service(Source& source, std::string path, Clock clock = monotonic_ns, std::string name = "identity",
          std::function<void(const feed::Msg&)> on_message = {});
  ~Service();
  Service(const Service&) = delete;
  Service& operator=(const Service&) = delete;

  /// Listen and begin. Throws if a live service has the path, or a file that is not a socket does. A service starts once.
  void start();
  /// Whether it has ended, waiting up to `limit`. Throws what ended it, unless that was `stop`.
  bool wait(std::chrono::milliseconds limit);
  /// End it, and wait. A source that hangs cannot be left behind in a thread, so it ends the whole program, with an error.
  void stop();

 private:
  struct Conn {
    int fd;
    std::string inbox, outbox;      ///< `outbox` is the line now being sent, perhaps part sent
    std::deque<std::string> queue;  ///< every one of these is sent
    std::optional<std::chrono::steady_clock::time_point> close_by;  ///< closing: when to stop waiting for it to hang up
    bool shut = false;                                              ///< closing: all is sent, and it has been told so
  };

  void listen_there();
  void run(void (Service::*work)());
  void wake() const;
  // The camera thread's.
  void watch();
  void relabel(feed::Reading& reading) const;
  // The socket thread's.
  void serve();
  void close_all();
  void accept_one();
  void drop(Conn& conn);
  void forget(const Conn& conn);
  void close(Conn& conn, const std::string& reason);
  void read(Conn& conn);
  void handle(Conn& conn, const feed::Msg& msg);
  void welcome(Conn& conn, const feed::HostHello& hello);
  void write(Conn& conn);
  bool fill(Conn& conn);
  std::optional<feed::Reading> take_reading();

  Source& source_;
  const std::string path_;
  const Clock clock_;
  const std::string name_;
  const std::function<void(const feed::Msg&)> on_message_;
  const std::set<std::string> known_;  ///< the animals the model knows
  const bool judges_;

  std::atomic<bool> stopping_{false};
  int lock_file_ = -1, listener_ = -1, wake_r_ = -1, wake_w_ = -1;
  std::thread camera_, socket_;

  std::mutex end_lock_;
  std::condition_variable end_changed_;
  bool camera_ended_ = false, ended_ = false;
  std::exception_ptr error_;

  // Shared by the two threads, under the lock.
  std::mutex lock_;
  std::optional<Answers> answers_;
  Answers::Due due_;                  ///< answers the camera thread found due
  std::optional<Frame> waiting_;      ///< the newest reading not yet sent
  std::set<std::string> recognized_;  ///< in the session and known to the model
  bool new_face_ = false;             ///< an unknown face has had no picture yet
  std::string last_seen_ = "nobody";

  // The socket thread's own.
  std::vector<std::unique_ptr<Conn>> conns_;
  Conn* host_ = nullptr;      ///< said hello, and gets the readings
  Conn* newcomer_ = nullptr;  ///< has not said hello
  std::optional<std::int64_t> pictured_at_;
};

}  // namespace kiosk
