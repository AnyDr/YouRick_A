# SubS05 · Vision and data

## Current checkpoint — 24 December 2026

**CAM-01 bench complete; V04.G — ACCEPT for continued development (owner decision).** Camera Module 3 Standard / IMX708 remains the inspection-camera technology. One native CSI channel on Pi 5 only; no claim of production inspection quality or qualification of other camera nodes. No operational media service, network/auth/control changes or motion integration.

All test conditions, L01–L14 data, methodology, evidence references, full-resolution original/derivative comparison archive, measured capture timing, limitations and provisional calculations are consolidated in [CAM-01 bench test report](CAM01_Bench_Test_Report.md). Older engineering history entries referring here are still traceable via that report.

- V01/V02: isolated Pi 5 and camera stack audited, first IMX708 detected.
- V03: single-photo, lighting, exposure, WB, ISP processing, RAW development and burst tests completed. Representative inspection photos reviewed; no physical composite sample available. Camera accepted by owner; actual defect detection and photometric qualification remain open.
- Distance-aware Adaptive Lighting & Capture architecture approved by owner: front LiDAR look-ahead geometry, planned local range sensors at the camera row, per-sector feed-forward and camera feedback, under existing MAN/AUTO ownership. See [§08.6.1](../../en/08_Inspection_Lighting.md) and §§05/09/21. No implementation; LED flux, preset bounds, sensor models/placement and AF burst policy remain to be agreed/tested. Key bench figures embedded in the report.
- Owner-retained isolated Pi Restart/Shutdown exception applies only to the single CSI-camera bench. Reassess/disable before integrating other robot hardware.
- V05.A approved on 24 December 2026. [Contracts and V05.B plan](ImplementationPlan.md#5-v05a-decisions--24-december-2026). B.1 catalogue and admission implemented; executor and owner-reported Pi tests 20/20 PASS (Pi: 0.120 s). See [Storage handover](../../../storage/Developing.md). B.2 publication implemented after scope approval; executor 49/49 PASS (20 catalogue + 29 publication/migration), Pi verification pending. Next: B.2 target check, then B.3 scope approval. No camera access or service changes. V09 remains gated by V08 and separate permission.
- Pending optical field tests: actual composite, calibrated illumination and detail target, lighting geometry, banding, adaptive control, stop-to-resume critical path including safe original storage, concurrent resource/thermal behavior. No production thresholds assumed.

[§03](../../en/03_Storage.md) · [§05](../../en/05_Inspection_Cameras.md) · [§06](../../en/06_Course_and_Zoom_Camera.md) · [§08](../../en/08_Inspection_Lighting.md) · [§19](../../en/19_Software_Architecture.md) · [Video & Media](../01_Operator_HUD/VideoMedia.md)

Owner inventory at Pi 526e2e8 vs main f873e13 (documentation/resources only). No tracked edits reported, untracked deployment/network/__pycache__/. yorik-web active as yorick, 30 s stop timeout, isolated power opt-in true. System Python 3.13.5 imports Picamera2 0.3.39 and libcamera 0.8.0, Web venv lacks both. SQLite available in both. NVMe ext4 rw,noatime, 869 GiB available, RAM 6.8 GiB available, 46.6 °C, throttled=0x0. PipeWire/WirePlumber hold descriptors. No proven acquisition conflict, leave unchanged and verify exclusive capture at C. Developer-selectable adaptive CCT approved per §08, unimplemented.
