#include "robomaster_can_controller/tx_scheduler.h"
#include <chrono>
#include <iostream>
#include <stdexcept>
using namespace robomaster_can_controller;
using namespace std::chrono_literals;
static void check(bool result, const char* message) {
    if (!result) throw std::runtime_error(message);
}
static Message enable() { return Message(0x201,0xc309,0,{0x40,0x3f,0x19,1}); }
static Message disable() { return Message(0x201,0xc309,0,{0x40,0x3f,0x19,0}); }
static Message wheel(uint16_t sequence, int16_t rpm) {
    Message m(0x201,0xc3c9,sequence,{0x40,0x3f,0x20,0,0,0,0,0,0,0,0});
    m.setValueInt16(3,rpm);
    return m;
}
static Message other() { return Message(0x201,0x0309,0,{0x40,0x48,4,0,9,0}); }
static TxPacket dispatch(TxScheduler& q, TxScheduler::Clock::time_point t, TxKind kind, bool hb=false) {
    auto decision=q.next(t,hb);
    check(decision.action==TxAction::Packet && decision.packet && decision.packet->kind==kind,
          "unexpected packet/order");
    auto result=*decision.packet; q.sent(result); return result;
}
int main() {
    try {
        auto t=TxScheduler::Clock::time_point{}+1s;
        TxScheduler q;
        check(q.submit(wheel(1,15),TxKind::Nonzero,t)==TxAdmission::Rejected,"motion before enable");
        check(q.submit(wheel(1,15),TxKind::Other,t)==TxAdmission::Rejected,"raw FIFO bypass");
        check(q.submit(wheel(1,15),TxKind::Stop,t)==TxAdmission::Rejected,"nonzero mislabeled stop");
        check(q.submit(wheel(1,0),TxKind::Nonzero,t)==TxAdmission::Rejected,"zero mislabeled nonzero");
        check(q.submit(enable(),TxKind::Enable,t)==TxAdmission::Accepted,"enable admission");
        check(q.submit(wheel(1,15),TxKind::Nonzero,t)==TxAdmission::Rejected,"enable not yet sent");
        dispatch(q,t,TxKind::Enable);
        check(q.submit(wheel(1,15),TxKind::Nonzero,t)==TxAdmission::Accepted,"motion admission");
        check(q.submit(wheel(2,30),TxKind::Nonzero,t+10ms)==TxAdmission::Replaced,"latest replace");
        check(q.next(t+10ms,true).action==TxAction::Heartbeat,"normal heartbeat priority");
        check(dispatch(q,t+10ms,TxKind::Nonzero).message.getSequence()==2,"stale speed replay");
        check(q.wakeBy(t+200ms)==t+110ms,"active deadline wake");
        check(q.submit(wheel(3,40),TxKind::Nonzero,t+90ms)==TxAdmission::Accepted,"new pending");
        check(q.submit(other(),TxKind::Other,t+90ms)==TxAdmission::Accepted,"other queue");
        check(q.submit(wheel(4,0),TxKind::Stop,t+91ms)==TxAdmission::Accepted,"stop admission");
        check(q.submit(disable(),TxKind::Disable,t+92ms)==TxAdmission::Accepted,"disable admission");
        check(q.submit(wheel(5,15),TxKind::Nonzero,t+93ms)==TxAdmission::Rejected,"motion after inhibit");
        check(q.protectivePending(),"shutdown sees queued protection");
        dispatch(q,t+93ms,TxKind::Stop,true);
        check(q.protectivePending(),"disable retained after STOP");
        dispatch(q,t+94ms,TxKind::Disable,true);
        check(!q.protectivePending(),"protective drain complete after both dispatches");
        check(q.next(t+120ms,true).action==TxAction::Heartbeat,"stop did not clear active deadline");
        check(q.next(t+120ms,false).action==TxAction::Idle,"old queue survived inhibit");
        check(q.submit(wheel(6,15),TxKind::Nonzero,t+121ms)==TxAdmission::Rejected,"automatic re-enable");
        q.submit(enable(),TxKind::Enable,t+122ms);
        dispatch(q,t+123ms,TxKind::Enable);
        q.submit(wheel(7,15),TxKind::Nonzero,t+124ms);
        dispatch(q,t+125ms,TxKind::Nonzero);
        // Renewing pending commands alone cannot hide an old applied command.
        q.submit(wheel(8,15),TxKind::Nonzero,t+223ms);
        check(q.next(t+224ms,true).action==TxAction::DeadlineFault,"heartbeat after expired active drive");
        check(q.submit(enable(),TxKind::Enable,t+225ms)==TxAdmission::Rejected,"fault revived");

        TxScheduler z; z.submit(enable(),TxKind::Enable,t); dispatch(z,t,TxKind::Enable);
        z.submit(wheel(1,15),TxKind::Nonzero,t); dispatch(z,t,TxKind::Nonzero);
        z.submit(wheel(2,0),TxKind::Zero,t+50ms); dispatch(z,t+50ms,TxKind::Zero);
        check(z.next(t+300ms,true).action==TxAction::Heartbeat,"zero incorrectly expires");
        z.submit(wheel(3,15),TxKind::Nonzero,t+400ms);
        check(z.next(t+500ms,false).action==TxAction::DeadlineFault,"expired unsent drive dispatched");
        TxScheduler e; e.submit(enable(),TxKind::Enable,t);
        check(e.next(t+100ms,false).action==TxAction::DeadlineFault,"expired enable dispatched");
        TxScheduler deadline;
        deadline.submit(enable(),TxKind::Enable,t); dispatch(deadline,t,TxKind::Enable);
        check(deadline.enableSent(),"enable dispatch evidence");
        check(deadline.submit(wheel(1,15),TxKind::Nonzero,t,t)==TxAdmission::Rejected,"expired source admitted");
        check(deadline.submit(wheel(2,15),TxKind::Nonzero,t,t+20ms)==TxAdmission::Accepted,"source deadline admission");
        check(dispatch(deadline,t+5ms,TxKind::Nonzero).deadline==t+20ms,"source deadline extended");
        check(deadline.next(t+20ms,true).action==TxAction::DeadlineFault,"source deadline failed");
        check(!deadline.enableSent(),"enable gate after expired source");
        TxScheduler arm_deadline;
        check(arm_deadline.submit(enable(),TxKind::Enable,t,t)==TxAdmission::Rejected,"expired arm admitted");
        check(arm_deadline.submit(enable(),TxKind::Enable,t,t+20ms)==TxAdmission::Accepted,"arm deadline admission");
        check(arm_deadline.next(t+20ms,false).action==TxAction::DeadlineFault,"expired arm dispatched");
        TxScheduler full;
        for (size_t i=0;i<TxScheduler::normal_limit;++i)
            check(full.submit(other(),TxKind::Other,t)==TxAdmission::Accepted,"normal capacity");
        check(full.submit(wheel(0,0),TxKind::Stop,t)==TxAdmission::Accepted,"full queue blocked STOP");
        dispatch(full,t,TxKind::Stop,true);
        check(full.next(t,false).action==TxAction::Idle,"STOP did not flush queue");
        for (size_t i=0;i<TxScheduler::normal_limit;++i) full.submit(other(),TxKind::Other,t);
        check(full.submit(other(),TxKind::Other,t)==TxAdmission::Overflow,"overflow not detected");
        check(full.next(t,true).action==TxAction::DeadlineFault,"overflow continued heartbeat");

        std::cout << "TX scheduler tests PASS (virtual clock, no hardware)\n";
        return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
