# Vision — conceptual development

## YORIK-RND-003 — Near-infrared inspection imaging

2026-12-25 | Research candidate — owner-approved investigation; no purchase, implementation or qualification yet.

Evaluate one Raspberry Pi Camera Module 3 NoIR (normal FoV) against the existing IMX708 Standard camera. Hypotheses: additional near-infrared illumination may reduce required visible lighting or reveal useful contrast in composite defects. NoIR has no IR-cut filter; it is not thermal imaging and cannot image in total darkness without illumination. Energy savings and improved defect visibility are unproven.

**Proposed bench tests**
- Use real blade composite specimens, representative known defects and a reference detail/color target; fix geometry, distance, camera mode and repeatable lighting.
- Compare Standard and NoIR under white light; test NoIR under near-IR (e.g. 850/940 nm LED) and mixed white/IR light. Use safe, appropriately rated illuminators.
- Capture RAW and processed frames; compare matched exposure/gain and matched image quality separately. Record autofocus success, sharpness, noise, defect contrast, color accuracy, exposure duration, source electrical power and energy per capture. Lux is applicable to visible illumination, not a measure of near-IR irradiance.
- Evaluate whether the NoIR channel adds reproducible, useful diagnostic information or reduces total lighting energy without compromising defect visibility or capture time. Agree quantitative acceptance limits before qualification.

Keep four Standard inspection cameras and current Vision development priorities unchanged. Consider NoIR as a supplemental modality only if comparative evidence justifies a separate architecture decision.

Sources: [Raspberry Pi Camera Module 3 specification](https://www.raspberrypi.com/products/camera-module-3/), [Raspberry Pi camera documentation](https://www.raspberrypi.com/documentation/accessories/camera-module-3.html).

[Technical baseline](../../en/05_Inspection_Cameras.md) · [CAM01 bench test report](../../Build_Development/05_Vision/CAM01_Bench_Test_Report.md)
