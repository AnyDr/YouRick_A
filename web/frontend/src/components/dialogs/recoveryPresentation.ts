import type { SessionSnapshot } from "../../services/previewSession";
import type { LinkSnapshot } from "../../services/stateConnection";

type SyncFailure = Readonly<{stage:string;kind:string}>;
export type RecoveryView = Readonly<{
  destination:"STARTUP"|"WORK"|"RECOVERY";
  heading:string; detail:string; retryAvailable:boolean; initialNotice:boolean;
  elapsedMs:number; diagnostic:string|null;
}>;

// Presentation only. Retry eligibility and exhaustion are authoritative owner
// projections; elapsed time never starts or extends a connection attempt.
export function recoveryView(session:SessionSnapshot,link:LinkSnapshot,syncFailure:SyncFailure|null,entered:boolean):RecoveryView {
  const revoked=session.logoutRequested||session.state==="AUTH_REQUIRED";
  const destination=revoked?"STARTUP":session.workAllowed?"WORK":entered?"RECOVERY":"STARTUP";
  const elapsedMs=Math.max(session.outageMs,link.outageMs);
  const initialNotice=!entered&&!revoked&&(session.initialExhausted||
    (link.mode==="INITIAL"&&link.status==="RETRY_REQUIRED"));
  const diagnostic=syncFailure?syncFailure.stage+" · "+syncFailure.kind:
    link.failure?"STATE · "+link.failure:session.state==="UNAVAILABLE"?"HTTPS · SESSION UNAVAILABLE":null;
  const common={destination,elapsedMs,initialNotice,retryAvailable:!revoked&&session.retryAvailable,diagnostic} as const;
  if(session.logoutRequested)return {...common,heading:"LOGOUT NOT CONFIRMED",detail:"Working screens locked · Retry logout when reachable"};
  if(session.state==="AUTH_REQUIRED")return {...common,heading:"AUTHENTICATION REQUIRED",detail:"Backend reachable · Login to continue"};
  if(session.workAllowed)return {...common,heading:"SESSION SYNCHRONIZED",detail:"Preview only · Robot state unknown · No control"};
  if(initialNotice)return {...common,heading:"CONNECTION FAILED",detail:"Check robot power and Wi-Fi"};
  if(!session.confirmedAccess&&(session.state==="AUTHENTICATED"||session.state==="LOCAL_PREVIEW"))
    return {...common,heading:"DATA ACCESS DENIED",detail:"Retry connection or logout"};
  if(syncFailure&&session.retryAvailable)return {...common,heading:"SYNCHRONIZATION FAILED",detail:"Retry read-only synchronization"};
  if(session.state==="UNAVAILABLE"||session.state==="CHECKING"||link.status==="CONNECTING"||link.status==="RECONNECTING"){
    if(entered)return {...common,heading:"CONNECTION LOST",detail:"Move closer or restore line of sight. Reconnecting…"};
    return elapsedMs<10000?{...common,heading:"SEARCHING FOR YORIK-A",detail:"Checking connection…"}:
      {...common,heading:"ROBOT UNAVAILABLE · RETRYING",detail:"Retrying connection…"};
  }
  return {...common,heading:"SYNCHRONIZING",detail:"Checking session and read-only State…"};
}
