# D02.C.05 — Video & Media Pipeline

> V05.A design. When enabled, CAM05 records MJPEG streamcopy in MKV segments (60 s trial). After FINISH encode MP4 H.264, with H.265 as second candidate. Live Preview is independent. Apply §03 V05.A retention and cleanup. Bitrate and load unmeasured.

21 Dec 2026 · Blocks 01–05 approved. [Русский](VideoMedia.ru.md) · [Communication](Communication.md) · [Data Model](DataModel.md) · [Camera §05](../../en/05_Inspection_Cameras.md) · [CAM05 §06](../../en/06_Course_and_Zoom_Camera.md) · [Media Viewer](MediaViewer.md). Design and target profiles only, no camera/runtime/performance qualification.

## 01 · Media architecture and ownership

CAM01/02 (CSI on Pi 5), CAM03/04 (Camera Module 3 on independent Pi Zero 2 W over USB Gadget Ethernet), CAM05 (IADIY USB/UVC course/zoom camera). One owner/acquisition pipeline per physical camera; screens/observers do not reopen hardware. Pi owns originals and metadata, not terminal; SDH only state/diagnostics/metadata, no image bytes. Separate live stream, on-demand Camera Preview, original photo/recording, thumbnail and tablet identification photo. Inspection AF/full-resolution capture has priority over previews; viewing never implicitly records. Store originals on NVMe independent of tablet. Pi performs necessary scaling, encoding, thumbnail/preview and storage; panorama stitching/postprocessing external server.

## 02 · Live transport and codec

Approved main candidate WebRTC/H.264 (Constrained Baseline, low-latency, no B-frames); local-only direct peer connectivity, no obligatory public STUN/TURN/cloud. Verify real iPad mini 5 and Android browser, connection and latency. MJPEG over HTTP simple diagnostic/early fallback; RTSP if useful internally, not compulsory browser transport; HLS not chosen for primary control. No H.265/VP8/VP9/AV1 requirement now. CAM05 vendor specifies 3840×2160 MJPEG at 30 FPS over USB2, not verified on our Pi. Record original compressed MJPEG from single acquisition using streamcopy/remux to NVMe, decode/resize/encode reduced live stream separately. Pi 5 H.264 encode is software; actual concurrent input/record/encode capacity to measure. V4L2, FFmpeg or GStreamer, and MediaMTX as candidate ready-made WebRTC relay; choose minimal compatible implementation based on profiling, do not develop codec/WebRTC server from scratch. [Camera datasheet](https://www.iadiy.com/image/catalog/IADIY/products/camera-module/ZCM8M30M33QX10/8M-motorized-zoom-lens-usb-camera-module-ZCM8M30M33QX10.pdf), [Pi 5 H.264](https://www.raspberrypi.com/documentation/accessories/camera-software.html), [FFmpeg streamcopy](https://ffmpeg.org/ffmpeg.html), [WebRTC codecs](https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Formats/WebRTC_codecs); actual products not tested.

## 03 · Stream profiles and resources

| Profile | Resolution | FPS | Initial bitrate candidate |
|---|---|---:|---|
| LOW | 640×360 | 15 | 0.5–1 Mbit/s |
| NORMAL (default) | 1280×720 | 30 | 1.5–3 Mbit/s |
| HIGH | 1920×1080 | 30 | 3–6 Mbit/s |
| CUSTOM | Configured/qualified | Configured | Configured |

4K reserved for maximum verified original recording, not baseline live. When recording, keep acquisition mode at maximum qualified recording quality; adapt live output without rewriting original. With recording off, lower input mode if beneficial; avoid unnecessary active-camera mode switching. Shedding order: secondary traffic, bitrate, resolution, FPS, hysteretic recovery; operator preference subordinate to resource constraints. Shared encoded stream fanout, not per-client encoder by default; each peer still consumes network bandwidth. Inspector priority, limit/remove slow Observer stream rather than degrade Inspector because of individual Observer. No unbounded old frames; live prioritizes latest display; gaps in recording explicit. Protect control and required inspection capture; optional Mission Video, previews/Observer and background media subordinate. Monitor CPU/RAM buffers/NVMe free and writes/Wi-Fi RTT, loss, bitrate/tablet decode FPS and drops/camera input FPS. Normal ≥25 FPS, glass-to-glass ≤200 ms targets, LOW separately degraded, no unbounded growth or hidden recording gaps. Not measured.

## 04 · Capture, preview and recording

Prepare → individual AF → full-resolution capture → capture-time metadata association → durable original/metadata on NVMe → confirmed result → preview. Stable Media/Frame ID, Mission, Inspection Point, Camera ID, capture time, pose, illumination and camera parameters, other telemetry with validity; not file write time. Remote node retains original until verified durable Pi storage ACK, retransmit same original/reconcile rather than new exposure. PiP only last saved photo, never substitute snapshot of live. Separate Thumbnail, Original and on-demand Live Preview.

**Record Mission Video**: Operation Settings toggle, default OFF, registered configuration, fixed at session START for Mission. On authorized START in MAN/AUTO request local recording, preferably before motion; no starting on rejected request. Maximum verified camera original quality, native compressed MJPEG streamcopy if capacity permits, independent reduced WebRTC live. PAUSE, RESUME, Detailed Inspection, screen switches and tablet loss do not stop recording while Pi/camera/NVMe available and Mission active. Confirmed FINISH finalizes recording and reconciles metadata before durable closure; cancellation of Finish confirmation is not Mission completion. If recording fails warn and mark incomplete; optional recording does not override main photo priority or existing protections. No unannounced downgrade of originals. Manual Record remains where authorized; no second parallel recording if automatic recording already active. Confirmed REC only after Video Service RECORDING. State IDLE, STARTING, RECORDING, FINALIZING, SAVED, ERROR, INCOMPLETE. One logical Recording ID per recording, segments managed as a single recording to operator; actual segment duration/size/container and durability test pending. Completed segment boundaries facilitate recovery, not guarantee power-loss integrity. Resume recovered Mission only on explicit action; new linked segment/recording after interruption, no automatic motion. No automatic full archive transcode or original duplicate for playback.

## 05 · Media delivery, recovery & verification

Proposed authorized HTTPS API prefix /api/v1:
- GET /media/{id}/metadata, /thumbnail, /original, /playback (each under /media/{id}).
- POST /media/live creates permitted Live Session; DELETE /media/live/{id} terminates it. WebRTC signaling/media transport as selected component, no bypass of authorization.
- Media ID, never arbitrary filesystem path; archive/manifest lists in D02.C.06. HTTP Range on supported media for selective playback/seek, not full file download. Compatible derivative on demand if resources and original unsupported; otherwise report unavailable; source immutable. [HTTP Range](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Range_requests).

NORMAL, DEGRADED/DELAYED, FROZEN/LOST, RECOVERING; detect camera input, sequence/timestamps and actual terminal presentation independently; stationary image alone not freeze. Do not replay old frame backlog. Recover live independently; do not automatically restart camera/recording service. Tablet decoder/connection/closing affects viewing, not recording. Camera loss explicitly interrupts both; recording failure preserves available materials and reports gaps. Low free space protects primary photos first. Preserve per recording/segment IDs, Mission ID, start/end, actual format/resolution/FPS, file size, confirmed gaps, completion status and checksum. No hidden gaps or duplicate materials.

G1 media access/recovery/file availability; G2 permissions, viewer controls and START/FINISH/automatic recording; G3 concurrent 4K record + 720p live + CAM01–04 + telemetry + navigation, CPU/RAM/NVMe/network, latency/recovery. Also test browser playback formats and exact camera output, record/drop behavior and protected quality prioritization. G1–G3 NOT TESTED. Next D02.C.06 Storage / Mission / Server Sync.
