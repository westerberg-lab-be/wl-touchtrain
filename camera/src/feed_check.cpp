// The tests' way in: one JSON request a line, one reply. See tests/camera_build.py.

#include <iostream>
#include <optional>
#include <string>

#include <nlohmann/json.hpp>

#include "kiosk/answers.hpp"
#include "kiosk/feed.hpp"

using json = nlohmann::json;
namespace feed = kiosk::feed;

namespace {

json decode(const json& ask) {
  const auto sender = ask.at("sender") == "host" ? feed::Sender::host : feed::Sender::service;
  const auto line = feed::from_base64(ask.at("line_b64").get<std::string>());
  try {
    return {{"again", json::parse(feed::encode(feed::decode(line.value(), sender)))}};
  } catch (const feed::FeedError& e) {
    return {{"kind", e.kind}};
  }
}

template <class T>
std::optional<T> maybe(const json& v) {
  return v.is_null() ? std::nullopt : std::optional(v.get<T>());
}

std::optional<kiosk::Answers> answers;

kiosk::Answers::Due due(const std::string& op, const json& ask) {
  const std::int64_t now = ask.at("now");
  if (op == "hello") {
    std::vector<feed::Unanswered> unanswered;
    for (const auto& u : ask.at("unanswered")) unanswered.push_back({u.at("n"), u.at("at"), maybe<std::int64_t>(u.at("end_at"))});
    return answers->connect(now, ask.at("session"), ask.at("animals"), unanswered);
  }
  if (op == "disconnect") {
    answers->disconnect();
    return {};
  }
  if (op == "dose") return answers->dose({ask.at("n"), ask.at("at")}, now);
  if (op == "dose_end") return answers->dose_end({ask.at("n"), ask.at("at"), ask.at("given")}, now);
  if (op == "look")
    return answers->look({ask.at("at"), ask.at("run"), ask.at("frame"), ask.at("spout_seen"), ask.at("drinkers"), ask.at("unknown_drinker"),
                          ask.at("unsure"), maybe<double>(ask.at("confidence"))},
                         now);
  if (op == "tick") return answers->tick(now);
  throw std::runtime_error("unknown op " + op);
}

json answer(const json& ask) {
  const std::string op = ask.at("op");
  if (op == "decode") return decode(ask);
  if (op == "times") return {{"stale_ms", kiosk::kStaleNs / 1'000'000}, {"answer_ms", kiosk::kAnswerNs / 1'000'000}};
  if (op == "new") {
    answers.emplace(ask.at("started_at").get<std::int64_t>(), ask.at("judges").get<bool>());
    return json::object();
  }
  json list = json::array();
  try {
    for (const auto& d : due(op, ask)) list.push_back(json::parse(feed::encode(d)));
  } catch (const feed::FeedError& e) {
    return {{"kind", e.kind}};
  }
  return {{"due", list}};
}

}  // namespace

int main() {
  std::string line;
  while (std::getline(std::cin, line)) std::cout << answer(json::parse(line)).dump() << std::endl;
}
