# SubS05 · Vision and data

## Current checkpoint — 24 December 2026

**Scope:** first CAM-01 (inspection camera, not CAM-05) on Pi 5 CSI. Camera Manager and media/data contracts remain hardware-independent. No source, service, network, authentication, control or actuator changes. RP-CAM-01 and other cameras remain deferred until first-camera acceptance.

- V01.A/B audit: GitHub baseline `9d29346`; target `526e2e8` differs only by documentation. Pi 5 Rev 1.1 ARM64, Debian 13.8, kernel 6.18.65+rpt-rpi-2712, Python 3.13.5, libcamera 0.8.0+rpt20261104, Picamera2 0.3.39, rpicam-apps 1.15.0; native imports OK, auto-detection enabled, NVMe ext4 with 872 GiB available at audit.
- V01.C: owner explicitly retained the temporary isolated Pi Restart/Shutdown exception for the single CSI-powered camera bench only. Pi remains isolated from all other robot hardware; no power request during capture/write. Shut down and physically disconnect supply before CSI handling. Reassess/disable exception before other robot hardware integration; not operational robot shutdown.
- V02 PASS: IMX708 registered by libcamera/Picamera2, stable device path `/base/axi/pcie@1000120000/rp1/i2c@80000/imx708@1a`, index 0; 4608×2592 10-bit sensor mode available. Two unhandled control notices observed during probe; no observed registration failure. Web service active, CPU 36.7 °C, throttled=0x0.
- V03.A PASS (capture only): full-resolution JPEG, 3.3 MiB; camera estimated 16.86 lx, 66.645 ms exposure, 11.253× analogue gain, AF Idle / AE Searching on the saved frame. Mode-switch CLI capture lacked temporal denoise; focus/exposure confirmation not established.
- V03.B PASS for bench lighting comparison: three independent CLI captures per condition, `rpicam-still` 1.15.0, 4608×2592 JPEG quality 100, ZSL, AF auto + autofocus-on-capture, automatic AE/AWB. All nine JPEGs and associated JSON checked in supplied archive `CAM01_Lighting_20261224_171904.zip` (originals held by owner; no binary files in Git). All nine AfState=2, AeState=2. DNG requested, not supplied or inspected. Individual AF duration not measured.

| Series | Camera estimated lx | Exposure ms | Analogue gain | Digital gain | AWB CCT K | FocusFoM |
|---|---:|---:|---:|---:|---:|---:|
| L01 ambient | 22.9 | 66.645 | 9.253 | 1.007 | 2597 | 1717 |
| L02 spotlight | 430.4 | 17.675 | 1.499 | 1.001 | 5105 | 2986 |
| L03 diffuse | 365.2 | 26.798 | 1.499 | 1.001 | 4968 | 1820 |

Three-frame means, not calibrated light measurements. L02 improves exposure but produces local glare/shadow; pixels with any JPEG channel ≥250: 1.356% in L02 vs 0.014% in L03 (not sensor clipping). L03 best overall illumination uniformity; slight magenta cast observed. Fine text readable; no calibrated resolution/defect target. Paper orientation changed between L01/L02; compared unchanged objects. FoM depends on texture and illumination, not an absolute sharpness metric. Initial 350–450 camera-estimated lx is a test reference only, not a production illumination specification.

### V03.C — Diffuse-light optimization (active)

Owner confirmed bench geometry: HoneyComb lamp placed on its side immediately behind camera, camera-to-door 1.00 m, lamp-to-door 1.10 m; door distance is not necessarily the distance to every test object. Lamp brightness and white-temperature setpoints adjustable; actual L03 setpoints, electrical power, calibrated illuminance, CCT and spectral quality not yet supplied. AWB CCT estimate above is distinct from lamp setpoint and measured CCT. HoneyComb RGB source is a bench reference, not a substitute for the planned COB CCT inspection lighting (§08).

Owner approved retaining diffuse illumination and finding best attainable inspection detail using capture settings and non-destructive post-processing. Establish reference images at recorded lamp brightness/CCT; vary brightness and CCT separately, then exposure/gain, AF and ISP/RAW processing. Preserve originals, record derivative settings, verify fine-detail retention / artefacts. Do not equate sharpened edges with new information or use generative reconstruction. Compare repeated frames; assess calibrated detail/representative composite targets before setting a production quality threshold.

**Next exact action:** L04 — at unchanged lamp CCT and geometry, record previous L03 brightness/CCT and test higher normal lamp brightness (if already maximum, report and select next variable), same CLI settings, three frames. Then optimize exposure/gain and white balance; RAW/DNG and sharpening comparison separately.

**Decision gate:** V04.G — ACCEPT / OPTIMIZE / REPLACE based on measured inspection quality; currently OPTIMIZE, no replacement decision. V05 storage qualification, V06 camera service/live preview, V07 registry, V08 acceptance remain open. No operational media service, actuator control, full Vision hardware qualification or code implementation claimed.

[§03](../../en/03_Storage.md) · [§05](../../en/05_Inspection_Cameras.md) · [§06](../../en/06_Course_and_Zoom_Camera.md) · [§08](../../en/08_Inspection_Lighting.md) · [§19](../../en/19_Software_Architecture.md) · [Video & Media](../01_Operator_HUD/VideoMedia.md)
