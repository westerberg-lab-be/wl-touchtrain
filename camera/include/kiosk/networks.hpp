#pragma once

#include <array>
#include <memory>
#include <string>
#include <vector>

#include "kiosk/judge.hpp"
#include "kiosk/model.hpp"
#include "kiosk/pictures.hpp"

/// The model folder's three networks, run on the processor with ONNX Runtime. The enrolling tool gets its vectors from this same code
/// (kiosk-faces), so that the known pictures and the camera's are never prepared differently.
namespace kiosk {

class Networks {
 public:
  using Milliseconds = std::array<double, 3>;  ///< finding faces, their points, their vectors

  /// Runs each once, on nothing, so that one of another kind or size is refused now. Throws `ModelError`.
  Networks(const Model& model, int threads);
  ~Networks();

  /// The faces in it, the surest first and at most four, each found once. One thread at a time.
  std::vector<Face> see(const Picture& picture);
  /// How long the last picture took.
  Milliseconds took() const { return took_; }

 private:
  struct Runtime;
  const std::unique_ptr<Runtime> runtime_;
  const double face_least_, point_least_;
  Milliseconds took_{};
};

}  // namespace kiosk
