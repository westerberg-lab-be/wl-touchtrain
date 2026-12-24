#pragma once

#include <optional>
#include <stdexcept>
#include <string>

#include "kiosk/keep.hpp"
#include "kiosk/looking.hpp"
#include "kiosk/pictures.hpp"

namespace kiosk {

/// A setting that is missing, unknown or makes no sense. It is named.
struct SettingsError : std::runtime_error {
  using std::runtime_error::runtime_error;
};

/// camera/settings.example.toml says what each one is.
struct Settings {
  std::string socket;
  CameraSettings camera;
  std::chrono::nanoseconds quiet;
  int simulated_width, simulated_height, simulated_lose_every;
  std::string script;                       ///< recognition is scripted,
  std::optional<NetworkSettings> networks;  ///< unless it is by the networks
  std::string pictures;  ///< the folder
  KeepSettings keep;
};

/// Throws `SettingsError`.
Settings load_settings(const std::string& path);

}  // namespace kiosk
