# 20A — Inspection Setup (HUD-01)

[Русский](../ru/20A_Inspection_Setup.md) · English

> YORIK-A · Object registration. SVGs are historical illustrations. See [HUD-01](../Build_Development/01_Operator_HUD/InspectionSetup.md) for current decisions.



## Current visual reference

> **Implemented visual reference · 0.1.11-dev · 21 December 2026.** Owner-provided iPad screenshots. TEST fixtures are not real robot measurements or operational permission. OS values, where marked LIVE · OS, were observed at capture time. Screenshots do not qualify hardware, control, transport, persistence or safety. Earlier SVG drawings below are historical design references, not current screenshots.

![Setup](../assets/HUD/Screenshots/IMG_2258.png)

![Incomplete data](../assets/HUD/Screenshots/IMG_2259.png)

![Critical omissions](../assets/HUD/Screenshots/IMG_2260.png)

**Implementation boundary:** Local form/chamber selection and omission confirmation; catalogue, durable identity/Mission IDs, applicability/N/A, RTC, original identification photos, draft reconciliation, stationary PAUSE access and FINISH review pending.

Detailed approved design and outstanding contracts: [InspectionSetup](../Build_Development/01_Operator_HUD/InspectionSetup.md).

## 20A.1. Purpose

Inspection Setup opens when an authorized operator first connects to the robot. The screen supports entering and confirming the identification of the turbine, blade and chamber, selecting a new or incomplete inspection, displaying turbine inspection progress and adding identification photographs from the operator terminal.

The application uses the common React/TypeScript, HTML/CSS/SVG graphics platform and Web Backend of [20 — Operator HUD](20_Operator_HUD.md). Actual states come from SDH and the inspection catalog on Pi 5. Registration and context changes are performed through the authorized backend in accordance with SCH and Robot Logic. This screen does not directly control equipment. Internet access is not required.

[SVG · Current HUD-01](../Build_Development/01_Operator_HUD/HUD-01_Inspection_Setup.svg)

The top Status Tray and menu are inherited from Main HUD. Unlike the FPV screen, this uses an opaque dark background and a full form: date and operator on one row above equal-height columns: object parameters on the left, chamber progress, identification photographs and notes on the right, with clear and confirm controls below. Smaller screens may scroll the form without losing access to confirmation. Keep the form action bar mounted while editing, including the native date picker; field focus alone must not change the layout. Scroll the form within the available viewport.

## 20A.2. Fields and autofill

| Field | Control | Purpose |
|---|---|---|
| Inspection Date * | Automatic value, confirmed by operator | Date from verified system clock; does not replace actual capture time |
| Wind Farm * | Text and selection from history | Wind farm name |
| Turbine Number * | Text / history | Turbine number |
| Turbine Type | Text and selection from history | Turbine manufacturer and model |
| Rotor Blade Type | Text and selection from history | Blade model |
| Blade Serial Number * | Text | Actual blade serial number |
| Blade Position * | A / B / C | Blade position on rotor |
| Chamber * | LE / BWC2 / BWC3 / TE | Display labels for stable CH1–CH4 IDs |
| Operator * | Text / history | Name or initials; session authorization is verified separately |
| Notes | Multiline text | Additional comments |

Asterisks mark critical fields. All three photo categories are critical. Turbine Type and Rotor Blade Type are noncritical. Optional Notes trigger no warning. Never invent missing values. Use the immutable Blade Record ID even when the serial is unknown.

History and suggestions come from the existing local SQLite Inspection Archive. Selecting a wind farm filters turbines; selecting a turbine suggests known models and related information. New values may be entered manually. Autofill is a suggestion; the operator confirms the actual identification. No separate turbine model database is required. Changing the object must not transfer another object's serial number, chamber, photographs or progress without verification. An incomplete form is stored as a draft and is not considered a registered mission.

Current TEST draft: the editable date originates from the terminal clock; no claim of Pi-clock verification or registered Mission. Operator shares the date row; legacy Turbine Name is not an entry or a validation requirement.

## 20A.3. Inspection matrix

Select A/B/C separately and present a single row of four chamber buttons: LE, BWC2, BWC3, TE (CH1–CH4 respectively). Blue selection is independent of progress. Retain the same blade context on chamber changes. Never transfer another blade’s serial or blade-specific images.

| State | Representation | Basis |
|---|---|---|
| COMPLETE | Green check mark | Inspection complete according to Manifest completeness rules |
| INCOMPLETE | Yellow symbol | Unfinished or incomplete pass |
| NOT STARTED | Gray outline | No inspection record for selected context |
| UNKNOWN | Neutral symbol / label | Catalog unavailable or insufficient data |
| N/A | Disabled cell | Chamber absent by design, excluded from progress |

The Complete / Total counter reflects actual applicable chambers. The sources are the catalog and Manifest; file presence alone does not mean COMPLETE. Status does not depend on whether originals remain locally after verified export. Progress pertains to the selected survey of the object and does not mix independent campaigns. Selecting a previously surveyed cell again does not change old records or delete images. Use a unique Campaign ID and start date. Keep both across midnight. A new campaign gets a new ID even on the same date.

## 20A.4. Identification Photos

| Button | Purpose | Indication |
|---|---|---|
| Turbine ID | Turbine nameplate or marking | Accepted images / required images |
| Blade S/N | Serial number plate or marking | Same |
| Root Photos | Six overlapping views around the root | Accepted / 6 |

For existing images use the shared viewer with Previous, Next, Close, Retake and Add Photo for incomplete sets. For a new image offer capture with the terminal's built-in camera or select an existing photograph from terminal storage. The browser's native capture/file picker mechanism is preferred, without a separate native application. If an integrated live preview is required, `navigator.mediaDevices.getUserMedia()` may be used with HTTPS, a trusted certificate and camera permission. Availability and quality of the resulting file are verified on Safari on iPad mini 5 and the future Android terminal. If permission is denied, show the reason and retain existing file selection. GPS, OCR and microphone access are not required. No mandatory cloud integration.

[SVG · Adding an identification photograph](../assets/20A_HUD_assets/20A_04_Identification_Photos.svg)

### Storage and unified export

1. The terminal transfers the original file provided by the OS/browser over a local secure connection to Pi 5. Do not take a preview screenshot, reduce resolution or re-encode the received original on the robot. If the OS converted the file before transfer, do not claim identity to the sensor file; store the received file and actual format. Preview/thumbnail images are permitted only as derivatives.
2. Storage Service validates the permitted format, size, operation identifier and integrity, and performs reliable storage according to chapter 19. The counter and green status advance only after commit confirmation; a network acknowledgement of data receipt alone is insufficient. Retransmitting the same operation does not create a duplicate; an actual new capture is stored as a new file. On error, inform the operator and allow upload retry.
3. Until form confirmation, photographs belong to the draft with an explicit link to the specified object. Upon registration, they are linked to Mission ID and the respective farm, turbine and blade. Changing the object requires verification of the association; unconfirmed photographs must not be automatically assigned to another object. Turbine-level photographs may be used across several related inspections without mandatory duplication of the original on SSD.
4. On the robot, identification photographs are logically and physically separate from CAM01…CAM05 frames (for example, an `identification/` subdirectory within the object/mission structure). The exact directory tree is coordinated with chapter 19 during integration. Store the unique file ID, category, source TABLET, actual filename/format, size, SHA-256, date/time if reliable data are available, object and Mission ID associations, local availability and export status. Do not assign fictitious distance, angle or robot Camera ID; define naming rules for these materials separately from the mandatory robot frame format.
5. **During export, all identification photographs related to the selected inspection are included in the common photograph list, common export Manifest and unified package of originals alongside robot images.** Separate SSD directories do not imply separate manual export. Category and source are retained for subsequent filtering; each photograph in the common catalog has an unambiguous ID, relative path and hash. If shared material is linked to several missions, inclusion is determined by the selected export scope; identical IDs are not duplicated within one unified package.
6. Integrity checks and recipient confirmation apply to both material types. A missing or untransferred identification file is explicitly recorded in the inventory rather than silently lost. Deletion of a local original is allowed only according to the VERIFIED export rules of chapter 19, accounting for all associations; the index and metadata are retained.

One Turbine ID photo per turbine per campaign. Capture a fresh Blade S/N ×1 and Root Photos ×6 per blade. These do not increment Manifest point counts. On Retake replace the active frame only after Pi commit. Keep the prior original as Superseded. Default reports use the active version. Keep tablet reserves separate from PWA cache. Under storage pressure discard oldest confirmed copies first, never automatically discard unconfirmed originals. On reconnection verify robot, session and operation outcome. Automatically retry missing transfers with the same Operation ID.

## 20A.5. Form confirmation

[SVG · Incomplete data warning](../assets/20A_HUD_assets/20A_02_Incomplete_Data.svg)

| Form state | Confirm & Continue action |
|---|---|
| All fields filled and valid | Register a new mission or offer continuation of an existing one; proceed to Main HUD |
| Noncritical omissions only | One entry warning, Continue |
| Any critical omission | One compact entry warning grouping required fields, unverified photo counts and noncritical omissions. Require one explicit Continue anyway confirmation. |
| Storage error or invalid data | Show error; do not claim successful registration |

Use one validation result across form exits. Return to Setup retains input. After confirmation allow MAN and AUTO subject to §21. Entry never starts motion or capture. At Finish list only remaining critical omissions with screen, fields and photo counts. Go to Setup opens HUD-01, scrolls to the first gap and highlights every affected item. Finish Inspection explicitly confirms closure with gaps. Never delay STOP or storage. Allow additions and confirmed, audited corrections per §19.

Clear Fields clears only the current form after confirmation. It does not delete the archive, registered mission or stored photographs. Drafts/unassociated photographs must remain available for review until explicitly deleted under the specified policy.

## 20A.6. Continuing a previously started inspection

[SVG · Selecting an existing inspection](../assets/20A_HUD_assets/20A_03_Existing_Inspection.svg)

If an incomplete inspection matches the selected object and chamber, show its date, state, progress and last recorded distance. If several records match, allow selection of the appropriate record rather than choosing arbitrarily.

- Continue Existing — retain Mission ID, original identification and Manifest; work with missing/incomplete Capture Points according to chapter 19. New actual frames receive new Frame IDs. A repeat pass and coordinate recovery require operator verification.
- Create New — separate mission with its own Mission ID and Manifest; retain the previous record. Do not overwrite files.
- Cancel / Close — return to the form without changing the active context.

The last stored distance is historical information, not the current coordinate after shutdown, relocation or slip. After the first frame, identification of a registered mission is not changed silently; corrections follow a separate explicit procedure. When switching between missions, complete/pause the current program and confirm a safe state; do not carry over control commands.

## 20A.7. Interface elements and states

| Element | Action / change |
|---|---|
| Wi-Fi, DJI, A/B, SYS, Camera, MEM, Audio | Common Status Tray indicators and actions according to chapter 20; no separate duplicate sources |
| Menu | Access to auxiliary screens |
| Inspection Date | Shows date; on clock error, INVALID/warning rather than inventing a date |
| Dropdown fields | History selection or free entry, Empty/Filled/Invalid |
| A/B/C and CH1–CH4 | Blade selector and one row of chamber buttons |
| Chamber buttons | Object selection and display of actual completeness |
| Turbine ID / Blade S/N / Root Photos | Terminal camera or existing file; counter, Pending/Saving/Saved/Error |
| Take photo | Native capture from terminal camera |
| Choose file | Select previously taken photograph; validate and upload |
| Close / Cancel in photo dialog | Close dialog, stop terminal camera stream if used; already confirmed originals are retained |
| Clear Fields | Clear form with confirmation |
| Confirm & Continue | Validate, register, proceed to Main HUD |
| Return to Setup | Correct incomplete fields |
| Continue | Acknowledge warning without bypassing operational checks |
| Continue Existing | Continue selected mission |
| Create New | Create independent mission |

Color and label reflect actual states; loss of communication does not imply zero progress or incorrect completeness. During storage, repeated confirmation is blocked until the result is received; an unknown request outcome is first reconciled with the backend.

## 20A.8. Lifecycle and integration

| Event | Response |
|---|---|
| First connection | Open Inspection Setup for the controlling Operator after synchronization. No mission changes by Observer. |
| Confirmation | Main HUD in IDLE; registered or test context |
| Brief Wi-Fi interruption | Draft/active mission retained; stale data marked |
| Reconnect | Obtain current context, restore screen; do not create a new mission |
| New inspection via menu | Setup after safe stop/pause of current program |
| Pi 5 restart | Find stored incomplete mission and offer continuation; no automatic motion |

Existing Web Backend, Storage Service, SQLite, SDH/SCH and Configuration Registry are used. No separate service or database is required just for Setup. Initial integration verifies form and validation, manual entry and history, chamber selection, loss/recovery of communication, camera permission and import on both terminal types, original file storage, counters only after commit, mission continuation and unified export of all materials with hash verification. These checks take place during actual integration, without a separate simulation environment.

D02.C will specify formats, limits, import parameters, transfer contract and catalog schema. Terminal checks are pending.

Related documents: [20 — Operator HUD](20_Operator_HUD.md), [19 — Software Architecture, J.2–J.9](19_Software_Architecture.md), [16 — Safety and Diagnostics](16_Safety_and_Diagnostics.md). Browser camera reference: [MDN getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia). Settings and archive are detailed in their own chapter 20 sections.

[Mission Lifecycle](../Build_Development/01_Operator_HUD/MissionLifecycle.md) is the final D02.B policy.

On turbine or blade selection, check catalogue history across campaigns, including records after verified local original removal. For a match, warn with the latest known date and matching identity and allow explicit continuation or cancellation. Do not block a new inspection or automatically activate an older Mission.

## Approved follow-up — offline Turbine Catalogue

Central server is authoritative for the catalogue; robot retains a versioned offline copy (revision, last successful sync, stable IDs). Park → turbine → blade model/designations → applicable chambers. The operator selects the actual object, blade and chamber; turbine properties and applicability come from the catalogue. Inspector enters blade serial and required identification photos; existing operator/date sources remain. Freeze the selected catalogue identity/revision per Mission. Missing/unavailable catalogue entries and conflicts require an explicit policy before implementation; do not silently invent identities. Catalogue sync shares the lightweight metadata operation, not the original media transfer. Implementation pending.
