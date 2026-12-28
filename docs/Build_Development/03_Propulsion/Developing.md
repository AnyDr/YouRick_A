# SubS01 · Propulsion

**Progress — 28 December 2026:** H01 development approved. CAN HAT installed; SocketCAN and DJI feedback unverified. Owner reports both the HAT–DJI Motion Controller CAN link and all four motor connections disconnected. This is the current development configuration, not verified hardware status.

**Development boundary:** proceed with software and disconnected-interface tests; connect CAN after electrical checks, independently of motor connection. Reconnect motors only when needed for feedback/bench qualification, with wheels raised or equivalent movement restraint under owner control. Existing normal-operation protections, source/lease fences and field qualification remain unchanged. No operational motion capability is claimed.

**Approved sequence:** H01.1 CAN hardware/SocketCAN; H01.2 genuine DJI telemetry; H01.3 command/loss qualification on protected bench; H01.4 Motion Service; H01.5 SCH/SSM integration; H01.6 SDH/Logger; H01.7 HUD; H01.8 manual-motion acceptance. Current wheel profile DJI Mecanum; no AUTO, Mission or Navigation expansion. Review each implementation block through the architecture gate.

**Next:** read-only Pi CAN/SPI inventory, verify exact HAT revision/termination and isolation. Review external HAT power separately before hardware changes; the existing EKM002 branch remains authoritative until a verified alternative is approved.

[§01](../../en/01_Chassis.md) · [§04](../../en/04_Communication_Buses.md) · [§16](../../en/16_Safety_and_Diagnostics.md) · [§19](../../en/19_Software_Architecture.md)
