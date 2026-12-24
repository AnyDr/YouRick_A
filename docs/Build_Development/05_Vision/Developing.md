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

Owner confirmed bench geometry: HoneyComb lamp on its side immediately behind camera, camera-to-door 1.00 m, lamp-to-door 1.10 m; door distance is not necessarily the distance to every test object. Lamp brightness at maximum normal setting (100%), initial White Light parameter at boot default, geometry unchanged for L04–L08B. HoneyComb V1.5 source review confirmed nominal CCT range 2700–6500 K, 100 K per encoder detent, 4000 K boot default; RGB anchors are experimental, not physically measured CCT. L07/L08/L08B nominal setpoints 3500/6500/5500 K respectively. No calibrated illuminance, CCT, spectral quality or electrical power measurement. HoneyComb RGB source is a bench reference, not a substitute for planned COB CCT inspection lighting (§08).

**Exposure sweep:** full-resolution 4608×2592, JPEG quality 100, ZSL, RAW DNG requested, AF and automatic WB; requested gain 1, measured minimum observed analogue gain 1.122807×, digital gain ≈1. All three captures per L04–L06 and L07–L08B reported AfState=2, AeState=0 (manual exposure). 

| Series | Exposure ms | Estimated lx | FocusFoM | JPEG any channel ≥250 (%) | DNG samples at 65535 (%) |
|---|---:|---:|---:|---:|---:|
| L04 4000 K | 39.987 | 357.0 | 2250 | 0.023 | 0.00060 |
| L05 4000 K | 49.977 | 349.1 | 3357 | 0.075 | 0.00340 |
| L06 4000 K | 59.994 | 345.9 | 4722 | 9.828 | 0.00959 |

L05 provisional diffuse-light JPEG reference; L06 retains useful RAW headroom, but 2.542% of JPEG pixels have at least one channel at 255 (vs 0.040% L05), principally blue. No convincing additional resolvable text detail at 1:1 from L06. FoM is exposure-dependent; not a resolution measurement.

**Nominal lamp CCT sweep:** fixed 49.977 ms / 1.122807× / 1.000442×, same capture options and brightness. Three JPEGs/JSON per condition, one middle DNG per condition examined, including L05 reference.

| Series | Nominal K | Estimated lx | AWB estimate K | AWB R/B gain | FocusFoM | JPEG any ≥250 (%) | JPEG any =255 (%) | DNG =65535 (%) |
|---|---:|---:|---:|---|---:|---:|---:|---:|
| L07 | 3500 | 313.4 | 4513 | 1.864 / 1.860 | 2865 | 0.0291 | 0.0192 | 0.00156 |
| L05 | 4000 | 349.1 | 5224 | 2.016 / 1.692 | 3357 | 0.0745 | 0.0403 | 0.00340 |
| L08C | 4500 | 373.0 | 6213 | 2.241 / 1.546 | 3793 | 4.7552 | 0.1576 | 0.00492 |
| L08B | 5500 | 417.6 | 7776 | 2.554 / 1.406 | 4576 | 14.070 | 6.3633 | 0.00861 |
| L08 | 6500 | 441.9 | 7853 | 2.572 / 1.400 | 5168 | 20.097 | 8.4116 | 0.01336 |

JPEG saturation predominantly blue (6.232%/8.249% at 255 for 5500/6500 K). Identical relatively homogeneous door ROI (x=2000–3099, y=1800–2199 in native JPEG coordinates): mean RGB 209/218/220, 221/221/237, 241/228/254, 242/239/254 respectively. RAW black-subtracted green-plane mean signals in same ROI approx. 37268, 40561, 47326, 50492 DNG counts; R signal approx. 17784, 18930, 18396, 18552. The colder light raised mainly G/B signal, not R. Relative Gaussian high-pass residual on G planes (sigma 1 Bayer-plane pixel, 4-pixel border excluded) 1.226%, 1.211%, 1.145%, 1.136% respectively; this includes surface texture and is not pure sensor noise or calibrated SNR. DNG 16-bit container, native sensor mode 10-bit. Strong magenta/blue cast at colder settings, no convincing additional readable characters in the compared native text crop. Door not a calibrated neutral target; color accuracy and defect resolution not qualified.

**Evidence:** owner archives CAM01_L04_Comparison.zip, CAM01_Exposure_Comparison.zip and CAM01_CCT_Comparison.zip; originals remain outside Git. JPEG metrics are means of three images, DNG metrics one middle frame per series. Preserving RAW and evaluating ISP/AWB separately is necessary: JPEG channel clipping can be extensive even with little RAW saturation. Estimated Lux and FoM alone are insufficient for Adaptive Lighting Manager; consider per-channel highlight statistics, ROI luminance, exposure/gain, and independently assessed focus/detail. These are bench findings, not new production thresholds.

**Manual WB (L09):** same 4500 K nominal illumination and capture settings as L08C, `--awbgains 2.30,1.35`. Experimental gains derived from the black-subtracted Bayer signal ratios on the door ROI, not calibrated colorimetry. All three metadata reports matched gains, AF Focused, exposure and analogue/digital gain unchanged. CCM and reported CCT changed (6875 K, not measured lamp CCT). Estimated lx 365.8 vs 373.0; FocusFoM 3711 vs 3793. 

| Measurement | L08C AWB | L09 manual WB |
|---|---:|---:|
| JPEG any channel ≥250 (%) | 4.7552 | 0.1806 |
| JPEG any channel =255 (%) | 0.1576 | 0.0774 |
| JPEG blue channel =255 (%) | 0.1011 | 0.0241 |
| ROI mean JPEG RGB | 230/223/248 | 232/228/229 |
| DNG samples =65535 (%) | 0.00492 | 0.00460 |
| ROI black-subtracted DNG G mean | 42837 | 42542 |

Near-saturation fell 96.2%, with approximately unchanged RAW green signal (−0.7%); compared native text crop retained readability and reduced magenta cast, no demonstrated new resolvable detail. JPEG metrics three-frame means, DNG one middle sample each. Relative G high-pass residual 1.183% vs 0.982%; WB is downstream of RAW and cannot be credited with this change (focus/texture/capture variation not isolated). Evidence: CAM01_L08C_Comparison.zip and CAM01_L09_Comparison.zip. L09 (4500 K, 50 ms, actual gain 1.123×, manual R/B 2.30/1.35) becomes provisional JPEG reference for current bench; L05 retained as automatic reference. 

**L09B 6500 K manual WB:** R/B gains 2.72/1.10, 50 ms, same exposure/gain as L08. JPEG near-saturation 20.097% → 8.1984%, any channel at 255: 8.4116% → 1.0213%; blue at 255: 8.2488% → 0.0777%, red at 255: 0.2044% → 0.9963%. RAW saturation 0.01336% → 0.01333%; compared to L09, RAW door G/B signal increased 18.7%/46.3%, R only 1.4%. No convincing gains in native fine text readability; L09 remains provisional JPEG reference and L09B retained for RAW processing. Evidence CAM01_L09B_Comparison.zip.

**ISP Sharpening sweep L10:** 4500 K, 100% lamp, unchanged 50 ms / 1.123× / WB 2.30/1.35, 3 captures per series, ZSL, AF Focused in all frames. L09 default sharpness 1 reference; L10A/B/C requested 0/2/4. Lens positions differ slightly (AF variation not isolated). Sharpness not reported in supplied metadata; commanded setting and JPEG changes observed. 

| Series | Sharpness | Mean JPEG MiB | Door luminance HP RMS (8-bit DN) | Text gradient p95 (DN/pixel) | Printed line dip (DN) | Bright overshoot before/after line (DN) |
|---|---:|---:|---:|---:|---:|---|
| L10A | 0 | 3.857 | 0.460 | 30.32 | 62.28 | 0.09 / -1.05 |
| L09 | 1 | 4.225 | 0.648 | 35.98 | 69.75 | 3.16 / 1.76 |
| L10B | 2 | 4.818 | 1.196 | 38.75 | 73.71 | 4.74 / 3.21 |
| L10C | 4 | 5.837 | 2.385 | 42.47 | 79.00 | 6.74 / 4.78 |

Metrics: three-frame means, native door ROI as above, JPEG luminance residual after Gaussian sigma=1 pixel (4-pixel border excluded), text ROI x=2850–3349/y=1140–1429, Sobel magnitude p95 (kernel scale 1/8); first horizontal rule x=2880–3000 aligned by darkest sample within y=1164–1191 for each column, dip relative to mean far flanks (offsets −10…−7 and +7…+10), overshoot from local maxima −5…−3 and +3…+5 relative to corresponding flank. These are local scene metrics, not MTF or sensor noise measurements. DNG G residual ≈0.98–0.99% across all four middle frames; JPEG high-frequency residual rises 85%/268% at sharpness 2/4 vs 1, gradient p95 increases only 7.7%/18.0%. At 4 visible grain and stronger edge halos, no convincing new resolvable characters. Keep 1.0 provisional archival JPEG reference; 2.0 candidate for display enhancement only; 0.0 useful for classical processing comparison. Evidence CAM01_Sharpening_Comparison.zip; no calibrated resolution target.

**ISP Noise Reduction L11:** L09 Auto vs L11A `--denoise off` and L11B `--denoise cdn_off`, 4500 K, same 50 ms, actual gain 1.123×, WB 2.30/1.35, sharpness 1. Three JPEGs per series, one central DNG. AF Focused in all frames, lens position variations not isolated. Modes requested through CLI, not independently reported in JSON.

| Mode | JPEG MiB | Door Y HP RMS (DN) | Door Cb/Cr HP RMS (DN) | Text gradient p95 (DN/pixel) | JPEG any ≥250 (%) | DNG G HP residual (%) |
|---|---:|---:|---|---:|---:|---:|
| Auto | 4.225 | 0.665 | 0.269 / 0.230 | 35.98 | 0.1806 | 0.982 |
| Off | 5.883 | 1.404 | 0.345 / 0.302 | 36.55 | 0.1501 | 0.979 |
| CDN off | 4.253 | 0.684 | 0.266 / 0.188 | 36.48 | 0.1471 | 0.987 |

Same ROIs as L10; Y/Cb/Cr from PIL JPEG conversion independently filtered with Gaussian sigma 1 pixel, 4-pixel border excluded; not identical rounding to PIL L conversion in L10. JPEG three-frame means and DNG one sample. Off increases Y residual by 111% and size by 39% for only 1.6% increase in text gradient p95. No convincing additional readable characters; CDN off close to Auto in this scene. Door is not an instrumented noise target; no general low-light/defect claim. Keep Auto for provisional L09 JPEG reference and retain Off/ColourOff captures for further derivative analysis. Evidence CAM01_Denoise_Comparison.zip. 

**L12 classical RAW development:** existing L09_02 and L09B_02 DNG, compared to same-exposure matched original JPEG. LibRaw 0.21.4 C API, demosaic q=0 (bilinear), 2 (PPG), 3 (AHD), 4 (DCB), output sRGB, 16-bit intermediate TIFF, no automatic brightness, brightness 1, gamma 1/2.4 and toe 12.92, highlight mode 0 (no reconstruction of saturated RAW), user WB R/G/B/G=2.30/1/1.35/1 or 2.72/1/1.10. AHD gave lowest text chroma high-pass residual of tested demosaic modes and nearly highest text gradients (L09B gradient p95: 28.03/32.43/32.44/32.18 DN/pixel; text Cb RMS: 5.463/1.635/1.509/2.048 DN). Bare RAW had visible false-color edges compared with PiSP. L09B AHD near-saturation 0.1878% vs matched JPEG 8.5546%; output tone/brightness differs, not new sensor DR. Full-frame RAW derivatives show darker corners/uneven illumination (lens shading correction not matched to PiSP; no flat-field calibration). 

Classical derivatives via ImageMagick 7.1.1 Q16: AHD RGB→YCbCr, separate channels; Gaussian sigma 1.2 px on Cb and Cr only; Y USM `0x0.8+0.65+0.012`; optional local contrast Y second USM `0x8+0.15+0.02`; recombine explicitly RGB channel assignment then interpret YCbCr→sRGB, 16-bit TIFF. Also tested 3-iteration Richardson–Lucy on Y using assumed separable Gaussian sigma 0.75 px, radius 2, edge clamp, epsilon 1e-5, per-iteration clamp to [0,1] (heuristic display-domain filter, not calibrated PSF), and Y gamma 1.18 after USM. Originals untouched; no generative recovery.

| L09B_02 output (same sensor exposure) | Any channel ≥250-equivalent (%) | Door Y HP RMS (DN) | Text gradient p95 (DN/pixel) | Text Cb/Cr HP RMS (DN) |
|---|---:|---:|---:|---|
| PiSP JPEG | 8.5546 | 0.725 | 34.96 | 0.377/0.355 |
| AHD only | 0.1878 | 0.747 | 32.44 | 1.509/1.149 |
| AHD + chroma blur | 0.1825 | 0.747 | 32.44 | 0.456/0.340 |
| + USM | 0.1950 | 0.901 | 39.35 | 0.456/0.340 |
| + local contrast | 0.2233 | 0.989 | 45.23 | 0.456/0.340 |
| Chroma blur + RL | 0.2011 | 1.080 | 42.38 | 0.456/0.340 |
| USM + gamma 1.18 | 0.5100 | 0.774 | 35.66 | 0.456/0.340 |

Single matched frame per condition, same door/text ROIs, floating Y=0.299R+0.587G+0.114B; Cb/Cr scaled from B−Y/R−Y; high-pass sigma 1, border 4; gradients Sobel /8. Normalize 16-bit output to 8-bit-equivalent DN for comparison. Not directly identical to integer PIL YCbCr in L11. L09 AHD+chroma+USM: near-saturation 0.0327%, text gradient 36.65 vs original 35.98, door residual 0.848 vs 0.647. L09B AHD+chroma+USM is promising high-quality derivative: reduced near-saturation, stronger edge contrast and controlled false color. No convincing new resolvable characters; local contrast/RL can introduce halos/alter apparent features and are not archival evidence. L09 PiSP remains simplest provisional JPEG profile; preserve DNG and derivative provenance. L12 results are single-frame comparisons, no calibrated CCT, PSF, resolution or production inspection qualification.

**Next exact action (proposed, awaiting owner confirmation):** L13 multi-frame capture using an already running camera, fixed exposure/WB/focus after initial AF, bounded burst (e.g. 8 frames) and metadata/timestamps, compare aligned 1/2/4/8-frame averages against same-source single frame; characterize capture cadence and write/processing time separately, no actuation or robot standstill claim. Consider 6500 K L09B high-quality RAW candidate; then L14 classical local contrast/derivative evaluation and final report.0, followed by classical RAW development (including cold-light RAW headroom), multi-frame processing and local contrast. Preserve originals, record derivative settings, verify fine-detail retention / artefacts. Do not equate sharpened edges with new information or use generative reconstruction. Compare repeated frames; assess calibrated detail/representative composite targets before setting a production quality threshold.

### Post-test deliverables — owner requests, pending discussion and acceptance (24 December 2026)

- Consolidate the full bench methodology, conditions, original evidence references, measurements, limitations and conclusions in one dedicated test report under this Vision subsystem directory. Main architecture and engineering handover should retain concise conclusions and links, not duplicate the report. Preserve historical evidence.
- Provide comparative original and final processed images/crops with settings, provenance and lossless or original-format files as appropriate; no generative reconstruction. Agree artifact storage/size and Git references before adding binary artifacts.
- Derive lighting recommendations from measured dependencies (usable ROI signal, per-channel clipping, spectral/color quality, uniformity, glare, brightness, exposure, gain, geometry and distance). Recommend LED/COB characteristics and power only after calibrated or otherwise defensible optical/electrical measurements; distinguish HoneyComb nominal CCT from physical CCT and bench results from production requirements.
- Owner will supply real manual-inspection surface photographs as representative targets. Evaluate candidate capture presets against actual defects/surfaces and discuss operator selection versus automatic adjustment on Pi 5; no preset count, automatic algorithm or UI change approved yet. Hardware-independent camera/media contracts unchanged.
- Measure stop-to-capture-to-resume critical path: odometry stop request, verified standstill/settling, lighting stabilization, camera readiness/AF/AE as required, capture(s), durable original acquisition/buffering, and safe motion release. Distinguish exposure, inter-frame cadence, actual capture/commit latency and deferred processing. Consider postprocessing during motion or after inspection finish only within bounded resources and verified storage/ownership contracts. Derive minimum stationary duration for each approved preset from repeatable measurements, not CLI cold-start timeout or exposure alone. No motor integration or motion tests in current isolated bench.

These items are future discussion and deliverables, not new implemented requirements. Complete current V03.C bench trials before selecting architecture/presets or publishing final report.

**Decision gate:** V04.G — ACCEPT / OPTIMIZE / REPLACE based on measured inspection quality; currently OPTIMIZE, no replacement decision. V05 storage qualification, V06 camera service/live preview, V07 registry, V08 acceptance remain open. No operational media service, actuator control, full Vision hardware qualification or code implementation claimed.

[§03](../../en/03_Storage.md) · [§05](../../en/05_Inspection_Cameras.md) · [§06](../../en/06_Course_and_Zoom_Camera.md) · [§08](../../en/08_Inspection_Lighting.md) · [§19](../../en/19_Software_Architecture.md) · [Video & Media](../01_Operator_HUD/VideoMedia.md)
