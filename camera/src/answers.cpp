#include "kiosk/answers.hpp"

#include <algorithm>
#include <limits>

namespace kiosk {
namespace {

/// The host names the times, so a sum of them stops at the last one there is.
std::int64_t plus(std::int64_t a, std::int64_t b) {
  constexpr auto last = std::numeric_limits<std::int64_t>::max();
  return a > last - b ? last : a + b;
}

/// The last run among the looks, and its first and last frame.
void put_frames(feed::Drank& d, const std::vector<const Look*>& looks) {
  if (looks.empty()) return;
  d.run = looks.back()->run;
  const auto first = std::find_if(looks.begin(), looks.end(), [&](const Look* k) { return k->run == *d.run; });
  d.frames = {(*first)->frame, looks.back()->frame};
}

}  // namespace

void check(const Look& look) {
  feed::check_int(look.at, "at");
  feed::check_text(look.run, "run");
  feed::check_int(look.frame, "frame");
  feed::check_ids(look.drinkers, "drinkers");
  if (!look.drinkers.empty() || look.confidence) feed::check_confidence(look.confidence);
}

Answers::Due Answers::connect(std::int64_t now, const std::string& session, const std::vector<std::string>& animals,
                              std::vector<feed::Unanswered> unanswered) {
  animals_ = {animals.begin(), animals.end()};
  if (session != session_) {
    session_ = session;
    open_.clear();
    rewards_.clear();
  }
  connected_ = true;
  std::stable_sort(unanswered.begin(), unanswered.end(), [](const auto& a, const auto& b) { return a.at < b.at; });
  Due again;
  for (const auto& u : unanswered) {
    const auto known = rewards_.find({u.n, u.at});
    Reward& reward = known == rewards_.end() ? add(u.n, u.at) : *known->second;
    if (!reward.end_at) reward.end_at = u.end_at;
    if (reward.answer) again.push_back(*reward.answer);
  }
  const Due due = tick(now);
  again.insert(again.end(), due.begin(), due.end());
  return again;
}

Answers::Due Answers::dose(const feed::Dose& d, std::int64_t now) {
  const auto known = rewards_.find({d.n, d.at});
  if (known == rewards_.end()) {
    add(d.n, d.at);
  } else if (known->second->answer) {
    return {*known->second->answer};
  }
  return tick(now);
}

Answers::Reward& Answers::add(std::int64_t n, std::int64_t at) {
  auto made = std::make_unique<Reward>(Reward{n, at, {}, {}, {}});
  Reward& reward = *made;
  for (const auto& [key, other] : rewards_)
    if (other->at > at && (!reward.next_at || other->at < *reward.next_at)) reward.next_at = other->at;
  for (Reward* other : open_)
    if (other->at < at && (!other->next_at || at < *other->next_at)) other->next_at = at;
  rewards_[{n, at}] = std::move(made);
  open_.insert(std::upper_bound(open_.begin(), open_.end(), at, [](std::int64_t t, const Reward* r) { return t < r->at; }), &reward);
  return reward;
}

Answers::Due Answers::dose_end(const feed::DoseEnd& e, std::int64_t now) {
  // The keys are in order of (n, at), so the newest dose with this number is the one before the next number's first.
  const auto after = rewards_.upper_bound({e.n, std::numeric_limits<std::int64_t>::max()});
  if (after != rewards_.begin()) {
    Reward& reward = *std::prev(after)->second;
    if (reward.n == e.n && !reward.end_at && e.at >= reward.at) reward.end_at = e.at;
  }
  return tick(now);
}

Answers::Due Answers::look(const Look& look, std::int64_t now) {
  check(look);
  if (!looks_.empty() && look.at <= looks_.back().at) return tick(now);  // not newer than the last: it shows nothing more
  looks_.push_back(look);
  if (looks_.front().at < look.at - 2 * kKeepLooksNs) {  // trimmed in blocks, not each time
    since_ = std::max(since_, look.at - kKeepLooksNs);
    std::erase_if(looks_, [&](const Look& k) { return k.at < since_; });
  }
  return tick(now);
}

Answers::Due Answers::tick(std::int64_t now) {
  Due due;
  if (!connected_) return due;
  std::erase_if(open_, [&](Reward* reward) {
    reward->answer = judge(*reward, now);
    if (reward->answer) due.push_back(*reward->answer);
    return reward->answer.has_value();
  });
  return due;
}

std::optional<feed::Drank> Answers::judge(const Reward& r, std::int64_t now) const {
  std::optional<std::int64_t> until;
  const auto cannot = [&](const char* reason, const Looks& looks = {}, std::vector<std::string> animals = {}, bool unknown = false) {
    feed::Drank d;
    d.n = r.n;
    d.dose_at = r.at;
    d.result = "not_judged";
    d.animals = std::move(animals);
    d.unknown_drinker = unknown;
    d.reason = reason;
    d.judged_until = until;
    put_frames(d, looks);
    return d;
  };
  const std::int64_t latest = plus(r.at, kNoEndNs);
  if (!judges_) {
    if (r.end_at || now >= latest) return cannot("judge_off");
    return std::nullopt;
  }
  if (r.at < since_) return cannot("restarted");
  std::int64_t end = plus(r.end_at ? std::min(*r.end_at, latest) : latest, kWindowNs);
  const bool cut_short = r.next_at && *r.next_at < end;
  if (cut_short) end = *r.next_at;
  until = cut_short ? end - 1 : end;  // the next dose's own instant is the next reward's
  const bool looked_past = !looks_.empty() && looks_.back().at > end;
  if (now < plus(end, looked_past ? kSettleNs : kDecideNs)) return std::nullopt;

  Looks looks;
  std::set<std::string> ours;
  bool stranger = false, unsure = false, in_view = true, stalled = false;
  double confidence = 0.0;
  std::int64_t last = r.at;
  for (auto k = std::lower_bound(looks_.begin(), looks_.end(), r.at, [](const Look& a, std::int64_t t) { return a.at < t; });
       k != looks_.end() && k->at <= end; ++k) {
    looks.push_back(&*k);
    for (const auto& animal : k->drinkers) {
      if (animals_.contains(animal)) {
        ours.insert(animal);
      } else {
        stranger = true;  // recognized, but not in this session
      }
    }
    if (!k->drinkers.empty()) confidence = std::max(confidence, *k->confidence);
    stranger |= k->unknown_drinker;
    unsure |= k->unsure;
    in_view &= k->spout_seen;
    stalled |= k->at - last > kStaleNs;
    last = k->at;
  }
  stalled |= end - last > kStaleNs;

  const std::vector<std::string> named(ours.begin(), ours.end());
  if (named.size() + (stranger ? 1 : 0) >= 2) return cannot("several", looks, named, stranger || unsure);
  if (unsure) return cannot("unsure", looks, named, true);
  if (stranger) return cannot("not_enrolled", looks, {}, true);
  if (named.empty()) {
    if (stalled) return cannot("camera_stopped", looks);
    if (!in_view) return cannot("view_blocked", looks);
    if (cut_short) return cannot("cut_short", looks);
  }
  feed::Drank d;
  d.n = r.n;
  d.dose_at = r.at;
  d.result = named.empty() ? "nobody" : "animal";
  d.animals = named;
  if (!named.empty()) {
    d.animal = named.front();
    d.confidence = confidence;
  }
  d.judged_until = until;
  put_frames(d, looks);
  return d;
}

}  // namespace kiosk
