# 20I — Media Viewer (HUD-04)

[RU](../ru/20I_Media_Viewer.md) · [HUD index](20_Operator_HUD.md)


## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Photo viewer](../assets/HUD/Screenshots/IMG_2297.webp)

**Implementation boundary:** Illustrative photo, Fit/1:1, gesture and local annotation preview; real video, original media integration, persistent annotations, save/retry and owner-deferred viewer refinements pending.

Detailed approved design and outstanding contracts: [MediaViewer](../Build_Development/01_Operator_HUD/MediaViewer.md).

## 20.F — HUD-04 Media Viewer

[Approved design (5/5)](../Build_Development/01_Operator_HUD/MediaViewer.md). Same HUD-04, now for photo/video.

[SVG · Media Viewer](../Build_Development/01_Operator_HUD/HUD-04_Media_Viewer.svg)

[SVG · Annotation](../Build_Development/01_Operator_HUD/HUD-04_Annotation.svg)

**Fig. 20.10–11.** Static illustrative photo from HUD-03, clean and annotation views; original historical SVG retained.

One viewer for HUD-01, HUD-03, HUD-06 Inspections and Files. Fit original aspect, pinch/pan, double tap Fit/1:1, no swipe paging. × accessible, context Previous/Next and HUD-01 Retake only. Video playback with Play/Pause, seek/time and optional mute, same visual gestures. No control gestures; Archive RUN retains tray and program controls with existing supervision. Critical alerts always available. Return to caller/selection/filters/scroll without auto-resume, no commands replayed.

Annotation panel Marker, Rectangle, Note, optional comment. Video creation pauses and stores video-relative timestamp, selecting mark seeks. Store stable ID, media/frame ID, normalized original coordinates, type, comment, author, creation/modification time separately in existing archive metadata; authorized Operator editing, no original changes, no extra DB. Individual confirmed save; preserve failed draft, save/discard unfinished changes on paging/close. Export current metadata revision; retained after verified local media removal. HUD-01 Retake preserves superseded original and marks; no mark transfer. Failed load displays reason and ×; stream selected media from Pi, no persistent duplicate on tablet. Support/format and verification per D02.C/D and G1–G3. Files detail in §20D.

### F.1. Practical HUD-03 / HUD-04 implementation parameters

Reuse VideoSurface, MotionJoystick, SlideSlider, PTZJoystick and shared LightingControl; add ZoomSlider, CaptureButton and simple full-screen MediaViewer. Coordinate UVC AF, optical zoom, actual maximum resolution, delay to full-resolution frame acquisition and storage confirmation availability. Determine safe detailed speed limit, relationship between PTZ speed and zoom, angular limits, control method for two MID/FAR channels. Perform checks in existing camera, lighting, traction and HUD integration stages: MID/FAR independence in shared HUD-09, MAN/AUTO pause, stop before frame, AF, original and metadata storage, absence of control touches in Media Viewer, return to live video without spontaneous motion. Do not create separate simulation environment.

[Mission Lifecycle](../Build_Development/01_Operator_HUD/MissionLifecycle.md) is the final D02.B policy.

Earlier SVGs 20_01–20_10 are historical sketches; current states: [RUN](../Build_Development/01_Operator_HUD/HUD-02_Main.svg) · [IDLE](../Build_Development/01_Operator_HUD/HUD-02_IDLE.svg) · [PAUSE](../Build_Development/01_Operator_HUD/HUD-02_PAUSE.svg) · [FINISH](../Build_Development/01_Operator_HUD/HUD-02_Finish.svg).

[Current Web technical specification and development handover](../../web/Developing.md).
