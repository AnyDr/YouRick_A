# Reuse the same generated contract and native client in every source build.
function(yorik_add_logger_client)
    if(TARGET yorik_logger_client)
        return()
    endif()
    get_filename_component(LOGGER_ROOT "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../.." ABSOLUTE)
    find_package(Threads REQUIRED)
    find_package(Protobuf REQUIRED)
    find_package(OpenSSL REQUIRED COMPONENTS Crypto)
    set(LOGGER_GEN "${CMAKE_CURRENT_BINARY_DIR}/logger-wire")
    file(MAKE_DIRECTORY "${LOGGER_GEN}")
    set(LOGGER_PROTO "${LOGGER_ROOT}/contracts/logger/v1/logger_event_v1.proto")
    add_custom_command(OUTPUT "${LOGGER_GEN}/logger_event_v1.pb.cc" "${LOGGER_GEN}/logger_event_v1.pb.h"
      COMMAND protobuf::protoc --proto_path=${LOGGER_ROOT}/contracts/logger/v1
        --proto_path=${LOGGER_ROOT}/contracts/ycl/v1 --cpp_out=${LOGGER_GEN} "${LOGGER_PROTO}"
      DEPENDS "${LOGGER_PROTO}" "${LOGGER_ROOT}/contracts/ycl/v1/ycl_transport_v1.proto" protobuf::protoc VERBATIM)
    add_library(yorik_logger_client STATIC "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/client.cpp"
      "${LOGGER_GEN}/logger_event_v1.pb.cc" "${LOGGER_GEN}/logger_event_v1.pb.h")
    target_compile_features(yorik_logger_client PUBLIC cxx_std_17)
    target_include_directories(yorik_logger_client PUBLIC "${CMAKE_CURRENT_FUNCTION_LIST_DIR}" "${LOGGER_GEN}")
    target_link_libraries(yorik_logger_client PUBLIC yorik_ycl_cpp Threads::Threads OpenSSL::Crypto)
    add_dependencies(yorik_logger_client yorik_ycl_cpp)
    set_target_properties(yorik_logger_client PROPERTIES CXX_EXTENSIONS OFF)
endfunction()
