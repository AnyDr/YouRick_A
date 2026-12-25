# SubS02 · Autonomous power and M3

**Progress** — M3 open. Autonomous power integration remains last.

**Open** — Verify Makita DATA/ENABLE levels before choosing interface circuitry. Record measured loads in the [power budget](../../registers/Power_Budget.csv).

[§14](../../en/14_Power_System.md) · [§15](../../en/15_Battery_Management_System.md) · [§16](../../en/16_Safety_and_Diagnostics.md) · [§18](../../en/18_System_Integration.md)

**25 Dec 2026 procurement / interface review.** Owner previously confirmed two LXT packs and two compatible docks purchased; cart contains two ESP32-S3-Zero-M (YBMS qualification candidate) and one SN65HVD230 CAN Board for both Matek nodes on the internal DroneCAN bus. No final MCU pin map or qualification. Two external GXCAS GX18B20S sensors (AniMage BOM-009 candidate) and one fan control output requested; verify fan method (typical three-wire fan has tach rather than speed-command pin). Cart does not show the two Matek monitors, two Protect+ units, accessible slot fuses, sensors, fan or protected diagnostic interface components. Verify existing stock before procurement. Rosvall reverse-engineering: yellow connector pin 2 DATA, pin 6 ENABLE, numbering starts closest to B-; signal reference B-. Other contacts not used. OBI discussion reports ENABLE acting as BMS MCU supply on a specific BL1850B revision; do not directly drive from GPIO or assume 3.3/5 V suitability. Measure contact orientation, voltage, current and backfeed with protected current-limited test interface. [Rosvall](https://github.com/rosvall/makita-lxt-protocol) · [OBI connector discussion](https://github.com/mnh-jansson/open-battery-information/discussions/76) · [BOM](../../registers/BOM.csv).
