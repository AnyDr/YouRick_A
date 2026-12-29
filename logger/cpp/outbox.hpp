#pragma once
// S01.C.2 TEST foundation: single producer / single consumer per source.
// offer() copies only fixed-size tokens, never allocates, waits or performs I/O.
#include <array>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <string_view>
#include <time.h>

namespace yorik::logger {
enum class Source { Sch, Ssm, RobotLogic, Motion, Web };
enum class Severity { Normal, Notice, Warning, Degraded, Critical };
enum class Phase { Observed, Admitted, Rejected, Applied, Completed, Failed, Uncertain, Raised, Resolved };
enum class Role { System, Inspector, Developer, Observer };

inline std::uint64_t observed_now() noexcept {
    timespec t{};
    if (clock_gettime(CLOCK_MONOTONIC, &t)!=0) return 0;
    return std::uint64_t(t.tv_sec)*1000000000ULL+std::uint64_t(t.tv_nsec);
}

struct EventView {
    std::uint64_t observed;
    Severity severity;
    Phase phase;
    Role role;
    std::string_view code, reason{}, request{}, operation{}, condition{};
    std::uint64_t utc=0; // 0 = unavailable; immutable after offer
};
class Sink {
public:
    virtual ~Sink() = default;
    virtual void offer(const EventView&) noexcept = 0;
};

template<std::size_t N> struct Token {
    std::array<char,N+1> bytes{};
    bool set(std::string_view s, bool code, bool required=false) noexcept {
        if (s.size()>N || (required&&s.empty())) return false;
        for(std::size_t i=0;i<s.size();++i) {
            const char c=s[i];
            const bool upper=c>='A'&&c<='Z', digit=c>='0'&&c<='9';
            if (code ? !(upper || (i>0&&(digit||c=='_')))
                     : !(upper||digit||(c>='a'&&c<='z')||c=='_'||c=='.'||c==':'||c=='-')) return false;
        }
        bytes.fill(0);
        if (!s.empty()) std::memcpy(bytes.data(),s.data(),s.size());
        return true;
    }
    std::string_view view() const noexcept { return bytes.data(); }
};

struct Event {
    std::uint64_t observed=0,utc=0;
    Severity severity=Severity::Notice;
    Phase phase=Phase::Observed;
    Role role=Role::System;
    Token<64> code,reason;
    Token<128> request,operation,condition;
    bool assign(const EventView& v) noexcept {
        if (!v.observed || v.observed>INT64_MAX || v.utc>INT64_MAX ||
            static_cast<unsigned>(v.severity)>static_cast<unsigned>(Severity::Critical) ||
            static_cast<unsigned>(v.phase)>static_cast<unsigned>(Phase::Resolved) ||
            static_cast<unsigned>(v.role)>static_cast<unsigned>(Role::Observer) ||
            ((v.phase==Phase::Raised||v.phase==Phase::Resolved)&&v.condition.empty())) return false;
        observed=v.observed; utc=v.utc; severity=v.severity; phase=v.phase; role=v.role;
        return code.set(v.code,true,true)&&reason.set(v.reason,true)&&
            request.set(v.request,false)&&operation.set(v.operation,false)&&condition.set(v.condition,false);
    }
};
static_assert(std::atomic<std::uint32_t>::is_always_lock_free);
static_assert(std::atomic<std::uint64_t>::is_always_lock_free);

template<std::size_t N> class Ring {
    static_assert(N&&!(N&(N-1)));
    std::array<Event,N> slots_{};
    std::atomic<std::uint32_t> head_{0},tail_{0};
public:
    bool push(const Event& e) noexcept {
        const auto h=head_.load(std::memory_order_relaxed);
        if (h-tail_.load(std::memory_order_acquire)>=N) return false;
        slots_[h&(N-1)]=e;
        head_.store(h+1,std::memory_order_release);
        return true;
    }
    bool pop(Event& e) noexcept {
        const auto t=tail_.load(std::memory_order_relaxed);
        if (t==head_.load(std::memory_order_acquire)) return false;
        e=slots_[t&(N-1)];
        tail_.store(t+1,std::memory_order_release);
        return true;
    }
};
struct Counts {
    std::uint64_t accepted, dropped, invalid, committed, refused, uncertain, abandoned;
};
class Outbox final : public Sink {
    struct Stats {
        std::atomic<std::uint64_t> accepted{0}, dropped{0}, invalid{0}, committed{0},
            refused{0}, uncertain{0}, abandoned{0};
        Counts snapshot() const noexcept {
            return {accepted.load(),dropped.load(),invalid.load(),committed.load(),
                    refused.load(),uncertain.load(),abandoned.load()};
        }
    };
    Ring<128> normal_;
    Ring<32> critical_;
    Stats counts_[2];
public:
    // Only the owner calls offer; only worker calls take/settle/error/abandon.
    void offer(const EventView& v) noexcept override {
        const bool critical=v.severity==Severity::Critical;
        auto& c=counts_[critical];
        Event e;
        if(!e.assign(v)) { ++c.invalid; return; }
        if(!(critical?critical_.push(e):normal_.push(e))) { ++c.dropped; return; }
        ++c.accepted;
    }
    bool take(bool critical, Event& e) noexcept { return critical?critical_.pop(e):normal_.pop(e); }
    void settle(bool critical,bool committed) noexcept {
        if(committed) ++counts_[critical].committed;
        else ++counts_[critical].refused;
    }
    void error(bool critical) noexcept { ++counts_[critical].uncertain; }
    void abandon(bool critical) noexcept { ++counts_[critical].abandoned; }
    Counts counts(bool critical) const noexcept { return counts_[critical].snapshot(); }
};
} // namespace yorik::logger
