# D02.B.04 · HUD-01 Inspection Setup

[Русский](InspectionSetup.ru.md) · [Progress](Developing.md) · [§20A](../../docs/en/20A_Inspection_Setup.md)

Design in progress. Accepted changes below supersede conflicting details in the [first mockup](HUD-01_Inspection_Setup.svg) and earlier chapters. No implementation or tests.

## Accepted decisions

- Keep the two columns, shared vertical scroll, Status Tray, validation summary and blue Confirm & Continue. Use the same validation result in the form and dialogs. The four-column matrix is the only A/B/C and CH1–CH4 selector. Remove duplicate selectors and use the full left column for the five identification fields. No expansion beyond four chambers in this revision.
- Preserve full values. End overflowing single-line display text with three dots. On focus show the editable value with caret scrolling. Keep the label and input above the keyboard, support Next/Done where available and dismissal by tapping outside. Hide the bottom form bar during on-screen input and restore layout and scroll after dismissal. Keep applicable safety controls accessible.
- Require the inspector in Operator independently of the session role. Require a verified system date and the actual unique serial for each blade. Same-blade chamber changes retain the blade context in one selection. Never carry another blade’s serial or photos into a new blade. Guard all in-app exits with explicit confirmation if required inputs are missing. Confirmation cannot grant registered status to incomplete data.
- Require one identification series per blade linked to its serial. Turbine ID ×1, Blade S/N ×1 and Root Photos ×6 for overlapping circumferential coverage. No sharing across blades, including turbine photos. Preserve originals and collect all available relevant telemetry with source, time and validity. Do not invent missing capture data.
- Open existing images in the common viewer with Previous, Next, Close and Retake. Explain denied camera access. Apply §20A durable save and duplicate protection to tablet-to-Pi transfers.

## Open decisions and verification

- Confirm applicability of fewer than four chambers, registration gates, restricted tests and handling of optional omissions.
- Resolve campaign boundaries across dates and repeat visits, photo scope across chamber missions, retakes and imported files. Align §§3, 19, 20A and 21 on shared references before closure.
- Verify correct site date and hour offline, after power loss and near midnight. RTC backup is planned (§2, BOM B010). Check actual hardware, clock validity, time zone and correction workflow. Keep acquisition timestamps distinct from upload time and preserve timing precision for telemetry. NOT TESTED.
