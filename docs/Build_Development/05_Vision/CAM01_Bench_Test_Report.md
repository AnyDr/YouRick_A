# CAM-01 — Inspection camera bench test report

Date: 24 December 2026. Scope: Raspberry Pi Camera Module 3 Standard / Sony IMX708 on Pi 5 CSI, one channel only. Owner accepts this camera for continued YORIK-A Vision development (V04.G — ACCEPT); this does not certify defect detectability or production hardware. No original files changed, no generative processing, no robot actuation. Existing design contracts remain unchanged.

**Initial scope:** first CAM-01 (inspection camera, not CAM-05) on Pi 5 CSI. Camera Manager and media/data contracts remain hardware-independent. No source, service, network, authentication, control or actuator changes. RP-CAM-01 and other cameras were deferred throughout this bench.

- V01.A/B audit: GitHub baseline `9d29346`; target `526e2e8` differs only by documentation. Pi 5 Rev 1.1 ARM64, Debian 13.8, kernel 6.18.65+rpt-rpi-2712, Python 3.13.5, libcamera 0.8.0+rpt20261104, Picamera2 0.3.39, rpicam-apps 1.15.0; native imports OK, auto-detection enabled, NVMe ext4 with 872 GiB available at audit.
- V01.C: owner explicitly retained the temporary isolated Pi Restart/Shutdown exception for the single CSI-powered camera bench only. Pi remains isolated from all other robot hardware; no power request during capture/write. Shut down and physically disconnect supply before CSI handling. Reassess/disable exception before other robot hardware integration; not operational robot shutdown.
- V02 PASS: IMX708 registered by libcamera/Picamera2, stable device path `/base/axi/pcie@1000120000/rp1/i2c@80000/imx708@1a`, index 0; 4608×2592 10-bit sensor mode available. Two unhandled control notices observed during probe; no observed registration failure. Web service active, CPU 36.7 °C, throttled=0x0.
- V03.A PASS (capture only): full-resolution JPEG, 3.3 MiB; camera estimated 16.86 lx, 66.645 ms exposure, 11.253× analogue gain, AF Idle / AE Searching on the saved frame. Mode-switch CLI capture lacked temporal denoise; focus/exposure confirmation not established.
- V03.B PASS for bench lighting comparison: three independent CLI captures per condition, `rpicam-still` 1.15.0, 4608×2592 JPEG quality 100, ZSL, AF auto + autofocus-on-capture, automatic AE/AWB. All nine JPEGs and associated JSON checked in supplied archive `CAM01_Lighting_20261224_171904.zip` (originals held by owner outside Git). All nine AfState=2, AeState=2. DNG requested, not supplied or inspected. Individual AF duration not measured.

| Series | Camera estimated lx | Exposure ms | Analogue gain | Digital gain | AWB CCT K | FocusFoM |
|---|---:|---:|---:|---:|---:|---:|
| L01 ambient | 22.9 | 66.645 | 9.253 | 1.007 | 2597 | 1717 |
| L02 spotlight | 430.4 | 17.675 | 1.499 | 1.001 | 5105 | 2986 |
| L03 diffuse | 365.2 | 26.798 | 1.499 | 1.001 | 4968 | 1820 |

Three-frame means, not calibrated light measurements. L02 improves exposure but produces local glare/shadow; pixels with any JPEG channel ≥250: 1.356% in L02 vs 0.014% in L03 (not sensor clipping). L03 best overall illumination uniformity; slight magenta cast observed. Fine text readable; no calibrated resolution/defect target. Paper orientation changed between L01/L02; compared unchanged objects. FoM depends on texture and illumination, not an absolute sharpness metric. Initial 350–450 camera-estimated lx is a test reference only, not a production illumination specification.

### V03.C — Diffuse-light optimization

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



### L13 — persistent acquisition and RAW burst

HoneyComb nominal 6500 K, maximum normal brightness, original bench geometry. Native 4608×2592, 10-bit sensor, YUV420 and BGGR_PISP_COMP1 RAW, 10 buffers, queue disabled; 8 frames in one running session, exposure 49.977 ms, analogue 1.122807×, digital 1.000442×, manual WB R/B 2.72/1.10. Estimated camera Lux 447.6–447.8 (not calibrated), FocusFoM 5395–5400. AF succeeded in 1.343 s and lens fixed at 0.9419474 dioptres throughout burst. Frame start intervals 69.667–69.672 ms, mean 69.670 ms (14.35 fps). Acquired 1/2/4/8 frames by 0.062/0.132/0.270/0.550 s after burst start, excluding preparation and AF. Eight JPEG/DNG/JSON sets encoded and written in 4.167 s, ~219 MiB. No fsync/durability measurement. Owner observed system CPU ~26%, core 2 100%, total system memory ~1.04 GB specifically during encoding/saving, not capture; not per-process profiling. Main/raw allocated buffer sizes 17,915,904/11,943,936 bytes; ten pairs ~284.8 MiB, eight held ~227.8 MiB, excluding overhead. No four-camera scaling or concurrent storage/processing qualification.

Green Bayer-plane fit on three textured ROIs (x=2850:3350,y=1140:1430; x=1100:1600,y=1000:1800; x=100:800,y=1100:1700) indicated maximum interframe shift ~0.060 native pixel on this stationary bench. Affine intensity nuisance terms and smoothed gradients used; no resampling in mean. DNG 16-bit container, native 10-bit sensor; arithmetic rounded mean before AHD demosaic. Same WB and L12 chroma/USM recipe. Equal-size disjoint groups used for temporal noise estimates (differences divided by sqrt(2)); Gaussian sigma 1 Bayer-plane pixel and 4-pixel border for G residual in door ROI. Processed metrics use same L12 Y/gradient convention.

| Frames | Warm acquisition s | G temporal RMS (DNG counts) | G relative HP residual (%) | Processed door Y HP RMS (8-bit DN) | Text gradient p95 (DN/pixel) |
|---:|---:|---:|---:|---:|---:|
| 1 | 0.062 | 491.20 | 0.9845 | 0.925 | 39.957 |
| 2 | 0.132 | 346.66 | 0.8025 | 0.672 | 39.912 |
| 4 | 0.270 | 245.52 | 0.6935 | 0.549 | 39.924 |
| 8 | 0.550 | not measured independently | 0.6315 | 0.482 | 39.908 |

N=2/4 temporal residual follows approximately 1/sqrt(N); N=8 independent noise estimate not possible with only eight captures. Processed high-pass residual includes actual texture; 4-frame reduction 40.6% vs 1, 8-frame 47.9%; 4→8 only 12.2% further reduction. No demonstrated gain in resolved spatial features. Candidate 4-frame derivative balances latency and residual; 8 optional, not default. Evidence CAM01_Burst_Comparison.zip, timing.json, owner telemetry. Warm, stable, single camera only; no verified stop-to-resume or vibration duration.

### L14 — classical local contrast on matched burst

Source L13_01 original JPEG and 4-frame mean of L13_01–04 DNG (L12 recipe). Y-only second USM sigma 12 px, threshold 0.01, amount 0.15/0.30/0.50, explicit YCbCr channel recombination, 16-bit sRGB TIFF. Measurements use floating 8-bit-equivalent Y, door/text ROIs as above with 36-pixel border excluded; Sobel magnitude p95, Gaussian sigma 1 Y high-pass residual; full-image any-channel ≥250 equivalent. Different border from L13, so absolute numbers differ slightly. 

| Image | Text gradient p95 | Door Y HP RMS | Any ≥250 equivalent (%) |
|---|---:|---:|---:|
| L13 original JPEG | 35.854 | 0.609 | 12.1078 |
| JPEG 0.15 | 41.232 | 0.677 | 11.9624 |
| JPEG 0.30 | 46.602 | 0.748 | 12.0756 |
| JPEG 0.50 | 53.777 | 0.844 | 12.2883 |
| RAW4 baseline | 40.166 | 0.552 | 0.7297 |
| RAW4 0.15 | 46.185 | 0.612 | 0.7840 |
| RAW4 0.30 | 52.202 | 0.771 | 0.8534 |
| RAW4 0.50 | 60.238 | 0.895 | 0.9692 |

Mild 0.15 derivative is candidate; stronger settings magnify existing edges and residual, no calibrated extra resolvable features. PiSP and RAW tone/white balance/lens shading differ, so clipping is not an increase in sensor dynamic range. Original PiSP JPEG and DNG remain authoritative evidence; derivative annotated separately. Full lossless TIFF plus native 16-bit PNG crop pairs and original camera JPEGs: CAM01_Inspection_Before_After.zip, CAM01_Before_After_1to1.png; archive manifest and SHA256 checks included. Original L13 DNGs retained in burst archive; files held privately outside Git. SHA-256 of CAM01_Inspection_Before_After.zip: `62ec6c7e8247a418518f4b38961201cc3cb1c2a3d92b32ec773b9236c3a851ae`. SHA-256 of CAM01_Before_After_1to1.png: `e7a9f8329dd42f516b6b3f103ee15d415991a3a6c6631f6bbb3192238957c235`. L14 archive CAM01_L14_Comparison.zip. 

### Selected photographic evidence — before and after

![L01 ambient versus L03 diffuse light](evidence/L01_L03_lighting_overview.png)

**Figure 1 — lighting:** left L01_02 (ambient), right L03_02 (diffuse). Separate original JPEG exposures, not a same-frame software edit; object/paper arrangement may differ. Overview resized to 800×450 per panel, lossless PNG presentation.

![L13 original JPEG versus L14 four-frame RAW derivative](evidence/L13_L14_processing_overview.png)

**Figure 2 — full scene:** left original L13_01 ISP JPEG, right mean of L13_01–04 RAW frames developed with AHD/chroma filtering/USM and mild L14 local contrast (0.15). Overview resized to 800×450 per panel, 8-bit PNG for display; full-resolution 16-bit TIFF and original JPEG remain in the comparison archive. Different tone/lens shading is not new spatial information.

![Native pixel crop of L13 JPEG versus L14 RAW4 derivative](evidence/L13_L14_text_1to1.png)

**Figure 3 — native 1:1:** same pair, 350×140 pixels from x=2910, y=1215 in each original image, left JPEG and right processed RAW4, 16-bit lossless RGB PNG, no resampling. Demonstrates the local contrast/texture trade-off, not qualified defect resolution.

### Representative field material and decision

Owner supplied 10 field inspection photographs of curved glass-fibre composite with uneven illumination, specular highlights, dark regions, markings, fine lines, visible weave and pale irregular patches. Observations identify imaging requirements, not diagnosed damage type or severity. Image files are private references, not published in the repository. No physical composite coupon available; no detection-resolution curve, calibrated color or glare qualification. Owner accepts IMX708 Camera Module 3 Standard for development. Dedicated course/detail camera and its separate lighting retained.

### Distance-aware adaptive lighting — approved architecture, not implemented

Owner approved the architecture on 24 December 2026, including front LiDAR look-ahead geometry, per-camera sector prediction in a common pose/time frame, planned local range sensors in the camera row to verify/refine distance at the point, and camera optical feedback to refine illumination/capture settings. See [canonical §08.6.1](../../en/08_Inspection_Lighting.md) with coordinated §§05, 09 and 21. Geometry predictions are not guarantees of accuracy or complete surface coverage. Existing MAN/AUTO, CCT, motion, and separate detailed camera/light ownership remain unchanged. Exact presets/frame count, sensor quantity/model/placement, AF-per-burst policy, thresholds and code remain open. 

### Preliminary flux sizing (not a calibrated minimum)

Observed quality reference is camera-estimated ~350–450 lx at low analogue gain ~1.123× and exposure 40–60 ms, not incident lux measured with a meter. Ambient L01 estimated 22.9 lx with ~9.25× gain and 66.6 ms, poorer quality. No universal detection threshold, minimum reflectance, calibrated lamp output or field minimum available. For screening only, assume actual target E=350 lx, no ambient, point Lambertian source on-axis, effective geometry/optical factor η=0.70 (illustrative, not measured). Pair total length 0.48 m from chapter 08. Flux model Φ=π E d²/η; subtract measured ambient contribution where appropriate. Point-source approximation poor at close distances and with separated, extended arcs; qualify with actual photometry. See [inverse-square law](https://www.ncbi.nlm.nih.gov/books/NBK11513/) and [SK-LED 22987](https://sk-led.com/led-streifen/led-streifen-12v/cob-cct-led-streifen-10-mm-608-leds-m-12v-14w-m-1490-lm-m-5m-2700-6500k-cri-90-ip33-tunable-white/22987).

| Distance m | Pair ideal lm | Pair with η=0.70 lm | Required lm/m at selected CCT |
|---:|---:|---:|---:|
| 0.20 | 44 | 63 | 131 |
| 0.30 | 99 | 141 | 295 |
| 0.50 | 275 | 393 | 818 |
| 0.75 | 619 | 884 | 1841 |
| 1.00 | 1100 | 1571 | 3272 |
| 2.00 | 4398 | 6283 | 13090 |

At 6500 K candidate CW 842 lm/m ×0.48=404 lm/pair; warm channel 650 lm/m ×0.48=312 lm/pair; combined 1492 lm/m cannot be presumed at selected CCT. Model CW output ≈360 lx at 0.5 m, 90 lx at 1 m and 22.5 lx at 2 m with η=0.70. Candidate provisional screen at 0.5 m: ~820 lm/m available at chosen CCT, preferably ≥1000 lm/m for margin (not a hard physical lower limit). Proposed near working range and external illumination for distant compartment must be agreed; no change to 12 V branch, power budget, LED selection or lighting ownership approved by this report. 2 m surface has ideal perpendicular GSD ~0.56 mm/px with 66°/4608, 1 mm ~1.8 px; more light cannot overcome insufficient optical detail. External illumination or detail camera instead of oversized onboard power may be preferable. Measure incident illuminance, CCT, current, uniformity, glare, PWM banding and actual defect visibility at distance before production threshold.

### Outstanding qualification

- Bench test complete; no representative physical coupon, calibrated optical resolution, photometry, or full field qualification.
- V05 original storage integrity, bounded buffering and durable write; V06 live preview; V07 Data Registry; V08 acceptance open.
- Stop-to-resume critical path: verified standstill/settling, lighting stabilization, camera preparation/AF, capture, safe original ownership and verified storage per current contract. Warm L13 independent AF+capture: ~1.405/1.613/1.893 s for 1/4/8 frames if serial; these exclude all other terms. 4.167 s save for 8 measured only; no measured 4-frame durable write, multi-camera concurrency or safe motion restart. Deferred processing proposal must preserve bounded resources/backpressure and motion/control ownership. No motion tests, no hardware dispatch.
- Distance-aware architecture approved, implementation and preset bounds/AF policy/photometry remain open. No further camera module or Pi Zero integration until next block explicitly agreed.
