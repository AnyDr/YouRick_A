# D02.B.01 · Visual Standards & Design System

[Русский](DesignSystem.ru.md) · [D02.A](Overview.md) · [Progress](Developing.md)

19 Dec 2026 · Approved design. Implementation and G1–G3 NOT TESTED. Values below are initial targets for tablet checks. D02.A governs behavior. B.01 governs visual design over earlier sketches. DJI Enterprise is a composition reference. YORIK uses custom informational symbols.

## 01 · Geometry

Hybrid Layout uses an 800 × 600 reference, anchors and viewport profiles. Landscape only. Cancel gestures on rotation. Preserve video aspect and center the reticle on the frame. Stream resolution never shifts controls. Developer adjusts supported terminal settings; layout changed in source. Support bare hands and thin touchscreen gloves only.

## 02 · Touch

Separate visual bounds, touch bounds and separation. Minimum hit areas in CSS px are 48 × 48 for ordinary controls, menu, close and tray targets, 56 × 56 for START/PAUSE/RESUME, 64 × 56 for FINISH, 64 × 64 for CAPTURE. Slider grip width 48, PTZ diameter 120–160. Gaps 6 within groups, 12 between groups, 16 for conflicts and FINISH neighbors. No overlapping active targets.

Discrete actions require press and release inside the same target. Leaving removes pressed feedback. Exception: [Mission Control Bar](MainHUD.md) commands and INSPECT fire once at the hold threshold while still inside the original target. Protective STOP bypasses ordinary work independently of UI. Protective stops have no gesture delay. Prevent duplicate requests until reconciliation and duplicate navigation during transition. Latest valid parameter wins. Independent pointer capture allows concurrent motion and PTZ. Start neutral, move to command, zero the affected channel on release, cancel or capture loss.

## 03 · Colour

Design tokens · background #101820 / panel #1E293B / nested #334155 / text #F5F7FA / secondary #CBD5E1 / disabled #94A3B8 / divider #475569.

OK #4ADE80 · WARNING #FACC15 · local scale #FB923C · CRITICAL #EF4444 · selected #60A5FA · info #22D3EE · unknown #94A3B8 · TEST #C084FC.

START/RESUME green, FINISH distinct red, DELETE red, PAUSE yellow, INSPECT cyan, CAPTURE white, CANCEL neutral, SAVE/APPLY and selected mode blue. Normal readings white, units and labels secondary. Use gradual scales, discrete value bands and threshold hysteresis. Pair color with symbols or text. Developer controls palette with contrast checks.

## 04 · Readability

Background opacity (%) · Status Tray 80–90 / Mission Control Bar 75–85 / buttons 25–40 / Motion Slider & PTZ 20–35 / active 50–65 / popup 80–90 / dialog 95 / critical 95–100 / Status & Settings 100.

Dark backplates, text shadows and dual outlines. Increase background opacity during use. No automatic hiding, frame analysis, blur or Clean View. Operator controls HUD brightness and Night Mode independently of video, exposure, lighting and originals. Preserve critical contrast. Component opacity and styling require Developer. Photo notes and review flags remain a HUD-04 proposal.

## 05 · Typography & i18n

Bundle Inter, Roboto and IBM Plex Sans locally. Developer switches live for comparison before selection on tablet. CSS px · labels/units 12 Regular, tray 14 Medium, values/buttons 16 Medium, headings 18 SemiBold, program buttons 18 Bold, key motion readings 20 SemiBold, critical 20–24 Bold.

Right-align tabular digits, reserve sign and width, fix units, no rolling digits. Match precision to measurement. Keep raw values. Examples 0.25 m/s, 24.35 m, 18.45 V, 3.25 A, 59.9 W, 45.3 °C, 78%, 24 ms, 30 FPS, −12.5°, 5.2×. Missing data never becomes zero. Use — before first data, STALE with previous value, OFFLINE, N/A, ERR and TEST as applicable.

HUD-only localization. English first, central catalogue keyed by event ID and parameters. Backend, API, logs and codes remain English. Unicode user text, metric units, decimal point, YYYY-MM-DD and 24 h time. Expand abbreviations in diagnostics where space permits.

## 06 · Icons

Local SVG Icon Registry. Use Lucide outlines for navigation and custom YORIK symbols for equipment. Show confirmed state through shape, fill, text and independent status border. Battery percentage inside frame, green >50%, yellow 20–50%, red <20% as initial display bands. A hot battery can show green fill and red border. These bands do not set protection thresholds. Show active light zones, link segments, camera, wheel configuration, storage, PTZ, recording and pose when available.

CSS px · secondary 16, tray 20–24, navigation 24–28, controls 28–36, primary 36–44, large warnings 48–64. Stroke 1.5–2 at 24. Keep text for program actions, icon plus text for evacuation and ambiguous functions. Preserve touch areas.

## 07 · Feedback

Timing targets (ms) · press 80 / release 120 / toggle 150 / popup in 180 / out 150 / screen crossfade 200 / Mission Control Bar 200 / opacity 150 / success 400 / warning cycle 1600 / critical cycle 1000.

Brighten on press and scale to 97% with fixed hit area. No global touch marks. Discrete actions show a moving cyan outline after 200 ms pending, one green perimeter sweep on confirmed success, red on rejection, yellow for uncertain timeout. Receipt alone never signals success. Continuous controls use natural feedback. Manual shutter audio follows durable save.

Fade cards and popups, slide side menu. Smooth ordinary scales only. Apply readings, link loss, critical alerts, protection and control positions immediately. Aim for 60 FPS and ≤50 ms local feedback. Simplify effects under load without delaying commands.

## 08 · Layout

L0 Background → L1 Graphics → L2 Telemetry → L3 Controls → L4 Auxiliary → L5 Navigation → L6 Persistent → L7 Dialog → L8 Critical.

Top tray, upper left navigation/mode, upper center program, upper right extras, left motion, right vision/lighting, bottom left auxiliary readings, bottom center motion readings, bottom right PTZ. Preserve center for observation. Use predefined offsets for mission, speed, menu and critical states. HUD-03 omits tray and routine popups; critical warnings remain visible. Dedicated Lighting Control (HUD-09) is a separate screen. Fix motion, PTZ, program and main camera controls within a profile. Only adaptive content shifts when needed. No permanent mission bar gap.

Protect applicable STOP, tray, link and critical messages, close and exit controls even with dialogs. One adjustment popup at a time. Toggle, outside touch or menu dismisses it subject to draft rules. No click-through, transferred gestures or old touches on new windows. Neutralize displaced continuous inputs.

Validate bounds, gaps, minimum sizes, protected access, all supported states and text fit per font and language. Validate source-built UI with ordinary browser tooling and static test values; no dedicated Component Gallery or overlay. No physical dispatch in UI tests.

## 09 · Extensibility

Primitives → composites → screens/panels. Register ID, type and version with applicable data/action bindings, permissions, layout, layer, style, states and capabilities. Separate activity, interaction, severity, freshness, source and visibility. TEST, WARNING and DISABLED may coexist.

Device, Data, Command, Configuration, Widget, Screen and Icon registries, design tokens and localization catalogue are logical responsibilities. Bind to standard data independent of hardware. Supported devices populate diagnostics automatically. Working screens require approved layouts. No arbitrary scripts, external executable plugins, duplicate control logic or service per widget.

Styling, placement and new screens are source-level changes; supported parameters and compatible devices use registered configuration/data, new components/protocols require development where affected. Preserve IDs, never recycle retired IDs, default optional fields, version schemas, validate migrations and retain working revisions. No automatic activation of incompatible layouts.

[Mission Lifecycle](MissionLifecycle.md) is the final D02.B policy.

Owner refinement, 27 December 2026: reuse the single shared HoldButton left-to-right fill surface (Developer Take/Release design) for deliberate holds. This is gesture progress, not command acceptance. Pending/result and protective-stop semantics remain distinct. Motion/PTZ use the shared translucent dark grip, contrasting directional arrows and cyan active ring/grip; geometry and input timing are unchanged.

Use the shared current panel and selection palette for System Status and Lighting: working panel #1B2735, border #405164, selection surface #17222E/#101820, selected #263F5E with #60A5FA border. The existing Vision selection appearance remains identical. Login uses the dark #1E293B action surface.
