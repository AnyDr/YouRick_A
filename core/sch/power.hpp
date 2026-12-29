#pragma once
#include "core.hpp"
#include <cerrno>
#include <csignal>
#include <filesystem>
#include <fcntl.h>
#include <spawn.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;
namespace yorik::sch {
// Give the existing Motion STOP observation window a bounded opportunity.
// Loss of evidence is not an OS power veto and is never reported as standstill.
inline bool power_motion_wait_complete(Ns admitted, Ns now, bool evidence) noexcept {
    constexpr Ns grace=2000000000ULL;
    return now>=admitted && (evidence || now-admitted>=grace);
}
// Fixed, noninteractive login1 call. Never shell out, wait in the arbitration
// loop, retry an uncertain request, or accept a caller-supplied executable.
class PowerExecutor {
public:
    explicit PowerExecutor(std::filesystem::path marker):marker_(std::move(marker)) {}
    bool fenced() const {
        struct stat st{};
        return ::lstat(marker_.c_str(), &st)==0 || errno!=ENOENT;
    }
    bool mark() const {
        const int fd=::open(marker_.c_str(),O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
        if(fd<0) return false;
        return ::close(fd)==0;
    }
    bool start(PowerAction action) {
        if(pid_>0 || !fenced()) return false;
        const char* method=action==PowerAction::Shutdown?"PowerOff":"Reboot";
        const char* args[]={"/usr/bin/busctl","--system","--timeout=5s","call",
            "org.freedesktop.login1","/org/freedesktop/login1","org.freedesktop.login1.Manager",
            method,"b","false",nullptr};
        pid_t child=-1;
        if(::posix_spawn(&child,args[0],nullptr,nullptr,const_cast<char* const*>(args),environ)!=0)
            return false;
        pid_=child;
        return true;
    }
    // nullopt means pending; false is NOT evidence that the OS did nothing.
    std::optional<bool> poll() {
        if(pid_<=0) return false;
        int status=0;
        const auto result=::waitpid(pid_,&status,WNOHANG);
        if(result==0 || (result<0 && errno==EINTR)) return std::nullopt;
        pid_=-1;
        return result>0 && WIFEXITED(status) && WEXITSTATUS(status)==0;
    }
    void cancel_wait() const { if(pid_>0) ::kill(pid_,SIGTERM); }
private:
    std::filesystem::path marker_;
    pid_t pid_=-1;
};
}
