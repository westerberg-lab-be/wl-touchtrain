#pragma once

#include <cstdint>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <string>
#include <utility>

#include "kiosk/answers.hpp"
#include "kiosk/storage.hpp"

/// Who drank each reward, judged as if it were trusted and told to nobody: a row a reward in `folder`/<day>/judged.csv, to compare with
/// what people see in the pictures. A reward still open when the program ends has no row.
namespace kiosk {

class Unheard {
 public:
  Unheard(Storage& storage, std::string folder, std::string model, std::int64_t now)
      : storage_(storage), folder_(std::move(folder)), model_(std::move(model)), answers_(now, true) {}

  // From any thread.
  void message(const feed::Msg& msg, std::int64_t now);
  void look(const Look& look, std::int64_t now);
  void tick(std::int64_t now);

 private:
  struct Disk {  ///< the storage thread's own
    std::string day;
    std::unique_ptr<LineFile> list;
  };
  void write(const Answers::Due& due);

  Storage& storage_;
  const std::string folder_, model_;
  const std::shared_ptr<Disk> disk_ = std::make_shared<Disk>();
  std::mutex lock_;
  Answers answers_;
  std::string session_;
  std::map<std::pair<std::int64_t, std::int64_t>, std::int64_t> ends_;  ///< this session's dose_ends, by their rewards
  std::map<std::int64_t, std::int64_t> told_;  ///< when the reward of each number began, the last one's
  std::set<std::pair<std::int64_t, std::int64_t>> written_;  ///< this session's: a host that comes back is answered again
};

}  // namespace kiosk
