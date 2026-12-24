// The tests' way in to the model folder and the judge: one JSON request a line, one reply.

#include <iostream>
#include <memory>

#include <nlohmann/json.hpp>

#include "kiosk/judge.hpp"
#include "kiosk/keep.hpp"
#include "kiosk/looking.hpp"
#include "kiosk/settings.hpp"

using json = nlohmann::json;

int main() {
  std::unique_ptr<kiosk::Model> model;
  std::unique_ptr<kiosk::Judge> judge;
  for (std::string line; std::getline(std::cin, line);) {
    const json ask = json::parse(line);
    json reply;
    if (ask["op"] == "sha256") {
      reply = kiosk::sha256(ask["text"]);
    } else if (ask["op"] == "model") {
      judge.reset();
      try {
        model = std::make_unique<kiosk::Model>(kiosk::load_model(ask["folder"]));
        reply = {{"name", model->name}, {"animals", model->animals}, {"known", model->known.size()}, {"sizes", {model->faces.size, model->landmarks.size, model->vectors.size}},
                 {"sure", model->sure}, {"numbers", {model->face_least, model->point_least, model->unknown_beyond, model->nearest, model->agree}}};
        const auto& s = ask["spout"];
        judge = std::make_unique<kiosk::Judge>(*model, kiosk::Spout{s[0], s[1], s[2]});
      } catch (const kiosk::ModelError& e) {
        reply = {{"field", e.field}, {"says", e.what()}};
      }
    } else if (ask["op"] == "spout") {
      try {
        const kiosk::SpoutView view({ask["x"], ask["y"], ask["reach"], ask["picture"], ask["dark_below"], ask["unlike_above"]}, ask["width"], ask["height"]);
        reply = json::array();
        for (const std::string path : ask["pictures"]) reply.push_back(view.visible(kiosk::read_jpeg(path)));
      } catch (const kiosk::SettingsError& e) {
        reply = {{"error", e.what()}};
      }
    } else {
      std::vector<kiosk::Face> faces;
      for (const auto& f : ask["faces"]) {
        kiosk::Face face{f["box"][0], f["box"][1], f["box"][2], f["box"][3], f["score"], {}, {}};
        for (std::size_t i = 0; i < face.points.size(); ++i) face.points[i] = {f["mouth"][0], f["mouth"][1], i < 48 ? 1.F : f["mouth"][2].get<float>()};
        for (const auto& [at, value] : f["vector"].items()) face.vector[std::stoul(at)] = value;
        faces.push_back(face);
      }
      const auto seen = judge->see(ask["at"], ask["run"], faces, ask["spout_visible"]);
      const auto& r = seen.reading;
      const auto& l = seen.look;
      reply = {{"seen", r.seen}, {"animal", r.animal ? json(*r.animal) : json()}, {"confidence", r.confidence ? json(*r.confidence) : json()}, {"animals", r.animals},
               {"spout_seen", l.spout_seen}, {"drinkers", l.drinkers}, {"unknown_drinker", l.unknown_drinker}, {"unsure", l.unsure},
               {"sure_of_drinkers", l.confidence ? json(*l.confidence) : json()}, {"face", seen.face}, {"unsure_face", seen.unsure_face}};
    }
    std::cout << reply.dump() << std::endl;
  }
}
