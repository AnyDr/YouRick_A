cmake_minimum_required(VERSION 3.18)
project(yorik_ycl_cpp LANGUAGES CXX)

find_package(Protobuf REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(ZMQ REQUIRED IMPORTED_TARGET libzmq)
find_package(Threads REQUIRED)

# Same source schema as the existing Python runtime; outputs stay in build/.
set(PROTO "${CMAKE_CURRENT_SOURCE_DIR}/../../../contracts/ycl/v1/ycl_transport_v1.proto")
protobuf_generate_cpp(PROTO_SOURCES PROTO_HEADERS "${PROTO}")
add_library(yorik_ycl_cpp STATIC transport.cpp protocol.cpp ${PROTO_SOURCES} ${PROTO_HEADERS})
target_compile_features(yorik_ycl_cpp PUBLIC cxx_std_17)
set_target_properties(yorik_ycl_cpp PROPERTIES CXX_EXTENSIONS OFF)
target_include_directories(yorik_ycl_cpp PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}" "${CMAKE_CURRENT_BINARY_DIR}")
target_link_libraries(yorik_ycl_cpp PUBLIC protobuf::libprotobuf PkgConfig::ZMQ Threads::Threads)

# Isolated test tool, not a production service or hardware executor.
add_executable(ycl_cpp_probe ../../../tests/ycl_cpp_probe.cpp)
target_link_libraries(ycl_cpp_probe PRIVATE yorik_ycl_cpp)
set_target_properties(ycl_cpp_probe PROPERTIES CXX_EXTENSIONS OFF)
