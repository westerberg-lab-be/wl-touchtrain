#pragma once

#include <array>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/// The model folder, which the enrolling tool writes. The reference is wl_xarcade/faceid/model.py.
namespace kiosk {

inline constexpr std::size_t kVectorLength = 384;
using Vector = std::array<float, kVectorLength>;  ///< of length 1

/// `field` is what is wrong, such as networks.faces.sha256.
struct ModelError : std::runtime_error {
  ModelError(const std::string& what_field, const std::string& why) : std::runtime_error(what_field + ": " + why), field(what_field) {}
  std::string field;
};

struct Network {
  std::string bytes;  ///< the file as it was checked, so that nothing can change between the check and the use
  int size = 0;       ///< of its picture, in pixels a side
};

struct Model {
  std::string name;
  std::string checksum;  ///< of model.json, which holds those of its files: two models may have one name
  Network faces, landmarks, vectors;
  std::vector<std::string> animals;
  std::vector<std::pair<std::size_t, Vector>> known;  ///< which animal, and one picture of it
  double face_least = 0;                              ///< a face's lowest score
  double point_least = 0;                             ///< a point's lowest score, to count as seen
  double unknown_beyond = 0;                          ///< a face farther than this from every animal is unknown
  int nearest = 0;                                    ///< an animal's distance is the mean of so many nearest pictures
  std::vector<std::pair<double, double>> sure;        ///< margin over the second animal, and the confidence from there on; rising
  int agree = 0;                                      ///< pictures in a row that name an animal before it has a confidence
};

/// Throws `ModelError`.
Model load_model(const std::string& folder);

std::string sha256(const std::string& data);

}  // namespace kiosk
