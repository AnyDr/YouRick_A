# D02.B.04 · HUD-01 Inspection Setup

[Русский](InspectionSetup.ru.md) · [Progress](Developing.md) · [§20A](../../docs/en/20A_Inspection_Setup.md)

Design in progress. Accepted changes below supersede conflicting details in the [first mockup](HUD-01_Inspection_Setup.svg) and earlier chapters. No implementation or tests.

## Accepted decisions

- Keep the two columns, shared vertical scroll, Status Tray, validation summary and blue Confirm & Continue. Use the same validation result in the form and dialogs. The four-column matrix is the only A/B/C and CH1–CH4 selector. Remove duplicate selectors and use the full left column for the five identification fields. No expansion beyond four chambers in this revision.
- Preserve full values. End overflowing single-line display text with three dots. On focus show the editable value with caret scrolling. Keep the label and input above the keyboard, support Next/Done where available and dismissal by tapping outside. Hide the bottom form bar during on-screen input and restore layout and scroll after dismissal. Keep applicable safety controls accessible.
- Keep turbine number and turbine name distinct. Reuse both and one Turbine ID photo across blades A/B/C of the same turbine in the same campaign. For each new blade take a fresh Blade S/N photo and six overlapping Root Photos. Link the set to that blade’s unique serial. Changing chambers on that blade retains context in one selection. Never carry another blade’s serial or blade-specific images forward.
- Preserve originals and available telemetry with source, time and validity. Do not assign a robot travel position to root photos. Open existing photos in the common viewer with Previous, Next, Close and Retake. Explain camera permission denial.
- Transfer tablet originals to Pi with durable confirmation and duplicate protection per §20A. Retain tablet copies as a local reserve after confirmation, separate from the PWA shell cache. Reclaim space only under storage pressure and only for confirmed copies. Never automatically discard an unconfirmed original. Pi remains the authoritative archive.

## Incomplete inspection data

- Priority fields include the inspector (Operator, independent of login), verified date and actual blade serial. Use one validation result across all in-app exits. Label the forward action Continue. Missing documentation alone does not force test mode. Both MAN and AUTO inspections remain available after confirmation. A valid mission record, applicable operational inputs, storage readiness, authority and all safety checks still apply.
- At entry list missing data once. Only if critical data are missing, require a second explicit confirmation naming the critical omissions. Mixed omissions use two prompts total. Do not repeat noncritical omissions at completion.
- On Finish recheck current critical omissions. Name HUD-01 Inspection Setup and each missing field or photo count. Allow correction or require explicit confirmation before finalizing with gaps. Never delay STOP, protective actions or durable writes. Keep missing data visible in records. Confirmation does not establish completeness.

## HUD-02 handoff

Add an editable inspection start distance in metres on Main HUD, including 0, 1 or 20 m. Show the longitudinal blade position alongside travelled distance. Keep the physical estimate, accumulated path and mission reference distinct. §20.C.6 currently defines zero reset only. Agree the reference, locking and metadata rules with §21 before implementation.

## Open decisions and verification

- Confirm priority mapping, provisional blade binding when the serial is missing, corrections after first capture, campaign boundaries, fewer than four chambers, retakes and imports. Align §§3, 19, 20, 20A and 21 before closure.
- Define tablet retention capacity, recovery after interruption and storage-full behavior. No guaranteed persistence or full mission mirror.
- RTC battery B010 received per owner, awaiting Pi installation. Verify site date and hour offline, after power loss and near midnight. Check time zone, clock validity and correction workflow. Preserve capture time separately from upload time and retain telemetry precision. NOT TESTED.
