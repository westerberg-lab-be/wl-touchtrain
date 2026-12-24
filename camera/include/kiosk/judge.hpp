#pragma once

#include <array>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <vector>

#include "kiosk/model.hpp"
#include "kiosk/recognize.hpp"

/// Who is at the screen and who drinks, from the faces found in a picture. Every doubt ends in unknown, several or a confidence of 0.
namespace kiosk {

struct Point {
  float x = 0, y = 0, score = 0;
};

/// In the picture's pixels.
struct Face {
  float x0 = 0, y0 = 0, x1 = 0, y1 = 0, score = 0;
  std::array<Point, 68> points{};
  Vector vector{};
};

/// Those scored at least `least`, the surest first, without second boxes on one face.
std::vector<Face> apart(std::vector<Face> faces, double least);
/// The mean of the points from `from` up to `to`: 36 to 42 and 42 to 48 are the eyes, as they are in the picture, and 48 to 68 the mouth.
Point middle(const Face& face, std::size_t from, std::size_t to);

/// Where the spout's end is in the picture; a mouth no farther from it than `reach` is drinking.
struct Spout {
  float x = 0, y = 0, reach = 0;
};

class Judge {
 public:
  Judge(const Model& model, Spout spout) : model_(model), spout_(spout) {}

  /// `spout_visible`: its place looks as it did when it was installed. It is not asked of a face in front of it.
  Seen see(std::int64_t at, const std::string& run, std::vector<Face> faces, bool spout_visible);

 private:
  struct Named {
    std::optional<std::size_t> animal;  ///< none: a stranger
    double confidence = 0;              ///< by this picture alone
  };
  Named name(const Face& face) const;
  double agreed(std::int64_t at, const std::string& run, const Named& named);

  const Model& model_;
  const Spout spout_;
  /// An animal's pictures in a row at the spout: it is a drinker once enough agree, as for who is there.
  struct Drinking {
    std::string run{};
    std::int64_t last = 0;
    std::vector<double> confidences{};
    bool agreed = false;
  };
  std::map<std::size_t, Drinking> drinking_;
  // The pictures in a row that name one animal.
  std::optional<std::size_t> animal_;
  std::string run_;
  std::int64_t last_ = 0;
  std::vector<double> confidences_;
};

}  // namespace kiosk
