# Operator HUD

**Progress** — D02.A design synchronized with earlier HUD chapters. D02.B.01 approved. [Design system](DesignSystem.md) · [Русский](DesignSystem.ru.md). [Design and grouped checks](Overview.md) · [Русский](Overview.ru.md). Implementation has not started. G1–G3 NOT TESTED.

**Application Shell** — [English](ApplicationShell.md) · [Русский](ApplicationShell.ru.md). B.02.01–10 approved. No tablet Mission Mirror. [Direct server sync](../../en/19_Software_Architecture.md) (§J.8.4) pending validation. 

**HUD-00 Startup & Connection** — [English](StartupConnection.md) · [Русский](StartupConnection.ru.md). B.03.01–09 approved. [Final robot photo session](StartupConnection.md#final-robot-photo-session) pending after final assembly.

**HUD-01 Inspection Setup** — [English](InspectionSetup.md) · [Русский](InspectionSetup.ru.md) · [§20A](../../en/20A_Inspection_Setup.md). B.04.01–10 approved. [Updated mockup](HUD-01_Inspection_Setup.svg) · 800 × 600, sample data. Implementation and G1–G3 NOT TESTED.

**HUD-02** — [Distance widget](InspectionSetup.md#hud-02-handoff) · Blade Station and Start Offset in one expandable control per §20.C.6. Travelled Distance optional if space permits.

**HUD-02 Main HUD** — D02.B.05 detailed design complete; implementation and acceptance pending. [English](MainHUD.md) · [Русский](MainHUD.ru.md) · [§20](../../en/20_Operator_HUD.md). B.05.01 layout approved. Motion and PTZ zero immediately on release. Both rings collapse after a short visual delay. Keep HOME without a PTZ close button. Slide at bottom right, translucent joystick grips and lower readouts. [Neutral](HUD-02_Main.svg) · [Touch down](HUD02_Touch.svg) · reference layouts.

**B.05.02 · Mission Control Bar** — Design approved (5/5). Initial hold times approved for tuning only. Verify visual fit, accidental touches, activation delays and additional travel during development and protected testing. Finalize joystick dimensions, icons and visual delay during screen development. Tune Drive and Turn independently in B.05.07 and verify under G2/G3. D02.C defines implementation contracts before D02.D coding.

**B.05.03 · Video Surface & Navigation** — Design approved (6/6). Contain + Adaptive HUD, passive course video, INSPECT opens HUD-03. Check 4:3, 16:10 and 16:9 layouts during screen development. PTZ angles beside HOME. Defer clearance guides to Navigation/LiDAR. No motion direction indicator. Object ID uses a completeness border and read-only popup. Show latency on the main view only above the provisional target. CAM05 outage alone does not lock manual control under direct observation. INSPECT uses an animated hold without a snapshot. MAN reports missed stations. AUTO targets the next required station per §21. Hold timing and grouped checks pending.

**B.05.04 · Motion Controls** — Block 1 geometry approved for tuning. Fixed rest anchor, touch-centred ring and neutral. Block 2 independent axis dead zones approved. Initial Drive 4 px and Turn 6 px at 40 px throw, pending tuning. Block 3 Adjustable Expo approved for tuning. Block 4 approved: radial normalization, automotive reverse steering, pivot turns and independent Max Turn Rate. Held Turn reversal interlock approved in B.05.07. Block 5 Slide approved. Initial lateral limit 50% of Max Speed per Mecanum profile. Block 6 Multi-Touch approved. Minimum 3 contacts, target 5, terminal verification pending. Block 7 release and cancellation approved, including fresh gesture after MAN capture and one-time cancellation on video loss. Block 8 Control Feedback approved: grip follows finger, limit glow and status colors, cyan fresh-gesture availability after capture, no sound/vibration. Motion Controls design approved (8/8). Verify terminal profiles in B.05.07.

**B.05.05 · Course PTZ Control** — Design approved (7/7). Independent Rate Control, 10% dead zone and 60% Expo per axis as initial tuning values, automatic 1/Z Precision Mode, directional Soft Limits, interruptible hold-to-HOME with feedback and separate return speed, measured angles beside HOME, independent chassis Max Speed with no PTZ angle-derived cap, and fault recovery requiring fresh input. Existing reduced HUD-03 speed and all independent protections retained. Review approximately 220° Pan range during mechanical design; not approved as a hardware range. G2/G3 and protected bench checks pending. 

**B.05.06 · Lighting Control** — Design approved (7/7). Dedicated HUD-09 accessible by LIGHT/menu; cancel manual input and stop MAN, authorized AUTO continues with STOP available. Correct pairs Z1/Z5 through Z4/Z8. Individual selection, remembered within session; absolute live Brightness/CCT, MIXED and exposure lock; shared independent MID/FAR across screens. Inspection MAN/AUTO owns lighting, no separate switch; in AUTO only manual search lighting. Existing status/fault/recovery. [Reference SVG](HUD-09_Lighting_Control.svg) reviewed as static layout; actual terminal checks pending.

**B.05.07 · Tuning & Verification** — Design approved (5/5). Terminal/Wheel/PTZ Hardware profiles, neutral rearm of Turn on steering inversion, independent joystick geometry and curves, timing candidates, adaptive layout and G1–G3 criteria. Bench and terminal calibration pending.

**D02.B.06 · HUD-03 Detailed Inspection** — Design approved (7/7). [English](DetailedInspection.md) · [Русский](DetailedInspection.ru.md) · [Reference SVG](HUD-03_Detailed_Inspection.svg). Video-first, no tray/program bar/routine popups/telemetry/HOME; critical alerts retained. Shared HUD-09 only. Drive/Turn 50% ordinary limits, Slide profile fraction of reduced Drive. One Pi context, explicit exit without resume, optical zoom/AF, hold CAPTURE, durable image + telemetry before viewer, no duplicate on recovery. Static layout reviewed; implementation, G1–G3 and hardware checks pending.

**D02.B.07 · HUD-04 Media Viewer** — Design approved (5/5). [English](MediaViewer.md) · [Русский](MediaViewer.ru.md) · [Photo SVG](HUD-04_Media_Viewer.svg) · [Annotation SVG](HUD-04_Annotation.svg). One photo/video viewer for HUD-01/03 and HUD-06 Inspections/Files; context controls, fit/native zoom, stable non-destructive annotations and metadata revision/export; no original changes or motion replay. Files requirements recorded for HUD-06; implementation, codec checks and G1–G3 pending.

**D02.B.08 · HUD-05 System Status** — Design approved (12/12). [English](SystemStatus.md) · [Русский](SystemStatus.ru.md) · [§20B](../../en/20B_System_Status.md) · [Developer detail SVG](HUD-05_Parameter_Details.svg). Nine tabs, role-specific UI, corrected lighting schematic and Navigation Drawer. Detailed tables/charts Developer-only in UI, existing command authorization unchanged. Implementation and G1–G3 pending.

**D02.B.09 · HUD-06 Inspection Archive** — Design approved (7/7). [English](InspectionArchive.md) · [Русский](InspectionArchive.ru.md) · [§20D](../../en/20D_Inspection_Archive.md). Four tabs; five SVG states. Direct authenticated HTTPS API server synchronization, durable per-object and manifest receipts, retained delivery history independent of originals, explicit verified cleanup with external copy availability. Implementation and G1–G3 pending.

**D02.B.10 · HUD-07 Settings & Developer Authorization** — Design approved (10/10). [English](Settings.md) · [Русский](Settings.ru.md) · [§20E](../../en/20E_Settings.md). Six tabs and PIN/drawer SVGs; locked Console entry, permanent role near menu, separate lease, takeover warning, Logout and normal software Shutdown Robot (manual battery removal). External Wi-Fi Forget, shared Apply/Discard and versioned config. Implementation and G1–G3 pending.

**Remaining D02.B** — B.11 Developer Console and HUD Editor. Detailed design and SVG reference before closing. Next B.11.

**Mission lifecycle · separate design review pending** — Reconcile HUD-01, HUD-02, Archive and §§19/21. Map ownership, switching, interrupted work, continuation and Finish. Program STOP leaves the Mission open.

**Open** — Compare all three fonts on tablet and verify layout, multitouch and animation targets within G1–G3. Verify navigation, viewer, permissions, layout recovery and telemetry changes against D02.A during integration. Keep physical checks separate from UI evidence. Record one report per grouped run with step outcomes per [§18](../../en/18_System_Integration.md).

[§12](../../en/12_Operator_Terminal.md) · [§20C](../../en/20C_Startup_Connection.md) · [§20](../../en/20_Operator_HUD.md) · [§20B](../../en/20B_System_Status.md) · [§19](../../en/19_Software_Architecture.md)
