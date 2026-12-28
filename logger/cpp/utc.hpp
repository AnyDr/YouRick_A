#pragma once
// Calendar time is optional metadata, never a control clock. All filesystem
// and kernel synchronization-state probes run before the owner loop or on
// the existing delivery worker, not in offer().
#include "outbox.hpp"
#include <fstream>
#include <sys/stat.h>
#include <sys/timex.h>

namespace yorik::logger {
constexpr std::uint64_t ns_per_second=1000000000ULL;
constexpr std::uint64_t utc_floor=1767225600ULL*ns_per_second; // 2026-01-01; reject reset RTC/epoch
constexpr std::uint64_t clock_tolerance=50000000ULL; // 50 ms: omit across an unqualified clock step
inline std::uint64_t realtime_now() noexcept {
    timespec t{};
    if(clock_gettime(CLOCK_REALTIME,&t)!=0||t.tv_sec<0||std::uint64_t(t.tv_sec)>INT64_MAX/ns_per_second) return 0;
    const auto value=std::uint64_t(t.tv_sec)*ns_per_second+std::uint64_t(t.tv_nsec);
    return value>=utc_floor&&value<=INT64_MAX?value:0;
}
inline std::uint64_t separation(std::uint64_t a,std::uint64_t b) noexcept { return a>b?a-b:b-a; }
// hctosys means the kernel successfully initialized system time from RTC.
// A plausible date alone (e.g. systemd saved-clock floor) is NOT evidence.
inline bool rtc_evidence(bool hctosys,std::uint64_t rtc_seconds,std::uint64_t realtime,
                         std::uint64_t saved_seconds) noexcept {
    return hctosys&&rtc_seconds>=utc_floor/ns_per_second&&saved_seconds>=utc_floor/ns_per_second&&
        rtc_seconds<=INT64_MAX/ns_per_second&&rtc_seconds+5>=saved_seconds&&
        realtime>=utc_floor&&separation(rtc_seconds,realtime/ns_per_second)<=5;
}
inline bool rtc_matches(std::uint64_t realtime) {
    unsigned hctosys=0;std::uint64_t rtc=0;struct stat saved{};
    std::ifstream h("/sys/class/rtc/rtc0/hctosys"),r("/sys/class/rtc/rtc0/since_epoch");
    if(!(h>>hctosys)||!(r>>rtc)||stat("/var/lib/systemd/timesync/clock",&saved)!=0||saved.st_mtim.tv_sec<0) return false;
    return rtc_evidence(hctosys==1,rtc,realtime,std::uint64_t(saved.st_mtim.tv_sec));
}
inline bool network_clock_evidence() noexcept {
    timex state{}; // query only; no clock changes or elevated privileges
    const int result=adjtimex(&state);
    if(result>=0&&result!=TIME_ERROR&&!(state.status&STA_UNSYNC)) return true;
    struct stat s{};
    return stat("/run/systemd/timesync/synchronized",&s)==0&&S_ISREG(s.st_mode);
}
// Pure helpers also exercise unsynchronized/stepped/old timestamp paths
// without changing either the test host clock or the robot clock.
inline std::uint64_t qualify_offset(std::uint64_t previous,std::uint64_t mono,std::uint64_t real,
                                    bool evidence) noexcept {
    if(!mono||real<utc_floor||real<=mono||real>INT64_MAX) return 0;
    const auto offset=real-mono;
    return evidence||(previous&&separation(previous,offset)<=clock_tolerance)?offset:0;
}
inline std::uint64_t event_utc(std::uint64_t reference,std::uint64_t observed,
                               std::uint64_t before,std::uint64_t real,std::uint64_t after) noexcept {
    if(!reference||!observed||!before||after<before||after-before>1000000||observed>after||
       after-observed>ns_per_second||real<utc_floor||real>INT64_MAX||real<=after) return 0;
    const auto midpoint=before+(after-before)/2;
    if(separation(real-midpoint,reference)>clock_tolerance) return 0;
    // Use the source's monotonic observation, NOT worker delivery time.
    const auto result=observed<=midpoint?real-(midpoint-observed):real+(observed-midpoint);
    return result>=utc_floor&&result<=INT64_MAX?result:0;
}
class UtcClock {
    std::atomic<std::uint64_t> reference_{0},valid_from_{0};
public:
    void refresh() noexcept {
        const auto before=observed_now(),real=realtime_now(),after=observed_now();
        if(!before||after<before||after-before>1000000){reference_.store(0);return;}
        bool evidence=network_clock_evidence();
        if(!evidence) try { evidence=rtc_matches(real); } catch(...) {} // metadata only
        const auto old=reference_.load();
        const auto next=qualify_offset(old,before+(after-before)/2,real,evidence);
        if(!old||!next||separation(old,next)>clock_tolerance){
            // Never project an observation made before this evidence/step
            // onto the newly established UTC offset.
            reference_.store(0);
            valid_from_.store(after);
        }
        reference_.store(next);
    }
    std::uint64_t capture(std::uint64_t observed) const noexcept {
        const auto reference=reference_.load();
        if(!reference||observed<valid_from_.load())return 0;
        const auto before=observed_now(),real=realtime_now(),after=observed_now();
        return reference_.load()==reference?event_utc(reference,observed,before,real,after):0;
    }
};
} // namespace yorik::logger
