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
# Reads the settings. As wl-xeyes pins it, headers alone too.
FetchContent_Declare(
  tomlplusplus
  URL https://github.com/marzer/tomlplusplus/archive/refs/tags/v3.5.1.tar.gz
  URL_HASH SHA256=4821c769370a6489b6a37814f16f3769eee0f2e733a5c129d5d99e2515a95c2b
  SOURCE_SUBDIR include)
FetchContent_MakeAvailable(nlohmann_json tomlplusplus)

# wl-xeyes' camera interface and its simulated camera, at a pinned commit. Only the sources we use: its one library is the whole eye
# tracker. When the lab has a camera library of its own (wl-xspectator's plan, `xcore`), use that.
set(XEYES_COMMIT 7660a049f72deb92f1192e6775c30e1d0941f5c9)
FetchContent_Declare(
  wl_xeyes
  GIT_REPOSITORY https://github.com/westerberg-lab-be/wl-xeyes.git
  GIT_TAG ${XEYES_COMMIT}
  SOURCE_SUBDIR include)
FetchContent_MakeAvailable(wl_xeyes)
set(camera_sources camera.cpp camera_file.cpp camera_push.cpp camera_sim.cpp)
# The file and pushed cameras are not used, but GCC calls the header's classes by guess and so needs them all.
list(TRANSFORM camera_sources PREPEND ${wl_xeyes_SOURCE_DIR}/src/)
add_library(xeyes_camera STATIC ${camera_sources} src/xeyes_version.cpp)
target_include_directories(xeyes_camera SYSTEM PUBLIC ${wl_xeyes_SOURCE_DIR}/include)
target_compile_definitions(xeyes_camera PRIVATE XEYES_COMMIT="${XEYES_COMMIT}")

# Runs the face networks, on the processor. Its own builds, by checksum.
set(ORT_VERSION 1.32.0)
if(APPLE AND CMAKE_SYSTEM_PROCESSOR STREQUAL "arm64")
  set(ort osx-arm64 8ddca23f532b9d4fbb279ba9b08dab6c0ac94fdc9aec2eb44a1db7049216c043)
elseif(UNIX AND CMAKE_SYSTEM_PROCESSOR STREQUAL "x86_64")
  set(ort linux-x64 bb169b7e374731730d2ae406fb39de7be4b315f413a9132efe896261c31bb503)
elseif(UNIX AND CMAKE_SYSTEM_PROCESSOR STREQUAL "aarch64")
  set(ort linux-aarch64 81a46251dd90da4122f4b9ceb4433f836fbc79ee1eddffca7c09033af81a1939)
else()
  message(FATAL_ERROR "no ONNX Runtime is set here for ${CMAKE_SYSTEM_NAME} on ${CMAKE_SYSTEM_PROCESSOR}")
endif()
list(GET ort 0 ort_system)
list(GET ort 1 ort_sha256)
FetchContent_Declare(
  onnxruntime
  URL https://github.com/microsoft/onnxruntime/releases/download/v${ORT_VERSION}/onnxruntime-${ort_system}-${ORT_VERSION}.tgz
  URL_HASH SHA256=${ort_sha256}
  SOURCE_SUBDIR include)
FetchContent_MakeAvailable(onnxruntime)
find_library(ONNXRUNTIME onnxruntime PATHS ${onnxruntime_SOURCE_DIR}/lib NO_DEFAULT_PATH REQUIRED)

add_library(kiosk STATIC src/answers.cpp src/feed.cpp src/judge.cpp src/keep.cpp src/looking.cpp src/model.cpp
            src/networks.cpp src/pictures.cpp src/recognize.cpp src/service.cpp src/settings.cpp src/storage.cpp src/unheard.cpp src/when.cpp)
find_package(Threads REQUIRED)
find_path(TURBOJPEG_INCLUDE turbojpeg.h REQUIRED)  # Fedora: turbojpeg-devel; macOS: brew install jpeg-turbo
find_library(TURBOJPEG turbojpeg REQUIRED)
target_link_libraries(kiosk PUBLIC Threads::Threads xeyes_camera PRIVATE ${TURBOJPEG} ${ONNXRUNTIME})
target_include_directories(kiosk SYSTEM PRIVATE ${TURBOJPEG_INCLUDE} ${onnxruntime_SOURCE_DIR}/include ${tomlplusplus_SOURCE_DIR}/include)
target_include_directories(kiosk PUBLIC include)
target_include_directories(kiosk SYSTEM PUBLIC ${nlohmann_json_SOURCE_DIR}/include)
target_compile_options(kiosk PRIVATE -Wall -Wextra -Wpedantic -Werror)

add_executable(kiosk-camera src/kiosk_camera.cpp)
target_link_libraries(kiosk-camera PRIVATE kiosk)
target_compile_options(kiosk-camera PRIVATE -Wall -Wextra -Wpedantic -Werror)

add_executable(kiosk-faces src/kiosk_faces.cpp)
target_link_libraries(kiosk-faces PRIVATE kiosk)
target_compile_options(kiosk-faces PRIVATE -Wall -Wextra -Wpedantic -Werror)

# With its own ONNX Runtime beside it, where nothing else finds it.
if(APPLE)
  set(beside @executable_path)
else()
  set(beside $ORIGIN)
endif()
set_target_properties(kiosk-camera kiosk-faces PROPERTIES INSTALL_RPATH "${beside}/../lib/wl-kiosk")
install(TARGETS kiosk-camera kiosk-faces RUNTIME DESTINATION bin)
install(DIRECTORY ${onnxruntime_SOURCE_DIR}/lib/ DESTINATION lib/wl-kiosk FILES_MATCHING PATTERN "libonnxruntime*.so*" PATTERN "libonnxruntime*.dylib" PATTERN "*.dSYM" EXCLUDE PATTERN "cmake" EXCLUDE
        PATTERN "pkgconfig" EXCLUDE)
install(FILES ${onnxruntime_SOURCE_DIR}/LICENSE ${onnxruntime_SOURCE_DIR}/ThirdPartyNotices.txt DESTINATION share/doc/wl-kiosk/onnxruntime)

# For the tests: the same questions to C++ as to the Python, the service on frames a test pushes,
# and the camera's thread on a simulated camera.
foreach(tool camera feed judge service)
  add_executable(${tool}-check src/${tool}_check.cpp)
  target_link_libraries(${tool}-check PRIVATE kiosk)
  target_compile_options(${tool}-check PRIVATE -Wall -Wextra -Wpedantic -Werror)
endforeach()
