# YCL — YORIK Communication Library

## Current operational checkpoint — 28 December 2026

Native C++/Python YCL local IPC and shared Linux endpoint/reconciliation, SDH State PUB/SUB and current logical Core integration accepted in documented scope. Target YCL regression 60/60 and seven interop checks per runtime at `11d775c`; reviewed operational Core source `2cc1be7` (Registry 10 / Command 7). Preserve bounded transport, ownership, generation/correlation and no replay. TD-08 performance hypotheses and new interface contracts reviewed only when relevant; no YCL changes required for S01.A. [Canonical audit](../../docs/Build_Development/EngineeringAudit.md).

Earlier sections are historical evidence, not outstanding development steps.

## 26 December 2026 · R02.A — C++17 local IPC (target acceptance PASS)

**Owner target acceptance:** source baseline `49f8a77`. Native C++ build and actual bidirectional C++/Python acceptance succeeded on Raspberry Pi 5. Supplied Web venv output: six checks PASS (reverse directions, correlation fence, timeout/no retry, stale endpoint refusal, multipart limit), `YCL_CPP_PYTHON_PASS`, `hardware_used:false`; existing YCL regression **57/57 PASS** in 1.063 s; `yorik-web.service` active. Owner confirmed the full prior `set -e` build/test block ran successfully, including system Python first; raw system-Python output and compiler log were not pasted. Reported C++ toolchain preflight g++ meta package 4:14.2.0-1 and protoc package 3.21.12-11+deb13u1; apt simulation for CMake/libzmq/Protobuf development packages proposed 19 additions, zero upgrades/deletions. These are preflight/simulation versions, not independently captured post-install versions. R02.A accepted in isolated local IPC scope only. No SCH, SDH, operational identity or hardware dispatch qualification. Next R02.B, separate detailed SDH contract/implementation approval.

Owner approved strict adherence to §19 and the [audit remediation sequence](https://github.com/AnyDr/YouRick_A/blob/a3c42ec2d50b3c9fcd66b2ed9be5b7b86ac83583/docs/Build_Development/05_Vision/RemediationPlan.md). The [C++17 library](cpp/CMakeLists.txt) adds native local ROUTER/DEALER and HEALTH helpers using the existing `ycl_transport_v1.proto` and libzmq C API. No new middleware, wire schema, Python behavior, production service, device command or authentication is introduced. One owner thread per endpoint; private 0700 directory, compatible 0600 advisory lock, no stale socket takeover, 64 KiB frame bound, HWM 4, local CLOCK_MONOTONIC deadlines ≤5 s, bounded multipart discard, explicit socket retirement on uncertain exchange; no automatic retry. Explicit close reports filesystem cleanup failure. C++ endpoint recovery uses the already implemented Python reconciliation procedure if needed; no automated cleanup added. Same-UID cooperative local scope only; operational service identities/ACL and command authority remain separate future requirements. Native C++ bulk endpoints and remote clock domains are outside R02.A.

Build out of tree with C++17, CMake, pkg-config, libzmq development headers/library, Protobuf development headers/library and protoc (compatible with the existing schema). Generated C++/Python artifacts are not tracked. [Probe](../../tests/ycl_cpp_probe.cpp) and [target acceptance](../../tests/accept_ycl_cpp_runtime.py) exercise bidirectional real native/Python exchanges, request/header errors, stale generation, malformed and oversized multipart count, duplicate ownership, stale socket refusal, correlation mismatch, bounded timeout, retirement/no replay, and endpoint cleanup. Run acceptance and existing YCL tests in system Python and Web venv. The probe is not a service, executes no device commands, and uses temporary private paths only.

Pre-target executor verification (historical): g++ 14.2 available; CMake, protoc, libzmq and Protobuf development headers, pyzmq and Python Protobuf unavailable. Public transport header C++17 syntax and Python acceptance AST syntax checks PASS only; full build and runtime checks were deferred to Pi and subsequently accepted by the owner above. R02.B requires separate detailed implementation approval. No change to existing Web deployment.

## D.1.2 — minimal local IPC, 25 December 2026

Owner approved the permanent local transport slice following D.1.1 Pi
cross-runtime compatibility PASS. See chapters 19 and 21 and
[Vision handover](../../vision/Developing.md). No camera/device, command
registry, authorization, safety, arbitration, Web API or systemd code here.
This is a Python transport client/server, not a separate service.

### Contract and bounds

- [Proto3 contract](../../contracts/ycl/v1/ycl_transport_v1.proto) defines
  reusable request/reply headers, version 1, typed liveness-only messages and
  explicit result codes. Source instance, transport correlation and worker
  generation are UUID4 strings; they do not prove identity/authority.
  Monotonic deadline is local to the same Linux boot, maximum 5 s; not a
  physical capture timeout. Long service operations will need separate
  admission/result semantics; no capture payload in this block.
- Build generated Python module into a configured private build/import
  directory using system protoc; schema is authoritative. Do not check
  generated files into Git or generate them during a service request.
  Service deployment/import path agreed in D.1.3. Service-specific typed
  contracts can reuse headers, without changing generic socket framing.
- ROUTER receives exactly route + binary body; DEALER exactly one binary body.
  Max body 64 KiB, MAXMSGSIZE set before bind/connect, SND/RCVHWM 4 per peer,
  LINGER 0, IMMEDIATE on DEALER, ROUTER_MANDATORY, no ROUTER_HANDOVER. These
  are provisional transport limits; HWM is not a hard aggregate memory cap.
  Read at most expected parts plus eight extra; malformed shorter multipart
  discarded, longer retires socket instead of unbounded application draining.
  libzmq may buffer multipart before the application sees it.
- One socket-owning thread, private context per endpoint. Synchronous bounded
  poll/exchange, no application retry; timeout/uncertain client exchange
  retires socket. Explicit new client/new request required. A transport send
  is not an execution receipt; transport reconnect cannot establish exactly
  once. Future capture uses existing persistent capture Request ID and authority
  fence. Unroutable first reply frame fails explicitly; uncertain multipart
  send retires router. No automatic replay.
- Only absolute canonical filesystem IPC path in current-user-owned mode
  0700 directory, max Linux pathname 107 bytes; reject non-socket existing
  target, owner-only lock file and nonblocking flock prevent duplicate bind
  by YCL. Never unlink a pre-existing endpoint at bind. On normal close,
  after socket/context shutdown and while holding the endpoint lock, unlink
  only the socket node recorded at successful bind (device/inode, socket
  type and current owner still match); absent is fine, replacement fails
  closed and is left untouched by application cleanup. Same-UID interference
  is outside this cooperative protection. Stale socket after abrupt owner
  exit requires explicit reconciliation (D.1.4 scope). No TCP or
  abstract Unix endpoints. Same-UID peers are trusted for this development
  liveness scope, not authenticated command authorities. OS/service security
  and SCH policy separate.
- Correlatable incorrect version, deadline, missing typed payload or stale
  generation rejected with typed result; malformed/no valid identity dropped
  as explicit protocol error (caller observes bounded timeout). Replies
  validate version, result, identity, generation, payload and local deadline.
  Health OK means transport liveness only, not camera READY or authority.
- Native API reference: [libzmq socket options](https://libzmq.readthedocs.io/en/latest/zmq_setsockopt.html).
  No generated byte serialization/parser invented.

### Verification status and procedure

Executor: temporary test-only wheel installs (outside repository): PyZMQ
27.3.0/Protobuf 7.37.1 on Python 3.13.5, PyZMQ 26.4.0/Protobuf 4.21.12
on Python 3.12.16; both libzmq 4.3.5. Generated with test-only protoc
3.21.11 (target protoc 3.21.12). 13 wire and 6 mocked framing tests PASS
on each runtime; 3 additional safe transport validation/timeout tests PASS
on newer runtime. Camera 48/48 and Storage 74/74 regression PASS.
Full isolated Unix bind attempt returned EPERM (executor also prohibits
native AF_UNIX socket creation); do not claim native IPC suite PASS here.
Actual target full suite and cross-runtime check pending. D.1.1 actual
cross-runtime smoke remains separate evidence. No operating service/IPC
activation, dependencies or camera access on Pi in this block.

Target Pi, ordinary user, repository root, no service restart:
```sh
GEN=$(mktemp -d "$HOME/yorik-ycl-gen-XXXXXX")
protoc -I contracts/ycl/v1 --python_out="$GEN" contracts/ycl/v1/ycl_transport_v1.proto
export PYTHONPATH="$PWD:$GEN"
WEBPY="$HOME/.local/venvs/yorik-web/bin/python"
"$WEBPY" -m pip check
/usr/bin/python3 -B -m unittest discover -s tests -p test_ycl_transport.py -q
"$WEBPY" -B -m unittest discover -s tests -p test_ycl_transport.py -q
/usr/bin/python3 -B tests/accept_ycl_cross_runtime.py --web-python "$WEBPY"
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_camera_*.py' -q
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_storage_*.py' -q
```

Expected 38 YCL tests in each interpreter (actual private local socket tests
plus wire and mocked framing); YCL_CROSS_RUNTIME_PASS, 48 camera and 74
storage regression PASS. No camera exposure. Target results required before
D.1.3 Camera Worker scope approval. D.1.4 abrupt restart/reconciliation,
resource profiling and operational service/security remain open.

### Target finding and correction — 25 December 2026

Owner target at fc629b3: pip check PASS; system YCL 32/34, two errors
ENDPOINT_EXISTS in clean rebind and restart generation tests. Remaining 32
passed; Web/cross-runtime not run because shell set -e. Native libzmq
close on this Pi left the socket pathname, and our conservative bind
fence (correctly) refused the existing entry. Corrected normal close to
remember its own bound socket node and remove it only after socket/context
shutdown while still owning the lock. Never unlink an existing socket at
bind, or an unverified/replaced node at close. Lock file remains for safe
subsequent flock; no automated crash cleanup. Four new deterministic
cleanup tests (owned, failed bind, already absent, changed node) PASS
on both executor runtimes; 13 wire + 6 framing also PASS on each, camera
48/48/storage 74/74 PASS. Executor still cannot bind native AF_UNIX:
target retest 38/38 each interpreter and cross-runtime check required.

### Target acceptance — 25 December 2026

Owner-reported retest after the normal-close correction: system Python
38/38 PASS (1.046 s), Web Python 38/38 PASS (1.044 s),
WEB_YCL_ROUNDTRIP_PASS and YCL_CROSS_RUNTIME_PASS. ERR-002 closed
within clean rebind/restart-generation scope. Expected source revision
03ed668; local HEAD not included in the output. D.1.2 target PASS;
D.1.3 scope approval next. Abrupt stale-endpoint reconciliation,
operational worker deployment and full Web regression remain open.

## D.1.3 — service-specific reuse, 25 December 2026

Vision status uses the same YCL header and health envelope. Reusable
bounded parse and request/reply header helpers extracted in protocol.py;
no socket framing, transport options, liveness contract or authorization
change. The separate Vision schema imports the common proto; generate
both modules with protoc before starting the isolated worker. See
[Vision handover](../../vision/Developing.md) for precise commands.
Executor YCL available subset 26/26 on both runtimes after extraction;
full native 38/38 target retest pending. No new generic command registry,
service-specific logic or automatic stale endpoint cleanup in YCL.

25 December 2026: owner-reported D.1.3 target at 50a7049, YCL 38/38
PASS per runtime (1.044 s each), pip check PASS; actual system worker
and Web VisionClient plus compatible HealthClient roundtrip PASS across
two normal startup/shutdown cycles, new Worker Generation and stale
generation rejection verified. D.1.3 transport non-regression PASS.
Abrupt stale-node reconciliation remains D.1.4; no automatic unlink at
startup, no operational service or full Web functional/load acceptance.

## D.1.4 — explicit offline endpoint reconciliation — 25 December 2026

Owner-approved `reconcile_stale_endpoint` uses the existing nonblocking
owner lock (shared acquisition helper with LocalRouter); normal bind
unchanged and never invokes it. Existing socket requires existing valid
owner-private lock, same Linux namespace and cooperative same-UID owners.
Check Linux socket table (bounded 65,536 entries, exact path or ambiguous
relative basename), native AF_UNIX connection probe (250 ms timeout,
only ECONNREFUSED permits continuation), socket table again, socket
device/inode/ctime and lock inode under held lock. Active, ambiguous,
inaccessible, replaced or non-socket entries are never removed; no-lock
existing socket refused, absent is a no-op, lock retained. No arbitrary
automatic unlink, no replay, no application messages in the probe.
No guarantee against a non-cooperating same-UID pathname race.
Vision isolated local CLI is the only integration for now.
Executor 15 policy + 26 available previous YCL tests PASS per runtime;
actual native AF_UNIX test refused EPERM, four native reconciliation
tests and full 38 old transport tests per runtime require Pi.
See [Vision handover](../../vision/Developing.md) for precise acceptance.

25 December 2026: owner target at 985e5a7, 57/57 YCL PASS per runtime
(1.065/1.064 s), VISION_RECOVERY_TARGET_PASS. Actual live/duplicate/stale
fences, explicit stale removal, absent no-op, separate new generation and
retired client confirmed. Explicit reconciliation CLI wall 151.844 ms
(includes Python launch); client loss timeout 500.899 ms; 50 serial Web
status exchanges 0.149942/0.160145/0.276940 ms min/median/max.
D.1.4 target transport PASS in isolated local scope, no long-run,
production service or physical fault claim. V05.D.1 complete.

## R02.B.2 — local single-frame PUB/SUB (target pending)

Added C++ `LocalPublisher` on the same bound Endpoint ownership path as ROUTER (private directory, lock, no stale takeover, own-node cleanup); Python `LocalSubscriber` reuses the bounded socket and single-frame read. PUB nonblocking best effort, HWM 4 per peer, max 64 KiB, LINGER 0; successful send does not prove delivery, no implicit ACK or retransmission. SDH owns version/generation, full-state announcements, application resync and expiry; transport does not own state, authentication or critical event policy. No changes to existing ROUTER/DEALER wire contract; existing native bidirectional acceptance and 57-test regressions must be rerun on Pi in both Python runtimes. See [SDH handover](../../core/sdh/Developing.md).

### R02.B.4.1 — explicit shared Linux endpoint policy

Owner approved the local IPC access boundary under §19.H/I. C++ LocalRouter/LocalPublisher/LocalDealer and Python connect-only LocalDealer/LocalSubscriber accept explicit `SharedAccess(owner, group)` for a pre-provisioned service-owned setgid 2750 directory and 0660 socket, with root-owned non-writable ancestor chain, exact owner/group/mode and no extended/default POSIX ACL on endpoint directory. Only owner binds; clients cannot write the directory or replace socket/lock. Shared bind derives group from directory and verifies node before/after mode setting; shared connect requires existing, verified socket. No implicit relaxation of 0700 same-UID endpoints, no abstract sockets, no deprecated libzmq IPC credential filter or new crypto/key infrastructure. Linux filesystem DAC and trusted group membership grant endpoint capability; application must still enforce allowed payload and logical group. The policy does not prove a specific PID or defend against privileged/root/server-account compromise; HWM remains per peer, not global hostile resource bound. Existing private reconciliation and stale socket refusal unchanged. See [R02.B.4.1 SDH](../../core/sdh/Developing.md) for role mapping, verified target test plan and outstanding deployment; no installed changes. Target source `72f6175`: native YCL interoperability 6/6 and 57/57 regression in both Python runtimes; cross-UID authority 7/7 per runtime, with channel retirement/rebind verified. Owner accepted B.4.1. Test-harness-only fresh interpreter correction does not change YCL.

### R02.B.4.2.B/C — supervised shared endpoint reconciliation

The existing explicit Linux stale endpoint reconciliation accepts shared access only for the endpoint owner's real/effective UID, validates the protected directory/ancestors and socket permissions/ACL, and rechecks before unlink under the existing lock, kernel registration and inactive probe fences. Read/write group members cannot reconcile, and ordinary shared client connect still requires an existing verified socket. No implicit unlink, transport or wire contract change. Added three policy regression tests; full target YCL regression and operational SDH SIGKILL/rebind acceptance pending.

Target follow-up at `4bbc6ae`: 60/60 Python YCL tests PASS in each interpreter (system and Web). Real systemd SDH SIGKILL recovered all four shared endpoints with REMOVED_STALE, followed by new SDH/Monitor epochs and LIVE data; subsequent clean restart found endpoints ABSENT. No YCL changes in the Web cleanup.


### R02.G.2.A — C++ subscriber for existing SDH State (staged, 26 December 2026)

Connect-only C++ LocalSubscriber reuses Endpoint ownership, exact SharedAccess/private DAC checks, HWM 4, 64 KiB single frames, bounded wait, owner thread and LINGER 0. No new socket path, wire schema, new server or credential; no ACK/retransmission. SSM requires an explicit correlated SDH snapshot, using announcements only as relevant-state wake evidence; independent heartbeat remains. Native Python PUB/C++ SUB idle/receipt and shared-UID SSM acceptance pending on Pi in both Python runtimes. No native build locally. Existing ROUTER/DEALER paths unchanged; rerun native interoperability regression.


R02.G.2.A target at `11d775c`: 60/60 Python regression and seven native C++/Python interop checks (including PYTHON_PUB_CPP_SUB) PASS in both system and Web runtimes. Existing shared-UID SSM integration and event/heartbeat fences PASS. No hardware used or installed changes.
