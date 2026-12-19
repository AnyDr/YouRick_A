# D02.B.05 · HUD-02 Main HUD

[Русский](MainHUD.ru.md) · [Progress](Developing.md) · [Design System](DesignSystem.md) · [§20](../../docs/en/20_Operator_HUD.md)

## 01 · Layout and controls

Approved motion scheme · Left Motion Joystick combines vertical Drive and horizontal Turn. Keep Slide on a separate horizontal slider for Mecanum only. Use the right joystick for PTZ. The earlier three-slider sketches are historical. Coordinates and dimensions remain open.

Start each gesture at zero. One pointer owns both joystick axes. Release, cancellation or lost capture clears both without disturbing independent permitted Slide or PTZ gestures. Global inhibition and loss of authority take precedence. Preserve §21 motion checks, expiry and watchdogs.

**Hybrid Joystick approved.** Fixed base. A touch in the central activation area defines neutral at the contact point for that gesture. Expand and brighten without shifting the gesture origin. Only subsequent displacement can produce a command. Zero both commands immediately on release while the artwork returns smoothly to centre.

**Layout proposal** · [Neutral](HUD-02_Main.svg) · [Touch down](HUD02_Touch.svg). MAN RUN, Mecanum, expanded PTZ, illustrative video. At 800 × 600 the left centre is (116, 420), diameter 160 → 184 px, activation and grip diameters 52 px, radial throw up to 40 px from contact. PTZ centre (684, 420), diameter 144 px. In the second drawing the first contact offset (+16, −10) px produces zero command. Dimensions pending review.

## 07 · Tuning and verification pending

Tune touch acquisition area, usable throw, neutral zones and response curves separately from visual size. Check straight tracking with thumb drift, fine yaw corrections under sustained Drive, combined axes, reversal through neutral, edge touches, release and simultaneous PTZ. Include bare hands and thin touchscreen gloves.

G2 with physical dispatch disabled · Log touch displacement, normalized Drive and Turn, unintended output on the other axis, release and cancellation. G3 · Measure local feedback under video load against the D02.A target (p95 ≤50 ms). Physical response and stopping require separate protected bench evidence. No tuning values or results approved.
