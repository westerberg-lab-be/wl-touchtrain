# The kiosk's camera program (docs/superpowers/specs/2026-12-23-camera-program-design.md).
cmake_minimum_required(VERSION 3.28)
project(kiosk_camera VERSION 0.1.0 LANGUAGES CXX)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE RelWithDebInfo CACHE STRING "Build type" FORCE)
endif()
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_CXX_SCAN_FOR_MODULES OFF)

option(KIOSK_SANITIZE "Build with the address and undefined-behavior sanitizers" OFF)
option(KIOSK_SANITIZE_THREADS "Build with the thread sanitizer" OFF)
if(KIOSK_SANITIZE)
  add_compile_options(-fsanitize=address,undefined -fno-sanitize-recover=all)
  add_link_options(-fsanitize=address,undefined)
elseif(KIOSK_SANITIZE_THREADS)
  add_compile_options(-fsanitize=thread)
  add_link_options(-fsanitize=thread)
endif()

include(FetchContent)
# Headers alone, at the hash wl-xeyes pins; `include/` has no CMakeLists.txt, so its own project is not entered.
FetchContent_Declare(
  nlohmann_json
  URL https://github.com/nlohmann/json/releases/download/v3.12.0/json.tar.xz
  URL_HASH SHA256=42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa
  SOURCE_SUBDIR include)
FetchContent_MakeAvailable(nlohmann_json)

add_library(kiosk STATIC src/answers.cpp src/feed.cpp src/service.cpp)
find_package(Threads REQUIRED)
target_link_libraries(kiosk PUBLIC Threads::Threads)
target_include_directories(kiosk PUBLIC include)
target_include_directories(kiosk SYSTEM PUBLIC ${nlohmann_json_SOURCE_DIR}/include)
target_compile_options(kiosk PRIVATE -Wall -Wextra -Wpedantic -Werror)

# For the tests: the same questions to C++ as to the Python, and the service on frames a test pushes.
foreach(tool feed service)
  add_executable(${tool}-check src/${tool}_check.cpp)
  target_link_libraries(${tool}-check PRIVATE kiosk)
  target_compile_options(${tool}-check PRIVATE -Wall -Wextra -Wpedantic -Werror)
endforeach()
