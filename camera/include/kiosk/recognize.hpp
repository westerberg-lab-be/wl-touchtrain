#pragma once

#include <memory>
#include <optional>
#include <set>
#include <string>
#include <vector>

#include "kiosk/answers.hpp"
#include "kiosk/feed.hpp"
#include "kiosk/keep.hpp"
#include "kiosk/pictures.hpp"
#include "kiosk/service.hpp"
#include "kiosk/unheard.hpp"

namespace kiosk {

/// What one picture shows. The times and numbers in `reading` and `look` are the picture's: a recognizer leaves them.
struct Seen {
  feed::Reading reading;
  Look look;
  bool face = false;         ///< worth keeping to train on
  bool unsure_face = false;  ///< a face it could not tell
};

class Recognizer {
 public:
  virtual ~Recognizer() = default;
  virtual std::string model() const = 0;
  virtual std::string checksum() const { return ""; }  ///< of the model's files, if it has any
  virtual std::set<std::string> animals() const = 0;
  virtual bool judges_drinking() const = 0;
  virtual Seen see(const Picture& picture) = 0;
};

/// Sees what a script says, whatever the picture: the stand-in's (wl_xarcade/faceid/standin.py), its times counted from the first
/// picture, without `stalled`, `frozen` and `frame_ms`, which are the camera's here. Throws `std::runtime_error` if the script
/// makes no sense.
std::unique_ptr<Recognizer> scripted(const std::string& path);

/// The feed's source: the newest picture each time, recognized. Pictures that come meanwhile are passed over.
class Recognized final : public Source {
 public:
  Recognized(Pictures& pictures, Recognizer& recognizer, Keeper& keeper, std::chrono::nanoseconds quiet, Unheard* unheard = nullptr)
      : pictures_(pictures), recognizer_(recognizer), keeper_(keeper), quiet_(quiet.count()), unheard_(unheard) {}
  std::string model() const override { return recognizer_.model(); }
  std::set<std::string> animals() const override { return recognizer_.animals(); }
  bool judges_drinking() const override { return recognizer_.judges_drinking(); }
  std::optional<Frame> next() override;

 private:
  Pictures& pictures_;
  Recognizer& recognizer_;
  Keeper& keeper_;
  const std::int64_t quiet_;  ///< with no face for this long, nobody is there
  Unheard* const unheard_;    ///< judges beside the service, if the recognizer does not claim to
  std::optional<std::int64_t> face_at_;
  PicturePtr last_;
  std::optional<std::int64_t> slow_at_;  ///< when it last was too slow
};

}  // namespace kiosk
