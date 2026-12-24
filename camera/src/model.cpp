#include "kiosk/model.hpp"

#include <bit>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iterator>
#include <set>
#include <sstream>

#include <nlohmann/json.hpp>

#include "kiosk/feed.hpp"

namespace kiosk {
namespace {

using json = nlohmann::json;

void need(bool ok, const std::string& field, const std::string& why) {
  if (!ok) throw ModelError(field, why);
}

void object(const json& value, const std::set<std::string>& fields, const std::string& at) {
  need(value.is_object(), at.empty() ? "model.json" : at, "is an object");
  const std::string dot = at.empty() ? "" : at + ".";
  for (const auto& key : fields) need(value.contains(key), dot + key, "is missing");
  for (const auto& [key, unused] : value.items()) need(fields.contains(key), dot + key, "is not a field");
}

int whole(const json& value, const std::string& field, int most) {
  need(value.is_number_integer() && value >= 1 && value <= most, field, "is a whole number from 1 to " + std::to_string(most));
  return value.get<int>();
}

double part(const json& value, const std::string& field, double most = 1) {
  need(value.is_number() && value >= 0 && value <= most, field, "is a number from 0 to " + std::to_string(static_cast<int>(most)));
  return value.get<double>();
}

std::string read(const std::string& path, const std::string& field) {
  std::ifstream file(path, std::ios::binary);
  std::string data;
  if (file) data.assign(std::istreambuf_iterator<char>(file), {});
  need(file.good() || file.eof(), field, "cannot read " + path);
  return data;
}

std::string file(const std::string& folder, const json& value, const std::string& at) {
  const auto& name = value.at("file");
  need(name.is_string() && name != "" && name != "." && name != ".." && name.get_ref<const std::string&>().find_first_of(std::string("/\\\0", 3)) == std::string::npos,
       at + ".file", "is the name of a file in the folder");
  std::string data = read(folder + "/" + name.get<std::string>(), at + ".file");
  need(value.at("sha256") == sha256(data), at + ".sha256", name.get<std::string>() + " is not the file described");
  return data;
}

}  // namespace

std::string sha256(const std::string& data) {
  static constexpr std::uint32_t k[64] = {
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74,
      0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d,
      0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e,
      0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5,
      0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
  std::uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  const auto block = [&h](const unsigned char* p) {
    std::uint32_t w[64];
    for (int i = 0; i < 16; ++i) w[i] = std::uint32_t{p[4 * i]} << 24 | std::uint32_t{p[4 * i + 1]} << 16 | std::uint32_t{p[4 * i + 2]} << 8 | p[4 * i + 3];
    for (int i = 16; i < 64; ++i)
      w[i] = w[i - 16] + w[i - 7] + (std::rotr(w[i - 15], 7) ^ std::rotr(w[i - 15], 18) ^ w[i - 15] >> 3) + (std::rotr(w[i - 2], 17) ^ std::rotr(w[i - 2], 19) ^ w[i - 2] >> 10);
    std::uint32_t v[8];
    std::memcpy(v, h, sizeof v);
    for (int i = 0; i < 64; ++i) {
      const std::uint32_t a = v[0], e = v[4];
      const std::uint32_t t = v[7] + (std::rotr(e, 6) ^ std::rotr(e, 11) ^ std::rotr(e, 25)) + ((e & v[5]) ^ (~e & v[6])) + k[i] + w[i];
      const std::uint32_t u = (std::rotr(a, 2) ^ std::rotr(a, 13) ^ std::rotr(a, 22)) + ((a & v[1]) ^ (a & v[2]) ^ (v[1] & v[2]));
      std::memmove(v + 1, v, 7 * sizeof *v);
      v[4] += t;
      v[0] = t + u;
    }
    for (int i = 0; i < 8; ++i) h[i] += v[i];
  };
  const auto* bytes = reinterpret_cast<const unsigned char*>(data.data());
  const std::size_t full = data.size() / 64 * 64;
  for (std::size_t i = 0; i < full; i += 64) block(bytes + i);
  std::string end = data.substr(full) + '\x80';
  end.resize(end.size() <= 56 ? 56 : 120, '\0');
  for (int i = 7; i >= 0; --i) end += static_cast<char>(static_cast<std::uint64_t>(data.size()) * 8 >> 8 * i);
  for (std::size_t i = 0; i < end.size(); i += 64) block(reinterpret_cast<const unsigned char*>(end.data()) + i);
  std::string hex;
  for (const std::uint32_t word : h)
    for (int i = 28; i >= 0; i -= 4) hex += "0123456789abcdef"[word >> i & 15];
  return hex;
}

Model load_model(const std::string& folder) {
  json told;
  Model m;
  try {
    const std::string text = read(folder + "/model.json", "model.json");
    m.checksum = sha256(text);
    told = json::parse(text);
  } catch (const json::exception& e) {
    throw ModelError("model.json", e.what());
  }
  object(told, {"format", "name", "networks", "animals", "known", "face_least", "point_least", "unknown_beyond", "nearest", "sure", "agree"}, "");
  need(told["format"].is_number_integer() && told["format"] == 1, "format", "is 1");
  need(told["name"].is_string() && told["name"] != "" && told["name"].get_ref<const std::string&>().size() <= 100, "name", "is 1 to 100 bytes of text");
  m.name = told["name"];
  object(told["networks"], {"faces", "landmarks", "vectors"}, "networks");
  for (const auto& [which, network] : {std::pair{"faces", &m.faces}, std::pair{"landmarks", &m.landmarks}, std::pair{"vectors", &m.vectors}}) {
    const std::string at = std::string("networks.") + which;
    const json& value = told["networks"][which];
    object(value, {"file", "sha256", "size"}, at);
    network->size = whole(value["size"], at + ".size", 4096);
    network->bytes = file(folder, value, at);
  }
  try {
    m.animals = told["animals"].get<std::vector<std::string>>();
    feed::check_ids(m.animals, "animals");
  } catch (const std::exception& e) {
    throw ModelError("animals", e.what());
  }
  object(told["known"], {"file", "sha256"}, "known");
  const std::string data = file(folder, told["known"], "known");
  static_assert(std::endian::native == std::endian::little);
  constexpr std::size_t kRow = sizeof(std::uint32_t) + sizeof(Vector);
  need(data.size() % kRow == 0, "known", "has rows of " + std::to_string(kRow) + " bytes");
  std::set<std::size_t> seen;
  for (std::size_t at = 0; at < data.size(); at += kRow) {
    std::uint32_t which = 0;
    Vector vector;
    std::memcpy(&which, data.data() + at, sizeof which);
    std::memcpy(vector.data(), data.data() + at + sizeof which, sizeof vector);
    need(which < m.animals.size(), "known", "has a picture of an animal that is not in animals");
    double length = 0;
    for (const float v : vector) length += double{v} * double{v};
    need(std::abs(length - 1) < 1e-3, "known", "has vectors of length 1");
    seen.insert(which);
    m.known.emplace_back(which, vector);
  }
  need(seen.size() == m.animals.size(), "known", "has pictures of each animal");
  m.face_least = part(told["face_least"], "face_least");
  m.point_least = part(told["point_least"], "point_least");
  m.unknown_beyond = part(told["unknown_beyond"], "unknown_beyond", 2);
  m.nearest = whole(told["nearest"], "nearest", 1000);
  need(told["sure"].is_array(), "sure", "is a list of [margin, confidence]");
  for (const auto& step : told["sure"]) {
    need(step.is_array() && step.size() == 2, "sure", "is a list of [margin, confidence]");
    const std::pair next{part(step[0], "sure", 2), part(step[1], "sure")};
    need(m.sure.empty() || (m.sure.back().first < next.first && m.sure.back().second <= next.second), "sure", "rises");
    m.sure.push_back(next);
  }
  m.agree = whole(told["agree"], "agree", 1000);
  return m;
}

}  // namespace kiosk
