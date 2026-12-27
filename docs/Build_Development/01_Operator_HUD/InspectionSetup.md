# D02.B.04 · HUD-01 Inspection Setup

[Русский](InspectionSetup.ru.md) · [Progress](Developing.md) · [§20A](../../en/20A_Inspection_Setup.md)

D02.B.04.01–10 approved. [800 × 600 mockup](HUD-01_Inspection_Setup.svg) with illustrative data. Implementation and G1–G3 NOT TESTED.

## Accepted decisions

- Keep the two columns, shared vertical scroll, Status Tray, validation summary and blue Confirm & Continue. Use the same validation result in the form and dialogs. One A/B/C selector and one row of four chamber buttons (LE, BWC2, BWC3, TE, mapping to CH1–CH4). Date and operator share the top row; equal-height columns contain five identification fields and chamber/photo/notes groups. No expansion beyond four chambers in this revision.
- Preserve full values. End overflowing single-line display text with three dots. On focus show the editable value with caret scrolling. Keep the label and input above the keyboard, support Next/Done where available and dismissal by tapping outside. Keep the bottom form bar mounted during input and date selection; do not reflow the grid on focus. Keep the form scrollable in the available viewport. Keep applicable safety controls accessible.
- Turbine Number is the visible turbine identifier; retain any legacy name in the data model without requiring manual entry. Reuse the identifier and one Turbine ID photo across blades A/B/C of the same turbine in the same campaign. For each new blade take a fresh Blade S/N photo and six overlapping Root Photos. Link the set to that blade’s unique serial. Changing chambers on that blade retains context in one selection. Never carry another blade’s serial or blade-specific images forward.
- Preserve originals and available telemetry with source, time and validity. Do not assign a robot travel position to root photos. Open existing photos in the common viewer with Previous, Next, Close and Retake. Explain camera permission denial. Offer Add Photo for incomplete sets. On Retake switch the active image only after Pi confirms durable storage. Preserve the previous original as Superseded with history. Default reports use the active version.
- Transfer tablet originals to Pi with durable confirmation and duplicate protection per §20A. Retain tablet copies as a local reserve after confirmation, separate from the PWA shell cache. Reclaim space only under storage pressure and only for confirmed copies. Never automatically discard an unconfirmed original. Pi remains the authoritative archive. Reclaim the oldest confirmed app copies first.

## Incomplete inspection data

Critical data include Inspection Date, Wind Farm, Turbine Number, Blade Serial Number, Blade Position, Chamber, Operator (inspector independent of login), Turbine ID Photo, Blade S/N Photo and six Root Photos. Noncritical fields are Turbine Type and Rotor Blade Type. Optional Notes never trigger warnings.

- Use one validation result across all in-app exits. Label the forward action Continue. Missing documentation alone does not force test mode. Both MAN and AUTO inspections remain available after confirmation. A valid mission record, applicable operational inputs, storage readiness, authority and all safety checks still apply.
- At entry show one compact warning for missing data, including mixed or critical omissions: group required fields, unverified photo counts and noncritical fields. One explicit Continue anyway confirmation; Return to Setup retains the draft. Do not repeat noncritical omissions at completion.
- On Finish recheck current critical omissions. Name HUD-01 Inspection Setup and each missing field or photo count. Allow correction or require explicit confirmation before finalizing with gaps. Never delay STOP, protective actions or durable writes. Keep missing data visible in records. Confirmation does not establish completeness. Go to Setup opens HUD-01, scrolls to the first omission and highlights every affected field and photo category.

## Identity and corrections

An immutable internal Blade Record ID links blade data, missions and photos even with an unknown serial. Mark the record incomplete without inventing a serial. Allow missing data and photos to be added whenever form access is safe, including after the first frame. Require separate confirmation to correct a populated value. Log old and new values. Preserve original files, IDs and capture history.

## HUD-02 handoff

One Distance widget per §20.C.6. Large Blade Station, small Start Offset. Show Travelled Distance only if space permits. Tap to expand the offset editor like Max Speed. Tap outside to collapse without applying edits.

## Campaign, time and storage

- Anchor each campaign to its local start date and a unique Campaign ID. Keep both when continuing the next day. A new campaign on the same turbine gets a new ID even on the same date. Preserve individual capture timestamps.
- Mark structurally absent chambers N/A, disable selection and exclude them from the denominator. Unknown status is distinct. Three blades with three applicable chambers each give nine eligible cells.
- Check Pi time against the RTC and terminal, accounting for time zones. Warn when the Pi and terminal differ by more than 5 minutes. Never set Pi time automatically from the tablet.
- On reconnect to the same robot after session verification, reconcile unconfirmed operations and automatically retry missing transfers with the original Operation ID. Count only durable Pi saves. Report full storage without discarding pending photos. PWA reserve persistence is not guaranteed.
- Substitute Blade Record ID in the filename when the serial is missing. Mark the missing serial explicitly in metadata. Later corrections never automatically rename committed originals.

## Grouped checks · NOT TESTED

- G1 · Continue across midnight, create a second campaign on the same date, check clock, draft, interrupted transfer without duplicates and stable frame links before and after serial correction.
- G2 · Check matrix, N/A, keyboard, entry and Finish warnings, Go to Setup, edit history, retakes and no control transfer on navigation. No hardware commands.
- G3 · Check repeated uploads, storage pressure, eviction order and retention of pending originals.

- RTC battery B010 received per owner, awaiting Pi installation. Verify site date and hour offline, after power loss and near midnight. Check time zone, clock validity and correction workflow. Preserve capture time separately from upload time and retain telemetry precision. NOT TESTED.

[Mission Lifecycle](MissionLifecycle.md) is the final D02.B policy.

On turbine or blade selection, check catalogue history across campaigns, including records after verified local original removal. For a match, warn with the latest known date and matching identity and allow explicit continuation or cancellation. Do not block a new inspection or automatically activate an older Mission.



## Current approved follow-up

[Inspection Setup](../../en/20A_Inspection_Setup.md#approved-follow-up--offline-turbine-catalogue). See the new requirement; previous contracts remain valid unless explicitly superseded. No implementation.
