#include "kiosk/unheard.hpp"

#include "kiosk/when.hpp"

namespace kiosk {
namespace {

std::string quoted(const std::string& text) {
  std::string out = "\"";
  for (const char c : text) out += c == '"' ? std::string("\"\"") : std::string(1, c);
  return out + "\"";
}

}  // namespace

void Unheard::message(const feed::Msg& msg, std::int64_t now) {
  const std::lock_guard hold(lock_);
  if (const auto* hello = std::get_if<feed::HostHello>(&msg)) {
    if (hello->session != session_) written_.clear();
    session_ = hello->session;
    write(answers_.connect(now, hello->session, hello->animals, hello->unanswered));
  } else if (const auto* dose = std::get_if<feed::Dose>(&msg)) {
    write(answers_.dose(*dose, now));
  } else if (const auto* end = std::get_if<feed::DoseEnd>(&msg)) {
    write(answers_.dose_end(*end, now));
  }
}

void Unheard::look(const Look& look, std::int64_t now) {
  const std::lock_guard hold(lock_);
  write(answers_.look(look, now));
}

void Unheard::tick(std::int64_t now) {
  const std::lock_guard hold(lock_);
  write(answers_.tick(now));
}

void Unheard::write(const Answers::Due& due) {
  for (const auto& d : due) {
    if (!written_.insert({d.n, d.dose_at}).second) continue;
    const std::int64_t utc = utc_ns();
    std::string animals;
    for (const auto& a : d.animals) animals += (animals.empty() ? "" : " ") + a;
    const std::string row = std::to_string(utc) + "," + quoted(session_) + "," + std::to_string(d.n) + "," + std::to_string(d.dose_at) + "," + d.result + "," +
                            d.animal.value_or("") + "," + animals + "," + (d.unknown_drinker ? "yes" : "no") + "," + (d.confidence ? std::to_string(*d.confidence) : "") +
                            "," + d.reason.value_or("") + "," + d.run.value_or("") + "," + (d.frames ? std::to_string((*d.frames)[0]) : "") + "," +
                            (d.frames ? std::to_string((*d.frames)[1]) : "") + ",no," + (d.judged_until ? std::to_string(*d.judged_until) : "") + "," + quoted(model_);
    storage_.post([disk = disk_, folder = folder_, day = day_name(utc), row] {
      if (disk->day != day) {
        disk->list = std::make_unique<LineFile>(folder + "/" + day + "/judged.csv", true,
                                                "utc_ns,session,n,dose_at,result,animal,animals,unknown_drinker,confidence,reason,run,first_frame,last_frame,heard,judged_until,model");
        disk->day = day;
      }
      disk->list->line(row);
    });
  }
}

}  // namespace kiosk
