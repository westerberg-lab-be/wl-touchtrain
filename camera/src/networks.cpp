#include "kiosk/networks.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <optional>

#include <onnxruntime_cxx_api.h>

namespace kiosk {
namespace {

constexpr std::size_t kMostFaces = 4;     // more only cost time: two are already "several"
constexpr float kAround = 1.25F;          // the landmark network's crop, of the face's longer side, as it was trained
constexpr int kMostPlaces = 32;           // looked at for one point of a crop, a side
constexpr std::size_t kPoints = std::tuple_size_v<decltype(Face::points)>;
constexpr std::array kMean{0.485F, 0.456F, 0.406F}, kSpread{0.229F, 0.224F, 0.225F};  // what all three were trained with

struct Step {
  double x = 0, y = 0;
};

/// `n` x `n` points about (`x`, `y`) in the picture's pixels, a step apart: each the mean of enough places that no pixel between two is
/// passed over. Black outside the picture. Then as the networks take it: gray three times, scaled.
std::vector<float> crop(const Picture& p, double x, double y, Step across, Step down, int n) {
  const auto places = [](Step s) { return static_cast<int>(std::clamp(std::ceil(std::hypot(s.x, s.y)), 1.0, double{kMostPlaces})); };
  const int kx = places(across), ky = places(down);
  const auto at = [&p](double px, double py) -> double {
    if (!(px >= 0 && px <= p.width && py >= 0 && py <= p.height)) return 0;
    const double fx = std::clamp(px - 0.5, 0.0, p.width - 1.0), fy = std::clamp(py - 0.5, 0.0, p.height - 1.0);
    const int x0 = std::min(static_cast<int>(fx), std::max(p.width - 2, 0)), y0 = std::min(static_cast<int>(fy), std::max(p.height - 2, 0));
    const int right = p.width > 1 ? 1 : 0;
    const std::uint8_t* above = p.pixels.data() + static_cast<std::size_t>(y0) * static_cast<std::size_t>(p.width) + x0;
    const std::uint8_t* below = p.height > 1 ? above + p.width : above;
    const double ax = fx - x0, ay = fy - y0;
    return (above[0] * (1 - ax) + above[right] * ax) * (1 - ay) + (below[0] * (1 - ax) + below[right] * ax) * ay;
  };
  const auto points = static_cast<std::size_t>(n) * static_cast<std::size_t>(n);
  std::vector<float> out(3 * points);
  std::size_t to = 0;
  for (int row = 0; row < n; ++row)
    for (int column = 0; column < n; ++column, ++to) {
      double sum = 0;
      for (int j = 0; j < ky; ++j)
        for (int i = 0; i < kx; ++i) {
          const double u = column + (i + 0.5) / kx - n / 2.0, v = row + (j + 0.5) / ky - n / 2.0;
          sum += at(x + u * across.x + v * down.x, y + u * across.y + v * down.y);
        }
      const auto gray = static_cast<float>(sum / (kx * ky) / 255);
      for (std::size_t c = 0; c < 3; ++c) out[c * points + to] = (gray - kMean[c]) / kSpread[c];
    }
  return out;
}

struct Output {
  std::vector<std::int64_t> shape;
  std::vector<float> values;
};

class Net {
 public:
  Net(Ort::Env& env, const Ort::SessionOptions& options, const Network& from, std::string field, std::vector<const char*> outputs)
      : field_("networks." + std::move(field)), size_(from.size), outputs_(std::move(outputs)) {
    try {
      session_.emplace(env, from.bytes.data(), from.bytes.size(), options);
      if (session_->GetInputCount() != 1) throw ModelError(field_, "takes more than a picture");
      input_ = session_->GetInputNameAllocated(0, Ort::AllocatorWithDefaultOptions()).get();
      const auto have = session_->GetInputTypeInfo(0).GetTensorTypeAndShapeInfo().GetShape();
      const std::vector<std::int64_t> want{1, 3, size_, size_};
      bool fits = have.size() == want.size();
      for (std::size_t i = 0; fits && i < want.size(); ++i) fits = have[i] == want[i] || have[i] < 0;
      if (!fits) throw ModelError(field_, "does not take a picture of " + std::to_string(size_) + " x " + std::to_string(size_));
    } catch (const Ort::Exception& e) {
      throw ModelError(field_, e.what());
    }
  }

  int size() const { return size_; }
  void need(bool ok, const char* why) const {
    if (!ok) throw ModelError(field_, why);
  }

  std::vector<Output> run(std::vector<float> picture) {
    try {
      const std::array<std::int64_t, 4> shape{1, 3, size_, size_};
      const auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
      const auto in = Ort::Value::CreateTensor<float>(memory, picture.data(), picture.size(), shape.data(), shape.size());
      const char* name = input_.c_str();
      const auto got = session_->Run(Ort::RunOptions{nullptr}, &name, &in, 1, outputs_.data(), outputs_.size());
      std::vector<Output> out;
      for (const auto& value : got) {
        const auto info = value.GetTensorTypeAndShapeInfo();
        if (info.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT) throw ModelError(field_, "does not answer in 32-bit floating-point numbers");
        const float* data = value.GetTensorData<float>();
        out.push_back({info.GetShape(), {data, data + info.GetElementCount()}});
      }
      return out;
    } catch (const Ort::Exception& e) {
      throw ModelError(field_, e.what());
    }
  }

 private:
  const std::string field_;
  const int size_;
  const std::vector<const char*> outputs_;
  std::string input_;
  std::optional<Ort::Session> session_;
};

/// Where a heatmap is highest, a quarter of a cell toward its higher neighbor.
Point highest(const float* map, int rows, int columns) {
  const auto top = static_cast<int>(std::max_element(map, map + rows * columns) - map);
  const int row = top / columns, column = top % columns;
  const auto lean = [&](int before, int after, bool inside) {
    if (!inside || map[before] == map[after]) return 0.F;
    return map[after] > map[before] ? 0.25F : -0.25F;
  };
  return {static_cast<float>(column) + lean(top - 1, top + 1, column > 0 && column < columns - 1),
          static_cast<float>(row) + lean(top - columns, top + columns, row > 0 && row < rows - 1), map[top]};
}

Ort::SessionOptions options(int threads) {
  Ort::SessionOptions o;
  o.SetIntraOpNumThreads(threads);
  o.AddConfigEntry("session.intra_op.allow_spinning", "0");  // waiting threads leave the processor to the screen
  return o;
}

}  // namespace

struct Networks::Runtime {
  Runtime(const Model& m, int threads)
      : faces(env, options(threads), m.faces, "faces", {"dets", "labels"}), landmarks(env, options(threads), m.landmarks, "landmarks", {"heatmaps"}),
        vectors(env, options(threads), m.vectors, "vectors", {"vector"}) {}
  Ort::Env env{ORT_LOGGING_LEVEL_ERROR, "kiosk"};
  Net faces, landmarks, vectors;
};

Networks::Networks(const Model& model, int threads)
    : runtime_(std::make_unique<Runtime>(model, threads)), face_least_(model.face_least), point_least_(model.point_least) {
  const auto blank = [](const Net& net) { return std::vector<float>(3 * static_cast<std::size_t>(net.size()) * static_cast<std::size_t>(net.size())); };
  auto& [env, faces, landmarks, vectors] = *runtime_;
  const auto f = faces.run(blank(faces));
  const auto &boxes = f[0].shape, &scores = f[1].shape;
  faces.need(boxes.size() == 3 && boxes[0] == 1 && boxes[2] == 4 && scores.size() == 3 && scores[0] == 1 && scores[1] == boxes[1] && scores[2] >= 1,
             "gives no boxes with scores");
  const auto l = landmarks.run(blank(landmarks))[0].shape;
  landmarks.need(l.size() == 4 && l[0] == 1 && l[1] == static_cast<std::int64_t>(kPoints) && l[2] > 0 && l[3] > 0, "gives no 68 heatmaps");
  vectors.need(vectors.run(blank(vectors))[0].shape == std::vector<std::int64_t>{1, static_cast<std::int64_t>(kVectorLength)}, "gives no vector of 384 numbers");
}

Networks::~Networks() = default;

std::vector<Face> Networks::see(const Picture& p) {
  using Clock = std::chrono::steady_clock;
  took_ = {};
  auto began = Clock::now();
  const auto lap = [&](std::size_t stage) {
    const auto now = Clock::now();
    took_[stage] += std::chrono::duration<double, std::milli>(now - began).count();
    began = now;
  };
  auto& [env, finder, pointer, namer] = *runtime_;

  const int n = finder.size();
  const auto w = static_cast<float>(p.width), h = static_cast<float>(p.height);
  const auto found = finder.run(crop(p, w / 2, h / 2, {double{w} / n, 0}, {0, double{h} / n}, n));
  std::vector<Face> faces;
  const auto count = static_cast<std::size_t>(found[0].shape[1]), wide = static_cast<std::size_t>(found[1].shape[2]);
  for (std::size_t i = 0; i < count; ++i) {
    const float* b = found[0].values.data() + 4 * i;
    Face f;
    f.score = 1 / (1 + std::exp(-found[1].values[wide * i]));  // the first column is the face's
    f.x0 = (b[0] - b[2] / 2) * w;
    f.x1 = (b[0] + b[2] / 2) * w;
    f.y0 = (b[1] - b[3] / 2) * h;
    f.y1 = (b[1] + b[3] / 2) * h;
    // At least a pixel, and some of it in the picture. Written so that what is not a number fails too.
    if (f.x1 - f.x0 >= 1 && f.y1 - f.y0 >= 1 && f.x1 > 0 && f.y1 > 0 && f.x0 < w && f.y0 < h && std::isfinite(f.x1 - f.x0) && std::isfinite(f.y1 - f.y0))
      faces.push_back(f);
  }
  faces = apart(std::move(faces), face_least_);
  if (faces.size() > kMostFaces) faces.resize(kMostFaces);
  lap(0);

  for (Face& f : faces) {
    const double x = (f.x0 + f.x1) / 2, y = (f.y0 + f.y1) / 2, side = std::max(f.x1 - f.x0, f.y1 - f.y0);
    const int in = pointer.size();
    const double step = kAround * side / in;
    const auto maps = pointer.run(crop(p, x, y, {step, 0}, {0, step}, in))[0];
    const auto rows = static_cast<int>(maps.shape[2]), columns = static_cast<int>(maps.shape[3]);
    for (std::size_t i = 0; i < kPoints; ++i) {
      const Point c = highest(maps.values.data() + i * static_cast<std::size_t>(rows * columns), rows, columns);
      const auto place = [&](float cell, int cells, double middle) {
        return static_cast<float>(middle + (double{cell} * in / cells + 0.5 - in / 2.0) * step);
      };
      f.points[i] = {place(c.x, columns, x), place(c.y, rows, y), c.score};
    }
    lap(1);

    // Turned until the eyes are level, if both are seen.
    const Point left = middle(f, 36, 42), right = middle(f, 42, 48);
    double turn = 0;
    if (left.score >= point_least_ && right.score >= point_least_) turn = std::atan2(right.y - left.y, right.x - left.x);
    const int out = namer.size();
    const Step across{side / out * std::cos(turn), side / out * std::sin(turn)};
    const auto vector = namer.run(crop(p, x, y, across, {-across.y, across.x}, out))[0].values;
    double length = 0;
    for (const float v : vector) length += double{v} * double{v};
    length = std::sqrt(length);
    for (std::size_t i = 0; i < kVectorLength; ++i) f.vector[i] = length > 0 ? static_cast<float>(vector[i] / length) : 0;
    lap(2);
  }
  return faces;
}

}  // namespace kiosk
