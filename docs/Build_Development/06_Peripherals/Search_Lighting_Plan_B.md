# Search Lighting — Plan B (fixed TIR optics)

Approved by owner on 26 December 2026 for procurement and prototyping; formerly research variant C. Compare with [Plan A (zoomable 18650 modules)](Search_Lighting_Plan_A.md). This is a comparative build plan, not a production selection, physical verification result or modification of the authoritative [§08 baseline](../../en/08_Inspection_Lighting.md). No orders confirmed.

## Configuration

- Four individual light modules (two MID and two FAR), no flashlight body, battery, original driver or Copper Pill. Each has a Luminus SFT-25R 5000 K LED on copper DTP MCPCB, fixed TIR lens assembly and passive aluminum heatsink with continuous flat base. The heatsink is the structural and thermal base; open fin channels must remain unobstructed.
- Same LED as Plan A: 3535 Gen 2, CRI ≥70, supplier flux/tint bin F9 DB (not a verified full manufacturer ordering code). 16 × 1.5 mm MCPCB preferred for commonality; 20 × 1.5 mm boards for fit experiments, same LED batch where possible.
- FAR: two LEDiL CA18102_TINA-Y-RS; MID: two CA18104_TINA-Y-M. Both Ø16.1 × 10 mm assemblies include holder, locating pins and tape. Fixed optics, no zoom mechanism.
- Primary heatsink: Fischer Elektronik ICK LED R 33 × 16.5 (Ø33 mm, 16.5 mm tall, 3.5 mm solid base, nominal 13.87 K/W). Reserve thermal candidate: ICK LED R 40 × 27 (Ø40 mm, 27 mm tall, 5 mm solid base, 9.41 K/W). Smaller Ø32 × 14 mm part (15.23 K/W) was considered but not selected for procurement.
- LED → DTP MCPCB → thin thermal interface → flat aluminum base → fins → air. Screw mounting with thermal compound or qualified thermal adhesive; no drilling into MCPCB traces. Retain the lens separately at its design height above PCB; do not rely on pressure on the LED or fill the optical cavity with adhesive.
- Custom PTZ mount/strain relief and optional protective cover are to be designed after receipt. No IP rating assumed. Keep driver electrically insulated, accessible and away from the LED heat path; locate beside/behind heatsink without blocking convection. Exact driver housing/mount, overall envelope, mass and torque are pending. Approximate bare optical stack height 28 mm (16.5 + 1.5 + 10 mm plus interface/assembly tolerance), excluding mounting, driver and wiring.

## Common electrical and control contract

Retain Plan A electrical design and verification requirements; no additional board, rail or controller. Each lamp has one Electrokit EKM033 (41036499, 32 × 10 mm) CC buck driver. Existing protected 12 V PB09 branch, common AUX ground, two 3.3 V ESP32-S3 PWM outputs (MID/FAR; two DIM inputs per group), 2 kHz hardware PWM initial setting. Verify fanout, GPIO and peripheral allocation, supply headroom and branch protection before integration.

- Open both factory current jumpers, fit 0.1 Ω 1% sense resistor (≥0.25 W; 0.5 W if space permits), FB to GND per vendor; nominal 990 mA. Measure current before sustained operation. Do not short LED− to GND/chassis or bypass the sense path. Firmware brightness limits alone cannot enforce a safe peak current.
- DIM floating otherwise produces ~33% brightness: verified local pull-down is required for default OFF on startup/reset/high impedance/disconnection. Resistor value remains TBD from bench verification; stuck HIGH is not prevented by pull-down. Check backfeed, logic levels and supply sequencing. No reverse-polarity protection; no hot plug.
- Same keyed, latched 2×2 Molex Micro-Fit 3.0 candidate as Plan A: pin 1 +12 V, 2 GND, 3 PWM, 4 reserve (insulated; no new GPIO/sensor allocation). Supply side recessed female contacts; confirm actual cavity mapping and cable retention.
- Build two independent complete prototype sets for direct comparison without re-soldering. Common driver, power and interface are preferred; ability to exchange only the suspended light/heatsink/optic while keeping the driver and supply installed is desirable, not a mandatory acceptance criterion. Do not impose a new connector or PCB merely to achieve this preference.

## Open mechanical interface

Optical simulation compatibility does not establish mechanical fit. TINA-Y holder Ø16.1 mm nearly matches the 16 mm MCPCB diameter; locating pins are 8.6 mm center-to-center and the stock MCPCB has no confirmed matching holes. Solder pads and leads may interfere with the holder and optical seating. Verify with received parts before bonding: PCB/holder dimensions, pin interference, LED center/height, wire exit, pad clearance and retention. Evaluate the 20 mm MCPCB and a pinless optic/holder solution if necessary without changing the lens optical position; no alternative optic SKU approved until verified. Do not assume simply removing locating pins solves wire clearance or alignment. Avoid solder shorts and mechanical load on LED package. This is the main unresolved Plan B assembly question.

## Calculated operating envelope (not measurements)

Electrical: same design target as Plan A, 0.99 A per LED, ~3 W LED electrical input each, ~12 W total LED load, ~13–15 W total branch input (~1.1–1.25 A at 12 V), ~440 lm per LED before optics (F9 interpolation at 85 °C). All estimates require measurement.

Manufacturer optical simulation for the SFT-25R family (not measured on the procured 5000 K assembly): FAR ~10° FWHM, ~89% optical efficiency, peak intensity ~18.1 cd/lm; MID ~26° FWHM, ~88%, ~4.2 cd/lm. Treat values as indicative; use actual optic/LED report and bench results. The following idealized estimates assume two co-aligned lamps per group, 440 lm each, no obstruction or losses beyond the simulated optic profile, and inverse-square peak scaling.

| Distance | FAR FWHM diameter / peak lux | MID FWHM diameter / peak lux |
|---|---|---|
| 5 m | 0.87 m / ~637 lx | 2.31 m / ~148 lx |
| 10 m | 1.75 m / ~159 lx | 4.62 m / ~37 lx |
| 20 m | 3.50 m / ~40 lx | 9.23 m / ~9 lx |
| 30 m | 5.25 m / ~18 lx | 13.85 m / ~4 lx |

Thermal screening uses a conservative 3 W dissipated heat per LED and nominal heatsink-to-air resistance. Main Ø33 mm: ~42 K rise (~67 °C at 25 °C ambient); reserve Ø40 mm: ~28 K (~53 °C). These are not measured junction temperatures or safety limits. Actual convection depends on orientation, enclosure/clearance, ambient and power; add MCPCB/interface/junction temperature rise and driver effects. Verify equilibrium at worst qualified ambient and duty; select the larger heatsink if necessary.

## Combined procurement list — Plan A and Plan B

Approved prototype quantities including development spares; these are planned purchases, not expenditure. Two separate four-lamp sets. Some spare LEDs/boards and driver parts may be sacrificed in initial experiments. Prices are indicative listings from the design research, not live checkout quotations; verify stock, VAT, shipping and exact variants before ordering.

| Item | A working | B working | Additional | Total to procure | Source / detail |
|---|---:|---:|---:|---:|---|
| SFT-25R 5000 K F9 DB on 16 mm copper DTP | 4 | 4 | 2 | 10 | [Kaidomain S030989](https://kaidomain.com/SFT-25R-29W-7_5A-2000-Lumens-SMD-3535-LED); select board |
| SFT-25R 5000 K on 20 mm copper DTP | 0 | 0 | 4 | 4 | Same source, mechanical experiment |
| EKM033 | 4 | 4 | 2 | 10 | [Electrokit 41036499](https://www.electrokit.com/en/led-drivare-step-down-4-30v-/-330-660ma) |
| SK98 or equivalent 18650 zoom host | 4 | 0 | 1 | 5 | [UltraFire 5-pack](https://www.ultrafire.com/de/collections/compact-flashlights/products/sk98-edc-mini); pill fit TBD |
| ICK LED R 33 × 16.5 | 0 | 4 | 1 | 5 | [Reichelt 228002](https://www.reichelt.de/de/de/shop/produkt/kuehlkoerper_fuer_led_33_mm_alu_13_87_k_w-228002), €8.15 each |
| ICK LED R 40 × 27 | 0 | 0 | 2 | 2 | [Reichelt 101003](https://www.reichelt.de/de/de/shop/produkt/led_kuehlkoerperdisc_40_x_27_mm-101003), €13.90 each |
| CA18102 TINA-Y-RS FAR | 0 | 2 | 1 | 3 | [DigiKey](https://www.digikey.de/de/products/detail/ledil/CA18102-TINA-Y-RS/17738426) |
| CA18104 TINA-Y-M MID | 0 | 2 | 1 | 3 | [DigiKey](https://www.digikey.de/de/products/detail/ledil/CA18104-TINA-Y-M/17738412) |
| Micro-Fit 3.0 mating 4-pin set | 4 | 4 | 2 | 10 sets | [43025-0400 female housing](https://de.rs-online.com/web/p/steckergehause-und-stecker/2332753), [43020-0400 male housing](https://www.reichelt.de/de/de/shop/produkt/molex_crimpgehaeuse_-_micro-fit_-_2x2-polig_-_stecker-236622); confirm orientation/fit |
| Crimp contacts | — | — | spare contacts | ≥40 of each gender | [43030-0007](https://www.reichelt.de/de/de/shop/produkt/molex_crimpkontakt_-_micro-fit_-_buchse-236641), [43031-0007](https://www.reichelt.de/de/de/shop/produkt/molex_crimpkontakt_-_micro-fit_-_stift-190288); 20–24 AWG, buy extra for crimp practice |
| 0.1 Ω sense resistors, pull-down assortment, wiring, electrical insulation, thermal compound/adhesive, mounting and strain relief | — | — | development stock | TBD | Per Plan A electrical/thermal requirements; pull-down value and physical mounts TBD |
| Cu-ETP rod/solid pill and machining | as required | 0 | TBD | TBD | Only if Plan A host teardown requires it |

## Next steps and comparative qualification

1. Procure and inspect exact components; record actual purchases in the central resource workbook only after owner confirmation. Check fit on one sample before assembling the remaining lamps.
2. Build one of each variant. Confirm LED/optic seat, electrical insulation, cable clearance and retention. Use current-limited bench supply and verify current, PWM, OFF/ON, duty sweep, boot/reset/disconnect default OFF, power sequencing/backfeed and branch input power per Plan A.
3. Thermal soak both at same LED current/duty, ambient and orientation; record LED board/case and driver temperatures, equilibrium and junction estimate. Confirm actual permitted temperature limits before formal acceptance; do not use software cap alone to compensate for inadequate hardware protection.
4. Compare MID/FAR peak lux, beam width/uniformity and stray light at matched distances and power. Record RAW/JPEG/video quality with CAM01, stable light during capture, actual exposure metadata, flicker OFF/ON at representative low-to-full duty and short/manual/automatic exposures, main + search combined. 2 kHz period 500 µs; assess 500/1000 µs anti-flicker settings as described in Plan A. No guarantee; no camera firmware changes authorized here.
5. Assemble complete four-module sets; check PTZ dimensions, mass, inertia/torque, cable movement, thermal clearance, two group controls, supply dips, EMI, failure/recovery and serviceability. Confirm existing PB09 capacity and resources before integration. Agree measurable lux/beam, temperature and banding acceptance thresholds before formal qualification.
6. Compare actual performance, complexity, cost, cooling, size, weight, serviceability and replaceability. Select production configuration only after evidence and owner approval; then reconcile mirrored baseline and registers. No presumption that either plan wins.

## References

- [Fischer Ø33 model and dimensions](https://www.traceparts.com/en/product/fischer-elektronik-gmbh-co-kg-ick-led-r-33-x-165-for-led-o-33-x-165-mm-o-x-h?CatalogPath=FISCHERELEKTRONIK%3AFISCHERELEKTRONIK.010.015.040&Product=30-22012018-109555) · [Fischer Ø40 datasheet](https://www.farnell.com/datasheets/809513.pdf)
- [LEDiL TINA-Y family and mechanical drawing](https://www.mouser.de/new/ledil/ledil-tina-y-led-lighting-lens-assemblies/) · [FAR optical assembly datasheet](https://media.distrelec.com/Web/Downloads/_t/ds/CA18102_TINA-Y-RS_eng_tds.pdf)
- [Luminus LED datasheet](https://download.luminus.com/datasheets/Luminus_SFT-25R-WES-A_3535_Datasheet.pdf) · [EKM033 manufacturer documentation](https://docs.electrokit.com/en/modules/EKM033/)
- [Plan A](Search_Lighting_Plan_A.md) · [Subsystem handover](Developing.md) · [Power Budget](../../registers/Power_Budget.csv)
