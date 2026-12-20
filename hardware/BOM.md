# Bill of materials

| Qty | Part | Notes |
|---|---|---|
| 1 | Raspberry Pi 4 Model B | Vision unit: YOLO inference + web dashboard |
| 1 | Microsoft USB webcam | Mounted above the drop opening, looking down |
| 1 | ESP32 dev board | Control unit, Wi-Fi endpoint |
| 1 | REV Spark MAX motor controller | PWM input from the ESP32 |
| 1 | Mini CIM motor + 20:1 reduction | Rotates the carousel |
| 1 | REV Through Bore Encoder | Absolute angle (0–359°) via duty-cycle output |
| 1 | Hobby servo, ~10 kg·cm (Steren) | Trapdoor |
| 1 | 12 V, 500 W power supply (internal fuse only) | Motor + Spark MAX only (logic powered separately) |
| 1 | Large plastic planter | Bin body |
| 1 | Wooden base | Holds the motor and keeps the bin stable |
| — | Cardboard sheets | Compartment dividers and lid (prototype; to be replaced with a sturdier material) |

## Power notes

The first build powered everything from one old supply. The motor's current
draw tripped it and reset the ESP32. The current prototype uses separate rails:
the supply feeds only the Spark MAX and motor, and the ESP32, servo and encoder
run from USB. A dedicated, correctly sized supply with a regulated logic rail is
on the roadmap (custom PCB).

Schematics: [`esp32-schematic.png`](esp32-schematic.png) (ESP32 control wiring) · [`motor-power-schematic.png`](motor-power-schematic.png) (12 V supply, Spark MAX and motor)
