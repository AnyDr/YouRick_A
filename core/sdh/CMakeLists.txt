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
# In-memory regression target (independent of IPC).
add_executable(sdh_core_tests "${ROOT}/tests/sdh_core_tests.cpp")
target_link_libraries(sdh_core_tests PRIVATE yorik_sdh_core)
set_target_properties(sdh_core_tests PROPERTIES CXX_EXTENSIONS OFF)
enable_testing()
add_test(NAME sdh_core COMMAND sdh_core_tests)

option(YORIK_SDH_WITH_YCL "Build local SDH IPC and isolated probe" ON)
if(YORIK_SDH_WITH_YCL)
    find_package(Protobuf REQUIRED)
    if(NOT TARGET yorik_ycl_cpp)
        add_subdirectory("${ROOT}/libraries/ycl/cpp" "${CMAKE_CURRENT_BINARY_DIR}/ycl" EXCLUDE_FROM_ALL)
    endif()
    set(SDH_PROTO "${ROOT}/contracts/sdh/v1/sdh_state_v1.proto")
    set(YCL_PROTO "${ROOT}/contracts/ycl/v1/ycl_transport_v1.proto")
    add_custom_command(
        OUTPUT sdh_state_v1.pb.cc sdh_state_v1.pb.h
        COMMAND protobuf::protoc
            --proto_path=${ROOT}/contracts/sdh/v1
            --proto_path=${ROOT}/contracts/ycl/v1
            --cpp_out=${CMAKE_CURRENT_BINARY_DIR} "${SDH_PROTO}"
        DEPENDS "${SDH_PROTO}" "${YCL_PROTO}" protobuf::protoc
        VERBATIM)
    # Both producers and the SDH service use the same generated wire code.
    add_library(yorik_sdh_wire STATIC sdh_state_v1.pb.cc sdh_state_v1.pb.h)
    target_link_libraries(yorik_sdh_wire PUBLIC yorik_sdh_core yorik_ycl_cpp)
    set_target_properties(yorik_sdh_wire PROPERTIES CXX_EXTENSIONS OFF)
    add_dependencies(yorik_sdh_wire yorik_ycl_cpp)
    add_library(yorik_sdh_service STATIC service.cpp)
    target_link_libraries(yorik_sdh_service PUBLIC yorik_sdh_wire)
    set_target_properties(yorik_sdh_service PROPERTIES CXX_EXTENSIONS OFF)
    add_executable(yorik_sdh main.cpp)
    target_link_libraries(yorik_sdh PRIVATE yorik_sdh_service)
    set_target_properties(yorik_sdh PROPERTIES CXX_EXTENSIONS OFF)
    add_executable(sdh_ipc_probe "${ROOT}/tests/sdh_ipc_probe.cpp")
    target_link_libraries(sdh_ipc_probe PRIVATE yorik_sdh_service)
    set_target_properties(sdh_ipc_probe PROPERTIES CXX_EXTENSIONS OFF)
endif()
