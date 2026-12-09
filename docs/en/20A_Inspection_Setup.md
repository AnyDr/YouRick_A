# 20A — Inspection Setup (HUD-01)

[Русский](../ru/20A_Inspection_Setup.md) · English

> YORIK-A · Rev. 1.0 · 08.12.2026 · Registration of the inspection object. Vector mockups define the functional layout; their readings and identifiers are illustrative.

## 20A.1. Purpose

Inspection Setup opens when an authorized operator first connects to the robot. The screen supports entering and confirming the identification of the turbine, blade and chamber, selecting a new or incomplete inspection, displaying turbine inspection progress and adding identification photographs from the operator terminal.

The application uses the common React/TypeScript, HTML/CSS/SVG graphics platform and Web Backend of [20 — Operator HUD](20_Operator_HUD.md). Actual states come from SDH and the inspection catalog on Pi 5. Registration and context changes are performed through the authorized backend in accordance with SCH and Robot Logic. This screen does not directly control equipment. Internet access is not required.

![Inspection Setup — main screen](../assets/20A_HUD_assets/20A_01_Inspection_Setup.svg)

The top Status Tray and menu are inherited from Main HUD. Unlike the FPV screen, this uses an opaque dark background and a full form: object parameters on the left, progress, identification photographs and operator information on the right, with clear and confirm controls below. Smaller screens may scroll the form without losing access to confirmation.

## 20A.2. Fields and autofill

| Field | Control | Purpose |
|---|---|---|
| Inspection Date | Automatic value, confirmed by operator | Date from verified system clock; does not replace actual capture time |
| Wind Farm * | Text and selection from history | Wind farm name |
| Turbine ID * | Text and selection from history | Turbine identifier in selected farm |
| Turbine Type | Text and selection from history | Turbine manufacturer and model |
| Rotor Blade Type | Text and selection from history | Blade model |
| Blade Serial Number * | Text | Actual blade serial number |
| Blade Position | A / B / C | Blade position on rotor |
| Chamber | CH1…CHn | Internal blade chamber under inspection |
| Operator | Text / history | Name or initials; session authorization is verified separately |
| Notes | Multiline text | Additional comments |

Asterisks mark mandatory identification fields for a registered mission. The date must be valid. Empty optional fields are listed in a warning; the operator may confirm their omission. The number of chambers and required additional information are defined for the specific blade type; exact values are refined in practical configuration. Do not substitute arbitrary serial numbers, dates or chambers as actual data.

History and suggestions come from the existing local SQLite Inspection Archive. Selecting a wind farm filters turbines; selecting a turbine suggests known models and related information. New values may be entered manually. Autofill is a suggestion; the operator confirms the actual identification. No separate turbine model database is required. Changing the object must not transfer another object's serial number, chamber, photographs or progress without verification. An incomplete form is stored as a draft and is not considered a registered mission.

## 20A.3. Inspection matrix

The matrix displays blades A/B/C and the actual number of specified chambers. Four chambers and 12 cells in the mockup are an example, not a universal design. If necessary, chamber count and labels are obtained from the object parameters. A cell selects Blade Position and Chamber; these values are synchronized with the form fields. Serial number is verified separately. A blue outline indicates the current selection regardless of the cell status.

| State | Representation | Basis |
|---|---|---|
| COMPLETE | Green check mark | Inspection complete according to Manifest completeness rules |
| INCOMPLETE | Yellow symbol | Unfinished or incomplete pass |
| NOT STARTED | Gray outline | No inspection record for selected context |
| UNKNOWN | Neutral symbol / label | Catalog unavailable or insufficient data |

The Complete / Total counter reflects actual applicable chambers. The sources are the catalog and Manifest; file presence alone does not mean COMPLETE. Status does not depend on whether originals remain locally after verified export. Progress pertains to the selected survey of the object and does not mix independent campaigns; grouping of repeat surveys is refined together with Archive. Selecting a previously surveyed cell again does not change old records or delete images.

## 20A.4. Identification Photos

| Button | Purpose | Indication |
|---|---|---|
| Turbine ID | Turbine nameplate or marking | Accepted images / required images |
| Blade S/N | Serial number plate or marking | Same |
| Root Photos | Additional photographs of blade root | Same; required count configurable |

Pressing a button opens image addition for the selected category: capture with the terminal's built-in camera or select an existing photograph from terminal storage. The browser's native capture/file picker mechanism is preferred, without a separate native application. If an integrated live preview is required, `navigator.mediaDevices.getUserMedia()` may be used with HTTPS, a trusted certificate and camera permission. Availability and quality of the resulting file are verified on Safari on iPad mini 5 and the future Android terminal. If permission is denied, show the reason and retain existing file selection. GPS, OCR and microphone access are not required. No mandatory cloud integration.

![Adding an identification photograph](../assets/20A_HUD_assets/20A_04_Identification_Photos.svg)

### Storage and unified export

1. The terminal transfers the original file provided by the OS/browser over a local secure connection to Pi 5. Do not take a preview screenshot, reduce resolution or re-encode the received original on the robot. If the OS converted the file before transfer, do not claim identity to the sensor file; store the received file and actual format. Preview/thumbnail images are permitted only as derivatives.
2. Storage Service validates the permitted format, size, operation identifier and integrity, and performs reliable storage according to chapter 19. The counter and green status advance only after commit confirmation; a network acknowledgement of data receipt alone is insufficient. Retransmitting the same operation does not create a duplicate; an actual new capture is stored as a new file. On error, inform the operator and allow upload retry.
3. Until form confirmation, photographs belong to the draft with an explicit link to the specified object. Upon registration, they are linked to Mission ID and the respective farm, turbine and blade. Changing the object requires verification of the association; unconfirmed photographs must not be automatically assigned to another object. Turbine-level photographs may be used across several related inspections without mandatory duplication of the original on SSD.
4. On the robot, identification photographs are logically and physically separate from CAM01…CAM05 frames (for example, an `identification/` subdirectory within the object/mission structure). The exact directory tree is coordinated with chapter 19 during integration. Store the unique file ID, category, source TABLET, actual filename/format, size, SHA-256, date/time if reliable data are available, object and Mission ID associations, local availability and export status. Do not assign fictitious distance, angle or robot Camera ID; define naming rules for these materials separately from the mandatory robot frame format.
5. **During export, all identification photographs related to the selected inspection are included in the common photograph list, common export Manifest and unified package of originals alongside robot images.** Separate SSD directories do not imply separate manual export. Category and source are retained for subsequent filtering; each photograph in the common catalog has an unambiguous ID, relative path and hash. If shared material is linked to several missions, inclusion is determined by the selected export scope; identical IDs are not duplicated within one unified package.
6. Integrity checks and recipient confirmation apply to both material types. A missing or untransferred identification file is explicitly recorded in the inventory rather than silently lost. Deletion of a local original is allowed only according to the VERIFIED export rules of chapter 19, accounting for all associations; the index and metadata are retained.

Root Photos 0/6 in the mockup is an example. The exact count and mandatory status of photographs are defined by the inspection profile. Identification photographs do not replace the expected interval frames in the Manifest or increment the counter of completed points.

## 20A.5. Form confirmation

![Incomplete data warning](../assets/20A_HUD_assets/20A_02_Incomplete_Data.svg)

| Form state | Confirm & Continue action |
|---|---|
| All fields filled and valid | Register a new mission or offer continuation of an existing one; proceed to Main HUD |
| Mandatory fields valid, optional fields omitted | List omissions; after explicit confirmation allow registered inspection |
| Mandatory identification incomplete | List omissions; after confirmation open Main HUD for manual checks, without a registered mission |
| Storage error or invalid data | Show error; do not claim successful registration |

Return to Setup closes the warning and retains the form. Continue without data explicitly confirms transition for equipment testing; when mandatory data are present, confirming omitted optional fields does not change the mission to a test category. Manual control and test photographs are allowed in test mode; they are stored separately and not marked as a regular inspection. START of a registered program is blocked until a valid context and required readiness exist. Transition to Main HUD does not itself start motion, image capture or AUTO. Identification validity and record storage are controlled by the backend, not just the HTML form.

Clear Fields clears only the current form after confirmation. It does not delete the archive, registered mission or stored photographs. Drafts/unassociated photographs must remain available for review until explicitly deleted under the specified policy.

## 20A.6. Continuing a previously started inspection

![Selecting an existing inspection](../assets/20A_HUD_assets/20A_03_Existing_Inspection.svg)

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
| A/B/C and CH1…CHn | Blade and chamber selection; active outline; synchronization with matrix |
| Matrix cells | Object selection and display of actual completeness |
| Turbine ID / Blade S/N / Root Photos | Terminal camera or existing file; counter, Pending/Saving/Saved/Error |
| Take photo | Native capture from terminal camera |
| Choose file | Select previously taken photograph; validate and upload |
| Close / Cancel in photo dialog | Close dialog, stop terminal camera stream if used; already confirmed originals are retained |
| Clear Fields | Clear form with confirmation |
| Confirm & Continue | Validate, register, proceed to Main HUD |
| Return to Setup | Correct incomplete fields |
| Continue without data | Explicit confirmation of restricted test mode if mandatory identification is missing |
| Continue Existing | Continue selected mission |
| Create New | Create independent mission |

Color and label reflect actual states; loss of communication does not imply zero progress or incorrect completeness. During storage, repeated confirmation is blocked until the result is received; an unknown request outcome is first reconciled with the backend.

## 20A.8. Lifecycle and integration

| Event | Response |
|---|---|
| First connection | Inspection Setup after authorized connection is established |
| Confirmation | Main HUD in IDLE; registered or test context |
| Brief Wi-Fi interruption | Draft/active mission retained; stale data marked |
| Reconnect | Obtain current context, restore screen; do not create a new mission |
| New inspection via menu | Setup after safe stop/pause of current program |
| Pi 5 restart | Find stored incomplete mission and offer continuation; no automatic motion |

Existing Web Backend, Storage Service, SQLite, SDH/SCH and Configuration Registry are used. No separate service or database is required just for Setup. Initial integration verifies form and validation, manual entry and history, chamber selection, loss/recovery of communication, camera permission and import on both terminal types, original file storage, counters only after commit, mission continuation and unified export of all materials with hash verification. These checks take place during actual integration, without a separate simulation environment.

Practical open parameters: list and mandatory status of additional fields, chamber profiles, Root Photos count, campaign grouping, file formats/limits and naming scheme, exact upload interface and catalog schema, camera availability/photo quality on terminals. Hardware and browser compatibility have not yet been tested. Changes to chapter 19 for the common inventory and identification photograph catalog are checked during cross-document audit; existing robot frame rules remain unchanged.

<<<<<<< HEAD
Related documents: [20 — Operator HUD](20_Operator_HUD.md), [19 — Software Architecture, J.2–J.9](19_Software_Architecture.md), [16 — Safety and Diagnostics](16_Safety_and_Diagnostics.md). Browser camera reference: [MDN getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia). Settings and archive are detailed in their own chapter 20 sections.
=======
Related documents: [20 — Operator HUD](20_Operator_HUD.md), [19 — Software Architecture, J.2–J.9 (RU)](../ru/19_Software_Architecture.md), [16 — Safety and Diagnostics (RU)](../ru/16_Safety_and_Diagnostics.md). Browser camera reference: [MDN getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia). Settings and archive are detailed in their own chapter 20 sections.
>>>>>>> 3474f91986a4a21faef329e494d88df2648f21f7
