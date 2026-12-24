#pragma once

#include <memory>
#include <string>
#include <vector>

#include "kiosk/recognize.hpp"

namespace kiosk {

/// Where the spout is in the picture, and how to tell that it can be seen. Marked by staff at each installation.
struct SpoutSettings {
  double x, y;          ///< its end, in the picture's pixels
  double reach;         ///< a mouth this near is drinking; also half the side of the patch looked at below
  std::string picture;  ///< a JPEG from this camera at the installation, with nobody there
  double dark_below;    ///< the patch's mean gray, 0 to 255: darker, and the spout is not seen
  double unlike_above;  ///< 1 less the patch's correlation with that picture's, 0 to 2: more unlike, and it is not seen
};

/// Whether the spout's place looks as it did at the installation.
class SpoutView {
 public:
  /// For pictures of `width` x `height`. Throws `SettingsError`.
  SpoutView(const SpoutSettings& settings, int width, int height);
  bool visible(const Picture& picture) const;

 private:
  struct Patch;
  Patch patch(const Picture& picture) const;

  const SpoutSettings settings_;
  const int width_, height_;
  std::vector<double> there_;  ///< the patch then, less its mean and to length 1
};

struct NetworkSettings {
  std::string folder;  ///< the model folder
  int threads;
  SpoutSettings spout;
};

/// The recognizer that looks at the pictures, which are `width` x `height`. It never claims to judge drinking: nobody has checked it yet
/// (docs/superpowers/specs/2026-12-23-camera-program-design.md, §4). Throws `SettingsError`.
std::unique_ptr<Recognizer> looking(const NetworkSettings& settings, int width, int height);

}  // namespace kiosk
