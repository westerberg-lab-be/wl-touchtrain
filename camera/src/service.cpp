#include "kiosk/service.hpp"

#include <fcntl.h>
#include <poll.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <system_error>

namespace kiosk {
namespace {

using namespace std::chrono_literals;
using SteadyClock = std::chrono::steady_clock;

constexpr std::int64_t kPictureNs = 2 * kSecond;  // a picture at most this often,
constexpr std::int64_t kNewFaceNs = kSecond;      // or this, for the first of an unknown face
constexpr int kTickMs = 50;                       // how often deadlines are looked at
constexpr auto kLinger = 1s;                      // how long a closing connection may take to read its error
constexpr auto kCameraStop = 2s;                  // how long `stop` waits for the source to return

[[noreturn]] void fail(const std::string& what) { throw std::system_error(errno, std::generic_category(), what); }

int need(int result, const std::string& what) {
  if (result < 0) fail(what);
  return result;
}

void close_fd(int& fd) {
  if (fd >= 0) ::close(fd);
  fd = -1;
}

/// Neither blocks nor passes to a child.
void set_up(int fd) {
  need(fcntl(fd, F_SETFL, O_NONBLOCK), "fcntl");
  need(fcntl(fd, F_SETFD, FD_CLOEXEC), "fcntl");
}

bool would_block() { return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR; }

}  // namespace

std::int64_t monotonic_ns() {
#ifdef __APPLE__
  constexpr clockid_t clock = CLOCK_UPTIME_RAW;  // what Python's time.monotonic reads there; only the tests run on one
#else
  constexpr clockid_t clock = CLOCK_MONOTONIC;
#endif
  timespec t{};
  need(clock_gettime(clock, &t), "clock_gettime");
  return static_cast<std::int64_t>(t.tv_sec) * kSecond + t.tv_nsec;
}

Service::Service(Source& source, std::string path, Clock clock, std::string name, std::function<void()> on_hello)
    : source_(source), path_(std::move(path)), clock_(std::move(clock)), name_(std::move(name)), on_hello_(std::move(on_hello)),
      known_(source.animals()), judges_(source.judges_drinking()) {}

Service::~Service() {
  stop();
  close_fd(wake_r_);
  close_fd(wake_w_);
}

// Starting and stopping --------------------------------------------------------------------------

void Service::start() {
  std::signal(SIGPIPE, SIG_IGN);  // a host that has gone is an error from `send`, not the end of the program
  lock_file_ = need(open((path_ + ".lock").c_str(), O_RDWR | O_CREAT | O_CLOEXEC, 0660), path_ + ".lock");  // left in place: only the lock counts
  try {
    need(flock(lock_file_, LOCK_EX | LOCK_NB), path_ + " has a live service");
    int pair[2];
    need(socketpair(AF_UNIX, SOCK_STREAM, 0, pair), "socketpair");
    wake_r_ = pair[0];
    wake_w_ = pair[1];
    set_up(wake_r_);
    set_up(wake_w_);
    listen_there();
  } catch (...) {
    close_fd(listener_);
    close_fd(lock_file_);
    throw;
  }
  answers_.emplace(clock_(), judges_);
  camera_ = std::thread([this] {
    run(&Service::watch);
    const std::lock_guard hold(end_lock_);
    camera_ended_ = true;
    end_changed_.notify_all();
  });
  socket_ = std::thread([this] {
    run(&Service::serve);
    close_all();
    const std::lock_guard hold(end_lock_);
    ended_ = true;
    end_changed_.notify_all();
  });
}

/// Holding the lock, so a socket already at the path is one that a crash left.
void Service::listen_there() {
  sockaddr_un address{};
  address.sun_family = AF_UNIX;
  if (path_.size() >= sizeof address.sun_path) throw std::runtime_error(path_ + " is too long for a socket's path");
  std::memcpy(address.sun_path, path_.c_str(), path_.size() + 1);
  struct stat there{};
  if (lstat(path_.c_str(), &there) == 0) {
    if (!S_ISSOCK(there.st_mode)) throw std::runtime_error(path_ + " exists and is not a socket");
    need(unlink(path_.c_str()), path_);
  }
  listener_ = need(socket(AF_UNIX, SOCK_STREAM, 0), "socket");
  set_up(listener_);
  need(bind(listener_, reinterpret_cast<const sockaddr*>(&address), sizeof address), path_);
  need(chmod(path_.c_str(), 0660), path_);  // before listen, so nobody connects sooner
  need(listen(listener_, 16), path_);
}

/// Either thread. If one fails, the whole service ends: half of one would keep the path and tell the host nothing.
void Service::run(void (Service::*work)()) {
  try {
    (this->*work)();
  } catch (...) {
    const std::lock_guard hold(end_lock_);
    if (!error_) error_ = std::current_exception();
  }
  stopping_ = true;
  wake();
}

/// The socket thread's last act.
void Service::close_all() {
  for (const auto& conn : conns_) ::close(conn->fd);
  conns_.clear();
  close_fd(listener_);
  unlink(path_.c_str());
  close_fd(lock_file_);  // after the unlink: the next service's file is its own
}

bool Service::wait(std::chrono::milliseconds limit) {
  std::unique_lock hold(end_lock_);
  end_changed_.wait_for(hold, limit, [this] { return ended_; });
  if (ended_ && error_) std::rethrow_exception(error_);
  return ended_;
}

void Service::stop() {
  if (!camera_.joinable()) return;  // it never started, or has been stopped
  stopping_ = true;
  wake();
  socket_.join();
  {
    std::unique_lock hold(end_lock_);
    if (!end_changed_.wait_for(hold, kCameraStop, [this] { return camera_ended_; })) {
      std::fputs("the camera source hangs: ending without it\n", stderr);
      std::_Exit(1);
    }
  }
  camera_.join();
}

void Service::wake() const {
  [[maybe_unused]] const auto sent = send(wake_w_, "x", 1, 0);  // if it is full, a wake is already waiting
}

// The camera thread ------------------------------------------------------------------------------

void Service::watch() {
  std::string run;
  std::int64_t count = -1;
  while (!stopping_) {
    auto frame = source_.next();
    if (!frame) continue;
    if (frame->reading.run == run && frame->reading.frame <= count) continue;  // the count did not advance: a frozen camera
    run = frame->reading.run;
    count = frame->reading.frame;
    feed::encode(frame->reading);  // a source's bad reading stops here, not in a send
    {
      const std::lock_guard hold(lock_);
      const auto due = answers_->look(frame->look, clock_());
      due_.insert(due_.end(), due.begin(), due.end());
      relabel(frame->reading);
      const std::string& seen = frame->reading.seen;
      if (seen != "unknown") {
        new_face_ = false;
      } else if (last_seen_ != "unknown") {
        new_face_ = true;
      }
      last_seen_ = seen;
      waiting_ = std::move(frame);
    }
    wake();
  }
}

/// A reading names only animals in the session that the model knows.
void Service::relabel(feed::Reading& r) const {
  if (r.seen == "confirmed" && !recognized_.contains(*r.animal)) {
    r.seen = "unknown";
    r.animal.reset();
    r.confidence.reset();
  }
  std::erase_if(r.animals, [this](const std::string& a) { return !recognized_.contains(a); });
}

// The socket thread ------------------------------------------------------------------------------

void Service::serve() {
  while (!stopping_) {
    std::vector<pollfd> watched{{listener_, POLLIN, 0}, {wake_r_, POLLIN, 0}};
    for (const auto& conn : conns_)
      watched.push_back({conn->fd, static_cast<short>(conn->outbox.empty() ? POLLIN : POLLIN | POLLOUT), 0});
    if (poll(watched.data(), static_cast<nfds_t>(watched.size()), kTickMs) < 0 && errno != EINTR) fail("poll");
    if (watched[1].revents) {
      char bytes[4096];
      while (recv(wake_r_, bytes, sizeof bytes, 0) > 0) {}
    }
    for (std::size_t k = 2; k < watched.size(); ++k) {
      Conn& conn = *conns_[k - 2];
      if (conn.fd >= 0 && (watched[k].revents & ~POLLOUT)) read(conn);
    }
    if (watched[0].revents) accept_one();
    Answers::Due due;
    {
      const std::lock_guard hold(lock_);
      due.swap(due_);
      const auto late = answers_->tick(clock_());
      due.insert(due.end(), late.begin(), late.end());
    }
    if (host_)  // with no host there are none: see Answers
      for (const auto& d : due) host_->queue.push_back(feed::encode(d));
    for (const auto& conn : conns_)
      if (conn->fd >= 0) write(*conn);
    std::erase_if(conns_, [](const auto& conn) { return conn->fd < 0; });
  }
}

void Service::accept_one() {
  const int fd = accept(listener_, nullptr, nullptr);
  if (fd < 0) return;  // it left before it was let in
  set_up(fd);
  if (newcomer_) drop(*newcomer_);  // one may wait to say hello: the newest
  conns_.push_back(std::make_unique<Conn>(Conn{fd, {}, {}, {}, {}, false}));
  newcomer_ = conns_.back().get();
}

/// Closed now, and gone from the list at the end of this round.
void Service::drop(Conn& conn) {
  forget(conn);
  close_fd(conn.fd);
}

void Service::forget(const Conn& conn) {
  if (&conn == host_) {
    host_ = nullptr;
    const std::lock_guard hold(lock_);
    answers_->disconnect();
    due_.clear();  // it will ask for these again
  }
  if (&conn == newcomer_) newcomer_ = nullptr;
}

/// Say why, then close once it has hung up. Closing with its input unread would, on Linux, reset the connection and could cost it
/// the reason.
void Service::close(Conn& conn, const std::string& reason) {
  forget(conn);
  conn.queue.push_back(feed::encode(feed::Error{reason}));
  conn.close_by = SteadyClock::now() + kLinger;
}

void Service::read(Conn& conn) {
  static thread_local char bytes[65536];
  const auto got = recv(conn.fd, bytes, sizeof bytes, 0);
  if (got < 0 && would_block()) return;
  if (got <= 0) {
    drop(conn);
    return;
  }
  if (conn.close_by) return;  // closing: what it still sends is not read
  conn.inbox.append(bytes, static_cast<std::size_t>(got));
  try {
    std::size_t from = 0;
    for (std::size_t end; (end = conn.inbox.find('\n', from)) != std::string::npos; from = end + 1) {
      handle(conn, feed::decode(std::string_view(conn.inbox).substr(from, end + 1 - from), feed::Sender::host));
      if (conn.close_by) return;
    }
    conn.inbox.erase(0, from);
    if (conn.inbox.size() >= feed::kMaxLine) throw feed::FeedError("too_long", "no newline in a whole line's length");
  } catch (const feed::FeedError& bad) {
    close(conn, bad.kind);
  }
}

void Service::handle(Conn& conn, const feed::Msg& msg) {
  if (const auto* hello = std::get_if<feed::HostHello>(&msg)) {
    welcome(conn, *hello);
    return;
  }
  if (&conn != host_) {
    close(conn, "no_hello");
    return;
  }
  const std::int64_t now = clock_();
  Answers::Due due;
  {
    const std::lock_guard hold(lock_);
    if (const auto* dose = std::get_if<feed::Dose>(&msg)) {
      due = answers_->dose(*dose, now);
    } else {
      due = answers_->dose_end(std::get<feed::DoseEnd>(msg), now);
    }
  }
  for (const auto& d : due) conn.queue.push_back(feed::encode(d));
}

void Service::welcome(Conn& conn, const feed::HostHello& hello) {
  if (host_ && host_ != &conn) close(*host_, "replaced");
  forget(conn);
  host_ = &conn;
  Answers::Due due;
  {
    const std::lock_guard hold(lock_);
    due = answers_->connect(clock_(), hello.session, hello.animals, hello.unanswered);
    due_.clear();  // those are among `due`, or not for this session
    recognized_.clear();
    for (const auto& animal : hello.animals)
      if (known_.contains(animal)) recognized_.insert(animal);
    waiting_.reset();  // labelled for the session before this one
  }
  feed::ServiceHello ours{name_, source_.model(), judges_, {}, kStaleNs / 1'000'000, kAnswerNs / 1'000'000};
  for (const auto& animal : hello.animals)
    if (!known_.contains(animal)) ours.unknown_animals.push_back(animal);
  try {
    conn.queue.push_back(feed::encode(ours));
  } catch (const feed::FeedError& bad) {  // our fault, so not the host's to be told of
    throw std::runtime_error(std::string("our own hello: ") + bad.what());
  }
  for (const auto& d : due) conn.queue.push_back(feed::encode(d));
  if (on_hello_) on_hello_();
}

/// Send what the socket will take now: queued messages first, then the newest reading.
void Service::write(Conn& conn) {
  while (!conn.shut && (!conn.outbox.empty() || fill(conn))) {
    const auto sent = send(conn.fd, conn.outbox.data(), conn.outbox.size(), 0);
    if (sent < 0 && would_block()) break;
    if (sent < 0) {
      drop(conn);
      return;
    }
    conn.outbox.erase(0, static_cast<std::size_t>(sent));
  }
  if (!conn.close_by) return;
  if (SteadyClock::now() > *conn.close_by) {
    drop(conn);
  } else if (conn.outbox.empty() && !conn.shut) {
    conn.shut = true;
    shutdown(conn.fd, SHUT_WR);
  }
}

/// Put the next line in an empty outbox. False if there is none.
bool Service::fill(Conn& conn) {
  if (!conn.queue.empty()) {
    conn.outbox = std::move(conn.queue.front());
    conn.queue.pop_front();
  } else if (&conn == host_) {
    if (const auto reading = take_reading()) conn.outbox = feed::encode(*reading);
  }
  return !conn.outbox.empty();
}

/// The newest reading, with its picture if one is due. Pacing counts only pictures taken here, so one lost with an overwritten
/// reading is offered again by the next.
std::optional<feed::Reading> Service::take_reading() {
  const std::int64_t now = clock_();
  std::optional<Frame> frame;
  {
    const std::lock_guard hold(lock_);
    frame.swap(waiting_);
    if (!frame) return std::nullopt;
    if (!frame->jpeg || frame->jpeg->empty() || frame->jpeg->size() > feed::kMaxJpeg) return std::move(frame->reading);
    if (pictured_at_ && now - *pictured_at_ < (new_face_ ? kNewFaceNs : kPictureNs)) return std::move(frame->reading);
    pictured_at_ = now;
    new_face_ = false;
  }
  frame->reading.jpeg = *frame->jpeg;
  return std::move(frame->reading);
}

}  // namespace kiosk
