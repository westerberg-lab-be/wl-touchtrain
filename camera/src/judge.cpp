#include "kiosk/judge.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <set>

namespace kiosk {
namespace {

constexpr std::int64_t kGapNs = 1'000'000'000;  // a longer time without the animal, and the pictures are not in a row
constexpr float kSame = 0.5F;                   // two boxes whose shared part is so much of both together are one face
constexpr std::size_t kMouth = 48;              // the points from here on are the mouth's

float area(const Face& f) { return std::max(0.F, f.x1 - f.x0) * std::max(0.F, f.y1 - f.y0); }

bool same_face(const Face& a, const Face& b) {
  const float w = std::min(a.x1, b.x1) - std::max(a.x0, b.x0), h = std::min(a.y1, b.y1) - std::max(a.y0, b.y0);
  // Never by the smaller box alone: a small face in front of a large one, or behind it, is another animal's.
  return w > 0 && h > 0 && w * h > kSame * (area(a) + area(b) - w * h);
}

}  // namespace

std::vector<Face> apart(std::vector<Face> faces, double least) {
  std::erase_if(faces, [least](const Face& f) { return !(f.score >= least) || area(f) <= 0; });
  std::stable_sort(faces.begin(), faces.end(), [](const Face& a, const Face& b) { return a.score > b.score; });
  std::vector<Face> one_each;
  for (const auto& f : faces)
    if (std::none_of(one_each.begin(), one_each.end(), [&f](const Face& kept) { return same_face(f, kept); })) one_each.push_back(f);
  return one_each;
}

Point middle(const Face& face, std::size_t from, std::size_t to) {
  Point m;
  for (std::size_t i = from; i < to; ++i) {
    m.x += face.points[i].x;
    m.y += face.points[i].y;
    m.score += face.points[i].score;
  }
  const auto n = static_cast<float>(to - from);
  return {m.x / n, m.y / n, m.score / n};
}

Judge::Named Judge::name(const Face& face) const {
  std::vector<std::vector<double>> far(model_.animals.size());
  for (const auto& [which, vector] : model_.known) {
    double dot = 0;
    for (std::size_t i = 0; i < kVectorLength; ++i) dot += double{vector[i]} * double{face.vector[i]};
    far[which].push_back(1 - dot);
  }
  std::optional<std::size_t> best;
  double first = std::numeric_limits<double>::infinity(), second = first;
  for (std::size_t which = 0; which < far.size(); ++which) {
    auto& d = far[which];
    const auto n = std::min(d.size(), static_cast<std::size_t>(model_.nearest));
    std::partial_sort(d.begin(), d.begin() + static_cast<std::ptrdiff_t>(n), d.end());
    double mean = 0;
    for (std::size_t i = 0; i < n; ++i) mean += d[i] / static_cast<double>(n);
    if (mean < first) {
      second = first;
      first = mean;
      best = which;
    } else {
      second = std::min(second, mean);
    }
  }
  if (!best || !(first <= model_.unknown_beyond)) return {};  // so is a vector that is not a number
  // An animal alone in the folder is measured against the line where strangers begin.
  const double margin = std::min(second, model_.unknown_beyond) - first;
  Named named{best, 0};
  for (const auto& [least, confidence] : model_.sure)
    if (margin >= least) named.confidence = confidence;
  return named;
}

/// 0 until enough pictures in a row name the same animal, and then the lowest of theirs.
double Judge::agreed(std::int64_t at, const std::string& run, const Named& named) {
  if (animal_ != named.animal || run_ != run || at - last_ > kGapNs) confidences_.clear();
  animal_ = named.animal;
  run_ = run;
  last_ = at;
  confidences_.push_back(named.confidence);
  const auto agree = static_cast<std::size_t>(model_.agree);
  if (confidences_.size() > agree) confidences_.erase(confidences_.begin());
  return confidences_.size() < agree ? 0 : *std::min_element(confidences_.begin(), confidences_.end());
}

Seen Judge::see(std::int64_t at, const std::string& run, std::vector<Face> faces, bool spout_visible) {
  const std::vector<Face> one_each = apart(std::move(faces), model_.face_least);

  Seen seen;
  seen.reading.seen = "nobody";
  seen.look.spout_seen = spout_visible;
  seen.face = !one_each.empty();
  std::vector<Named> names;
  bool agreeing = false;
  for (const auto& f : one_each) names.push_back(name(f));

  if (names.size() == 1 && names[0].animal) {
    seen.reading.seen = "confirmed";
    seen.reading.animal = model_.animals[*names[0].animal];
    seen.reading.confidence = agreed(at, run, names[0]);
    seen.unsure_face = names[0].confidence == 0;
  } else if (!names.empty()) {
    confidences_.clear();  // a stranger or a second animal: nothing before it counts any more
    seen.reading.seen = names.size() == 1 ? "unknown" : "several";
    seen.unsure_face = names.size() == 1;
    if (names.size() > 1)
      for (const auto& n : names)
        if (n.animal && n.confidence > 0 && std::find(seen.reading.animals.begin(), seen.reading.animals.end(), model_.animals[*n.animal]) == seen.reading.animals.end())
          seen.reading.animals.push_back(model_.animals[*n.animal]);
  }

  std::set<std::size_t> at_spout;
  for (std::size_t i = 0; i < one_each.size(); ++i) {
    const Face& f = one_each[i];
    const bool covers = f.x0 <= spout_.x && spout_.x <= f.x1 && f.y0 <= spout_.y && spout_.y <= f.y1;
    if (covers) seen.look.spout_seen = true;  // what is in front of it is what we look at
    const Point m = middle(f, kMouth, f.points.size());
    if (!(m.score >= model_.point_least)) {
      if (covers) seen.look.unsure = true;
      continue;
    }
    if (std::hypot(m.x - spout_.x, m.y - spout_.y) > spout_.reach) continue;
    seen.look.spout_seen = true;
    if (!names[i].animal) {
      seen.look.unknown_drinker = true;
    } else if (names[i].confidence == 0 || !at_spout.insert(*names[i].animal).second) {
      seen.look.unsure = true;  // not sure of its name, or two faces with one name
    } else {
      auto& row = drinking_[*names[i].animal];
      if (row.run != run || at - row.last > kGapNs) {
        if (!row.agreed && !row.confidences.empty()) seen.look.unsure = true;
        row = {};
      }
      row.run = run;
      row.last = at;
      row.confidences.push_back(names[i].confidence);
      if (row.confidences.size() > static_cast<std::size_t>(model_.agree)) row.confidences.erase(row.confidences.begin());
      if (row.confidences.size() < static_cast<std::size_t>(model_.agree)) {
        agreeing = true;
        continue;
      }
      row.agreed = true;
      seen.look.drinkers.push_back(model_.animals[*names[i].animal]);
      seen.look.confidence = std::min(seen.look.confidence.value_or(1), *std::min_element(row.confidences.begin(), row.confidences.end()));
    }
  }
  if (agreeing) seen.look.spout_seen = false;  // somebody drinks and cannot be named yet: a reward with no more than this is nobody's to judge
  // One that never came to be agreed on: a wrong name, or an animal that drank too briefly to tell.
  std::erase_if(drinking_, [&](const auto& entry) {
    const Drinking& row = entry.second;
    if (row.run == run && at - row.last <= kGapNs) return false;
    if (!row.agreed) seen.look.unsure = true;
    return true;
  });
  return seen;
}

}  // namespace kiosk
