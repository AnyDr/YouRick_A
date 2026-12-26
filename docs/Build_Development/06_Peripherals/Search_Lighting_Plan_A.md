# Search Lighting — Plan A (zoomable modules)

Approved by owner on 26 December 2026 for procurement and prototyping; formerly research variant B. Former variant C is now Plan B, a separate comparative prototype. No purchase, physical test or final production selection is implied. This detailed build plan supplements [§08](../../en/08_Inspection_Lighting.md), not a change to the authoritative system baseline or registers.

## Configuration

- Four identical zoomable 18650-format housings (SK98 or equivalent; not AA/14500), with original LED, driver, switch/current path and battery removed. No cell installed. Individual CC buck driver inside each housing, electrically insulated from metal. Reuse the stock aspheric lens/zoom mechanism; two lights MID and two FAR, mechanically set and independently controlled by group.
- Luminus SFT-25R 5000 K, 3535 Gen 2, CRI ≥70, flux bin F9, chromaticity bin DB; mounted on copper DTP MCPCB. 16 mm diameter × 1.5 mm proposed pending pill measurement. Same batch preferred. Do not equate the retailer's DB bin with a verified full manufacturer ordering code.
- Four Electrokit EKM033 (41036499, 32 × 10 mm), one per LED; existing protected 12 V Search Lighting branch (PB09), common AUX ground, no new rail or MCU. Two independent 3.3 V PWM outputs from ESP32-S3, one per MID/FAR group with fanout to two compatible DIM inputs. Each driver regulates its own LED; no parallel raw LED outputs. Confirm fanout loading and GPIO/timer allocation before wiring.
- EKM033: open both factory current jumpers; fit 0.1 Ω 1% sense resistor (≥0.25 W; 0.5 W if space permits) between FB and GND per manufacturer; nominal 990 mA. Confirm actual current and solder joints. Do not bypass the sense path (LED− must not be shorted to GND or chassis).
- 2 kHz hardware PWM (500 µs period) initial setting within vendor recommended range, active high. No level-shifter/DAC/PWM-to-analog board. DIM open circuit produces ~33% brightness per module documentation: install an appropriate local pull-down, size and verify experimentally; default OFF at boot/reset/high-Z/disconnection required, not yet proved. Fault-stuck HIGH is not covered by a pull-down. Observe no backfeed when ESP or driver supply is absent, verify input levels and power sequencing. EKM033 has no reverse polarity protection. Branch protection remains independent of software. De-energize before replacement; no hot plug.
- Four-pin keyed, latched 2×2 connector preferred. Proposed Molex Micro-Fit 3.0, cable/retention and mechanical fit pending. Logical pins: 1 +12 V, 2 GND, 3 PWM, 4 reserve (potential temperature data; no sensor or GPIO allocated). Confirm numbered cavity mapping/orientation before assembly. Recessed female contacts on supply side. Insulate reserve. No new temperature sensor is mandatory; measure on bench.
- Thermal path: LED → DTP MCPCB → thin thermal interface → solid metal pill → aluminum body → air. If stock pill hollow, fabricate Cu-ETP insert from rod sized after disassembly; ensure close contact and electrically insulating thermal adhesive where bonded. Keep lens distance, focus and LED centering correct; isolate driver and wiring from copper/body; secure screws/adhesive, strain relief and harness through full PTZ travel. No IP rating retained by assumption after modification. Check actual assembly mass, balance and PTZ torque.

## Prototype BOM and sourcing

Quantities for four working lamps; optional fifth housing/LED/driver for spare or initial experiments only. Indicative listings checked during design, not actual purchases. Exact sizes and delivered prices to confirm.

| Item | Qty | Part / supplier | Status |
|---|---:|---|---|
| 18650 zoomable host | 4 | [UltraFire SK98 5-pack](https://www.ultrafire.com/de/collections/compact-flashlights/products/sk98-edc-mini) (one reserve; listed 114 × 30 × 22 mm, 80 g/host, $37.99/pack) | Candidate; actual pill and lens fit unverified |
| LED + DTP MCPCB | 4 | [Kaidomain S030989, 5000 K F9 DB](https://kaidomain.com/SFT-25R-29W-7_5A-2000-Lumens-SMD-3535-LED); select 16 mm copper DTP; 10/20 mm options | Selected LED; board diameter provisional |
| CC buck driver | 4 | [Electrokit EKM033 / 41036499](https://www.electrokit.com/en/led-drivare-step-down-4-30v-/-330-660ma), listed 49 SEK each (196 SEK/4) | Preferred; qualification pending |
| Sense resistor | 4 | 0.1 Ω, 1%, 0.25–0.5 W | Final physical mounting TBD |
| Pull-down resistor | 4 | Value TBD from DIM test | Required for default OFF |
| Female housing | 4 | [Molex 43025-0400, RS](https://de.rs-online.com/web/p/steckergehause-und-stecker/2332753) | Candidate |
| Male housing | 4 | [Molex 43020-0400, Reichelt](https://www.reichelt.de/de/de/shop/produkt/molex_crimpgehaeuse_-_micro-fit_-_2x2-polig_-_stecker-236622) | Candidate |
| Female crimp contacts | 20 | [Molex 43030-0007](https://www.reichelt.de/de/de/shop/produkt/molex_crimpkontakt_-_micro-fit_-_buchse-236641), 20–24 AWG, spare contacts included | Candidate |
| Male crimp contacts | 20 | [Molex 43031-0007](https://www.reichelt.de/de/de/shop/produkt/molex_crimpkontakt_-_micro-fit_-_stift-190288), 20–24 AWG, spare contacts included | Candidate |
| Solid pill/Cu-ETP rod | 4 inserts if required | Diameter/length TBD | After host teardown |
| Thermal interface/adhesive | 1 set | Electrically insulating, thin bond line, rated for measured temperature | TBD |
| Wire/driver insulation, strain relief and mount | 4 sets | 0.25–0.5 mm² within connector contact/insulation limits; suitable isolation and retention | TBD |

Backup driver only: [MikroE MIKROE-3297 LED Driver 5 Click](https://www.mikroe.com/led-driver-5-click), TPS54200, direct 3.3 V PWM-to-analog dimming. Not in main BOM. If revisited, configure hardware current within module rating (0.15 Ω gives nominal 1.33 A in analog mode; limit commands to 1 A only after thermal qualification of hardware maximum, or fit 0.20 Ω for 1 A hardware cap). Do not use 0.10 Ω for a 2 A analog setpoint.

## Calculated operating envelope (not measurements)

| Parameter | Estimate/design setting |
|---|---|
| LED current | 0.99 A per LED |
| LED power | ~3 W each, ~12 W total (forward voltage varies) |
| Total input power / 12 V current | ~13–15 W / ~1.1–1.25 A; verify efficiency in 12 V to single-LED topology |
| LED output before optics | ~440 lm per LED, ~1760 lm total; interpolation of F9 data at 85 °C, not a photometric measurement |
| PWM | 2 kHz, initial; main Inspection Lighting unchanged (25 kHz candidate) |
| Light CCT | Fixed 5000 K; actual tint and uniformity to measure |
| Beam / range | MID and FAR set by adjustable optics; lux at distance and actual beam profile TBD |

## Camera compatibility and verification

EKM033 digital DIM switches LED current in pulses. At 2 kHz the period is 500 µs. A stable ideal periodic source integrates equally across rolling-shutter rows when actual exposure is an integer multiple of its period. A 1000 µs period is common to 2 kHz and 25 kHz; investigate libcamera/Picamera2 AeFlickerMode=FlickerManual and AeFlickerPeriod=1000 (or 500 for Search alone). Test supported range on target runtime; automatic adjustment depends on auto exposure/gain, and sensor line quantization, clocks, ambient sources, duty cycle and changing light prevent a guarantee. When manual, choose suitable actual exposure and check metadata. No changes to camera code here. Keep light setpoints stable across the entire capture, protection overrides; no forced exposure that compromises blur/quality. Do not treat postprocessing as a substitute for valid original inspection images.

Verification gates before production selection:

1. Teardown one host: geometry, pill, MCPCB seat, clearances, electrical isolation, heat path, lens center/focus and driver retention.
2. Current-limited bench power: verify polarity, 0.99 A target (tolerance per measured driver/resistor), stable output, 0/100% OFF/ON, sweep duty including low values, actual 2 kHz and waveform, branch input power, fault and power sequence behavior. Check default OFF for boot/reset/high-Z and detached PWM. Do not hot-plug LED output.
3. Thermal soak at worst qualified ambient and 100% duty: record LED board/case/driver temperatures and stable state; establish limits from datasheets, junction estimate and actual assembly. Check metal clearances and cable strain.
4. Measure fixed-distance MID/FAR lux, beam width and uniformity at matched power; assess glare/stray light, camera image quality, RAW/JPEG/video, flicker OFF/ON across 5/10/25/50/75/100% duty, automatic/manual exposures incl. short ones, main + search combined. Use actual exposure metadata. Repeat for Plan B under matched conditions. Numerical acceptable lux/beam/banding/thermal limits to agree before formal acceptance.
5. Full four modules and PTZ: two group controls, independent electrical failure, supply dips, EMC, harness interference, mass/torque, safe recovery, no capture setpoint change. Confirm PB09 fuse/rail/headroom and resource map before integration.

## Comparison contract

Plan B (formerly C): same LED, preferably same driver, 12 V branch, MID/FAR PWM and pinout; fixed optics and heatsink module instead of zoom body. Compare at same LED current, same camera/exposure/target and distance; compare delivered lux/beam/thermal/stability, mass, envelope, cost, serviceability. Desirable, not mandatory: exchange only light/heatsink/optic assembly on the suspension and keep driver/power in place; a detachable driver cartridge may be evaluated if it is simpler than duplicating drivers. No final ranking until both measured.

## References

- [EKM033 manufacturer documentation](https://docs.electrokit.com/en/modules/EKM033/)
- [TI TPS92200 datasheet](https://www.ti.com/lit/ds/symlink/tps92200.pdf)
- [Luminus SFT-25R-WES-A 3535 datasheet](https://download.luminus.com/datasheets/Luminus_SFT-25R-WES-A_3535_Datasheet.pdf)
- [Picamera2 documentation and source](https://github.com/raspberrypi/picamera2)
- [Raspberry Pi libcamera AGC implementation](https://github.com/raspberrypi/libcamera/blob/main/src/ipa/rpi/controller/rpi/agc_channel.cpp)
- [Plan context and existing baseline](Developing.md) · [Power Budget](../../registers/Power_Budget.csv)
