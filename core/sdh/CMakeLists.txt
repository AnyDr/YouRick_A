cmake_minimum_required(VERSION 3.18)
project(yorik_sdh_core LANGUAGES CXX)

find_package(Python3 REQUIRED COMPONENTS Interpreter)
find_package(Threads REQUIRED)
get_filename_component(ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(REGISTRY "${ROOT}/contracts/data_registry.json")
set(GENERATED "${CMAKE_CURRENT_BINARY_DIR}/registry_generated.hpp")
add_custom_command(
    OUTPUT "${GENERATED}"
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/generate_registry.py"
            --registry "${REGISTRY}" --output "${GENERATED}"
    DEPENDS "${REGISTRY}" "${CMAKE_CURRENT_SOURCE_DIR}/generate_registry.py"
            "${ROOT}/web/backend/app/data_registry.py"
    VERBATIM)
add_library(yorik_sdh_core STATIC registry.cpp state.cpp "${GENERATED}")
target_compile_features(yorik_sdh_core PUBLIC cxx_std_17)
set_target_properties(yorik_sdh_core PROPERTIES CXX_EXTENSIONS OFF)
target_include_directories(yorik_sdh_core PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}"
                                               "${CMAKE_CURRENT_BINARY_DIR}")
target_link_libraries(yorik_sdh_core PUBLIC Threads::Threads)
# Core tests only; no service, socket, telemetry acquisition or hardware.
add_executable(sdh_core_tests "${ROOT}/tests/sdh_core_tests.cpp")
target_link_libraries(sdh_core_tests PRIVATE yorik_sdh_core)
set_target_properties(sdh_core_tests PROPERTIES CXX_EXTENSIONS OFF)
enable_testing()
add_test(NAME sdh_core COMMAND sdh_core_tests)
