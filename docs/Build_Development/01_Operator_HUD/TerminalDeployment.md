# D02.C.07–08 — Terminal, deployment and implementation handover

> **Implementation status (24 Dec 2026):** existing code is authoritative for Preview behavior. [Current checkpoint](../../../web/Developing.md). The remaining design describes the intended complete system, not evidence of implementation or qualification. HTTPS/WSS and systemd are implemented; Development/Standalone accepted, Office optional. PWA and full qualification remain open.

[Русский](TerminalDeployment.ru.md) · Approved 21 December 2026. D02.C complete; D02.D implementation authorized.

## Terminal and offline lifecycle
One Web application: Touch Terminal (iPad mini 5 and future Galaxy Tab Active) and Desktop Terminal (Windows); input profiles do not change permissions. Landscape adaptive layout and actual capability checks, no OS-specific HUD. Test multitouch, video, focus/lock, reconnect and performance on each actual terminal. Local offline shell/static resources and noncritical UI preferences only; never cache telemetry, originals, commands, secrets or authority. Service Worker/Manifest/Cache Storage without extra PWA dependency initially. Pi supplies complete validated updates; do not activate during Mission, PAUSE, Detailed Inspection or disconnection. Activate only in confirmed IDLE, retain previous working build; Frontend/Backend versions and API protocol compatibility are checked before control. See [StartupConnection](StartupConnection.md) §09.

## Network and deployment

Pi serves the built Frontend through one FastAPI/Uvicorn worker under systemd, HTTPS/WSS with local CA, no TLS bypass. Development (STA), Standalone (AP), Office (optional STA); one active wlan0, Developer-only switching with 300 s confirmation. See [runbook](../../../deployment/network/README.md). Do not reinstall a working deployment. Hardware dispatch=false.

## Roadmap
Preserve [Overview](Overview.md) A.08: D.01–07 environment/idle reference, Backend connection, shell, data/commands, configuration/registries, widgets; D.08–10 System Status, Main HUD + lighting, real test camera; D.11–17 remaining screens and integration. Component progress Layout Ready → Interaction Ready → Data Ready → Integrated → Validated. G1 startup/data/recovery, G2 interaction/permissions, G3 load/video/endurance, existing evidence rules. Static TEST fixture for unimplemented signals, no hardware dispatch in Foundation. No simulator or additional test framework. Pi environment toolchain preparation verified; capture idle reference on target before comparing feature load. The initial loopback-only phase is historical; authentication, TLS and logical ownership are implemented. PWA and physical robot commands remain pending. No hardware qualification.
