cmake_minimum_required(VERSION 3.18)
project(yorik_system_monitor LANGUAGES CXX)

find_package(Threads REQUIRED)
get_filename_component(ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
add_subdirectory("${ROOT}/core/sdh" "${CMAKE_CURRENT_BINARY_DIR}/sdh" EXCLUDE_FROM_ALL)
add_library(yorik_system_monitor_core STATIC monitor.cpp)
target_link_libraries(yorik_system_monitor_core PUBLIC yorik_sdh_core)
target_include_directories(yorik_system_monitor_core PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
set_target_properties(yorik_system_monitor_core PROPERTIES CXX_EXTENSIONS OFF)

enable_testing()
add_executable(system_monitor_tests "${ROOT}/tests/system_monitor_tests.cpp")
target_link_libraries(system_monitor_tests PRIVATE yorik_system_monitor_core)
set_target_properties(system_monitor_tests PROPERTIES CXX_EXTENSIONS OFF)
add_test(NAME system_monitor COMMAND system_monitor_tests)

if(YORIK_SDH_WITH_YCL)
    # Independent producer, no StateStore/Service instance or Web runtime.
    add_executable(yorik_system_monitor main.cpp)
    target_link_libraries(yorik_system_monitor PRIVATE yorik_system_monitor_core yorik_sdh_wire)
    set_target_properties(yorik_system_monitor PROPERTIES CXX_EXTENSIONS OFF)
    # Root-owned status view, published only by the existing Monitor process.
    # Link the same qualified parser used by the isolated parity executable.
    add_library(yorik_network_profile STATIC network_profile.cpp)
    target_link_libraries(yorik_network_profile PUBLIC yorik_sdh_wire)
    target_include_directories(yorik_network_profile PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
    set_target_properties(yorik_network_profile PROPERTIES CXX_EXTENSIONS OFF)
    target_link_libraries(yorik_system_monitor PRIVATE yorik_network_profile)
    add_executable(network_profile_tests "${ROOT}/tests/network_profile_tests.cpp")
    target_link_libraries(network_profile_tests PRIVATE yorik_network_profile)
    set_target_properties(network_profile_tests PROPERTIES CXX_EXTENSIONS OFF)
    add_test(NAME network_profile COMMAND network_profile_tests)
    # Only the disposable isolated acceptance launcher owns the SDH service.
    add_executable(sdh_system_probe "${ROOT}/tests/sdh_system_probe.cpp")
    target_link_libraries(sdh_system_probe PRIVATE yorik_system_monitor_core yorik_sdh_service)
    set_target_properties(sdh_system_probe PROPERTIES CXX_EXTENSIONS OFF)
endif()
