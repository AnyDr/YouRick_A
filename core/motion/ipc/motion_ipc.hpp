#pragma once
#include "../motion_executor.hpp"
#include "protocol.hpp"
#include "motion_command_v1.pb.h"

namespace yorik::motion {
enum class EndpointMode { Control, TelemetryOnly };
// Pure message handler invoked only after the dedicated YCL capability has
// delivered a request. Also testable without a device or socket.
class MotionWire {
public:
    MotionWire(MotionExecutor&,std::string sch_instance,std::string motion_instance,
               EndpointMode mode=EndpointMode::Control);
    v1::Reply respond(const v1::Request&);
private:
    MotionExecutor& executor_;
    const std::string sch_instance_,motion_instance_;
    const EndpointMode mode_;
};
// Construct/use/destroy on the Motion owner thread. The actual supervisor
// supplies the dedicated SCH-only Linux group plus pinned boot instances.
// No default launcher or physical authority is installed by this slice.
class MotionEndpoint {
public:
    MotionEndpoint(MotionExecutor&,const std::filesystem::path&,ycl::SharedAccess,
                   std::string sch_instance,std::string motion_instance,
                   EndpointMode mode=EndpointMode::Control);
    void step();
    void close();
private:
    MotionExecutor& executor_;
    MotionWire wire_;
    ycl::LocalRouter router_;
};
// Bounded RPC; caller must NOT run blocking exchanges on the SCH owner loop.
// A future isolated dispatch bridge owns this client. No automatic retry.
class MotionRpcClient {
public:
    MotionRpcClient(const std::filesystem::path&,ycl::SharedAccess,std::string sch_instance,
                    std::string motion_instance);
    v1::Reply exchange(v1::Request request,int timeout_ms=20);
private:
    const std::string sch_instance_,motion_instance_;
    ycl::LocalDealer dealer_;
};
}
