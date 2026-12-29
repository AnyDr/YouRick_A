cmake_minimum_required(VERSION 3.18)
project(yorik_sch_core LANGUAGES CXX)

find_package(Python3 REQUIRED COMPONENTS Interpreter)
find_package(Threads REQUIRED)
get_filename_component(ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
set(REGISTRY "${ROOT}/contracts/command_registry.json")
set(GENERATED "${CMAKE_CURRENT_BINARY_DIR}/registry_generated.hpp")
add_custom_command(
    OUTPUT "${GENERATED}"
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/generate_registry.py"
            --registry "${REGISTRY}" --output "${GENERATED}"
    DEPENDS "${REGISTRY}" "${CMAKE_CURRENT_SOURCE_DIR}/generate_registry.py"
            "${ROOT}/vision/capture_profiles.py" "${ROOT}/vision/provider.py"
    VERBATIM)
add_library(yorik_sch_core STATIC core.cpp ownership.cpp motion_bridge.cpp "${GENERATED}")
target_compile_features(yorik_sch_core PUBLIC cxx_std_17)
target_link_libraries(yorik_sch_core PUBLIC Threads::Threads)
set_target_properties(yorik_sch_core PROPERTIES CXX_EXTENSIONS OFF)
target_include_directories(yorik_sch_core PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(sch_core_tests "${ROOT}/tests/sch_core_tests.cpp")
target_link_libraries(sch_core_tests PRIVATE yorik_sch_core)
set_target_properties(sch_core_tests PROPERTIES CXX_EXTENSIONS OFF)
enable_testing()
add_test(NAME sch_core COMMAND sch_core_tests)
add_executable(sch_ownership_tests "${ROOT}/tests/sch_ownership_tests.cpp")
target_link_libraries(sch_ownership_tests PRIVATE yorik_sch_core)
set_target_properties(sch_ownership_tests PROPERTIES CXX_EXTENSIONS OFF)
add_test(NAME sch_ownership COMMAND sch_ownership_tests)
add_executable(sch_motion_lane_tests "${ROOT}/tests/sch_motion_lane_tests.cpp")
target_link_libraries(sch_motion_lane_tests PRIVATE yorik_sch_core)
set_target_properties(sch_motion_lane_tests PROPERTIES CXX_EXTENSIONS OFF)
add_test(NAME sch_motion_lane COMMAND sch_motion_lane_tests)
add_executable(sch_motion_bridge_tests "${ROOT}/tests/sch_motion_bridge_tests.cpp")
target_link_libraries(sch_motion_bridge_tests PRIVATE yorik_sch_core)
set_target_properties(sch_motion_bridge_tests PROPERTIES CXX_EXTENSIONS OFF)
add_test(NAME sch_motion_bridge COMMAND sch_motion_bridge_tests)
add_executable(sch_motion_owner_tests "${ROOT}/tests/sch_motion_owner_tests.cpp")
target_link_libraries(sch_motion_owner_tests PRIVATE yorik_sch_core)
set_target_properties(sch_motion_owner_tests PROPERTIES CXX_EXTENSIONS OFF)
add_test(NAME sch_motion_owner COMMAND sch_motion_owner_tests)

option(YORIK_SCH_WITH_YCL "Build local SCH IPC and isolated TEST probe" ON)
if(YORIK_SCH_WITH_YCL)
    find_package(Protobuf REQUIRED)
    add_subdirectory("${ROOT}/libraries/ycl/cpp" "${CMAKE_CURRENT_BINARY_DIR}/ycl" EXCLUDE_FROM_ALL)
    set(SCH_PROTO "${ROOT}/contracts/sch/v1/sch_command_v1.proto")
    set(YCL_PROTO "${ROOT}/contracts/ycl/v1/ycl_transport_v1.proto")
    add_custom_command(
        OUTPUT sch_command_v1.pb.cc sch_command_v1.pb.h
        COMMAND protobuf::protoc
            --proto_path=${ROOT}/contracts/sch/v1
            --proto_path=${ROOT}/contracts/ycl/v1
            --cpp_out=${CMAKE_CURRENT_BINARY_DIR} "${SCH_PROTO}"
        DEPENDS "${SCH_PROTO}" "${YCL_PROTO}" protobuf::protoc
        VERBATIM)
    add_library(yorik_sch_service STATIC service.cpp "${ROOT}/core/system_monitor/network_profile.cpp" sch_command_v1.pb.cc sch_command_v1.pb.h)
    target_include_directories(yorik_sch_service PRIVATE "${ROOT}/core/system_monitor" "${ROOT}/core/sdh")
    target_link_libraries(yorik_sch_service PUBLIC yorik_sch_core yorik_ycl_cpp)
    add_dependencies(yorik_sch_service yorik_ycl_cpp)
    set_target_properties(yorik_sch_service PROPERTIES CXX_EXTENSIONS OFF)
    add_executable(yorik_sch main.cpp)
    include("${ROOT}/logger/cpp/client.cmake")
    yorik_add_logger_client()
    target_link_libraries(yorik_sch PRIVATE yorik_sch_service yorik_logger_client)
    set_target_properties(yorik_sch PROPERTIES CXX_EXTENSIONS OFF)
    add_executable(sch_ipc_probe "${ROOT}/tests/sch_ipc_probe.cpp")
    target_link_libraries(sch_ipc_probe PRIVATE yorik_sch_service)
    set_target_properties(sch_ipc_probe PROPERTIES CXX_EXTENSIONS OFF)
    add_executable(sch_ownership_probe "${ROOT}/tests/sch_ownership_probe.cpp")
    target_link_libraries(sch_ownership_probe PRIVATE yorik_sch_service)
    set_target_properties(sch_ownership_probe PROPERTIES CXX_EXTENSIONS OFF)
endif()
