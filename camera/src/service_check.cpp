// The service on frames a test pushes: `service-check SOCKET`, one JSON object a line on stdin. See tests/test_camera_service.py.

#include <poll.h>
#include <unistd.h>

#include <atomic>
#include <csignal>
#include <iostream>

#include <nlohmann/json.hpp>

#include "kiosk/service.hpp"

using json = nlohmann::json;
using namespace std::chrono_literals;

namespace {

std::atomic<bool> asked_to_stop{false};
static_assert(std::atomic<bool>::is_always_lock_free);

template <class T>
std::optional<T> maybe(const json& v) {
  return v.is_null() ? std::nullopt : std::optional(v.get<T>());
}

class Pushed : public kiosk::Source {
 public:
  Pushed() {
    while (!(about_ = line())) {}
    if (!(*about_)["now"].is_null()) now_ = (*about_)["now"].get<std::int64_t>();
  }
  std::string name() const { return (*about_)["name"]; }
  std::string model() const override { return (*about_)["model"]; }
  std::set<std::string> animals() const override { return (*about_)["animals"]; }
  bool judges_drinking() const override { return (*about_)["judges_drinking"]; }
  std::int64_t now() const { return now_ < 0 ? kiosk::monotonic_ns() : now_.load(); }

  std::optional<kiosk::Frame> next() override {
    const auto got = line();
    if (!got) return std::nullopt;
    if (got->contains("ends")) throw std::runtime_error((*got)["ends"].get<std::string>());
    if (got->contains("hang")) while (true) pause();
    if (got->contains("now") && !(*got)["now"].is_null()) now_ = (*got)["now"].get<std::int64_t>();
    if (!got->contains("reading")) return std::nullopt;
    const json &r = (*got)["reading"], &k = (*got)["look"], &jpeg = (*got)["jpeg"];
    if (jpeg.is_null()) {
      jpeg_.reset();
    } else if (jpeg != "same") {
      jpeg_ = std::make_shared<const std::string>(kiosk::feed::from_base64(jpeg.get<std::string>()).value());
    }
    return kiosk::Frame{{r["seen"], maybe<std::string>(r["animal"]), maybe<double>(r["confidence"]), r["at"], r["run"], r["frame"], r["animals"], {}},
                        {k["at"], k["run"], k["frame"], k["spout_seen"], k["drinkers"], k["unknown_drinker"], k["unsure"], maybe<double>(k["confidence"])},
                        jpeg_};
  }

 private:
  /// The next line, or nothing after a short wait.
  std::optional<json> line() {
    std::size_t end;
    while ((end = in_.find('\n', from_)) == std::string::npos) {
      in_.erase(0, from_);
      from_ = 0;
      pollfd there{STDIN_FILENO, POLLIN, 0};
      if (poll(&there, 1, 50) <= 0) return std::nullopt;
      char bytes[65536];
      const auto got = ::read(STDIN_FILENO, bytes, sizeof bytes);
      if (got <= 0) throw std::runtime_error("the test hung up");
      in_.append(bytes, static_cast<std::size_t>(got));
    }
    auto obj = json::parse(std::string_view(in_).substr(from_, end - from_));
    from_ = end + 1;
    return obj;
  }

  std::string in_;
  std::size_t from_ = 0;
  std::optional<json> about_;
  std::atomic<std::int64_t> now_{-1};
  std::shared_ptr<const std::string> jpeg_;
};

}  // namespace

int main(int, char** argv) {
  try {
    std::signal(SIGTERM, [](int) { asked_to_stop = true; });
    Pushed source;
    kiosk::Service service(source, argv[1], [&] { return source.now(); }, source.name(), [](const kiosk::feed::Msg& msg) {
      if (std::holds_alternative<kiosk::feed::HostHello>(msg)) std::cout << "hello" << std::endl;
    });
    service.start();
    std::cout << "listening" << std::endl;
    while (!asked_to_stop && !service.wait(20ms)) {}
    service.stop();
  } catch (const std::exception& e) {
    std::cerr << e.what() << std::endl;
    return 1;
  }
}
