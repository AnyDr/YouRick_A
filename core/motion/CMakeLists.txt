cmake_minimum_required(VERSION 3.16)
project(yorik_motion LANGUAGES CXX)
include(CTest)
if(NOT TARGET robomaster_can_controller)
    add_subdirectory("../../libraries/robomaster_can_controller" vendor)
endif()
add_library(yorik_motion_core STATIC kinematics.cpp feedback.cpp dji_adapter.cpp motion_service.cpp motion_executor.cpp)
target_include_directories(yorik_motion_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(yorik_motion_core PUBLIC cxx_std_17)
target_link_libraries(yorik_motion_core PUBLIC robomaster_can_controller)
if(BUILD_TESTING)
    add_executable(yorik_motion_tests tests/motion_tests.cpp)
    target_link_libraries(yorik_motion_tests PRIVATE yorik_motion_core)
    add_test(NAME yorik_motion_tests COMMAND yorik_motion_tests)
    add_executable(yorik_service_tests tests/service_tests.cpp)
    target_link_libraries(yorik_service_tests PRIVATE yorik_motion_core)
    add_test(NAME yorik_service_tests COMMAND yorik_service_tests)
endif()

# Explicit manual raised-wheel qualification; excluded from normal build/CTest.
add_executable(yorik_motion_bench EXCLUDE_FROM_ALL tests/bench_smoke.cpp)
target_link_libraries(yorik_motion_bench PRIVATE yorik_motion_core)

# Private Motion YCL contract, not part of the default offline core build.
option(YORIK_MOTION_WITH_YCL "Build private Motion IPC source candidate" OFF)
if(YORIK_MOTION_WITH_YCL)
    find_package(Protobuf REQUIRED)
    if(NOT TARGET yorik_ycl_cpp)
        add_subdirectory("../../libraries/ycl/cpp" ycl EXCLUDE_FROM_ALL)
    endif()
    get_filename_component(ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)
    set(MOTION_PROTO "${ROOT}/contracts/motion/v1/motion_command_v1.proto")
    set(YCL_PROTO "${ROOT}/contracts/ycl/v1/ycl_transport_v1.proto")
    add_custom_command(
        OUTPUT motion_command_v1.pb.cc motion_command_v1.pb.h
        COMMAND protobuf::protoc
            --proto_path=${ROOT}/contracts/motion/v1
            --proto_path=${ROOT}/contracts/ycl/v1
            --cpp_out=${CMAKE_CURRENT_BINARY_DIR} "${MOTION_PROTO}"
        DEPENDS "${MOTION_PROTO}" "${YCL_PROTO}" protobuf::protoc
        VERBATIM)
    add_library(yorik_motion_ipc STATIC ipc/motion_ipc.cpp ipc/sch_motion_port.cpp motion_command_v1.pb.cc motion_command_v1.pb.h)
    target_include_directories(yorik_motion_ipc PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/ipc" "${CMAKE_CURRENT_BINARY_DIR}")
    target_link_libraries(yorik_motion_ipc PUBLIC yorik_motion_core yorik_ycl_cpp)
    add_dependencies(yorik_motion_ipc yorik_ycl_cpp)
    if(BUILD_TESTING)
        add_executable(yorik_motion_wire_tests tests/wire_tests.cpp)
        target_link_libraries(yorik_motion_wire_tests PRIVATE yorik_motion_ipc)
        add_test(NAME yorik_motion_wire_tests COMMAND yorik_motion_wire_tests)
        find_package(Threads REQUIRED)
        add_executable(yorik_motion_bridge_wire_tests tests/bridge_wire_tests.cpp ../sch/motion_bridge.cpp)
        target_link_libraries(yorik_motion_bridge_wire_tests PRIVATE yorik_motion_ipc Threads::Threads)
        add_test(NAME yorik_motion_bridge_wire_tests COMMAND yorik_motion_bridge_wire_tests)
        set_tests_properties(yorik_motion_bridge_wire_tests PROPERTIES SKIP_RETURN_CODE 77)
    endif()
endif()
