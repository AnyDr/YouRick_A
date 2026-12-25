# SubS04 · Peripherals

**Progress** — Firmware work pending.

**Next** — Agree on UART behavior, failure handling and acceptance criteria before implementation.

**Pan-Tilt mechanical review** — Owner would prefer approximately 220° total Pan travel. Current §07 baseline remains 180° (−90°…+90°) until geometry, cables, servo range and loads are verified and the change is approved. HUD reads calibrated limits from the profile. See [Course PTZ Control](../01_Operator_HUD/MainHUD.md#05--course-ptz-control--approved-77).

**Pan-Tilt power revision — approved 25 Dec 2026; implementation pending.** Replace the shared 5 V servo supply with a dedicated protected 12 V DC/DC branch from the AUX distribution, independent of the 5 V compute/peripheral and 12 V lighting rails. Retain Waveshare Bus Servo Adapter (A), SKU 25514 (rated 9–12.6 V input; servo supply passes through, 3.3 V UART logic). Replace the 5 V STS3032-C036 selection with compact compatible 12 V servos; do not connect the former model to 12 V. At Pan-Tilt/lighting implementation, select the servos and converter from torque, simultaneous peak/stall current, wiring, braking transients and thermal requirements; verify voltage dips, backfeed, protection and uninterrupted computing operation. Common AUX ground remains; this is not galvanic isolation. The existing §07/§14 and registers describe the former 5 V design and must be reconciled before procurement/integration of the revised servo power path. No component selection, implementation or qualification yet. [Adapter specification](https://docs.waveshare.com/Bus_Servo_Adapter_A) · [Schematic](https://files.waveshare.com/wiki/Bus-Servo-Adapter-%28A%29/Bus%20Servo%20Adapter%20%28A%29-Sch.pdf).

[§07](../../en/07_Pan_Tilt.md) · [§08](../../en/08_Inspection_Lighting.md) · [§13](../../en/13_Peripheral_Controller.md) · [§16](../../en/16_Safety_and_Diagnostics.md)
