#pragma once
#include "core.hpp"
#include "network_profile.hpp"
#include <algorithm>
#include <cerrno>
#include <filesystem>
#include <fstream>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;
namespace yorik::sch {
// The root worker owns the transaction, deadline, confirmation and rollback.
// SCH only grants one fixed systemd start; never retries or waits for Web.
class NetworkMaintenance {
public:
    explicit NetworkMaintenance(std::filesystem::path marker):marker_(std::move(marker)) {}
    struct View { std::string phase, revision; };
    static View view() {
        const auto s=system_monitor::read_network_profile();
        if(s.validity!=sdh::Validity::Valid) return {};
        const auto& obj=std::get<sdh::Value::Object>(s.value.data);
        return {std::get<std::string>(obj.at("phase").data),
                std::get<std::string>(obj.at("status_revision").data)};
    }
    static bool uuid(const std::string& id) {
        if(id.size()!=36) return false;
        for(std::size_t i=0;i<id.size();++i) {
            const char c=id[i];
            if(i==8||i==13||i==18||i==23) { if(c!='-') return false; }
            else if(!((c>='0'&&c<='9')||(c>='a'&&c<='f'))) return false;
        }
        return true;
    }
    void reap() {
        if(child_<=0) return;
        int status=0;
        const auto r=::waitpid(child_,&status,WNOHANG);
        if(r==child_||(r<0&&errno==ECHILD)) child_=-1;
    }
    // A changed root revision in a settled state is the only automatic release.
    // Marker survives SCH/Web restart under the existing private tmpfiles path.
    bool fenced() {
        const auto v=view(); const auto m=marker();
        if(m) {
            if(!m->empty()&&!v.revision.empty()&&v.revision!=*m&&(v.phase=="STABLE"||v.phase=="RECOVERY")&&child_<=0) {
                std::error_code ec; std::filesystem::remove(marker_,ec);
                if(ec) return true;
            } else return true;
        }
        return v.phase=="PENDING"||v.phase=="TRANSITION";
    }
    std::string start(bool confirm,const std::string& value,const std::string& revision,
                      const std::string& request,Ns deadline,Ns now) {
        reap();
        for(auto it=seen_.begin();it!=seen_.end();) {
            if(it->second<=now) it=seen_.erase(it); else ++it;
        }
        if(seen_.count(request)) return "NETWORK_OUTCOME_UNKNOWN";
        if(seen_.size()>=ledger_capacity||child_>0) return "NETWORK_BUSY";
        const auto v=view();
        if(v.revision.empty()||v.revision!=revision) return "NETWORK_STATUS_CHANGED";
        if(confirm ? (v.phase!="PENDING"||!uuid(value)) :
           ((v.phase!="STABLE"&&v.phase!="RECOVERY")||
            (value!="development"&&value!="standalone"&&value!="office")))
            return "NETWORK_PHASE_OR_TARGET";
        if(const auto prior=marker(); prior&&(prior->empty()||*prior==revision)) return "NETWORK_BUSY";
        if(!mark(revision)) return "NETWORK_FENCE_FAILED";
        seen_.emplace(request,deadline);
        std::string unit="yorik-network-"+std::string(confirm?"confirm@":"switch@")+value+".service";
        char exe[]="/usr/bin/systemctl", noask[]="--no-ask-password", async[]="--no-block", start[]="start";
        char* argv[]={exe,noask,async,start,unit.data(),nullptr};
        if(::posix_spawn(&child_,exe,nullptr,nullptr,argv,environ)!=0) {
            child_=-1;
            // No dispatch occurred; root phase itself still guards pending.
            std::error_code ec; std::filesystem::remove(marker_,ec);
            return "NETWORK_NOT_STARTED";
        }
        return "NETWORK_ACCEPTED";
    }
private:
    std::optional<std::string> marker() const {
        std::error_code ec;
        if(!std::filesystem::exists(marker_,ec)) return ec?std::optional<std::string>(""):std::nullopt;
        std::ifstream in(marker_);
        std::string value;
        if(!(in>>value)||value.size()>256) return std::string{};
        return value;
    }
    bool mark(const std::string& revision) {
        const auto tmp=marker_.string()+".new";
        std::ofstream out(tmp,std::ios::trunc);
        if(!(out<<revision<<'\n')) return false;
        out.close(); if(!out) return false;
        std::error_code ec; std::filesystem::rename(tmp,marker_,ec);
        return !ec;
    }
    std::filesystem::path marker_;
    pid_t child_=-1;
    std::map<std::string,Ns> seen_;
};
}
