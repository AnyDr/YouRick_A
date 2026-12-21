# D02.B.07 · HUD-04 Media Viewer

[Русский](MediaViewer.ru.md) · [Progress](Developing.md) · [§20.F](../../en/20_Operator_HUD.md)

Design approved (5/5); the existing HUD-04 identifier is retained. Implementation and acceptance pending.

## 1 · Shared layout

One viewer for HUD-01 identification/root photos, HUD-03 latest capture, HUD-06 Inspections and Files. Display original aspect ratio fitted to maximum available area, dark unused margins; no permanent telemetry, control gestures or program bar in IDLE/PAUSE. Close and Annotation remain accessible; contextual controls only. Archive in RUN retains Status Tray and Mission Control Bar per §20B; manual gestures cancelled, supervised AUTO may continue only with existing admission. Critical alerts, monitoring and protections active in all contexts. Files is a read-only media directory browser within HUD-06, scoped to approved NVMe material root, not Linux filesystem root; no implicit continuous video recording.

![Reference: photo](HUD-04_Media_Viewer.svg)

![Reference: annotation](HUD-04_Annotation.svg)

Illustrative 800 × 600 photos, HUD-03 context; dimensions and colors tuned on actual terminal; neither running app nor actual defect image. Video and list-context controls described below.

## 2 · Media Annotation

One compact Annotation panel: Marker, Rectangle, Note; optional text on marker/rectangle. Select, create, edit, delete and show/hide marks. Video pauses for creation; link to playback position; choosing a mark seeks to its relevant time. No modification of original. Store separately alongside existing archive metadata, not extra DB or permanently composited duplicate. Annotation ID, stable Media ID/Frame ID, type, normalized coordinates in original oriented image space, video-relative timestamp where applicable, comment, author, created/modified. Bind via stable identity, not current path or viewport; annotate a Files item without inventing inspection/telemetry (registered media record as needed). Operator authorized edits only, no Archive access for Observer. Preserve annotations in catalogue after verified local-original deletion; export alongside telemetry and manifest. Changed notes update metadata revision and require synchronization; old receipt does not verify changed metadata.

## 3 · Zoom, gestures & playback

Fit on open, pinch zoom and one-finger pan enlarged image; double tap Fit/1:1, no zoom beyond native 1:1 unless fit itself requires enlargement. Single tap reveals/hides contextual controls; × always reachable. Relative coordinates track image under scale/pan/orientation, text/editor stays readable. In annotation mode selected tool owns single-touch creation/edit; pinch for zoom, no accidental mark. No swipe to paginate. Video uses same image gestures; minimal play/pause, seek bar, position/duration, mute only if audio exists. Translucent controls hide on inactivity, keep relevant ones available when paused/editing. Playback and viewing do not modify originals, create recordings or perform editing/transcoding. Supported formats/codecs and actual iPad/Android behavior in D02.C/D.

## 4 · Navigation & context

| Control | HUD-01 | HUD-03 | Inspections | Files |
|---|---|---|---|---|
| Close, zoom/pan, Annotation | Yes | Yes | Yes | Yes |
| Previous/Next | Existing category | — | Current filtered list | Current folder of supported media |
| Retake | Yes | — | — | — |
| Playback | — | — | Video only | Video only |

Show previous/next only with available neighbor. Fit and reset annotation editing on media change; do not carry transform. Return to calling folder/list, selection, filters and scroll. Save completed annotation individually after confirmation, no bulk Apply; unfinished changes require save/discard decision before close/paging. On save failure preserve draft for retry without claiming persistence. HUD-01 Retake replaces active photo only after durable new original, supersedes old with annotations preserved; never copy marks onto new file. HUD-03 close and CAPTURE again, new original; restore achieved camera/light context and fresh gesture. Viewer issues no PAUSE/RESUME/motion/camera requests on navigation. RUN exception as §1.

## 5 · Failures & grouped acceptance

Missing/corrupt/unsupported file displays reason and ×; load selected item only, stream video from Pi with bounded resources, release on close, no full archive copy or persistent original duplicate on tablet. Connection Recovery reused. Verify annotation save result; no silent lost/duplicate edits on recovery. Preserve original hash and metadata after removal; new annotation revision included in export. Control/critical processing takes priority.

G1: missing files, reconnect, durable annotation and context recovery. G2: gestures, navigation, Retake, permissions, anchor coordinates at zoom/position, video timestamp, context and no unintended commands; persist marks across restarts. G3: large originals, video playback, memory/queues, repeated transitions under load. Original hash identical before/after view and edit. Verify latest metadata revision in export and retention after authorized deletion. Use G1–G3 and §18 evidence, no tests passed yet.

Next: HUD-05 System Status. Files details and archive lifecycle remain for HUD-06.



## Current approved follow-up

[Inspection Archive](../../en/20D_Inspection_Archive.md#approved-follow-up--direct-viewer-and-separate-synchronization). See the new requirement; previous contracts remain valid unless explicitly superseded. No implementation.
