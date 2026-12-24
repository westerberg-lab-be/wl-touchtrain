// kiosk-faces FOLDER: for each picture named on the input, a line of JSON with the faces that the model folder's networks find, each with
// its box, points and vector, and how long each stage took. The enrolling tool and the bench day use it.

#include <iostream>

#include <nlohmann/json.hpp>

#include "kiosk/keep.hpp"
#include "kiosk/networks.hpp"

using json = nlohmann::json;

int main(int argc, char** argv) {
  const std::vector<std::string> given(argv + 1, argv + argc);
  if (given.empty() || given.size() > 2) {
    std::cerr << "kiosk-faces FOLDER [THREADS] < names of JPEG files, one a line\n";
    return 2;
  }
  try {
    const kiosk::Model model = kiosk::load_model(given[0]);
    kiosk::Networks networks(model, given.size() > 1 ? std::stoi(given[1]) : 4);
    for (std::string path; std::getline(std::cin, path);) {
      json line{{"path", path}};
      try {
        const kiosk::Picture picture = kiosk::read_jpeg(path);
        line["width"] = picture.width;
        line["height"] = picture.height;
        line["faces"] = json::array();
        for (const auto& f : networks.see(picture)) {
          json points = json::array();
          for (const auto& p : f.points) points.push_back({p.x, p.y, p.score});
          line["faces"].push_back({{"box", {f.x0, f.y0, f.x1, f.y1}}, {"score", f.score}, {"points", points}, {"vector", f.vector}});
        }
        const auto ms = networks.took();
        line["ms"] = {{"faces", ms[0]}, {"landmarks", ms[1]}, {"vectors", ms[2]}};
      } catch (const kiosk::ModelError&) {
        throw;
      } catch (const std::exception& e) {
        line["error"] = e.what();
      }
      std::cout << line.dump(-1, ' ', false, json::error_handler_t::replace) << std::endl;
    }
  } catch (const std::exception& e) {
    std::cerr << "kiosk-faces: " << e.what() << "\n";
    return 1;
  }
}
