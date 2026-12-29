#include "motion_ipc.hpp"
#include "sdh_motion_port.hpp"
#include "local_identity.hpp"
#include "../log_events.hpp"
#include "../../../logger/cpp/client.hpp"
#include <csignal>
#include <iostream>
#include <string_view>
#include <unistd.h>

namespace {
volatile std::sig_atomic_t running=1;
void stop(int){running=0;}
}
int main(int argc,char** argv) {
    using namespace yorik;
    try {
        // Both capabilities are selected by the root supervisor before launch.
        // Control-capable does not mean armed or physically ready.
        const bool control=argc==14 && std::string_view(argv[1])=="--control-capable";
        if(argc!=14 || (!control && std::string_view(argv[1])!="--telemetry-only") ||
            getuid()==0 || getgid()==0 || getuid()!=geteuid() || getgid()!=getegid())
            throw std::invalid_argument("Usage: yorik_motion (--telemetry-only|--control-capable) MOTION_SOCKET SCH_GID SCH_INSTANCE MOTION_INSTANCE SDH_WRITER SDH_UID SDH_GID SDH_GENERATION BATTERY_EPOCH VELOCITY_EPOCH IMU_EPOCH DIAGNOSTICS_EPOCH (nonroot)");
        const auto sch_gid=sdh::local_identity(argv[3]),sdh_uid=sdh::local_identity(argv[7]),sdh_gid=sdh::local_identity(argv[8]);
        if(sch_gid==sdh_gid || sch_gid==getgid() || sdh_uid==getuid() ||
            std::string_view(argv[4])==argv[5])
            throw std::invalid_argument("Motion requires distinct command and SDH capabilities");
        if(std::signal(SIGINT,stop)==SIG_ERR || std::signal(SIGTERM,stop)==SIG_ERR)
            throw std::runtime_error("MOTION_SIGNAL_SETUP");
        auto event_sink=logger::make_live_client(logger::Source::Motion,argv[5]);
        motion::MotionEvents events(event_sink.get(),control);
        motion::MotionService service(control?motion::MotionMode::Latched:motion::MotionMode::TelemetryOnly);
        motion::MotionExecutor executor(service);
        // Validate and bind before touching CAN. Both generated instances are
        // pinned, provided by the trusted supervisor, not selected by Web.
        motion::MotionEndpoint endpoint(executor,argv[2],{geteuid(),sch_gid},argv[4],argv[5],
                                        control?motion::EndpointMode::Control:motion::EndpointMode::TelemetryOnly);
        auto factory=motion::make_sdh_motion_port({argv[6],{sdh_uid,sdh_gid},argv[9],{argv[10],argv[11],argv[12],argv[13]}});
        motion::TelemetryPump telemetry(std::move(factory));
        if(!service.start(motion::Clock::now())) throw std::runtime_error("MOTION_START_FAILED");
        std::cout<<"MOTION_TELEMETRY_STARTED (not ready or armed) "<<(control?"CONTROL":"TELEMETRY_ONLY")<<"\n"<<std::flush;
        while(running && !telemetry.failed()) {
            endpoint.step();
            const auto s=service.status();
            if(event_sink) events.observe(s,logger::observed_now());
            telemetry.offer(motion::project_telemetry(s,motion::Clock::now()));
        }
        endpoint.close();service.close();telemetry.close();
        if(telemetry.failed()) throw std::runtime_error("MOTION_SDH_PUBLICATION_FAILED");
        std::cout<<"MOTION_TELEMETRY_CLOSED (stop not confirmed by shutdown)\n";
        return 0;
    } catch(const std::exception& e) {
        std::cerr<<"MOTION_TELEMETRY_FAILED: "<<e.what()<<'\n';return 1;
    }
}
