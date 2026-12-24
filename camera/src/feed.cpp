#include "kiosk/feed.hpp"

#include <algorithm>
#include <limits>
#include <set>

#include <nlohmann/json.hpp>

namespace kiosk::feed {
namespace {

using json = nlohmann::ordered_json;
using Names = std::vector<std::string>;

constexpr std::array<std::string_view, 4> kSeen{"confirmed", "nobody", "unknown", "several"};
constexpr std::array<std::string_view, 3> kGiven{"yes", "no", "uncertain"};
constexpr std::array<std::string_view, 3> kResults{"animal", "nobody", "not_judged"};
constexpr std::array<std::string_view, 8> kReasons{"judge_off", "camera_stopped", "view_blocked", "unsure",
                                                   "several",   "not_enrolled",   "cut_short",    "restarted"};

[[noreturn]] void bad(const std::string& why) { throw FeedError("bad_value", why); }

void need(bool ok, const std::string& why) {
  if (!ok) bad(why);
}

template <std::size_t N>
void word(const std::string& value, std::string_view name, const std::array<std::string_view, N>& words) {
  need(std::find(words.begin(), words.end(), value) != words.end(), std::string(name) + " is not one of its words");
}

void id(const std::string& value) {
  need(!value.empty() && value.size() <= 8 &&
           std::all_of(value.begin(), value.end(), [](char c) { return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'); }),
       "an animal ID is 1 to 8 lowercase letters or digits");
}

// The rules ----------------------------------------------------------------------------------------

void check(const HostHello& m) {
  check_text(m.session, "session");
  check_text(m.group, "group");
  check_ids(m.animals, "animals");
  std::set<std::pair<std::int64_t, std::int64_t>> keys;
  for (const auto& u : m.unanswered) {
    check_int(u.n, "n", 1);
    check_int(u.at, "at");
    if (u.end_at) check_int(*u.end_at, "end_at", u.at);
    need(keys.emplace(u.n, u.at).second, "unanswered repeats a reward");
  }
}

void check(const Dose& m) {
  check_int(m.n, "n", 1);
  check_int(m.at, "at");
}

void check(const DoseEnd& m) {
  check_int(m.n, "n", 1);
  check_int(m.at, "at");
  word(m.given, "given", kGiven);
}

void check(const ServiceHello& m) {
  check_text(m.service, "service");
  check_text(m.model, "model");
  check_ids(m.unknown_animals, "unknown_animals");
  check_int(m.stale_ms, "stale_ms", 1);
  check_int(m.answer_ms, "answer_ms", 1);
}

void check(const Reading& m) {
  word(m.seen, "seen", kSeen);
  check_int(m.at, "at");
  check_text(m.run, "run");
  check_int(m.frame, "frame");
  check_ids(m.animals, "animals");
  if (m.seen == "confirmed") {
    need(m.animal.has_value(), "confirmed names an animal");
    id(*m.animal);
    check_confidence(m.confidence);
  } else {
    need(!m.animal && !m.confidence, m.seen + " names no animal and has no confidence");
  }
  need(m.seen == "several" || m.animals.empty(), "only several lists animals");
  need(!m.jpeg || (!m.jpeg->empty() && m.jpeg->size() <= kMaxJpeg), "a picture has bytes, and not too many");
}

void check(const Drank& m) {
  check_int(m.n, "n", 1);
  check_int(m.dose_at, "dose_at");
  word(m.result, "result", kResults);
  check_ids(m.animals, "animals");
  need(m.run.has_value() == m.frames.has_value(), "run and frames come together");
  if (m.frames) {
    check_text(*m.run, "run");
    for (const auto frame : *m.frames) check_int(frame, "frames");
    need((*m.frames)[0] <= (*m.frames)[1], "frames are in order");
  }
  const std::size_t drinkers = m.animals.size() + (m.unknown_drinker ? 1 : 0);
  if (m.result == "animal") {
    need(m.animal.has_value(), "animal names one");
    id(*m.animal);
    check_confidence(m.confidence);
    need(m.animals == Names{*m.animal} && !m.unknown_drinker, "animal has that one drinker");
  } else {
    need(!m.animal && !m.confidence, m.result + " names no one animal and has no confidence");
  }
  if (m.result == "not_judged") {
    need(m.reason.has_value(), "not_judged has a reason");
    word(*m.reason, "reason", kReasons);
    if (*m.reason == "several") {
      need(drinkers >= 2, "several has at least two drinkers");
    } else if (*m.reason == "not_enrolled") {
      need(m.unknown_drinker && m.animals.empty(), "not_enrolled has only unknown drinkers");
    } else if (*m.reason == "unsure") {
      need(m.unknown_drinker, "unsure may always have an unknown drinker");
    } else {
      need(drinkers == 0, *m.reason + " has no drinkers");
    }
  } else {
    need(!m.reason, "a reason is given only for not_judged");
    need(m.frames.has_value(), m.result + " has the frames it was judged on");
    need(m.result == "animal" || drinkers == 0, "nobody has no drinkers");
  }
}

void check(const Error& m) { check_text(m.reason, "reason"); }

// Writing ------------------------------------------------------------------------------------------

template <class T>
json maybe(const std::optional<T>& value) {
  return value ? json(*value) : json(nullptr);
}

json write(const HostHello& m) {
  json list = json::array();
  for (const auto& u : m.unanswered) list.push_back({{"n", u.n}, {"at", u.at}, {"end_at", maybe(u.end_at)}});
  return {{"type", "hello"}, {"session", m.session}, {"group", m.group}, {"animals", m.animals}, {"unanswered", list}, {"proto", kProto}};
}
json write(const Dose& m) { return {{"type", "dose"}, {"n", m.n}, {"at", m.at}}; }
json write(const DoseEnd& m) { return {{"type", "dose_end"}, {"n", m.n}, {"at", m.at}, {"given", m.given}}; }
json write(const ServiceHello& m) {
  return {{"type", "hello"},          {"service", m.service},   {"model", m.model}, {"judges_drinking", m.judges_drinking}, {"unknown_animals", m.unknown_animals},
          {"stale_ms", m.stale_ms}, {"answer_ms", m.answer_ms}, {"proto", kProto}};
}
json write(const Reading& m) {
  json out{{"type", "reading"}, {"seen", m.seen}, {"animal", maybe(m.animal)}, {"confidence", maybe(m.confidence)},
           {"at", m.at},        {"run", m.run},   {"frame", m.frame}};
  if (!m.animals.empty()) out["animals"] = m.animals;
  if (m.jpeg) out["jpeg"] = to_base64(*m.jpeg);
  return out;
}
json write(const Drank& m) {
  return {{"type", "drank"},       {"n", m.n},
          {"dose_at", m.dose_at},  {"result", m.result},
          {"animal", maybe(m.animal)}, {"animals", m.animals},
          {"unknown_drinker", m.unknown_drinker}, {"confidence", maybe(m.confidence)},
          {"reason", maybe(m.reason)}, {"run", maybe(m.run)},
          {"frames", maybe(m.frames)}};
}
json write(const Error& m) { return {{"type", "error"}, {"reason", m.reason}}; }

// Reading ------------------------------------------------------------------------------------------

/// One message's fields. Every one is found before any is read, so that what is missing is said before what is wrong.
class Fields {
 public:
  Fields(const json& obj, std::initializer_list<const char*> required) : obj_(obj) {
    for (const char* name : required)
      if (!obj.contains(name)) throw FeedError("missing_field", name);
  }

  std::int64_t integer(const char* name) const {
    const json& v = obj_.at(name);
    need(v.is_number_integer(), std::string(name) + " is a whole number");
    need(!v.is_number_unsigned() || v.get<std::uint64_t>() <= static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max()),
         std::string(name) + " is too large");
    return v.get<std::int64_t>();
  }
  std::string text(const char* name) const {
    const json& v = obj_.at(name);
    need(v.is_string(), std::string(name) + " is a string");
    return v.get<std::string>();
  }
  bool yes(const char* name) const {
    const json& v = obj_.at(name);
    need(v.is_boolean(), std::string(name) + " is true or false");
    return v.get<bool>();
  }
  Names names(const char* name) const {
    const json& v = obj_.at(name);
    need(v.is_array() && std::all_of(v.begin(), v.end(), [](const json& a) { return a.is_string(); }),
         std::string(name) + " is a list of animal IDs");
    return v.get<Names>();
  }
  std::optional<double> number(const char* name) const {
    const json& v = obj_.at(name);
    if (v.is_null()) return std::nullopt;
    need(v.is_number(), std::string(name) + " is a number");
    return v.get<double>();
  }
  std::optional<std::string> maybe_text(const char* name) const { return null(name) ? std::nullopt : std::optional(text(name)); }
  std::optional<std::int64_t> maybe_integer(const char* name) const { return null(name) ? std::nullopt : std::optional(integer(name)); }
  bool has(const char* name) const { return obj_.contains(name); }
  bool null(const char* name) const { return obj_.at(name).is_null(); }
  const json& raw(const char* name) const { return obj_.at(name); }

 private:
  const json& obj_;
};

HostHello read_host_hello(const json& obj) {
  const Fields f(obj, {"session", "group", "animals", "unanswered"});
  const json& list = f.raw("unanswered");
  need(list.is_array() && std::all_of(list.begin(), list.end(), [](const json& u) { return u.is_object(); }),
       "unanswered is a list of objects");
  for (const auto& u : list) Fields(u, {"n", "at", "end_at"});
  HostHello m{f.text("session"), f.text("group"), f.names("animals"), {}};
  for (const auto& u : list) {
    const Fields g(u, {});
    m.unanswered.push_back({g.integer("n"), g.integer("at"), g.maybe_integer("end_at")});
  }
  return m;
}

Dose read_dose(const json& obj) {
  const Fields f(obj, {"n", "at"});
  return {f.integer("n"), f.integer("at")};
}

DoseEnd read_dose_end(const json& obj) {
  const Fields f(obj, {"n", "at", "given"});
  return {f.integer("n"), f.integer("at"), f.text("given")};
}

ServiceHello read_service_hello(const json& obj) {
  const Fields f(obj, {"service", "model", "judges_drinking", "unknown_animals", "stale_ms", "answer_ms"});
  return {f.text("service"), f.text("model"), f.yes("judges_drinking"), f.names("unknown_animals"), f.integer("stale_ms"), f.integer("answer_ms")};
}

Reading read_reading(const json& obj) {
  const Fields f(obj, {"seen", "animal", "confidence", "at", "run", "frame"});
  Reading m{f.text("seen"), f.maybe_text("animal"), f.number("confidence"), f.integer("at"), f.text("run"), f.integer("frame"), {}, {}};
  if (f.has("animals")) m.animals = f.names("animals");
  if (f.has("jpeg") && !f.null("jpeg")) {
    m.jpeg = from_base64(f.text("jpeg"));
    need(m.jpeg.has_value(), "jpeg is base64");
  }
  return m;
}

Drank read_drank(const json& obj) {
  const Fields f(obj, {"n", "dose_at", "result", "animal", "animals", "unknown_drinker", "confidence", "reason", "run", "frames"});
  Drank m{f.integer("n"),  f.integer("dose_at"),    f.text("result"),       f.maybe_text("animal"), f.names("animals"), f.yes("unknown_drinker"),
          f.number("confidence"), f.maybe_text("reason"), f.maybe_text("run"), std::nullopt, std::nullopt};
  if (!f.null("frames")) {
    const json& pair = f.raw("frames");
    need(pair.is_array() && pair.size() == 2, "frames is first and last");
    const json two{{"first", pair[0]}, {"last", pair[1]}};
    const Fields g(two, {});
    m.frames = {g.integer("first"), g.integer("last")};
  }
  return m;
}

Error read_error(const json& obj) { return {Fields(obj, {"reason"}).text("reason")}; }

}  // namespace

void check_int(std::int64_t value, std::string_view name, std::int64_t least) {
  need(value >= least, std::string(name) + " is a whole number from " + std::to_string(least));
}

void check_text(const std::string& value, std::string_view name) {
  // Characters, not bytes: every byte of UTF-8 but those that carry one on.
  const auto length = std::count_if(value.begin(), value.end(), [](char c) { return (static_cast<unsigned char>(c) & 0xC0) != 0x80; });
  need(length >= 1 && static_cast<std::size_t>(length) <= kMaxText, std::string(name) + " is a string of 1 to 200 characters");
}

void check_ids(const std::vector<std::string>& value, std::string_view name) {
  for (const auto& animal : value) id(animal);
  need(std::set(value.begin(), value.end()).size() == value.size(), std::string(name) + " repeats an animal");
}

void check_confidence(const std::optional<double>& value) {
  need(value && *value >= 0.0 && *value <= 1.0, "a confidence is 0 to 1");  // so not NaN either
}

std::string encode(const Msg& msg) {
  std::visit([](const auto& m) { check(m); }, msg);
  std::string line;
  try {
    line = std::visit([](const auto& m) { return write(m); }, msg).dump(-1, ' ', true) + "\n";
  } catch (const json::exception& e) {  // a name that is not UTF-8
    bad(e.what());
  }
  if (line.size() > kMaxLine) throw FeedError("too_long", "a line is at most 524288 bytes");
  return line;
}

Msg decode(std::string_view line, Sender sender) {
  if (line.size() > kMaxLine) throw FeedError("too_long", "a line is at most 524288 bytes");
  if (line.starts_with("\xEF\xBB\xBF")) throw FeedError("not_json", "it begins with a byte order mark");
  json obj;
  try {
    obj = json::parse(line);
  } catch (const json::exception& e) {
    throw FeedError("not_json", e.what());
  }
  if (!obj.is_object()) throw FeedError("not_json", "a line is one JSON object");
  if (!obj.contains("type")) throw FeedError("missing_field", "type");
  const std::string type = obj["type"].is_string() ? obj["type"].get<std::string>() : "";
  const bool host = sender == Sender::host;
  if (type == "hello") {  // before the other fields: they may differ in another proto
    if (!obj.contains("proto")) throw FeedError("missing_field", "proto");
    if (!obj["proto"].is_number_integer() || obj["proto"] != kProto) throw FeedError("proto", "this speaks proto 1");
  }
  const Msg msg = [&]() -> Msg {
    if (type == "hello") return host ? Msg(read_host_hello(obj)) : Msg(read_service_hello(obj));
    if (host && type == "dose") return read_dose(obj);
    if (host && type == "dose_end") return read_dose_end(obj);
    if (!host && type == "reading") return read_reading(obj);
    if (!host && type == "drank") return read_drank(obj);
    if (!host && type == "error") return read_error(obj);
    throw FeedError("unknown_type", type);
  }();
  std::visit([](const auto& m) { check(m); }, msg);
  return msg;
}

// Base64 -------------------------------------------------------------------------------------------

constexpr std::string_view kDigits = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

std::string to_base64(std::string_view bytes) {
  std::string out;
  out.reserve((bytes.size() + 2) / 3 * 4);
  for (std::size_t k = 0; k < bytes.size(); k += 3) {
    const std::size_t n = std::min<std::size_t>(3, bytes.size() - k);
    std::uint32_t v = 0;
    for (std::size_t j = 0; j < 3; ++j) v = v << 8 | (j < n ? static_cast<unsigned char>(bytes[k + j]) : 0U);
    for (std::size_t j = 0; j < 4; ++j) out += j <= n ? kDigits[v >> (18 - 6 * j) & 63] : '=';
  }
  return out;
}

std::optional<std::string> from_base64(std::string_view text) {
  if (text.size() % 4) return std::nullopt;
  const std::size_t pad = text.ends_with("==") ? 2 : text.ends_with("=") ? 1 : 0;
  std::string out;
  out.reserve(text.size() / 4 * 3);
  std::uint32_t v = 0;
  for (std::size_t k = 0; k < text.size(); ++k) {
    const std::size_t digit = k < text.size() - pad ? kDigits.find(text[k]) : 0;
    if (digit == std::string_view::npos) return std::nullopt;
    v = v << 6 | static_cast<std::uint32_t>(digit);
    if (k % 4 == 3)
      for (int shift = 16; shift >= 0; shift -= 8) out += static_cast<char>(v >> shift & 255);
  }
  out.resize(out.size() - pad);
  return out;
}

}  // namespace kiosk::feed
